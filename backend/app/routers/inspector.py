import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.database import get_conn
from app.routers.complaints import _hydrate_complaint, _save_upload
from app.security import require_roles
from app.services.geo_priority import ROAD_CLASS_DEFAULTS, calculate_priority
from app.services.vision import haversine_meters

router = APIRouter(prefix="/api/inspector", tags=["inspector"])


class AssignTechnicianRequest(BaseModel):
    lead_technician_name: str = Field(min_length=2, max_length=120)
    lead_technician_mobile: str = Field(min_length=7, max_length=20)
    assigned_team: str = Field(default="Municipal Field Response Unit")
    notes: str = Field(default="")


class UpdatePriorityRoadRequest(BaseModel):
    severity: Optional[str] = Field(default=None, pattern="^(Critical|High|Medium|Normal)$")
    road_class: Optional[str] = None
    danger_score: Optional[int] = Field(default=None, ge=0, le=100)
    emergency_override: Optional[bool] = None


class StatusChangeRequest(BaseModel):
    new_status: str = Field(pattern="^(Unfinished|Under Review)$")
    notes: str = Field(default="")


class SplitReportRequest(BaseModel):
    report_id: str


@router.get("/overview")
def get_inspector_overview(claims: dict = Depends(require_roles("inspector", "admin"))):
    conn = get_conn()
    try:
        # Production complaints ONLY (strict demo isolation!)
        rows = conn.execute(
            "SELECT * FROM complaints WHERE is_demo = FALSE ORDER BY emergency_override DESC, priority_score DESC, created_at ASC"
        ).fetchall()
        hydrated = [_hydrate_complaint(conn, r) for r in rows]

        now = datetime.now(timezone.utc)
        total_reports = sum(c["report_count"] for c in hydrated)
        unfinished = sum(1 for c in hydrated if c["status"] == "Unfinished")
        under_review = sum(1 for c in hydrated if c["status"] == "Under Review")
        finished = sum(1 for c in hydrated if c["status"] == "Finished")
        critical = sum(1 for c in hydrated if c["severity"] == "Critical" or c["emergency_override"])
        overdue = sum(1 for c in hydrated if c["is_overdue"])
        new_today = sum(
            1 for c in hydrated
            if (now - datetime.fromisoformat(c["created_at"])).total_seconds() <= 86400
        )

        by_category: dict[str, int] = {}
        by_region: dict[str, int] = {}
        for c in hydrated:
            by_category[c["category"]] = by_category.get(c["category"], 0) + 1
            by_region[c["road_class"]] = by_region.get(c["road_class"], 0) + 1

        # Notify inspectors about approaching deadlines & auto-escalate overdue critical complaints
        now_iso = now.isoformat()
        for c in hydrated:
            if c["is_approaching_deadline"] and not c["is_overdue"]:
                already_alerted = conn.execute(
                    "SELECT 1 FROM notifications WHERE complaint_id = ? AND notification_type = 'sla_approaching'",
                    (c["id"],),
                ).fetchone()
                if not already_alerted:
                    staff = conn.execute(
                        "SELECT id FROM users WHERE role IN ('inspector', 'admin') AND is_active = TRUE"
                    ).fetchall()
                    for st in staff:
                        conn.execute(
                            """
                            INSERT INTO notifications (id, recipient_id, complaint_id, notification_type, title_translations, body_translations, metadata, is_read, is_demo, created_at)
                            VALUES (?, ?, ?, 'sla_approaching', ?, ?, ?, FALSE, FALSE, ?)
                            """,
                            (
                                str(uuid.uuid4()), st["id"], c["id"],
                                json.dumps({"en": f"SLA Deadline Approaching: {c['reference_code']}", "ta": f"SLA காலக்கெடு நெருங்குகிறது: {c['reference_code']}", "hi": f"SLA समयसीमा निकट: {c['reference_code']}"}),
                                json.dumps({"en": f"Complaint {c['reference_code']} has less than 2 hours remaining before SLA breach.", "ta": "புகார் காலக்கெடு முடிய 2 மணி நேரத்திற்கும் குறைவாக உள்ளது.", "hi": "शिकायत की SLA समयसीमा में 2 घंटे से कम शेष हैं।"}),
                                json.dumps({"reference_code": c["reference_code"]}), now_iso,
                            ),
                        )

            if c["is_overdue"] and (c["severity"] == "Critical" or c["emergency_override"]) and not c.get("escalated_at"):
                conn.execute("UPDATE complaints SET escalated_at = ? WHERE id = ?", (now_iso, c["id"]))
                admins = conn.execute("SELECT id FROM users WHERE role = 'admin' AND is_active = TRUE").fetchall()
                for adm in admins:
                    conn.execute(
                        """
                        INSERT INTO notifications (id, recipient_id, complaint_id, notification_type, title_translations, body_translations, metadata, is_read, is_demo, created_at)
                        VALUES (?, ?, ?, 'sla_escalation', ?, ?, ?, FALSE, FALSE, ?)
                        """,
                        (
                            str(uuid.uuid4()), adm["id"], c["id"],
                            json.dumps({"en": f"SLA ESCALATION: {c['reference_code']}", "ta": f"SLA அவசர உயர்வு: {c['reference_code']}", "hi": f"SLA एस्केलेशन: {c['reference_code']}"}),
                            json.dumps({"en": "Critical civic complaint exceeded SLA deadline and was escalated to Administrator.", "ta": "அவசர புகார் காலக்கெடுவை தாண்டியது.", "hi": "गंभीर शिकायत SLA समयसीमा पार कर गई।"}),
                            json.dumps({"reference_code": c["reference_code"]}), now_iso,
                        ),
                    )
        conn.commit()

        regions = [dict(r) for r in conn.execute("SELECT * FROM road_regions").fetchall()]
        feedback_list = []
        for c in hydrated:
            for fb in c["feedback"]:
                feedback_list.append({**fb, "reference_code": c["reference_code"], "category": c["category"], "road_class": c["road_class"]})

        return {
            "stats": {
                "total_complaints": len(hydrated),
                "new_complaints": new_today,
                "unfinished": unfinished,
                "under_review": under_review,
                "finished": finished,
                "critical": critical,
                "total_citizen_reports": total_reports,
                "overdue": overdue,
            },
            "by_category": by_category,
            "by_region": by_region,
            "complaints": hydrated,
            "road_regions": regions,
            "feedback": feedback_list,
        }
    finally:
        conn.close()


