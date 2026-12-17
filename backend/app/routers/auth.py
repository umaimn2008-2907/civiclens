import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.database import DEMO_CITIZEN_ID, get_conn
from app.security import (
    create_access_token,
    get_current_claims,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class CitizenRegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    mobile_number: str = Field(min_length=7, max_length=20)
    email: Optional[str] = None
    password: str = Field(min_length=6, max_length=128)
    preferred_language: str = Field(default="en", pattern="^(en|ta|hi)$")


class LoginRequest(BaseModel):
    identifier: str = Field(min_length=3, max_length=120)  # mobile, email, or badge_code
    password: str = Field(min_length=1, max_length=128)


class LanguageUpdateRequest(BaseModel):
    preferred_language: str = Field(pattern="^(en|ta|hi)$")


def _serialize_user(row) -> dict:
    return {
        "id": row["id"],
        "full_name": row["full_name"],
        "mobile_number": row["mobile_number"],
        "email": row["email"],
        "role": row["role"],
        "preferred_language": row["preferred_language"],
        "civil_score": row["civil_score"],
        "is_active": bool(row["is_active"]),
        "created_at": row["created_at"],
    }


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register_citizen(payload: CitizenRegisterRequest):
    conn = get_conn()
    try:
        existing = conn.execute(
            "SELECT id FROM users WHERE mobile_number = ?",
            (payload.mobile_number.strip(),),
        ).fetchone()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this mobile number already exists.",
            )
        user_id = str(uuid.uuid4())
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO users (id, full_name, mobile_number, email, password_hash, role, preferred_language, civil_score, is_active, created_at)
            VALUES (?, ?, ?, ?, ?, 'citizen', ?, 0, TRUE, ?)
            """,
            (
                user_id,
                payload.full_name.strip(),
                payload.mobile_number.strip(),
                payload.email.strip() if payload.email else None,
                hash_password(payload.password),
                payload.preferred_language,
                now_iso,
            ),
        )
        conn.commit()
        user_row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        token = create_access_token(user_id, "citizen", is_demo=False)
        return {"access_token": token, "token_type": "bearer", "user": _serialize_user(user_row)}
    finally:
        conn.close()


@router.post("/login")
def login_citizen(payload: LoginRequest):
    conn = get_conn()
    try:
        ident = payload.identifier.strip()
        row = conn.execute(
            "SELECT * FROM users WHERE mobile_number = ? OR lower(email) = lower(?)",
            (ident, ident),
        ).fetchone()
        if not row or not verify_password(payload.password, row["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials.",
            )
        if not row["is_active"]:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is deactivated.")
        if row["role"] != "citizen":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Inspectors and administrators must sign in via the Inspector Portal login.",
            )
        is_demo = row["id"] == DEMO_CITIZEN_ID
        token = create_access_token(row["id"], row["role"], is_demo=is_demo)
        return {"access_token": token, "token_type": "bearer", "user": _serialize_user(row), "is_demo": is_demo}
    finally:
        conn.close()


@router.post("/inspector/login")
def login_staff(payload: LoginRequest):
    conn = get_conn()
    try:
        ident = payload.identifier.strip()
        row = conn.execute(
            """
            SELECT u.*, ip.badge_code, ip.department, ip.assigned_zone, ip.permissions, ip.is_active AS profile_active
            FROM users u
            LEFT JOIN inspector_profiles ip ON ip.user_id = u.id
            WHERE u.mobile_number = ? OR lower(u.email) = lower(?) OR upper(ip.badge_code) = upper(?)
            """,
            (ident, ident, ident),
        ).fetchone()
        if not row or not verify_password(payload.password, row["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid inspector or administrator credentials.",
            )
        if row["role"] not in ("inspector", "admin"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access restricted to authorised municipal inspectors and administrators.",
            )
        if not row["is_active"] or (row["role"] == "inspector" and not row["profile_active"]):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Inspector account is currently deactivated.",
            )
        token = create_access_token(row["id"], row["role"], is_demo=False)
        user_data = _serialize_user(row)
        user_data["badge_code"] = row["badge_code"]
        user_data["department"] = row["department"]
        user_data["assigned_zone"] = row["assigned_zone"]
        return {"access_token": token, "token_type": "bearer", "user": user_data}
    finally:
        conn.close()


@router.post("/demo")
def start_demo_session(preferred_language: str = "en"):
    if preferred_language not in ("en", "ta", "hi"):
        preferred_language = "en"
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (DEMO_CITIZEN_ID,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Demo account unavailable")
        conn.execute(
            "UPDATE users SET preferred_language = ? WHERE id = ?",
            (preferred_language, row["id"]),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
        token = create_access_token(row["id"], "citizen", is_demo=True)
        return {
            "access_token": token,
            "token_type": "bearer",
            "user": _serialize_user(row),
            "is_demo": True,
        }
    finally:
        conn.close()


@router.get("/me")
def get_me(claims: dict = Depends(get_current_claims)):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (claims["sub"],)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found")
        data = _serialize_user(row)
        data["is_demo"] = bool(claims.get("is_demo", False))
        if row["role"] == "inspector":
            prof = conn.execute("SELECT * FROM inspector_profiles WHERE user_id = ?", (row["id"],)).fetchone()
            if prof:
                data["badge_code"] = prof["badge_code"]
                data["department"] = prof["department"]
                data["assigned_zone"] = prof["assigned_zone"]
        return data
    finally:
        conn.close()


@router.patch("/me/language")
def update_language(payload: LanguageUpdateRequest, claims: dict = Depends(get_current_claims)):
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE users SET preferred_language = ? WHERE id = ?",
            (payload.preferred_language, claims["sub"]),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM users WHERE id = ?", (claims["sub"],)).fetchone()
        return _serialize_user(row)
    finally:
        conn.close()
