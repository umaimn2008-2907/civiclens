import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

import httpx
from PIL import Image, ImageDraw

from app.config import (
    DATABASE_URL,
    DB_PATH,
    SUPABASE_SERVICE_ROLE_KEY,
    SUPABASE_URL,
    UPLOAD_DIR,
)
from app.security import hash_password

# Deterministic UUID constants (compatible with both SQLite TEXT and PostgreSQL UUID)
ADMIN_USER_ID = "00000000-0000-0000-0000-000000000001"
INSPECTOR_USER_ID = "00000000-0000-0000-0000-000000000002"
CITIZEN_USER_ID = "00000000-0000-0000-0000-000000000003"
DEMO_CITIZEN_ID = "00000000-0000-0000-0000-000000000004"
DEFAULT_TECH_ID = "00000000-0000-0000-0000-000000000101"

DEMO_COMP_IDS = [
    "00000000-0000-0000-0001-000000000001",
    "00000000-0000-0000-0001-000000000002",
    "00000000-0000-0000-0001-000000000003",
]

STORAGE_BUCKET = "civiclens-evidence"


class PgRow(dict):
    """Dictionary row supporting both row['col'] and row[index] access like sqlite3.Row."""

    def __init__(self, mapping: dict[str, Any]):
        normalized = {k: _normalize_pg_val(v) for k, v in mapping.items()}
        super().__init__(normalized)
        self._values = list(normalized.values())

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


def _normalize_pg_val(val: Any) -> Any:
    if isinstance(val, datetime):
        return val.isoformat()
    if isinstance(val, uuid.UUID):
        return str(val)
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (dict, list)):
        return json.dumps(val)
    return val


def _qmark_to_pct(sql: str) -> str:
    """Convert SQLite `?` placeholders to psycopg `%s` outside single-quoted literals."""
    out: list[str] = []
    in_quote = False
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_quote and i + 1 < n and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_quote = not in_quote
        elif ch == "?" and not in_quote:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


class PgCursorAdapter:
    def __init__(self, cur: Any):
        self._cur = cur

    @property
    def rowcount(self) -> int:
        return self._cur.rowcount

    def fetchone(self) -> Optional[PgRow]:
        row = self._cur.fetchone()
        return PgRow(row) if row is not None else None

    def fetchall(self) -> list[PgRow]:
        return [PgRow(r) for r in self._cur.fetchall()]


class PgConnAdapter:
    """PostgreSQL psycopg connection adapter exposing a sqlite3-compatible API."""

    is_postgres = True

    def __init__(self, dsn: str):
        import psycopg
        from psycopg.rows import dict_row

        # prepare_threshold=None ensures compatibility with Supabase Transaction Pooler (PgBouncer port 6543)
        self._conn = psycopg.connect(dsn, row_factory=dict_row, prepare_threshold=None)

    def execute(self, sql: str, params: Any = ()) -> PgCursorAdapter:
        pg_sql = _qmark_to_pct(sql)
        cur = self._conn.cursor()
        cur.execute(pg_sql, params if params else None)
        return PgCursorAdapter(cur)

    def executemany(self, sql: str, seq_of_params: list[Any]) -> None:
        pg_sql = _qmark_to_pct(sql)
        cur = self._conn.cursor()
        cur.executemany(pg_sql, seq_of_params)

    def executescript(self, _sql: str) -> None:
        # DDL on Postgres is managed via Supabase migrations
        return None

    def commit(self) -> None:
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()


def get_conn() -> Any:
    if DATABASE_URL:
        return PgConnAdapter(DATABASE_URL)
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _guess_mime(filename: str) -> str:
    low = filename.lower()
    if low.endswith(".png"):
        return "image/png"
    if low.endswith(".webp"):
        return "image/webp"
    return "image/jpeg"