@router.post("/complaints/{complaint_id}/assign")
def assign_technician(
    complaint_id: str,
    payload: AssignTechnicianRequest,
    claims: dict = Depends(require_roles("inspector", "admin")),
):
    conn = get_conn()
    try:
        comp = conn.execute("SELECT * FROM complaints WHERE id = ? AND is_demo = FALSE", (complaint_id,)).fetchone()
        if not comp:
            raise HTTPException(status_code=404, detail="Production complaint not found.")

        now_iso = datetime.now(timezone.utc).isoformat()
        inspector_id = claims["sub"]
        prev_status = comp["status"]

        # Create/upsert technician directory entry
        tech = conn.execute(
            "SELECT id FROM technicians WHERE mobile_number = ?",
            (payload.lead_technician_mobile.strip(),),
        ).fetchone()
        if tech:
            tech_id = tech["id"]
        else:
            tech_id = str(uuid.uuid4())
            conn.execute(
                """
                INSERT INTO technicians (id, full_name, mobile_number, team_name, specialization, is_active, created_at)
                VALUES (?, ?, ?, ?, 'Municipal Infrastructure Team', TRUE, ?)
                """,
                (tech_id, payload.lead_technician_name.strip(), payload.lead_technician_mobile.strip(), payload.assigned_team.strip(), now_iso),
            )

        conn.execute(
            """
            INSERT INTO complaint_assignments (id, complaint_id, technician_id, assigned_by, lead_technician_name, lead_technician_mobile, assigned_team, assigned_at, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()), complaint_id, tech_id, inspector_id,
                payload.lead_technician_name.strip(), payload.lead_technician_mobile.strip(),
                payload.assigned_team.strip(), now_iso, payload.notes.strip(),
            ),
        )
        conn.execute(
            "UPDATE complaints SET status = 'Under Review', updated_at = ? WHERE id = ?",
            (now_iso, complaint_id),
        )
        conn.execute(
            """
            INSERT INTO complaint_status_history (id, complaint_id, previous_status, new_status, inspector_id, notes, changed_at)
            VALUES (?, ?, ?, 'Under Review', ?, ?, ?)
            """,
            (str(uuid.uuid4()), complaint_id, prev_status, inspector_id, f"Assigned technician {payload.lead_technician_name}", now_iso),
        )

        # Notify EVERY citizen associated with this grouped complaint
        citizen_rows = conn.execute(
            "SELECT DISTINCT citizen_id FROM complaint_reports WHERE complaint_id = ?",
            (complaint_id,),
        ).fetchall()
        for c_row in citizen_rows:
            conn.execute(
                """
                INSERT INTO notifications (id, recipient_id, complaint_id, notification_type, title_translations, body_translations, metadata, is_read, is_demo, created_at)
                VALUES (?, ?, ?, 'technician_assigned', ?, ?, ?, FALSE, FALSE, ?)
                """,
                (
                    str(uuid.uuid4()), c_row["citizen_id"], complaint_id,
                    json.dumps({
                        "en": f"Under Review · Technician Assigned ({comp['reference_code']})",
                        "ta": f"ஆய்வில் உள்ளது · தொழில்நுட்ப வல்லுநர் நியமிக்கப்பட்டார் ({comp['reference_code']})",
                        "hi": f"समीक्षाधीन · तकनीशियन नियुक्त ({comp['reference_code']})",
                    }),
                    json.dumps({
                        "en": f"Lead Technician {payload.lead_technician_name} ({payload.lead_technician_mobile}) - {payload.assigned_team} is now handling this issue.",
                        "ta": f"தலைமை தொழில்நுட்ப வல்லுநர் {payload.lead_technician_name} ({payload.lead_technician_mobile}) - {payload.assigned_team} இந்தப் பணியை மேற்கொண்டுள்ளார்.",
                        "hi": f"लीड तकनीशियन {payload.lead_technician_name} ({payload.lead_technician_mobile}) - {payload.assigned_team} इस समस्या पर कार्य कर रहे हैं।",
                    }),
                    json.dumps({
                        "technician_name": payload.lead_technician_name,
                        "technician_mobile": payload.lead_technician_mobile,
                        "assigned_team": payload.assigned_team,
                    }),
                    now_iso,
                ),
            )

        conn.execute(
            """
            INSERT INTO audit_logs (id, actor_id, actor_role, action, entity_type, entity_id, previous_state, new_state, created_at)
            VALUES (?, ?, ?, 'ASSIGN_TECHNICIAN', 'complaint', ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()), inspector_id, claims["role"], complaint_id,
                json.dumps({"status": prev_status}),
                json.dumps({"status": "Under Review", "technician": payload.lead_technician_name}),
                now_iso,
            ),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM complaints WHERE id = ?", (complaint_id,)).fetchone()
        return _hydrate_complaint(conn, updated)
    finally:
        conn.close()


