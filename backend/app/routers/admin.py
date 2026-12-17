import csv
import io
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.database import DEMO_CITIZEN_ID, _create_sample_road_image, get_conn, seed_demo_environment
from app.security import hash_password, require_roles
from app.services.geo_priority import ROAD_CLASS_DEFAULTS, calculate_priority

router = APIRouter(prefix="/api/admin", tags=["admin"])


class CreateInspectorRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    mobile_number: str = Field(min_length=7, max_length=20)
    email: Optional[str] = None
    password: str = Field(min_length=6, max_length=128)
    badge_code: str = Field(min_length=3, max_length=30)
    department: str = Field(default="Public Works & Roads")
    assigned_zone: str = Field(default="Central Zone")
    permissions: dict = Field(default_factory=lambda: {"can_verify": True, "can_assign": True, "can_resolve": True, "can_split_duplicates": True})


class ToggleInspectorRequest(BaseModel):
    is_active: bool
    permissions: Optional[dict] = None


class RoadRegionRequest(BaseModel):
    name: str
    road_class: str
    importance_score: int = Field(ge=0, le=100)
    sla_review_hours: int = Field(ge=1, le=168)
    sla_resolution_hours: int = Field(ge=2, le=720)
    zone_code: str = "ZONE-1"
    center_lat: float
    center_lng: float
    radius_m: int = Field(default=800, ge=100, le=10000)


class SlaConfigRequest(BaseModel):
    severity: str = Field(pattern="^(Critical|High|Medium|Normal)$")
    review_hours: int = Field(ge=1, le=168)
    resolution_hours: int = Field(ge=2, le=720)


class DemoImportItem(BaseModel):
    category: str = "Pothole"
    description: str = "Imported demo civic issue"
    latitude: float = 13.065
    longitude: float = 80.262
    status: str = "Unfinished"
    severity: str = "Medium"
    report_count: int = 1


class DemoImportRequest(BaseModel):
    batch_label: str = "Admin Demo Batch"
    items: List[DemoImportItem]


