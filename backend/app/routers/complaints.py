import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from app.database import get_conn, save_media_bytes
from app.security import get_current_claims, require_roles
from app.services.ai_engine import CATEGORIES, analyze_complaint_ai, translate_multilingual
from app.services.geo_priority import (
    calculate_priority,
    classify_road_region,
    compute_sla_deadlines,
    find_duplicate_complaint,
)
from app.services.vision import evaluate_verification_status, extract_image_evidence

router = APIRouter(prefix="/api", tags=["citizen-complaints"])

DUPLICATE_NOTICE = {
    "en": "Thank you for your report! This issue has already been reported and is currently being addressed.",
    "ta": "உங்கள் புகாருக்கு நன்றி! இந்தப் பிரச்சனை ஏற்கனவே புகாரளிக்கப்பட்டு தற்போது கவனிக்கப்பட்டு வருகிறது.",
    "hi": "आपकी रिपोर्ट के लिए धन्यवाद! यह समस्या पहले ही दर्ज की जा चुकी है और इस पर कार्रवाई की जा रही है।",
}


def _save_upload(image_bytes: bytes, prefix: str, ext: str = ".jpg") -> str:
    safe_ext = ext if ext in (".jpg", ".jpeg", ".png", ".webp") else ".jpg"
    fname = f"{prefix}_{uuid.uuid4().hex[:12]}{safe_ext}"
    return save_media_bytes(fname, image_bytes)


def _award_civil_score(
    conn,
    citizen_id: str,
    complaint_id: str,
    activity_type: str,
    points: int,
    description: str,
    now_iso: str,
) -> bool:
    cur = conn.execute(
        """
        INSERT INTO civil_score_transactions
        (id, citizen_id, complaint_id, activity_type, points, description, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (citizen_id, complaint_id, activity_type) DO NOTHING
        """,
        (str(uuid.uuid4()), citizen_id, complaint_id, activity_type, points, description, now_iso),
    )
    if cur.rowcount > 0:
        conn.execute(
            "UPDATE users SET civil_score = civil_score + ? WHERE id = ?",
            (points, citizen_id),
        )
        return True
    return False


def _notify_staff(conn, complaint_id: str, ntype: str, title_tr: dict, body_tr: dict, meta: dict, is_demo: bool, now_iso: str):
    if is_demo:
        # Demo notifications must NEVER reach real staff/citizens outside demo isolation
        return
    staff_rows = conn.execute(
        "SELECT id FROM users WHERE role IN ('inspector', 'admin') AND is_active = TRUE"
    ).fetchall()
    for s in staff_rows:
        conn.execute(
            """
            INSERT INTO notifications (id, recipient_id, complaint_id, notification_type, title_translations, body_translations, metadata, is_read, is_demo, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, FALSE, FALSE, ?)
            """,
            (str(uuid.uuid4()), s["id"], complaint_id, ntype, json.dumps(title_tr), json.dumps(body_tr), json.dumps(meta), now_iso),
        )


