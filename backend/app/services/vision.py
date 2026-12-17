import hashlib
import io
import math
from datetime import datetime
from typing import Any, Dict, Optional, Tuple

import cv2
import imagehash
import numpy as np
from PIL import ExifTags, Image


def _dms_to_decimal(dms, ref: str) -> Optional[float]:
    try:
        def _val(x):
            return float(x[0]) / float(x[1]) if isinstance(x, tuple) else float(x)

        deg = _val(dms[0])
        minutes = _val(dms[1])
        seconds = _val(dms[2])
        dec = deg + minutes / 60.0 + seconds / 3600.0
        if ref in ("S", "W"):
            dec = -dec
        return round(dec, 7)
    except Exception:
        return None


def haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return round(2.0 * r * math.asin(min(1.0, math.sqrt(a))), 2)


def phash_similarity(hex_a: str, hex_b: str) -> float:
    try:
        ha = imagehash.hex_to_hash(hex_a)
        hb = imagehash.hex_to_hash(hex_b)
        dist = ha - hb
        max_bits = len(ha.hash.flatten())
        return round(max(0.0, 1.0 - (dist / float(max_bits))), 4)
    except Exception:
        return 0.0


def phash_distance(hex_a: str, hex_b: str) -> int:
    try:
        return int(imagehash.hex_to_hash(hex_a) - imagehash.hex_to_hash(hex_b))
    except Exception:
        return 64


def extract_image_evidence(image_bytes: bytes) -> Dict[str, Any]:
    sha256_hex = hashlib.sha256(image_bytes).hexdigest()
    img = Image.open(io.BytesIO(image_bytes))
    rgb_img = img.convert("RGB")
    phash_hex = str(imagehash.phash(rgb_img))

    exif_meta: Dict[str, Any] = {}
    exif_lat: Optional[float] = None
    exif_lng: Optional[float] = None
    capture_ts: Optional[str] = None

    raw_exif = img.getexif()
    if raw_exif:
        for tag_id, val in raw_exif.items():
            tag_name = ExifTags.TAGS.get(tag_id, str(tag_id))
            if tag_name in ("Make", "Model", "Software", "DateTime", "DateTimeOriginal"):
                exif_meta[tag_name] = str(val)
            if tag_name == "DateTimeOriginal":
                try:
                    dt = datetime.strptime(str(val), "%Y:%m:%d %H:%M:%S")
                    capture_ts = dt.isoformat() + "Z"
                except Exception:
                    pass
        try:
            gps_ifd = raw_exif.get_ifd(ExifTags.IFD.GPSInfo)
            if gps_ifd:
                gps_parsed = {ExifTags.GPSTAGS.get(k, str(k)): v for k, v in gps_ifd.items()}
                if "GPSLatitude" in gps_parsed and "GPSLatitudeRef" in gps_parsed:
                    exif_lat = _dms_to_decimal(gps_parsed["GPSLatitude"], str(gps_parsed["GPSLatitudeRef"]))
                if "GPSLongitude" in gps_parsed and "GPSLongitudeRef" in gps_parsed:
                    exif_lng = _dms_to_decimal(gps_parsed["GPSLongitude"], str(gps_parsed["GPSLongitudeRef"]))
                if exif_lat is not None and exif_lng is not None:
                    exif_meta["GPSLatitude"] = exif_lat
                    exif_meta["GPSLongitude"] = exif_lng
        except Exception:
            pass

    # OpenCV texture & hazard visual descriptors
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    cv_metrics: Dict[str, float] = {"edge_density": 0.0, "dark_ratio": 0.0, "hazard_tone_ratio": 0.0}
    if bgr is not None:
        resized = cv2.resize(bgr, (256, 256))
        gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 70, 170)
        hsv = cv2.cvtColor(resized, cv2.COLOR_BGR2HSV)
        dark_mask = gray < 65
        # Red/Amber hazard tones (cones, barricades, live sparks/wires, warning signs)
        amber_mask = (hsv[:, :, 0] <= 28) & (hsv[:, :, 1] >= 110) & (hsv[:, :, 2] >= 90)
        cv_metrics = {
            "edge_density": round(float(np.mean(edges > 0)), 4),
            "dark_ratio": round(float(np.mean(dark_mask)), 4),
            "hazard_tone_ratio": round(float(np.mean(amber_mask)), 4),
        }

    return {
        "sha256_hash": sha256_hex,
        "perceptual_hash": phash_hex,
        "exif_metadata": exif_meta,
        "exif_lat": exif_lat,
        "exif_lng": exif_lng,
        "capture_timestamp": capture_ts,
        "width": rgb_img.width,
        "height": rgb_img.height,
        "cv_metrics": cv_metrics,
    }


def evaluate_verification_status(
    reported_lat: float,
    reported_lng: float,
    exif_lat: Optional[float],
    exif_lng: Optional[float],
    capture_timestamp: Optional[str],
    perceptual_hash: str,
    existing_hashes: list[Tuple[str, str, float, float]],
) -> Tuple[str, str, bool, Optional[float]]:
    """
    existing_hashes: list of (complaint_id, perceptual_hash, lat, lng)
    Returns (verification_status, notes, reused_image_detected, gps_distance_m).
    Missing metadata never automatically implies fraud -> Needs Review.
    """
    notes = []
    reused_detected = False
    gps_dist_m: Optional[float] = None

    for comp_id, existing_phash, ex_lat, ex_lng in existing_hashes:
        dist_bits = phash_distance(perceptual_hash, existing_phash)
        geo_dist = haversine_meters(reported_lat, reported_lng, ex_lat, ex_lng)
        if dist_bits <= 4:
            if geo_dist > 50.0:
                reused_detected = True
                notes.append(
                    f"Near-identical perceptual hash (Δ={dist_bits} bits) reused {geo_dist:.0f}m away from complaint {comp_id}."
                )
                break
            else:
                notes.append(f"Similar photo within 50m cluster (Δ={dist_bits} bits).")

    if exif_lat is not None and exif_lng is not None:
        gps_dist_m = haversine_meters(reported_lat, reported_lng, exif_lat, exif_lng)
        if gps_dist_m > 300.0:
            notes.append(f"EXIF GPS differs from reported GPS by {gps_dist_m:.0f}m.")
            return "Suspicious", " ".join(notes), reused_detected, gps_dist_m
        notes.append(f"EXIF GPS matches reported location ({gps_dist_m:.1f}m delta).")
    else:
        notes.append("EXIF GPS unavailable (common in browser live canvas capture); flagged as indicator only.")

    if reused_detected:
        return "Suspicious", " ".join(notes), True, gps_dist_m

    if exif_lat is not None and exif_lng is not None and capture_timestamp:
        return "Verified", " ".join(notes), False, gps_dist_m

    if capture_timestamp:
        notes.append("Live capture timestamp recorded.")
        return "Verified", " ".join(notes), False, gps_dist_m

    return "Needs Review", " ".join(notes), False, gps_dist_m