@router.get("/inspectors")
def list_inspectors(claims: dict = Depends(require_roles("admin"))):
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT u.id, u.full_name, u.mobile_number, u.email, u.is_active, u.created_at,
                   ip.badge_code, ip.department, ip.assigned_zone, ip.permissions, ip.is_active AS profile_active
            FROM users u
            JOIN inspector_profiles ip ON ip.user_id = u.id
            WHERE u.role = 'inspector'
            ORDER BY u.created_at DESC
            """
        ).fetchall()
        return {
            "items": [
                {
                    **dict(r),
                    "is_active": bool(r["is_active"]) and bool(r["profile_active"]),
                    "permissions": json.loads(r["permissions"] or "{}"),
                }
                for r in rows
            ]
        }
    finally:
        conn.close()


@router.post("/inspectors", status_code=status.HTTP_201_CREATED)
def create_inspector(payload: CreateInspectorRequest, claims: dict = Depends(require_roles("admin"))):
    conn = get_conn()
    try:
        if conn.execute("SELECT 1 FROM users WHERE mobile_number = ?", (payload.mobile_number.strip(),)).fetchone():
            raise HTTPException(status_code=409, detail="Mobile number already registered.")
        if conn.execute("SELECT 1 FROM inspector_profiles WHERE upper(badge_code) = upper(?)", (payload.badge_code.strip(),)).fetchone():
            raise HTTPException(status_code=409, detail="Inspector badge code already exists.")

        now_iso = datetime.now(timezone.utc).isoformat()
        uid = str(uuid.uuid4())
        conn.execute(
            """
            INSERT INTO users (id, full_name, mobile_number, email, password_hash, role, preferred_language, civil_score, is_active, created_at)
            VALUES (?, ?, ?, ?, ?, 'inspector', 'en', 0, TRUE, ?)
            """,
            (uid, payload.full_name.strip(), payload.mobile_number.strip(), payload.email, hash_password(payload.password), now_iso),
        )
        conn.execute(
            """
            INSERT INTO inspector_profiles (id, user_id, badge_code, department, assigned_zone, permissions, created_by, is_active, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, TRUE, ?)
            """,
            (str(uuid.uuid4()), uid, payload.badge_code.strip().upper(), payload.department, payload.assigned_zone, json.dumps(payload.permissions), claims["sub"], now_iso),
        )
        conn.execute(
            """
            INSERT INTO audit_logs (id, actor_id, actor_role, action, entity_type, entity_id, previous_state, new_state, created_at)
            VALUES (?, ?, 'admin', 'CREATE_INSPECTOR', 'user', ?, NULL, ?, ?)
            """,
            (str(uuid.uuid4()), claims["sub"], uid, json.dumps({"badge_code": payload.badge_code.upper(), "full_name": payload.full_name}), now_iso),
        )
        conn.commit()
        return {"id": uid, "badge_code": payload.badge_code.upper(), "full_name": payload.full_name}
    finally:
        conn.close()


@router.patch("/inspectors/{user_id}")
def toggle_inspector(user_id: str, payload: ToggleInspectorRequest, claims: dict = Depends(require_roles("admin"))):
    conn = get_conn()
    try:
        active_val = bool(payload.is_active)
        conn.execute("UPDATE users SET is_active = ? WHERE id = ? AND role = 'inspector'", (active_val, user_id))
        if payload.permissions is not None:
            conn.execute(
                "UPDATE inspector_profiles SET is_active = ?, permissions = ? WHERE user_id = ?",
                (active_val, json.dumps(payload.permissions), user_id),
            )
        else:
            conn.execute("UPDATE inspector_profiles SET is_active = ? WHERE user_id = ?", (active_val, user_id))

        conn.execute(
            """
            INSERT INTO audit_logs (id, actor_id, actor_role, action, entity_type, entity_id, previous_state, new_state, created_at)
            VALUES (?, ?, 'admin', 'UPDATE_INSPECTOR_STATUS', 'user', ?, NULL, ?, ?)
            """,
            (str(uuid.uuid4()), claims["sub"], user_id, json.dumps({"is_active": payload.is_active}), datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@router.get("/road-regions")
def list_road_regions(claims: dict = Depends(require_roles("inspector", "admin"))):
    conn = get_conn()
    try:
        rows = conn.execute("SELECT * FROM road_regions ORDER BY importance_score DESC").fetchall()
        sla = conn.execute("SELECT * FROM sla_configs").fetchall()
        return {"road_regions": [dict(r) for r in rows], "sla_configs": [dict(s) for s in sla]}
    finally:
        conn.close()


@router.post("/road-regions", status_code=status.HTTP_201_CREATED)
def create_road_region(payload: RoadRegionRequest, claims: dict = Depends(require_roles("admin"))):
    if payload.road_class not in ROAD_CLASS_DEFAULTS:
        raise HTTPException(status_code=400, detail="Invalid road_class.")
    conn = get_conn()
    try:
        rid = str(uuid.uuid4())
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO road_regions (id, name, road_class, importance_score, sla_review_hours, sla_resolution_hours, zone_code, center_lat, center_lng, radius_m, updated_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (rid, payload.name, payload.road_class, payload.importance_score, payload.sla_review_hours, payload.sla_resolution_hours, payload.zone_code, payload.center_lat, payload.center_lng, payload.radius_m, claims["sub"], now_iso),
        )
        conn.commit()
        return {"id": rid}
    finally:
        conn.close()


@router.put("/road-regions/{region_id}")
def update_road_region(region_id: str, payload: RoadRegionRequest, claims: dict = Depends(require_roles("admin"))):
    if payload.road_class not in ROAD_CLASS_DEFAULTS:
        raise HTTPException(status_code=400, detail="Invalid road_class.")
    conn = get_conn()
    try:
        cur = conn.execute(
            """
            UPDATE road_regions
            SET name = ?, road_class = ?, importance_score = ?, sla_review_hours = ?,
                sla_resolution_hours = ?, zone_code = ?, center_lat = ?, center_lng = ?,
                radius_m = ?, updated_by = ?
            WHERE id = ?
            """,
            (
                payload.name, payload.road_class, payload.importance_score,
                payload.sla_review_hours, payload.sla_resolution_hours, payload.zone_code,
                payload.center_lat, payload.center_lng, payload.radius_m, claims["sub"], region_id,
            ),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Road region not found.")
        conn.commit()
        return {"ok": True, "id": region_id}
    finally:
        conn.close()


@router.put("/sla-configs")
def update_sla_config(payload: SlaConfigRequest, claims: dict = Depends(require_roles("admin"))):
    conn = get_conn()
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            UPDATE sla_configs SET review_hours = ?, resolution_hours = ?, updated_by = ?, updated_at = ?
            WHERE severity = ?
            """,
            (payload.review_hours, payload.resolution_hours, claims["sub"], now_iso, payload.severity),
        )
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@router.post("/demo/import")
def import_demo_data(payload: DemoImportRequest, claims: dict = Depends(require_roles("admin"))):
    conn = get_conn()
    try:
        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()
        demo_cit = conn.execute("SELECT id FROM users WHERE id = ?", (DEMO_CITIZEN_ID,)).fetchone()
        if not demo_cit:
            raise HTTPException(status_code=500, detail="Demo citizen missing.")
        img_url = _create_sample_road_image("demo_imported.png", "ADMIN DEMO IMPORT", (51, 65, 85), (245, 158, 11))

        created_ids = []
        for idx, item in enumerate(payload.items):
            cid = str(uuid.uuid4())
            ref = f"DEMO-IMP-{uuid.uuid4().hex[:5].upper()}"
            sev_map = {"Critical": 95, "High": 80, "Medium": 58, "Normal": 35}
            s_score = sev_map.get(item.severity, 50)
            prio = calculate_priority(item.severity, s_score, 70, s_score, item.severity == "Critical", "Collector Road", item.description)
            conn.execute(
                """
                INSERT INTO complaints (
                    id, reference_code, category, ai_suggested_category, category_mismatch_flagged,
                    description_original, original_language, translations, latitude, longitude, location_accuracy_m,
                    road_class, severity, severity_score, regional_score, danger_score, priority_score,
                    emergency_override, priority_reasoning, status, citizen_verified, report_count,
                    sla_review_deadline, sla_resolution_deadline, is_demo, created_at, updated_at
                ) VALUES (?, ?, ?, ?, FALSE, ?, 'en', ?, ?, ?, 8.0, 'Collector Road', ?, ?, 70, ?, ?, ?, ?, ?, FALSE, ?, ?, ?, TRUE, ?, ?)
                """,
                (
                    cid, ref, item.category if item.category in ("Road Blockage", "Drainage", "Pothole", "Others") else "Others",
                    item.category, item.description, json.dumps({"en": item.description, "ta": item.description, "hi": item.description}),
                    item.latitude, item.longitude, item.severity if item.severity in sev_map else "Medium",
                    s_score, s_score, prio["priority_score"], item.severity == "Critical",
                    json.dumps(prio["reasoning"]), item.status if item.status in ("Unfinished", "Under Review", "Finished") else "Unfinished",
                    max(1, item.report_count), (now + timedelta(hours=6)).isoformat(), (now + timedelta(hours=24)).isoformat(),
                    now_iso, now_iso,
                ),
            )
            rep_id = str(uuid.uuid4())
            conn.execute(
                """
                INSERT INTO complaint_reports (id, complaint_id, citizen_id, photo_url, description_original, original_language, translations, latitude, longitude, captured_at, submitted_at, is_demo)
                VALUES (?, ?, ?, ?, ?, 'en', ?, ?, ?, ?, ?, TRUE)
                """,
                (rep_id, cid, demo_cit["id"], img_url, item.description, json.dumps({"en": item.description}), item.latitude, item.longitude, now_iso, now_iso),
            )
            created_ids.append(ref)

        conn.execute(
            "INSERT INTO demo_data (id, batch_label, payload, imported_by, created_at) VALUES (?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), payload.batch_label, json.dumps({"imported_refs": created_ids}), claims["sub"], now_iso),
        )
        conn.commit()
        return {"imported_count": len(created_ids), "references": created_ids}
    finally:
        conn.close()