@router.post("/complaints/{complaint_id}/resolve")
async def resolve_complaint(
    complaint_id: str,
    latitude: float = Form(...),
    longitude: float = Form(...),
    notes: str = Form(default="Issue resolved by municipal team."),
    capture_source: str = Form(default="live_camera"),
    photo: UploadFile = File(...),
    claims: dict = Depends(require_roles("inspector", "admin")),
):
    if capture_source != "live_camera":
        raise HTTPException(status_code=400, detail="Resolution photo must be captured via the authorised in-app camera.")
    image_bytes = await photo.read()
    if not image_bytes or len(image_bytes) < 100:
        raise HTTPException(status_code=400, detail="Invalid resolution photograph.")

    conn = get_conn()
    try:
        comp = conn.execute("SELECT * FROM complaints WHERE id = ? AND is_demo = FALSE", (complaint_id,)).fetchone()
        if not comp:
            raise HTTPException(status_code=404, detail="Production complaint not found.")

        now_iso = datetime.now(timezone.utc).isoformat()
        inspector_id = claims["sub"]
        prev_status = comp["status"]
        ext = Path(photo.filename or "res.jpg").suffix.lower() or ".jpg"
        res_photo_url = _save_upload(image_bytes, "res", ext)
        res_dist = haversine_meters(comp["latitude"], comp["longitude"], latitude, longitude)

        conn.execute(
            """
            UPDATE complaints
            SET status = 'Finished', resolution_photo_url = ?, resolution_latitude = ?, resolution_longitude = ?,
                resolution_distance_m = ?, resolved_at = ?, resolved_by = ?, updated_at = ?
            WHERE id = ?
            """,
            (res_photo_url, latitude, longitude, res_dist, now_iso, inspector_id, now_iso, complaint_id),
        )
        conn.execute(
            """
            INSERT INTO complaint_status_history (id, complaint_id, previous_status, new_status, inspector_id, notes, changed_at)
            VALUES (?, ?, ?, 'Finished', ?, ?, ?)
            """,
            (str(uuid.uuid4()), complaint_id, prev_status, inspector_id, f"{notes} (Resolution GPS delta: {res_dist}m)", now_iso),
        )

        # Notify all associated citizens (distinct from Citizen Verified!)
        citizen_rows = conn.execute(
            "SELECT DISTINCT citizen_id FROM complaint_reports WHERE complaint_id = ?",
            (complaint_id,),
        ).fetchall()
        for c_row in citizen_rows:
            conn.execute(
                """
                INSERT INTO notifications (id, recipient_id, complaint_id, notification_type, title_translations, body_translations, metadata, is_read, is_demo, created_at)
                VALUES (?, ?, ?, 'complaint_finished', ?, ?, ?, FALSE, FALSE, ?)
                """,
                (
                    str(uuid.uuid4()), c_row["citizen_id"], complaint_id,
                    json.dumps({
                        "en": f"Inspector Marked Finished: {comp['reference_code']}",
                        "ta": f"ஆய்வாளர் பணி முடிந்ததாகக் குறித்தார்: {comp['reference_code']}",
                        "hi": f"निरीक्षक ने पूर्ण चिह्नित किया: {comp['reference_code']}",
                    }),
                    json.dumps({
                        "en": f"Resolution photo uploaded on {now_iso[:10]}. Please verify completion and submit feedback (+2 Civil Score).",
                        "ta": "தீர்வு புகைப்படம் பதிவேற்றப்பட்டது. பணி முடிந்ததை உறுதிப்படுத்தி கருத்து தெரிவிக்கவும் (+2 மதிப்பெண்).",
                        "hi": "समाधान फोटो अपलोड किया गया है। कृपया पुष्टि करें और प्रतिक्रिया दें (+2 अंक)।",
                    }),
                    json.dumps({
                        "resolution_photo_url": res_photo_url,
                        "completion_date": now_iso,
                        "resolution_distance_m": res_dist,
                        "citizen_verified": False,
                    }),
                    now_iso,
                ),
            )

        conn.execute(
            """
            INSERT INTO audit_logs (id, actor_id, actor_role, action, entity_type, entity_id, previous_state, new_state, created_at)
            VALUES (?, ?, ?, 'RESOLVE_COMPLAINT', 'complaint', ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()), inspector_id, claims["role"], complaint_id,
                json.dumps({"status": prev_status}),
                json.dumps({"status": "Finished", "resolution_distance_m": res_dist}),
                now_iso,
            ),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM complaints WHERE id = ?", (complaint_id,)).fetchone()
        return _hydrate_complaint(conn, updated)
    finally:
        conn.close()


@router.patch("/complaints/{complaint_id}/status")
def change_status(
    complaint_id: str,
    payload: StatusChangeRequest,
    claims: dict = Depends(require_roles("inspector", "admin")),
):
    conn = get_conn()
    try:
        comp = conn.execute("SELECT * FROM complaints WHERE id = ? AND is_demo = FALSE", (complaint_id,)).fetchone()
        if not comp:
            raise HTTPException(status_code=404, detail="Production complaint not found.")
        now_iso = datetime.now(timezone.utc).isoformat()
        prev_status = comp["status"]
        conn.execute("UPDATE complaints SET status = ?, updated_at = ? WHERE id = ?", (payload.new_status, now_iso, complaint_id))
        conn.execute(
            """
            INSERT INTO complaint_status_history (id, complaint_id, previous_status, new_status, inspector_id, notes, changed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (str(uuid.uuid4()), complaint_id, prev_status, payload.new_status, claims["sub"], payload.notes, now_iso),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM complaints WHERE id = ?", (complaint_id,)).fetchone()
        return _hydrate_complaint(conn, updated)
    finally:
        conn.close()


@router.patch("/complaints/{complaint_id}/classification")
def update_priority_or_road(
    complaint_id: str,
    payload: UpdatePriorityRoadRequest,
    claims: dict = Depends(require_roles("inspector", "admin")),
):
    conn = get_conn()
    try:
        comp = conn.execute("SELECT * FROM complaints WHERE id = ? AND is_demo = FALSE", (complaint_id,)).fetchone()
        if not comp:
            raise HTTPException(status_code=404, detail="Production complaint not found.")

        sev = payload.severity or comp["severity"]
        sev_map = {"Critical": 95, "High": 80, "Medium": 58, "Normal": 35}
        sev_score = sev_map[sev] if payload.severity else comp["severity_score"]

        road_class = payload.road_class or comp["road_class"]
        if road_class not in ROAD_CLASS_DEFAULTS:
            raise HTTPException(status_code=400, detail="Invalid road classification.")
        reg_score = ROAD_CLASS_DEFAULTS[road_class] if payload.road_class else comp["regional_score"]

        danger = payload.danger_score if payload.danger_score is not None else comp["danger_score"]
        override = payload.emergency_override if payload.emergency_override is not None else bool(comp["emergency_override"])

        existing_reason = json.loads(comp["priority_reasoning"] or "{}")
        prio = calculate_priority(
            sev, sev_score, reg_score, danger, override, road_class,
            existing_reason.get("safety_risk", "Verified by municipal inspector.")
        )

        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            UPDATE complaints
            SET severity = ?, severity_score = ?, road_class = ?, regional_score = ?, danger_score = ?,
                emergency_override = ?, priority_score = ?, priority_reasoning = ?, updated_at = ?
            WHERE id = ?
            """,
            (sev, sev_score, road_class, reg_score, danger, bool(override), prio["priority_score"], json.dumps(prio["reasoning"]), now_iso, complaint_id),
        )
        conn.execute(
            """
            INSERT INTO audit_logs (id, actor_id, actor_role, action, entity_type, entity_id, previous_state, new_state, created_at)
            VALUES (?, ?, ?, 'RECLASSIFY_PRIORITY', 'complaint', ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()), claims["sub"], claims["role"], complaint_id,
                json.dumps({"severity": comp["severity"], "road_class": comp["road_class"], "priority_score": comp["priority_score"]}),
                json.dumps({"severity": sev, "road_class": road_class, "priority_score": prio["priority_score"]}),
                now_iso,
            ),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM complaints WHERE id = ?", (complaint_id,)).fetchone()
        return _hydrate_complaint(conn, updated)
    finally:
        conn.close()


@router.post("/complaints/{complaint_id}/split-duplicate")
def split_grouped_report(
    complaint_id: str,
    payload: SplitReportRequest,
    claims: dict = Depends(require_roles("inspector", "admin")),
):
    """Allow inspectors to manually separate an incorrectly grouped citizen report into its own complaint ticket."""
    conn = get_conn()
    try:
        comp = conn.execute("SELECT * FROM complaints WHERE id = ? AND is_demo = FALSE", (complaint_id,)).fetchone()
        rep = conn.execute(
            "SELECT * FROM complaint_reports WHERE id = ? AND complaint_id = ?",
            (payload.report_id, complaint_id),
        ).fetchone()
        if not comp or not rep:
            raise HTTPException(status_code=404, detail="Complaint or grouped report not found.")
        if comp["report_count"] <= 1:
            raise HTTPException(status_code=400, detail="Cannot split a complaint with only one citizen report.")

        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()
        new_comp_id = str(uuid.uuid4())
        new_ref = f"CL-{now.strftime('%Y')}-{uuid.uuid4().hex[:5].upper()}"

        conn.execute(
            """
            INSERT INTO complaints (
                id, reference_code, category, ai_suggested_category, category_mismatch_flagged,
                description_original, original_language, translations, latitude, longitude, location_accuracy_m,
                road_region_id, road_class, severity, severity_score, regional_score, danger_score,
                priority_score, emergency_override, priority_reasoning, status, citizen_verified, report_count,
                sla_review_deadline, sla_resolution_deadline, is_demo, created_at, updated_at
            ) VALUES (?, ?, ?, ?, FALSE, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Unfinished', FALSE, 1, ?, ?, FALSE, ?, ?)
            """,
            (
                new_comp_id, new_ref, comp["category"], comp["ai_suggested_category"],
                rep["description_original"], rep["original_language"], rep["translations"],
                rep["latitude"], rep["longitude"], rep["location_accuracy_m"],
                comp["road_region_id"], comp["road_class"], comp["severity"],
                comp["severity_score"], comp["regional_score"], comp["danger_score"],
                comp["priority_score"], bool(comp["emergency_override"]), comp["priority_reasoning"],
                comp["sla_review_deadline"], comp["sla_resolution_deadline"], now_iso, now_iso,
            ),
        )
        conn.execute(
            "UPDATE complaint_reports SET complaint_id = ?, is_duplicate_contribution = FALSE WHERE id = ?",
            (new_comp_id, rep["id"]),
        )
        conn.execute("UPDATE evidence SET complaint_id = ? WHERE report_id = ?", (new_comp_id, rep["id"]))
        conn.execute(
            "UPDATE complaints SET report_count = report_count - 1, updated_at = ? WHERE id = ?",
            (now_iso, complaint_id),
        )
        conn.execute(
            """
            INSERT INTO audit_logs (id, actor_id, actor_role, action, entity_type, entity_id, previous_state, new_state, created_at)
            VALUES (?, ?, ?, 'SPLIT_DUPLICATE', 'complaint', ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()), claims["sub"], claims["role"], complaint_id,
                json.dumps({"report_id": rep["id"]}), json.dumps({"new_complaint_id": new_comp_id, "new_reference_code": new_ref}), now_iso,
            ),
        )
        conn.commit()
        new_row = conn.execute("SELECT * FROM complaints WHERE id = ?", (new_comp_id,)).fetchone()
        return {"split_complaint": _hydrate_complaint(conn, new_row)}
    finally:
        conn.close()