def save_media_bytes(filename: str, data: bytes, content_type: Optional[str] = None) -> str:
    """Persist media locally and mirror to Supabase Storage when configured."""
    safe_name = Path(filename).name
    try:
        (UPLOAD_DIR / safe_name).write_bytes(data)
    except Exception:
        pass

    if SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY:
        mime = content_type or _guess_mime(safe_name)
        url = f"{SUPABASE_URL.rstrip('/')}/storage/v1/object/{STORAGE_BUCKET}/{safe_name}"
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(
                    url,
                    headers={
                        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
                        "apikey": SUPABASE_SERVICE_ROLE_KEY,
                        "Content-Type": mime,
                        "x-upsert": "true",
                    },
                    content=data,
                )
                if resp.status_code in (200, 201):
                    return f"/api/uploads/{safe_name}"
        except Exception:
            pass

    return f"/api/uploads/{safe_name}"


def read_media_bytes(filename: str) -> Optional[tuple[bytes, str]]:
    """Retrieve uploaded evidence bytes from local cache or Supabase Storage."""
    safe_name = Path(filename).name
    mime = _guess_mime(safe_name)
    local_path = UPLOAD_DIR / safe_name
    if local_path.exists():
        return local_path.read_bytes(), mime

    if SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY:
        url = f"{SUPABASE_URL.rstrip('/')}/storage/v1/object/authenticated/{STORAGE_BUCKET}/{safe_name}"
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.get(
                    url,
                    headers={
                        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
                        "apikey": SUPABASE_SERVICE_ROLE_KEY,
                    },
                )
                if resp.status_code == 200:
                    try:
                        local_path.write_bytes(resp.content)
                    except Exception:
                        pass
                    return resp.content, resp.headers.get("content-type", mime)
        except Exception:
            pass
    return None


def _create_sample_road_image(filename: str, label: str, bg_rgb: tuple[int, int, int], accent_rgb: tuple[int, int, int]) -> str:
    path = UPLOAD_DIR / filename
    if not path.exists():
        img = Image.new("RGB", (640, 420), bg_rgb)
        draw = ImageDraw.Draw(img)
        draw.polygon([(120, 420), (260, 120), (380, 120), (520, 420)], fill=(51, 65, 85))
        draw.line([(320, 140), (320, 400)], fill=(248, 250, 252), width=6)
        draw.ellipse([(240, 230), (410, 340)], fill=accent_rgb, outline=(245, 158, 11), width=4)
        draw.rectangle([(20, 20), (620, 72)], fill=(15, 23, 42))
        draw.text((34, 38), f"CIVICLENS SAMPLE EVIDENCE · {label}", fill=(248, 250, 252))
        img.save(path, format="PNG")
    return save_media_bytes(filename, path.read_bytes(), "image/png")