def _hydrate_complaint(conn, row, citizen_id: Optional[str] = None) -> dict:
    d = dict(row)
    d["translations"] = json.loads(d.get("translations") or "{}")
    d["priority_reasoning"] = json.loads(d.get("priority_reasoning") or "{}")
    d["category_mismatch_flagged"] = bool(d.get("category_mismatch_flagged"))
    d["emergency_override"] = bool(d.get("emergency_override"))
    d["citizen_verified"] = bool(d.get("citizen_verified"))
    d["is_demo"] = bool(d.get("is_demo"))

    reports = conn.execute(
        """
        SELECT cr.*, u.full_name AS citizen_name, u.preferred_language AS citizen_lang
        FROM complaint_reports cr
        JOIN users u ON u.id = cr.citizen_id
        WHERE cr.complaint_id = ?
        ORDER BY cr.submitted_at ASC
        """,
        (d["id"],),
    ).fetchall()
    d["reports"] = [
        {**dict(r), "translations": json.loads(r["translations"] or "{}"), "is_duplicate_contribution": bool(r["is_duplicate_contribution"])}
        for r in reports
    ]
    d["primary_photo_url"] = d["reports"][0]["photo_url"] if d["reports"] else None

    ev_rows = conn.execute("SELECT * FROM evidence WHERE complaint_id = ? ORDER BY created_at ASC", (d["id"],)).fetchall()
    d["evidence"] = [
        {
            **dict(e),
            "exif_metadata": json.loads(e["exif_metadata"] or "{}"),
            "ai_analysis": json.loads(e["ai_analysis"] or "{}"),
            "reused_image_detected": bool(e["reused_image_detected"]),
        }
        for e in ev_rows
    ]
    d["verification_status"] = ev_rows[0]["verification_status"] if ev_rows else "Needs Review"

    assign = conn.execute(
        "SELECT * FROM complaint_assignments WHERE complaint_id = ? ORDER BY assigned_at DESC LIMIT 1",
        (d["id"],),
    ).fetchone()
    d["assignment"] = dict(assign) if assign else None

    hist = conn.execute(
        "SELECT * FROM complaint_status_history WHERE complaint_id = ? ORDER BY changed_at DESC",
        (d["id"],),
    ).fetchall()
    d["status_history"] = [dict(h) for h in hist]

    fb_rows = conn.execute(
        """
        SELECT f.*, u.full_name AS citizen_name
        FROM feedback f JOIN users u ON u.id = f.citizen_id
        WHERE f.complaint_id = ?
        ORDER BY f.submitted_at DESC
        """,
        (d["id"],),
    ).fetchall()
    d["feedback"] = [{**dict(f), "resolved_confirmed": bool(f["resolved_confirmed"])} for f in fb_rows]

    if citizen_id:
        already_fb = any(f["citizen_id"] == citizen_id for f in fb_rows)
        d["can_submit_feedback"] = d["status"] == "Finished" and not already_fb
        d["has_submitted_feedback"] = already_fb

    # Compute SLA state
    now = datetime.now(timezone.utc)
    try:
        res_dl = datetime.fromisoformat(d["sla_resolution_deadline"])
        rev_dl = datetime.fromisoformat(d["sla_review_deadline"])
        active_dl = rev_dl if d["status"] == "Unfinished" else res_dl
        remaining_sec = (active_dl - now).total_seconds() if d["status"] != "Finished" else 0
        d["sla_remaining_seconds"] = int(remaining_sec)
        d["is_overdue"] = d["status"] != "Finished" and remaining_sec < 0
        d["is_approaching_deadline"] = d["status"] != "Finished" and 0 <= remaining_sec <= 7200
    except Exception:
        d["sla_remaining_seconds"] = 0
        d["is_overdue"] = False
        d["is_approaching_deadline"] = False

    return d


