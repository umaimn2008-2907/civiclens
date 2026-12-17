import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.services.ai_engine import compute_text_similarity
from app.services.vision import haversine_meters, phash_similarity

ROAD_CLASS_DEFAULTS = {
    "Main Road / Highway Connector": 95,
    "Major Arterial Road": 85,
    "Collector Road": 68,
    "Residential Street": 45,
    "Internal / Local Street": 30,
}


def classify_road_region(conn: sqlite3.Connection, lat: float, lng: float) -> Dict[str, Any]:
    rows = conn.execute("SELECT * FROM road_regions").fetchall()
    best_match = None
    best_dist = float("inf")
    for row in rows:
        dist = haversine_meters(lat, lng, row["center_lat"], row["center_lng"])
        if dist <= row["radius_m"] and dist < best_dist:
            best_dist = dist
            best_match = row

    if best_match is None and rows:
        # Pick nearest road region if outside explicit polygon radii, or infer Residential Street
        nearest = min(rows, key=lambda r: haversine_meters(lat, lng, r["center_lat"], r["center_lng"]))
        nearest_dist = haversine_meters(lat, lng, nearest["center_lat"], nearest["center_lng"])
        if nearest_dist <= 3500:
            best_match = nearest
        else:
            return {
                "road_region_id": None,
                "road_region_name": "Municipal Local Network",
                "road_class": "Residential Street",
                "regional_score": 45,
                "sla_review_hours": 24,
                "sla_resolution_hours": 72,
            }

    if best_match:
        return {
            "road_region_id": best_match["id"],
            "road_region_name": best_match["name"],
            "road_class": best_match["road_class"],
            "regional_score": int(best_match["importance_score"]),
            "sla_review_hours": int(best_match["sla_review_hours"]),
            "sla_resolution_hours": int(best_match["sla_resolution_hours"]),
        }

    return {
        "road_region_id": None,
        "road_region_name": "Municipal Local Network",
        "road_class": "Residential Street",
        "regional_score": 45,
        "sla_review_hours": 24,
        "sla_resolution_hours": 72,
    }


def calculate_priority(
    severity: str,
    severity_score: int,
    regional_score: int,
    danger_score: int,
    emergency_override: bool,
    road_class: str,
    hazard_summary: str,
) -> Dict[str, Any]:
    s = max(0, min(100, int(severity_score)))
    r = max(0, min(100, int(regional_score)))
    d = max(0, min(100, int(danger_score)))
    weighted = round((0.40 * s) + (0.35 * r) + (0.25 * d), 2)

    if emergency_override or severity == "Critical":
        priority_category = "Immediate Emergency"
    elif weighted >= 75:
        priority_category = "High Priority"
    elif weighted >= 50:
        priority_category = "Medium Priority"
    else:
        priority_category = "Standard Priority"

    reasoning = {
        "formula": "P = (0.40 * S) + (0.35 * R) + (0.25 * D)",
        "severity_score_S": s,
        "regional_score_R": r,
        "danger_score_D": d,
        "weighted_score_P": weighted,
        "emergency_override": bool(emergency_override),
        "priority_category": priority_category,
        "road_class": road_class,
        "safety_risk": hazard_summary,
    }
    return {
        "priority_score": weighted,
        "priority_category": priority_category,
        "reasoning": reasoning,
    }


def compute_sla_deadlines(
    conn: sqlite3.Connection,
    severity: str,
    regional_review_hours: int,
    regional_resolution_hours: int,
    created_at: Optional[datetime] = None,
) -> Tuple[str, str]:
    now = created_at or datetime.now(timezone.utc)
    cfg = conn.execute(
        "SELECT review_hours, resolution_hours FROM sla_configs WHERE severity = ?",
        (severity,),
    ).fetchone()
    if cfg:
        rev_h = min(int(cfg["review_hours"]), regional_review_hours)
        res_h = min(int(cfg["resolution_hours"]), regional_resolution_hours)
    else:
        rev_h = regional_review_hours
        res_h = regional_resolution_hours

    return (
        (now + timedelta(hours=max(1, rev_h))).isoformat(),
        (now + timedelta(hours=max(2, res_h))).isoformat(),
    )


def find_duplicate_complaint(
    conn: sqlite3.Connection,
    category: str,
    lat: float,
    lng: float,
    phash_hex: str,
    description: str,
    is_demo: bool,
) -> Optional[Dict[str, Any]]:
    """
    Location-based duplicate detection:
    - 50-metre geographical radius
    - Active complaints (status != 'Finished')
    - Same problem category ONLY
    - Perceptual hash image similarity + description similarity
    - Strictly isolated between demo (is_demo=1) and genuine (is_demo=0)
    """
    candidates = conn.execute(
        """
        SELECT c.*, (
            SELECT e.perceptual_hash FROM evidence e
            WHERE e.complaint_id = c.id
            ORDER BY e.created_at ASC LIMIT 1
        ) AS primary_phash
        FROM complaints c
        WHERE c.status != 'Finished'
          AND c.category = ?
          AND c.is_demo = ?
        """,
        (category, bool(is_demo)),
    ).fetchall()

    best_match = None
    best_combined = 0.0

    for row in candidates:
        dist_m = haversine_meters(lat, lng, row["latitude"], row["longitude"])
        if dist_m > 50.0:
            continue

        img_sim = phash_similarity(phash_hex, row["primary_phash"] or "")
        desc_sim = compute_text_similarity(description, row["description_original"])
        geo_score = max(0.0, 1.0 - (dist_m / 50.0))

        # Combined multi-signal duplicate confidence
        combined = round((0.45 * geo_score) + (0.35 * img_sim) + (0.20 * desc_sim), 4)
        # Same category within 50m with either visual similarity >= 0.45 or text/close geo match >= 0.50
        if (img_sim >= 0.45 or desc_sim >= 0.35 or dist_m <= 25.0) and combined >= 0.42:
            if combined > best_combined:
                best_combined = combined
                best_match = {
                    "complaint": dict(row),
                    "distance_m": dist_m,
                    "image_similarity": img_sim,
                    "description_similarity": desc_sim,
                    "combined_score": combined,
                }

    return best_match