def init_db() -> None:
    conn = get_conn()
    try:
        if not getattr(conn, "is_postgres", False):
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    mobile_number TEXT NOT NULL UNIQUE,
                    email TEXT,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'citizen' CHECK (role IN ('citizen', 'inspector', 'admin')),
                    preferred_language TEXT NOT NULL DEFAULT 'en' CHECK (preferred_language IN ('en', 'ta', 'hi')),
                    civil_score INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS inspector_profiles (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
                    badge_code TEXT NOT NULL UNIQUE,
                    department TEXT NOT NULL DEFAULT 'Public Works & Roads',
                    assigned_zone TEXT NOT NULL DEFAULT 'Central Zone',
                    permissions TEXT NOT NULL DEFAULT '{"can_verify":true,"can_assign":true,"can_resolve":true,"can_split_duplicates":true}',
                    created_by TEXT REFERENCES users(id) ON DELETE SET NULL,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS road_regions (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    road_class TEXT NOT NULL,
                    importance_score INTEGER NOT NULL,
                    sla_review_hours INTEGER NOT NULL DEFAULT 12,
                    sla_resolution_hours INTEGER NOT NULL DEFAULT 48,
                    zone_code TEXT NOT NULL DEFAULT 'ZONE-1',
                    center_lat REAL NOT NULL,
                    center_lng REAL NOT NULL,
                    radius_m INTEGER NOT NULL DEFAULT 800,
                    updated_by TEXT REFERENCES users(id) ON DELETE SET NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sla_configs (
                    id TEXT PRIMARY KEY,
                    severity TEXT NOT NULL UNIQUE,
                    review_hours INTEGER NOT NULL,
                    resolution_hours INTEGER NOT NULL,
                    updated_by TEXT REFERENCES users(id) ON DELETE SET NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS complaints (
                    id TEXT PRIMARY KEY,
                    reference_code TEXT NOT NULL UNIQUE,
                    category TEXT NOT NULL CHECK (category IN ('Road Blockage', 'Drainage', 'Pothole', 'Others')),
                    ai_suggested_category TEXT,
                    category_mismatch_flagged INTEGER NOT NULL DEFAULT 0,
                    description_original TEXT NOT NULL DEFAULT '',
                    original_language TEXT NOT NULL DEFAULT 'en',
                    translations TEXT NOT NULL DEFAULT '{}',
                    latitude REAL NOT NULL,
                    longitude REAL NOT NULL,
                    location_accuracy_m REAL,
                    road_region_id TEXT REFERENCES road_regions(id) ON DELETE SET NULL,
                    road_class TEXT NOT NULL DEFAULT 'Residential Street',
                    severity TEXT NOT NULL DEFAULT 'Normal' CHECK (severity IN ('Critical', 'High', 'Medium', 'Normal')),
                    severity_score INTEGER NOT NULL DEFAULT 35,
                    regional_score INTEGER NOT NULL DEFAULT 45,
                    danger_score INTEGER NOT NULL DEFAULT 30,
                    priority_score REAL NOT NULL DEFAULT 36.75,
                    emergency_override INTEGER NOT NULL DEFAULT 0,
                    priority_reasoning TEXT NOT NULL DEFAULT '{}',
                    status TEXT NOT NULL DEFAULT 'Unfinished' CHECK (status IN ('Unfinished', 'Under Review', 'Finished')),
                    citizen_verified INTEGER NOT NULL DEFAULT 0,
                    report_count INTEGER NOT NULL DEFAULT 1,
                    sla_review_deadline TEXT NOT NULL,
                    sla_resolution_deadline TEXT NOT NULL,
                    escalated_at TEXT,
                    resolution_photo_url TEXT,
                    resolution_latitude REAL,
                    resolution_longitude REAL,
                    resolution_distance_m REAL,
                    resolved_at TEXT,
                    resolved_by TEXT REFERENCES users(id) ON DELETE SET NULL,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS complaint_reports (
                    id TEXT PRIMARY KEY,
                    complaint_id TEXT NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
                    citizen_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    photo_url TEXT NOT NULL,
                    description_original TEXT NOT NULL DEFAULT '',
                    original_language TEXT NOT NULL DEFAULT 'en',
                    translations TEXT NOT NULL DEFAULT '{}',
                    latitude REAL NOT NULL,
                    longitude REAL NOT NULL,
                    location_accuracy_m REAL,
                    captured_at TEXT,
                    submitted_at TEXT NOT NULL,
                    is_duplicate_contribution INTEGER NOT NULL DEFAULT 0,
                    similarity_score REAL NOT NULL DEFAULT 0,
                    is_demo INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS evidence (
                    id TEXT PRIMARY KEY,
                    complaint_id TEXT NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
                    report_id TEXT NOT NULL REFERENCES complaint_reports(id) ON DELETE CASCADE,
                    photo_url TEXT NOT NULL,
                    perceptual_hash TEXT NOT NULL,
                    sha256_hash TEXT NOT NULL,
                    capture_timestamp TEXT,
                    submission_timestamp TEXT NOT NULL,
                    reported_lat REAL NOT NULL,
                    reported_lng REAL NOT NULL,
                    exif_lat REAL,
                    exif_lng REAL,
                    exif_metadata TEXT NOT NULL DEFAULT '{}',
                    gps_distance_m REAL,
                    reused_image_detected INTEGER NOT NULL DEFAULT 0,
                    verification_status TEXT NOT NULL DEFAULT 'Needs Review' CHECK (verification_status IN ('Verified', 'Needs Review', 'Suspicious')),
                    verification_notes TEXT NOT NULL DEFAULT '',
                    ai_analysis TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS technicians (
                    id TEXT PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    mobile_number TEXT NOT NULL,
                    team_name TEXT NOT NULL DEFAULT 'Rapid Road Unit',
                    specialization TEXT NOT NULL DEFAULT 'Civil Infrastructure',
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS complaint_assignments (
                    id TEXT PRIMARY KEY,
                    complaint_id TEXT NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
                    technician_id TEXT REFERENCES technicians(id) ON DELETE SET NULL,
                    assigned_by TEXT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
                    lead_technician_name TEXT NOT NULL,
                    lead_technician_mobile TEXT NOT NULL,
                    assigned_team TEXT NOT NULL DEFAULT '',
                    assigned_at TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS complaint_status_history (
                    id TEXT PRIMARY KEY,
                    complaint_id TEXT NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
                    previous_status TEXT,
                    new_status TEXT NOT NULL,
                    inspector_id TEXT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
                    notes TEXT NOT NULL DEFAULT '',
                    changed_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS notifications (
                    id TEXT PRIMARY KEY,
                    recipient_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    complaint_id TEXT REFERENCES complaints(id) ON DELETE CASCADE,
                    notification_type TEXT NOT NULL,
                    title_translations TEXT NOT NULL DEFAULT '{}',
                    body_translations TEXT NOT NULL DEFAULT '{}',
                    metadata TEXT NOT NULL DEFAULT '{}',
                    is_read INTEGER NOT NULL DEFAULT 0,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS feedback (
                    id TEXT PRIMARY KEY,
                    complaint_id TEXT NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
                    citizen_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    resolved_confirmed INTEGER NOT NULL,
                    comment TEXT NOT NULL DEFAULT '',
                    photo_url TEXT NOT NULL,
                    latitude REAL NOT NULL,
                    longitude REAL NOT NULL,
                    submitted_at TEXT NOT NULL,
                    UNIQUE (complaint_id, citizen_id)
                );

                CREATE TABLE IF NOT EXISTS civil_score_transactions (
                    id TEXT PRIMARY KEY,
                    citizen_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    complaint_id TEXT NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
                    activity_type TEXT NOT NULL CHECK (activity_type IN ('report_submission', 'feedback_submission')),
                    points INTEGER NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    UNIQUE (citizen_id, complaint_id, activity_type)
                );

                CREATE TABLE IF NOT EXISTS demo_data (
                    id TEXT PRIMARY KEY,
                    batch_label TEXT NOT NULL,
                    payload TEXT NOT NULL DEFAULT '{}',
                    imported_by TEXT REFERENCES users(id) ON DELETE SET NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS audit_logs (
                    id TEXT PRIMARY KEY,
                    actor_id TEXT REFERENCES users(id) ON DELETE SET NULL,
                    actor_role TEXT NOT NULL,
                    action TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    previous_state TEXT,
                    new_state TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )
            conn.commit()
        seed_initial_data(conn)
    finally:
        conn.close()


def seed_initial_data(conn: Any) -> None:
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()

    # 1. SLA Configs
    sla_rows = [
        ("Critical", 2, 12),
        ("High", 6, 24),
        ("Medium", 12, 48),
        ("Normal", 24, 72),
    ]
    for sev, rev_h, res_h in sla_rows:
        conn.execute(
            """
            INSERT INTO sla_configs (id, severity, review_hours, resolution_hours, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (severity) DO NOTHING
            """,
            (str(uuid.uuid4()), sev, rev_h, res_h, now_iso),
        )

    # 2. Configurable Road Regions
    if conn.execute("SELECT COUNT(*) FROM road_regions").fetchone()[0] == 0:
        regions = [
            ("NH-48 Highway Connector", "Main Road / Highway Connector", 95, 2, 12, "Z-NORTH", 13.0925, 80.2610, 1400),
            ("Anna Salai Arterial Corridor", "Major Arterial Road", 85, 6, 24, "Z-CENTRAL", 13.0635, 80.2580, 1500),
            ("Cathedral Collector Road", "Collector Road", 68, 12, 48, "Z-SOUTH", 13.0480, 80.2540, 1100),
            ("T. Nagar Residential Grid", "Residential Street", 45, 24, 72, "Z-WEST", 13.0418, 80.2341, 1200),
            ("Mylapore Inner Lane", "Internal / Local Street", 30, 24, 96, "Z-EAST", 13.0338, 80.2680, 1000),
        ]
        for r in regions:
            conn.execute(
                """
                INSERT INTO road_regions (id, name, road_class, importance_score, sla_review_hours, sla_resolution_hours, zone_code, center_lat, center_lng, radius_m, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (str(uuid.uuid4()), *r, now_iso),
            )

    # 3. Core Staff & Demo Citizen Accounts
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        users = [
            (ADMIN_USER_ID, "Municipal System Administrator", "+919000000001", "admin@civiclens.gov.in", hash_password("Admin@123"), "admin", "en", 0, True, now_iso),
            (INSPECTOR_USER_ID, "Arjun Balasubramanian (Inspector)", "+919000000002", "inspector@civiclens.gov.in", hash_password("Inspector@123"), "inspector", "en", 0, True, now_iso),
            (CITIZEN_USER_ID, "Priya Sundaram", "+919840012345", "priya@example.com", hash_password("Citizen@123"), "citizen", "en", 0, True, now_iso),
            (DEMO_CITIZEN_ID, "Demo Citizen Explorer", "+919999900000", "demo@civiclens.local", hash_password("Demo@123"), "citizen", "en", 8, True, now_iso),
        ]
        conn.executemany(
            """
            INSERT INTO users (id, full_name, mobile_number, email, password_hash, role, preferred_language, civil_score, is_active, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT DO NOTHING
            """,
            users,
        )

        conn.execute(
            """
            INSERT INTO inspector_profiles (id, user_id, badge_code, department, assigned_zone, created_by, is_active, created_at)
            VALUES (?, ?, ?, ?, ?, ?, TRUE, ?)
            ON CONFLICT DO NOTHING
            """,
            (str(uuid.uuid4()), INSPECTOR_USER_ID, "INSP-101", "Highways & Stormwater Division", "Central & North Zones", ADMIN_USER_ID, now_iso),
        )

        conn.execute(
            """
            INSERT INTO technicians (id, full_name, mobile_number, team_name, specialization, is_active, created_at)
            VALUES (?, ?, ?, ?, ?, TRUE, ?)
            ON CONFLICT DO NOTHING
            """,
            (DEFAULT_TECH_ID, "R. Karthikeyan", "+919840011223", "Rapid Drainage & Road Unit A", "Stormwater & Asphalt Repair", now_iso),
        )

    conn.commit()
    seed_demo_environment(conn)


def seed_demo_environment(conn: Any) -> None:
    """Populate isolated DEMO dataset (is_demo = TRUE) safely without touching production rows."""
    if conn.execute("SELECT COUNT(*) FROM complaints WHERE is_demo = TRUE").fetchone()[0] > 0:
        return

    now = datetime.now(timezone.utc)
    demo_cit = conn.execute("SELECT id FROM users WHERE id = ?", (DEMO_CITIZEN_ID,)).fetchone()
    insp = conn.execute("SELECT id FROM users WHERE role = 'inspector' LIMIT 1").fetchone()
    if not demo_cit or not insp:
        return
    demo_cit_id = demo_cit["id"]
    insp_id = insp["id"]

    conn.execute("UPDATE users SET civil_score = 8 WHERE id = ?", (demo_cit_id,))

    img_manhole = _create_sample_road_image("demo_manhole.png", "DEMO OPEN MANHOLE", (30, 41, 59), (220, 38, 38))
    img_drain = _create_sample_road_image("demo_drainage.png", "DEMO DRAINAGE OVERFLOW", (51, 65, 85), (217, 119, 6))
    img_pothole = _create_sample_road_image("demo_pothole.png", "DEMO POTHOLE REPAIRED", (71, 85, 105), (16, 185, 129))

    regions = {r["road_class"]: r for r in conn.execute("SELECT * FROM road_regions").fetchall()}
    r_hw = regions.get("Main Road / Highway Connector")
    r_art = regions.get("Major Arterial Road")
    r_col = regions.get("Collector Road")

    demo_cases = [
        {
            "id": DEMO_COMP_IDS[0],
            "reference_code": "DEMO-CL-2026-001",
            "category": "Others",
            "ai_suggested_category": "Others",
            "description_original": "Open manhole without cover near NH-48 highway ramp posing severe fall hazard.",
            "translations": {
                "en": "Open manhole without cover near NH-48 highway ramp posing severe fall hazard.",
                "ta": "NH-48 நெடுஞ்சாலை அருகே மூடி இல்லாத திறந்த ஆள்நுழைவு குழி ஆபத்தான நிலையில் உள்ளது.",
                "hi": "NH-48 हाईवे रैंप के पास बिना ढक्कन का खुला मैनहोल गंभीर खतरा पैदा कर रहा है।",
            },
            "lat": 13.0928,
            "lng": 80.2615,
            "region": r_hw,
            "severity": "Critical",
            "s": 96,
            "d": 95,
            "override": True,
            "status": "Unfinished",
            "report_count": 3,
            "photo": img_manhole,
            "ver_status": "Verified",
            "hours_ago": 3,
        },
        {
            "id": DEMO_COMP_IDS[1],
            "reference_code": "DEMO-CL-2026-002",
            "category": "Drainage",
            "ai_suggested_category": "Drainage",
            "description_original": "Severe stormwater drainage overflow flooding Anna Salai bus lane.",
            "translations": {
                "en": "Severe stormwater drainage overflow flooding Anna Salai bus lane.",
                "ta": "அண்ணா சாலை பேருந்து பாதையில் கடுமையான மழைநீர் வடிகால் வழிந்தோடுகிறது.",
                "hi": "अन्ना सलाई बस लेन में नाली का पानी ओवरफ्लो होकर सड़क पर भर रहा है।",
            },
            "lat": 13.0638,
            "lng": 80.2584,
            "region": r_art,
            "severity": "High",
            "s": 82,
            "d": 74,
            "override": False,
            "status": "Under Review",
            "report_count": 4,
            "photo": img_drain,
            "ver_status": "Verified",
            "hours_ago": 5,
        },
        {
            "id": DEMO_COMP_IDS[2],
            "reference_code": "DEMO-CL-2026-003",
            "category": "Pothole",
            "ai_suggested_category": "Pothole",
            "description_original": "Large pothole at Cathedral Collector Road junction patched and resurfaced.",
            "translations": {
                "en": "Large pothole at Cathedral Collector Road junction patched and resurfaced.",
                "ta": "கதீட்ரல் கலெக்டர் சாலை சந்திப்பில் பெரிய பள்ளம் சரி செய்யப்பட்டது.",
                "hi": "कैथेड्रल कलेक्टर रोड जंक्शन पर बड़ा गड्ढा भरकर ठीक किया गया।",
            },
            "lat": 13.0484,
            "lng": 80.2542,
            "region": r_col,
            "severity": "Medium",
            "s": 58,
            "d": 50,
            "override": False,
            "status": "Finished",
            "report_count": 2,
            "photo": img_pothole,
            "ver_status": "Verified",
            "hours_ago": 28,
        },
    ]

    for idx, c in enumerate(demo_cases):
        reg = c["region"]
        r_score = int(reg["importance_score"]) if reg else 50
        road_cls = reg["road_class"] if reg else "Collector Road"
        reg_id = reg["id"] if reg else None
        p_score = round(0.40 * c["s"] + 0.35 * r_score + 0.25 * c["d"], 2)
        created = now - timedelta(hours=c["hours_ago"])
        rev_dl = (created + timedelta(hours=2 if c["severity"] == "Critical" else 6)).isoformat()
        res_dl = (created + timedelta(hours=12 if c["severity"] == "Critical" else 24)).isoformat()
        reasoning = {
            "formula": "P = (0.40 * S) + (0.35 * R) + (0.25 * D)",
            "severity_score_S": c["s"],
            "regional_score_R": r_score,
            "danger_score_D": c["d"],
            "weighted_score_P": p_score,
            "emergency_override": bool(c["override"]),
            "priority_category": "Immediate Emergency" if c["override"] else ("High Priority" if p_score >= 75 else "Medium Priority"),
            "road_class": road_cls,
            "safety_risk": c["description_original"],
        }
        conn.execute(
            """
            INSERT INTO complaints (
                id, reference_code, category, ai_suggested_category, category_mismatch_flagged,
                description_original, original_language, translations, latitude, longitude, location_accuracy_m,
                road_region_id, road_class, severity, severity_score, regional_score, danger_score,
                priority_score, emergency_override, priority_reasoning, status, citizen_verified, report_count,
                sla_review_deadline, sla_resolution_deadline, resolution_photo_url, resolution_latitude, resolution_longitude,
                resolution_distance_m, resolved_at, resolved_by, is_demo, created_at, updated_at
            ) VALUES (?, ?, ?, ?, FALSE, ?, 'en', ?, ?, ?, 6.0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, TRUE, ?, ?)
            """,
            (
                c["id"], c["reference_code"], c["category"], c["ai_suggested_category"],
                c["description_original"], json.dumps(c["translations"]), c["lat"], c["lng"],
                reg_id, road_cls, c["severity"], c["s"], r_score, c["d"], p_score, bool(c["override"]),
                json.dumps(reasoning), c["status"], c["status"] == "Finished", c["report_count"],
                rev_dl, res_dl,
                c["photo"] if c["status"] == "Finished" else None,
                c["lat"] if c["status"] == "Finished" else None,
                c["lng"] if c["status"] == "Finished" else None,
                3.4 if c["status"] == "Finished" else None,
                (created + timedelta(hours=10)).isoformat() if c["status"] == "Finished" else None,
                insp_id if c["status"] == "Finished" else None,
                created.isoformat(), now.isoformat(),
            ),
        )
        rep_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"civiclens-demo-rep-{idx+1}"))
        conn.execute(
            """
            INSERT INTO complaint_reports (
                id, complaint_id, citizen_id, photo_url, description_original, original_language, translations,
                latitude, longitude, location_accuracy_m, captured_at, submitted_at, is_duplicate_contribution, similarity_score, is_demo
            ) VALUES (?, ?, ?, ?, ?, 'en', ?, ?, ?, 6.0, ?, ?, FALSE, 1.0, TRUE)
            """,
            (
                rep_id, c["id"], demo_cit_id, c["photo"], c["description_original"],
                json.dumps(c["translations"]), c["lat"], c["lng"], created.isoformat(), created.isoformat(),
            ),
        )
        ev_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"civiclens-demo-ev-{idx+1}"))
        conn.execute(
            """
            INSERT INTO evidence (
                id, complaint_id, report_id, photo_url, perceptual_hash, sha256_hash,
                capture_timestamp, submission_timestamp, reported_lat, reported_lng,
                exif_lat, exif_lng, exif_metadata, gps_distance_m, reused_image_detected,
                verification_status, verification_notes, ai_analysis, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 2.1, FALSE, ?, ?, ?, ?)
            """,
            (
                ev_id, c["id"], rep_id, c["photo"],
                f"d0e1a2b3c4d5e6f{idx}", hashlib.sha256(c["id"].encode()).hexdigest(),
                created.isoformat(), created.isoformat(), c["lat"], c["lng"],
                c["lat"], c["lng"], json.dumps({"Source": "DEMO_SAMPLE"}),
                c["ver_status"], "DEMO sample evidence verified.",
                json.dumps({"ai_provider": "demo-seed", "severity": c["severity"]}),
                created.isoformat(),
            ),
        )

    conn.execute(
        """
        INSERT INTO complaint_assignments (id, complaint_id, technician_id, assigned_by, lead_technician_name, lead_technician_mobile, assigned_team, assigned_at, notes)
        VALUES (?, ?, ?, ?, 'R. Karthikeyan', '+919840011223', 'Rapid Drainage & Road Unit A', ?, 'Dispatched vacuum pump truck.')
        """,
        (str(uuid.uuid4()), DEMO_COMP_IDS[1], DEFAULT_TECH_ID, insp_id, (now - timedelta(hours=3)).isoformat()),
    )

    demo_notifs = [
        (
            str(uuid.uuid5(uuid.NAMESPACE_DNS, "civiclens-demo-notif-1")), demo_cit_id, DEMO_COMP_IDS[1], "technician_assigned",
            {"en": "DEMO: Technician Assigned to DEMO-CL-2026-002", "ta": "DEMO: தொழில்நுட்ப வல்லுநர் நியமிக்கப்பட்டார்", "hi": "DEMO: तकनीशियन नियुक्त किया गया"},
            {"en": "Lead Technician R. Karthikeyan (+919840011223) has been assigned to your drainage report.", "ta": "R. கார்த்திகேயன் (+919840011223) உங்கள் வடிகால் புகாருக்கு நியமிக்கப்பட்டுள்ளார்.", "hi": "लीड तकनीशियन आर. कार्तिकेयन (+919840011223) को आपकी शिकायत पर भेजा गया है।"},
            {"technician_name": "R. Karthikeyan", "technician_mobile": "+919840011223", "team": "Rapid Drainage & Road Unit A"},
        ),
        (
            str(uuid.uuid5(uuid.NAMESPACE_DNS, "civiclens-demo-notif-2")), demo_cit_id, DEMO_COMP_IDS[2], "complaint_finished",
            {"en": "DEMO: Issue Marked Finished — Feedback Requested", "ta": "DEMO: பணி முடிந்தது — கருத்து தெரிவிக்கவும்", "hi": "DEMO: कार्य पूर्ण — कृपया प्रतिक्रिया दें"},
            {"en": "DEMO-CL-2026-003 has been marked Finished. View resolution photo and verify completion.", "ta": "DEMO-CL-2026-003 முடிந்ததாகக் குறிக்கப்பட்டுள்ளது. புகைப்படத்தைப் பார்த்து உறுதிப்படுத்தவும்.", "hi": "DEMO-CL-2026-003 को पूर्ण चिह्नित किया गया है। समाधान फोटो देखें और पुष्टि करें।"},
            {"resolution_photo_url": img_pothole},
        ),
    ]
    for nid, uid, cid, ntype, tt, bt, meta in demo_notifs:
        conn.execute(
            """
            INSERT INTO notifications (id, recipient_id, complaint_id, notification_type, title_translations, body_translations, metadata, is_read, is_demo, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, FALSE, TRUE, ?)
            """,
            (nid, uid, cid, ntype, json.dumps(tt), json.dumps(bt), json.dumps(meta), now.isoformat()),
        )

    conn.execute(
        """
        INSERT INTO feedback (id, complaint_id, citizen_id, resolved_confirmed, comment, photo_url, latitude, longitude, submitted_at)
        VALUES (?, ?, ?, TRUE, 'DEMO: Road surface repaired cleanly.', ?, 13.0484, 80.2542, ?)
        """,
        (str(uuid.uuid5(uuid.NAMESPACE_DNS, "civiclens-demo-fb-1")), DEMO_COMP_IDS[2], demo_cit_id, img_pothole, (now - timedelta(hours=2)).isoformat()),
    )
    demo_tx = [
        (str(uuid.uuid5(uuid.NAMESPACE_DNS, "civiclens-demo-tx-1")), demo_cit_id, DEMO_COMP_IDS[0], "report_submission", 3, "DEMO: Reported Open Manhole (DEMO-CL-2026-001)"),
        (str(uuid.uuid5(uuid.NAMESPACE_DNS, "civiclens-demo-tx-2")), demo_cit_id, DEMO_COMP_IDS[1], "report_submission", 3, "DEMO: Reported Drainage Overflow (DEMO-CL-2026-002)"),
        (str(uuid.uuid5(uuid.NAMESPACE_DNS, "civiclens-demo-tx-3")), demo_cit_id, DEMO_COMP_IDS[2], "feedback_submission", 2, "DEMO: Submitted resolution feedback (DEMO-CL-2026-003)"),
    ]
    for tid, uid, cid, act, pts, desc in demo_tx:
        conn.execute(
            """
            INSERT INTO civil_score_transactions (id, citizen_id, complaint_id, activity_type, points, description, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT DO NOTHING
            """,
            (tid, uid, cid, act, pts, desc, now.isoformat()),
        )

    conn.commit()