@router.post("/complaints", status_code=status.HTTP_201_CREATED)
async def submit_complaint(
    category: str = Form(...),
    description: str = Form(default=""),
    language: str = Form(default="en"),
    latitude: float = Form(...),
    longitude: float = Form(...),
    accuracy_m: Optional[float] = Form(default=None),
    captured_at: Optional[str] = Form(default=None),
    capture_source: str = Form(default="live_camera"),
    photo: UploadFile = File(...),
    claims: dict = Depends(require_roles("citizen")),
):
    if category not in CATEGORIES:
        raise HTTPException(status_code=400, detail="Invalid problem category.")
    if language not in ("en", "ta", "hi"):
        language = "en"
    if category == "Others" and not description.strip():
        raise HTTPException(status_code=400, detail="Description is required when selecting 'Others'.")
    if capture_source != "live_camera":
        raise HTTPException(
            status_code=400,
            detail="Live in-app camera capture is mandatory for civic reports; gallery uploads are restricted.",
        )

    image_bytes = await photo.read()
    if not image_bytes or len(image_bytes) < 100:
        raise HTTPException(status_code=400, detail="Captured photograph is empty or invalid.")

    ext = Path(photo.filename or "capture.jpg").suffix.lower() or ".jpg"
    is_demo = bool(claims.get("is_demo", False))
    citizen_id = claims["sub"]
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()

    conn = get_conn()
    try:
        citizen = conn.execute("SELECT * FROM users WHERE id = ?", (citizen_id,)).fetchone()
        if not citizen:
            raise HTTPException(status_code=404, detail="Citizen account not found.")

        photo_url = _save_upload(image_bytes, "demo_rep" if is_demo else "rep", ext)
        ev_info = extract_image_evidence(image_bytes)
        ai_res = analyze_complaint_ai(
            image_bytes=image_bytes,
            mime_type=photo.content_type or "image/jpeg",
            selected_category=category,
            description=description,
            source_lang=language,
            cv_metrics=ev_info["cv_metrics"],
        )

        # Fetch existing perceptual hashes within same isolation domain (demo vs production)
        existing_ev = conn.execute(
            """
            SELECT e.complaint_id, e.perceptual_hash, e.reported_lat, e.reported_lng
            FROM evidence e
            JOIN complaints c ON c.id = e.complaint_id
            WHERE c.is_demo = ?
            """,
            (bool(is_demo),),
        ).fetchall()
        existing_hashes = [(r["complaint_id"], r["perceptual_hash"], r["reported_lat"], r["reported_lng"]) for r in existing_ev]

        ver_status, ver_notes, reused_detected, gps_dist_m = evaluate_verification_status(
            reported_lat=latitude,
            reported_lng=longitude,
            exif_lat=ev_info["exif_lat"],
            exif_lng=ev_info["exif_lng"],
            capture_timestamp=captured_at or ev_info["capture_timestamp"] or now_iso,
            perceptual_hash=ev_info["perceptual_hash"],
            existing_hashes=existing_hashes,
        )

        # Check 50m duplicate detection (same category + GPS + pHash + description)
        dup_match = find_duplicate_complaint(
            conn=conn,
            category=category,
            lat=latitude,
            lng=longitude,
            phash_hex=ev_info["perceptual_hash"],
            description=description,
            is_demo=is_demo,
        )

        report_id = str(uuid.uuid4())
        evidence_id = str(uuid.uuid4())

        if dup_match:
            comp = dup_match["complaint"]
            complaint_id = comp["id"]
            ref_code = comp["reference_code"]
            is_dup = True

            conn.execute(
                """
                INSERT INTO complaint_reports (
                    id, complaint_id, citizen_id, photo_url, description_original, original_language,
                    translations, latitude, longitude, location_accuracy_m, captured_at, submitted_at,
                    is_duplicate_contribution, similarity_score, is_demo
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, TRUE, ?, ?)
                """,
                (
                    report_id, complaint_id, citizen_id, photo_url, description, language,
                    json.dumps(ai_res["translations"]), latitude, longitude, accuracy_m,
                    captured_at or now_iso, now_iso, dup_match["combined_score"], bool(is_demo),
                ),
            )
            conn.execute(
                "UPDATE complaints SET report_count = report_count + 1, updated_at = ? WHERE id = ?",
                (now_iso, complaint_id),
            )
            conn.execute(
                """
                INSERT INTO evidence (
                    id, complaint_id, report_id, photo_url, perceptual_hash, sha256_hash,
                    capture_timestamp, submission_timestamp, reported_lat, reported_lng,
                    exif_lat, exif_lng, exif_metadata, gps_distance_m, reused_image_detected,
                    verification_status, verification_notes, ai_analysis, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    evidence_id, complaint_id, report_id, photo_url, ev_info["perceptual_hash"],
                    ev_info["sha256_hash"], captured_at or ev_info["capture_timestamp"] or now_iso,
                    now_iso, latitude, longitude, ev_info["exif_lat"], ev_info["exif_lng"],
                    json.dumps(ev_info["exif_metadata"]), gps_dist_m, bool(reused_detected),
                    ver_status, ver_notes, json.dumps(ai_res), now_iso,
                ),
            )

            points_awarded = _award_civil_score(
                conn, citizen_id, complaint_id, "report_submission", 3,
                f"{'DEMO: ' if is_demo else ''}Grouped contribution to {ref_code}", now_iso
            )

            # Duplicate notification to citizen
            conn.execute(
                """
                INSERT INTO notifications (id, recipient_id, complaint_id, notification_type, title_translations, body_translations, metadata, is_read, is_demo, created_at)
                VALUES (?, ?, ?, 'duplicate_grouped', ?, ?, ?, FALSE, ?, ?)
                """,
                (
                    str(uuid.uuid4()), citizen_id, complaint_id,
                    json.dumps({
                        "en": f"Grouped with Existing Ticket {ref_code}",
                        "ta": f"ஏற்கனவே உள்ள புகார் {ref_code}-உடன் இணைக்கப்பட்டது",
                        "hi": f"मौजूदा टिकट {ref_code} के साथ जोड़ा गया",
                    }),
                    json.dumps(DUPLICATE_NOTICE),
                    json.dumps({"reference_code": ref_code, "distance_m": dup_match["distance_m"], "similarity": dup_match["combined_score"]}),
                    bool(is_demo), now_iso,
                ),
            )

            _notify_staff(
                conn, complaint_id, "grouped_update",
                {"en": f"Grouped Report Added to {ref_code}", "ta": f"{ref_code}-இல் புதிய குடிமகன் அறிக்கை", "hi": f"{ref_code} में नई नागरिक रिपोर्ट"},
                {"en": f"Another citizen reported the same {category} issue ({dup_match['distance_m']}m away).", "ta": f"மற்றொரு குடிமகன் அதே {category} பிரச்சனையைப் புகாரளித்தார்.", "hi": f"एक अन्य नागरिक ने उसी {category} समस्या की रिपोर्ट की।"},
                {"reference_code": ref_code}, is_demo, now_iso,
            )
        else:
            is_dup = False
            complaint_id = str(uuid.uuid4())
            prefix = "DEMO-CL" if is_demo else "CL"
            ref_code = f"{prefix}-{now.strftime('%Y')}-{uuid.uuid4().hex[:5].upper()}"

            road_info = classify_road_region(conn, latitude, longitude)
            prio = calculate_priority(
                severity=ai_res["severity"],
                severity_score=ai_res["severity_score"],
                regional_score=road_info["regional_score"],
                danger_score=ai_res["danger_score"],
                emergency_override=ai_res["emergency_override"],
                road_class=road_info["road_class"],
                hazard_summary=ai_res["hazard_summary"],
            )
            rev_dl, res_dl = compute_sla_deadlines(
                conn, ai_res["severity"], road_info["sla_review_hours"], road_info["sla_resolution_hours"], now
            )

            conn.execute(
                """
                INSERT INTO complaints (
                    id, reference_code, category, ai_suggested_category, category_mismatch_flagged,
                    description_original, original_language, translations, latitude, longitude, location_accuracy_m,
                    road_region_id, road_class, severity, severity_score, regional_score, danger_score,
                    priority_score, emergency_override, priority_reasoning, status, citizen_verified, report_count,
                    sla_review_deadline, sla_resolution_deadline, is_demo, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Unfinished', FALSE, 1, ?, ?, ?, ?, ?)
                """,
                (
                    complaint_id, ref_code, category, ai_res["suggested_category"],
                    bool(ai_res["category_mismatch_flagged"]),
                    description, language, json.dumps(ai_res["translations"]),
                    latitude, longitude, accuracy_m,
                    road_info["road_region_id"], road_info["road_class"],
                    ai_res["severity"], ai_res["severity_score"], road_info["regional_score"],
                    ai_res["danger_score"], prio["priority_score"],
                    bool(ai_res["emergency_override"]), json.dumps(prio["reasoning"]),
                    rev_dl, res_dl, bool(is_demo), now_iso, now_iso,
                ),
            )
            conn.execute(
                """
                INSERT INTO complaint_reports (
                    id, complaint_id, citizen_id, photo_url, description_original, original_language,
                    translations, latitude, longitude, location_accuracy_m, captured_at, submitted_at,
                    is_duplicate_contribution, similarity_score, is_demo
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, FALSE, 1.0, ?)
                """,
                (
                    report_id, complaint_id, citizen_id, photo_url, description, language,
                    json.dumps(ai_res["translations"]), latitude, longitude, accuracy_m,
                    captured_at or now_iso, now_iso, bool(is_demo),
                ),
            )
            conn.execute(
                """
                INSERT INTO evidence (
                    id, complaint_id, report_id, photo_url, perceptual_hash, sha256_hash,
                    capture_timestamp, submission_timestamp, reported_lat, reported_lng,
                    exif_lat, exif_lng, exif_metadata, gps_distance_m, reused_image_detected,
                    verification_status, verification_notes, ai_analysis, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    evidence_id, complaint_id, report_id, photo_url, ev_info["perceptual_hash"],
                    ev_info["sha256_hash"], captured_at or ev_info["capture_timestamp"] or now_iso,
                    now_iso, latitude, longitude, ev_info["exif_lat"], ev_info["exif_lng"],
                    json.dumps(ev_info["exif_metadata"]), gps_dist_m, bool(reused_detected),
                    ver_status, ver_notes, json.dumps(ai_res), now_iso,
                ),
            )

            points_awarded = _award_civil_score(
                conn, citizen_id, complaint_id, "report_submission", 3,
                f"{'DEMO: ' if is_demo else ''}Submitted new civic report {ref_code}", now_iso
            )

            conn.execute(
                """
                INSERT INTO notifications (id, recipient_id, complaint_id, notification_type, title_translations, body_translations, metadata, is_read, is_demo, created_at)
                VALUES (?, ?, ?, 'submission_confirmed', ?, ?, ?, FALSE, ?, ?)
                """,
                (
                    str(uuid.uuid4()), citizen_id, complaint_id,
                    json.dumps({
                        "en": f"Report Registered: {ref_code}",
                        "ta": f"புகார் பதிவு செய்யப்பட்டது: {ref_code}",
                        "hi": f"शिकायत दर्ज हुई: {ref_code}",
                    }),
                    json.dumps({
                        "en": f"Your {category} report ({ref_code}) has been verified and queued for municipal inspection.",
                        "ta": f"உங்கள் {category} புகார் ({ref_code}) பதிவு செய்யப்பட்டு ஆய்வுக்கு அனுப்பப்பட்டுள்ளது.",
                        "hi": f"आपकी {category} शिकायत ({ref_code}) दर्ज कर ली गई है और निरीक्षक कतार में है।",
                    }),
                    json.dumps({"reference_code": ref_code, "priority_score": prio["priority_score"], "severity": ai_res["severity"]}),
                    bool(is_demo), now_iso,
                ),
            )

            _notify_staff(
                conn, complaint_id, "new_complaint",
                {"en": f"New {ai_res['severity']} Issue: {ref_code}", "ta": f"புதிய {ai_res['severity']} புகார்: {ref_code}", "hi": f"नई {ai_res['severity']} शिकायत: {ref_code}"},
                {"en": f"{category} on {road_info['road_class']} (P={prio['priority_score']}).", "ta": f"{road_info['road_class']} பகுதியில் {category} புகார்.", "hi": f"{road_info['road_class']} पर {category} की सूचना।"},
                {"reference_code": ref_code, "severity": ai_res["severity"], "priority_score": prio["priority_score"]},
                is_demo, now_iso,
            )

        conn.commit()
        updated_user = conn.execute("SELECT civil_score FROM users WHERE id = ?", (citizen_id,)).fetchone()
        complaint_row = conn.execute("SELECT * FROM complaints WHERE id = ?", (complaint_id,)).fetchone()

        return {
            "complaint": _hydrate_complaint(conn, complaint_row, citizen_id),
            "is_duplicate": is_dup,
            "duplicate_message": DUPLICATE_NOTICE.get(language, DUPLICATE_NOTICE["en"]) if is_dup else None,
            "points_awarded": 3 if points_awarded else 0,
            "civil_score": updated_user["civil_score"],
            "ai_analysis": ai_res,
            "verification_status": ver_status,
        }
    finally:
        conn.close()


@router.get("/complaints/my")
def list_my_complaints(claims: dict = Depends(require_roles("citizen"))):
    citizen_id = claims["sub"]
    is_demo = bool(claims.get("is_demo"))
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT c.*
            FROM complaints c
            JOIN complaint_reports cr ON cr.complaint_id = c.id
            WHERE cr.citizen_id = ? AND c.is_demo = ?
            ORDER BY c.created_at DESC
            """,
            (citizen_id, is_demo),
        ).fetchall()
        return {"items": [_hydrate_complaint(conn, r, citizen_id) for r in rows]}
    finally:
        conn.close()


@router.get("/complaints/public-map")
def public_map_complaints(claims: dict = Depends(get_current_claims)):
    is_demo = bool(claims.get("is_demo"))
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM complaints WHERE is_demo = ? ORDER BY emergency_override DESC, priority_score DESC",
            (is_demo,),
        ).fetchall()
        regions = [dict(r) for r in conn.execute("SELECT * FROM road_regions").fetchall()]
        return {"items": [_hydrate_complaint(conn, r) for r in rows], "road_regions": regions}
    finally:
        conn.close()


@router.get("/complaints/{complaint_id}")
def get_complaint_detail(complaint_id: str, claims: dict = Depends(get_current_claims)):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM complaints WHERE id = ?", (complaint_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Complaint not found.")
        if claims.get("role") == "citizen":
            if bool(row["is_demo"]) != bool(claims.get("is_demo", False)):
                raise HTTPException(status_code=403, detail="Access denied across demo/production boundary.")
        return _hydrate_complaint(conn, row, claims["sub"] if claims["role"] == "citizen" else None)
    finally:
        conn.close()


@router.post("/complaints/{complaint_id}/feedback", status_code=status.HTTP_201_CREATED)
async def submit_feedback(
    complaint_id: str,
    resolved_confirmed: bool = Form(...),
    comment: str = Form(default=""),
    latitude: float = Form(...),
    longitude: float = Form(...),
    capture_source: str = Form(default="live_camera"),
    photo: UploadFile = File(...),
    claims: dict = Depends(require_roles("citizen")),
):
    if capture_source != "live_camera":
        raise HTTPException(status_code=400, detail="Live in-app camera capture is mandatory for feedback photos.")
    image_bytes = await photo.read()
    if not image_bytes or len(image_bytes) < 100:
        raise HTTPException(status_code=400, detail="Feedback photograph is invalid.")

    citizen_id = claims["sub"]
    is_demo = bool(claims.get("is_demo", False))
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    try:
        comp = conn.execute("SELECT * FROM complaints WHERE id = ?", (complaint_id,)).fetchone()
        if not comp:
            raise HTTPException(status_code=404, detail="Complaint not found.")
        if bool(comp["is_demo"]) != is_demo:
            raise HTTPException(status_code=403, detail="Demo isolation violation.")
        if comp["status"] != "Finished":
            raise HTTPException(status_code=400, detail="Feedback can only be submitted once the complaint is marked Finished.")

        linked = conn.execute(
            "SELECT 1 FROM complaint_reports WHERE complaint_id = ? AND citizen_id = ?",
            (complaint_id, citizen_id),
        ).fetchone()
        if not linked:
            raise HTTPException(status_code=403, detail="Only citizens who reported this issue may submit feedback.")

        existing_fb = conn.execute(
            "SELECT id FROM feedback WHERE complaint_id = ? AND citizen_id = ?",
            (complaint_id, citizen_id),
        ).fetchone()
        if existing_fb:
            raise HTTPException(status_code=409, detail="You have already submitted feedback for this complaint.")

        ext = Path(photo.filename or "fb.jpg").suffix.lower() or ".jpg"
        photo_url = _save_upload(image_bytes, "demo_fb" if is_demo else "fb", ext)
        fb_id = str(uuid.uuid4())
        conn.execute(
            """
            INSERT INTO feedback (id, complaint_id, citizen_id, resolved_confirmed, comment, photo_url, latitude, longitude, submitted_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (fb_id, complaint_id, citizen_id, bool(resolved_confirmed), comment.strip(), photo_url, latitude, longitude, now_iso),
        )
        if resolved_confirmed:
            conn.execute("UPDATE complaints SET citizen_verified = TRUE, updated_at = ? WHERE id = ?", (now_iso, complaint_id))

        points_awarded = _award_civil_score(
            conn, citizen_id, complaint_id, "feedback_submission", 2,
            f"{'DEMO: ' if is_demo else ''}Verified feedback for {comp['reference_code']}", now_iso
        )

        # Citizen confirmation notification
        conn.execute(
            """
            INSERT INTO notifications (id, recipient_id, complaint_id, notification_type, title_translations, body_translations, metadata, is_read, is_demo, created_at)
            VALUES (?, ?, ?, 'feedback_confirmed', ?, ?, ?, FALSE, ?, ?)
            """,
            (
                str(uuid.uuid4()), citizen_id, complaint_id,
                json.dumps({
                    "en": f"Feedback Recorded for {comp['reference_code']}",
                    "ta": f"{comp['reference_code']}-க்கான கருத்து பதிவு செய்யப்பட்டது",
                    "hi": f"{comp['reference_code']} के लिए प्रतिक्रिया दर्ज की गई",
                }),
                json.dumps({
                    "en": "Thank you for verifying the civic resolution! +2 Civil Score points awarded." if points_awarded else "Thank you for submitting feedback.",
                    "ta": "தீர்வு சரிபார்ப்புக்கு நன்றி! +2 குடிமை மதிப்பெண் வழங்கப்பட்டது.",
                    "hi": "सत्यापन के लिए धन्यवाद! +2 सिविल स्कोर अंक जोड़े गए।",
                }),
                json.dumps({"feedback_id": fb_id, "resolved_confirmed": resolved_confirmed}),
                bool(is_demo), now_iso,
            ),
        )

        # Notify inspector inbox (if production)
        _notify_staff(
            conn, complaint_id, "citizen_feedback",
            {"en": f"Citizen Feedback on {comp['reference_code']}", "ta": f"{comp['reference_code']} குடிமகன் கருத்து", "hi": f"{comp['reference_code']} नागरिक प्रतिक्रिया"},
            {"en": f"Citizen marked issue as {'Resolved' if resolved_confirmed else 'Not Resolved'}: {comment.strip() or 'Photo attached.'}", "ta": f"குடிமகன் கருத்து: {comment.strip() or 'புகைப்படம் இணைக்கப்பட்டது'}", "hi": f"नागरिक प्रतिक्रिया: {comment.strip() or 'फोटो संलग्न'}"},
            {"feedback_photo_url": photo_url, "latitude": latitude, "longitude": longitude, "resolved_confirmed": resolved_confirmed},
            is_demo, now_iso,
        )

        conn.commit()
        user_row = conn.execute("SELECT civil_score FROM users WHERE id = ?", (citizen_id,)).fetchone()
        return {"feedback_id": fb_id, "points_awarded": 2 if points_awarded else 0, "civil_score": user_row["civil_score"]}
    finally:
        conn.close()


@router.get("/inbox")
def get_inbox(claims: dict = Depends(get_current_claims)):
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT * FROM notifications
            WHERE recipient_id = ?
            ORDER BY created_at DESC
            LIMIT 100
            """,
            (claims["sub"],),
        ).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            d["title_translations"] = json.loads(d["title_translations"] or "{}")
            d["body_translations"] = json.loads(d["body_translations"] or "{}")
            d["metadata"] = json.loads(d["metadata"] or "{}")
            d["is_read"] = bool(d["is_read"])
            d["is_demo"] = bool(d["is_demo"])
            items.append(d)
        return {"items": items, "unread_count": sum(1 for i in items if not i["is_read"])}
    finally:
        conn.close()


@router.patch("/inbox/{notif_id}/read")
def mark_notification_read(notif_id: str, claims: dict = Depends(get_current_claims)):
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE notifications SET is_read = TRUE WHERE id = ? AND recipient_id = ?",
            (notif_id, claims["sub"]),
        )
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@router.get("/civil-score")
def get_civil_score(claims: dict = Depends(require_roles("citizen"))):
    conn = get_conn()
    try:
        user_row = conn.execute("SELECT civil_score FROM users WHERE id = ?", (claims["sub"],)).fetchone()
        tx_rows = conn.execute(
            """
            SELECT t.*, c.reference_code, c.category
            FROM civil_score_transactions t
            JOIN complaints c ON c.id = t.complaint_id
            WHERE t.citizen_id = ?
            ORDER BY t.created_at DESC
            """,
            (claims["sub"],),
        ).fetchall()
        return {
            "civil_score": user_row["civil_score"] if user_row else 0,
            "is_demo": bool(claims.get("is_demo", False)),
            "transactions": [dict(t) for t in tx_rows],
        }
    finally:
        conn.close()