class DemoCsvImportRequest(BaseModel):
    batch_label: str = "Admin CSV Demo Batch"
    csv_text: str


@router.post("/demo/import-csv")
def import_demo_csv(payload: DemoCsvImportRequest, claims: dict = Depends(require_roles("admin"))):
    reader = csv.DictReader(io.StringIO(payload.csv_text.strip()))
    items: List[DemoImportItem] = []
    for row in reader:
        items.append(
            DemoImportItem(
                category=(row.get("category") or "Pothole").strip(),
                description=(row.get("description") or "Imported CSV demo civic issue").strip(),
                latitude=float(row.get("latitude") or 13.065),
                longitude=float(row.get("longitude") or 80.262),
                status=(row.get("status") or "Unfinished").strip(),
                severity=(row.get("severity") or "Medium").strip(),
                report_count=int(row.get("report_count") or 1),
            )
        )
    if not items:
        raise HTTPException(status_code=400, detail="No valid CSV rows found.")
    return import_demo_data(DemoImportRequest(batch_label=payload.batch_label, items=items), claims)


@router.post("/demo/reset")
def reset_demo_environment(claims: dict = Depends(require_roles("admin"))):
    conn = get_conn()
    try:
        demo_comp_ids = [r["id"] for r in conn.execute("SELECT id FROM complaints WHERE is_demo = TRUE").fetchall()]
        if demo_comp_ids:
            placeholders = ",".join("?" for _ in demo_comp_ids)
            conn.execute(f"DELETE FROM civil_score_transactions WHERE complaint_id IN ({placeholders})", demo_comp_ids)
            conn.execute(f"DELETE FROM feedback WHERE complaint_id IN ({placeholders})", demo_comp_ids)
            conn.execute(f"DELETE FROM notifications WHERE complaint_id IN ({placeholders}) OR is_demo = TRUE", demo_comp_ids)
            conn.execute(f"DELETE FROM complaints WHERE id IN ({placeholders})", demo_comp_ids)
        conn.execute("UPDATE users SET civil_score = 0 WHERE id = ?", (DEMO_CITIZEN_ID,))
        conn.commit()
        seed_demo_environment(conn)
        return {"ok": True, "message": "Demo environment cleanly reset to baseline."}
    finally:
        conn.close()


@router.get("/audit-logs")
def get_audit_logs(claims: dict = Depends(require_roles("admin"))):
    conn = get_conn()
    try:
        rows = conn.execute("SELECT * FROM audit_logs ORDER BY created_at DESC LIMIT 100").fetchall()
        return {"items": [dict(r) for r in rows]}
    finally:
        conn.close()
