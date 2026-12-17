import base64
import json
import re
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field

from app.config import GEMINI_API_KEY

CATEGORIES = ["Road Blockage", "Drainage", "Pothole", "Others"]
SEVERITIES = ["Critical", "High", "Medium", "Normal"]


class CivicAIAnalysis(BaseModel):
    suggested_category: str = Field(description="One of: Road Blockage, Drainage, Pothole, Others")
    category_confidence: float = Field(description="Confidence 0.0 to 1.0")
    severity: str = Field(description="One of: Critical, High, Medium, Normal")
    severity_score: int = Field(description="0 to 100")
    danger_score: int = Field(description="0 to 100")
    emergency_override: bool = Field(description="True only for life-safety hazards like open manhole or live electrical wire")
    hazard_summary: str = Field(description="Concise safety risk reasoning")
    translated_en: str = Field(description="English translation of citizen description")
    translated_ta: str = Field(description="Tamil translation of citizen description")
    translated_hi: str = Field(description="Hindi translation of citizen description")


# Deterministic multilingual lexicons for offline/no-API-key fallback
TAMIL_HINTS = {
    "pothole": ["குழி", "பள்ளம்", "சாலை சேதம்", "kuzhi"],
    "drainage": ["சாக்கடை", "வடிகால்", "நீர் தேக்கம்", "கழிவுநீர்", "sakadai"],
    "blockage": ["தடை", "மரம் விழுந்தது", "போக்குவரத்து தடை", "சாலை அடைப்பு"],
    "critical": ["திறந்த ஆள்நுழைவு", "மின்கம்பி", "open manhole", "live wire", "மின்சார"],
}
HINDI_HINTS = {
    "pothole": ["गड्ढा", "गड्ढे", "सड़क टूटी", "gaddha"],
    "drainage": ["नाली", "जलभराव", "सीवर", "गंदा पानी", "naali"],
    "blockage": ["जाम", "अवरोध", "रास्ता बंद", "पेड़ गिरा", "block"],
    "critical": ["खुला मैनहोल", "बिजली का तार", "करंट", "open manhole", "live wire"],
}

CATEGORY_UI_TRANSLATIONS = {
    "Road Blockage": {
        "en": "Road Blockage",
        "ta": "சாலை அடைப்பு",
        "hi": "सड़क अवरोध",
    },
    "Drainage": {
        "en": "Drainage",
        "ta": "வடிகால் / கழிவுநீர்",
        "hi": "जल निकासी / नाली",
    },
    "Pothole": {
        "en": "Pothole",
        "ta": "சாலைப் பள்ளம்",
        "hi": "सड़क का गड्ढा",
    },
    "Others": {
        "en": "Others",
        "ta": "மற்றவை",
        "hi": "अन्य",
    },
}


def _heuristic_analysis(
    image_bytes: bytes,
    selected_category: str,
    description: str,
    source_lang: str,
    cv_metrics: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    text_lower = (description or "").lower()
    cv_metrics = cv_metrics or {}

    emergency = False
    severity = "Normal"
    severity_score = 35
    danger_score = 30
    suggested = selected_category
    conf = 0.72
    reason = "Standard civic infrastructure report."

    critical_terms = [
        "manhole", "open manhole", "live wire", "electric wire", "electrocution",
        "exposed cable", "sinkhole", "collapsed bridge",
        *TAMIL_HINTS["critical"], *HINDI_HINTS["critical"],
    ]
    high_terms = [
        "major blockage", "severe", "flood", "overflow", "fallen tree",
        "accident", "highway", "deep pit", "sewage",
    ]
    medium_terms = ["large pothole", "waterlogging", "broken", "cracked", "damaged"]

    if any(t in text_lower for t in critical_terms):
        emergency = True
        severity = "Critical"
        severity_score = 96
        danger_score = 95
        reason = "Critical public-safety hazard detected (open manhole / exposed live electrical wire / collapse)."
    elif any(t in text_lower for t in high_terms):
        severity = "High"
        severity_score = 80
        danger_score = 74
        reason = "High-impact infrastructure disruption affecting traffic or public sanitation."
    elif any(t in text_lower for t in medium_terms):
        severity = "Medium"
        severity_score = 58
        danger_score = 52
        reason = "Moderate surface or drainage defect requiring scheduled repair."
    elif selected_category == "Road Blockage":
        severity = "High"
        severity_score = 72
        danger_score = 68
        reason = "Road blockage disrupts emergency and commuter movement."
    elif selected_category == "Drainage":
        severity = "Medium"
        severity_score = 60
        danger_score = 55
        reason = "Drainage issue risks waterlogging and hygiene hazards."
    elif selected_category == "Pothole":
        if cv_metrics.get("dark_ratio", 0.0) > 0.35 and cv_metrics.get("edge_density", 0.0) > 0.14:
            severity = "Medium"
            severity_score = 62
            danger_score = 58
            reason = "Deep surface cavity pattern observed in asphalt texture."
        else:
            severity = "Normal"
            severity_score = 40
            danger_score = 35
            reason = "Surface pothole flagged for routine road maintenance."

    # Keyword-based category suggestion to detect mismatches without overwriting citizen selection
    if any(k in text_lower for k in ["pothole", "crater", "asphalt hole", *TAMIL_HINTS["pothole"], *HINDI_HINTS["pothole"]]):
        suggested, conf = "Pothole", 0.86
    elif any(k in text_lower for k in ["drain", "sewage", "manhole", "gutter", "overflow", *TAMIL_HINTS["drainage"], *HINDI_HINTS["drainage"]]):
        suggested, conf = "Drainage", 0.85
    elif any(k in text_lower for k in ["blockage", "blocked", "tree fell", "barricade", "debris", *TAMIL_HINTS["blockage"], *HINDI_HINTS["blockage"]]):
        suggested, conf = "Road Blockage", 0.84

    base_desc = description.strip() or f"{selected_category} reported by citizen."
    cat_tr = CATEGORY_UI_TRANSLATIONS.get(selected_category, CATEGORY_UI_TRANSLATIONS["Others"])
    translations = {
        "en": base_desc if source_lang == "en" else f"[{cat_tr['en']}] {base_desc}",
        "ta": base_desc if source_lang == "ta" else f"[{cat_tr['ta']}] {base_desc}",
        "hi": base_desc if source_lang == "hi" else f"[{cat_tr['hi']}] {base_desc}",
    }

    return {
        "suggested_category": suggested,
        "category_confidence": conf,
        "category_mismatch_flagged": suggested != selected_category and conf >= 0.78,
        "severity": severity,
        "severity_score": severity_score,
        "danger_score": danger_score,
        "emergency_override": emergency,
        "hazard_summary": reason,
        "translations": translations,
        "ai_provider": "local-cv-nlp-fallback",
    }


def analyze_complaint_ai(
    image_bytes: bytes,
    mime_type: str,
    selected_category: str,
    description: str,
    source_lang: str,
    cv_metrics: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    fallback = _heuristic_analysis(image_bytes, selected_category, description, source_lang, cv_metrics)
    if not GEMINI_API_KEY:
        return fallback

    try:
        from google import genai

        client = genai.Client(api_key=GEMINI_API_KEY)
        b64_img = base64.b64encode(image_bytes).decode("utf-8")
        prompt = (
            "You are CIVICLENS Municipal Infrastructure Triage AI. Analyze the attached live civic street photo "
            "and citizen report.\n"
            f"Citizen selected category: {selected_category}\n"
            f"Original language code: {source_lang}\n"
            f"Citizen description: {description or '(none provided)'}\n\n"
            "Rules:\n"
            "1. Suggest the most accurate category from: Road Blockage, Drainage, Pothole, Others.\n"
            "2. Assess true physical safety severity (Critical, High, Medium, Normal), severity_score (0-100), "
            "and danger_score (0-100).\n"
            "3. Set emergency_override=true ONLY for immediate life-safety risks (open manhole, live electrical wire, "
            "collapsed road/bridge).\n"
            "4. Translate the citizen description accurately into English (translated_en), Tamil (translated_ta), "
            "and Hindi (translated_hi) while keeping the meaning faithful."
        )
        interaction = client.interactions.create(
            model="gemini-4-hydrogen",
            input=[
                {"type": "image", "mime_type": mime_type or "image/jpeg", "data": b64_img},
                {"type": "text", "text": prompt},
            ],
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": CivicAIAnalysis.model_json_schema(),
            },
        )
        parsed = CivicAIAnalysis.model_validate_json(interaction.output_text)
        suggested = parsed.suggested_category if parsed.suggested_category in CATEGORIES else selected_category
        sev = parsed.severity if parsed.severity in SEVERITIES else fallback["severity"]
        return {
            "suggested_category": suggested,
            "category_confidence": round(max(0.0, min(1.0, parsed.category_confidence)), 3),
            "category_mismatch_flagged": suggested != selected_category and parsed.category_confidence >= 0.7,
            "severity": sev,
            "severity_score": max(0, min(100, int(parsed.severity_score))),
            "danger_score": max(0, min(100, int(parsed.danger_score))),
            "emergency_override": bool(parsed.emergency_override),
            "hazard_summary": parsed.hazard_summary,
            "translations": {
                "en": parsed.translated_en,
                "ta": parsed.translated_ta,
                "hi": parsed.translated_hi,
            },
            "ai_provider": "gemini-4-hydrogen",
        }
    except Exception as exc:
        fallback["ai_fallback_reason"] = str(exc)[:180]
        return fallback


def translate_multilingual(text: str, source_lang: str = "en") -> Dict[str, str]:
    clean = (text or "").strip()
    if not clean:
        return {"en": "", "ta": "", "hi": ""}
    if not GEMINI_API_KEY:
        return {
            "en": clean if source_lang == "en" else f"[Translated from {source_lang.upper()}] {clean}",
            "ta": clean if source_lang == "ta" else f"[{source_lang.upper()}→TA] {clean}",
            "hi": clean if source_lang == "hi" else f"[{source_lang.upper()}→HI] {clean}",
        }
    try:
        from google import genai

        class _Tr(BaseModel):
            en: str
            ta: str
            hi: str

        client = genai.Client(api_key=GEMINI_API_KEY)
        interaction = client.interactions.create(
            model="gemini-4-hydrogen",
            input=f"Translate this civic notice into English (en), Tamil (ta), and Hindi (hi): {clean}",
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": _Tr.model_json_schema(),
            },
        )
        res = _Tr.model_validate_json(interaction.output_text)
        return {"en": res.en, "ta": res.ta, "hi": res.hi}
    except Exception:
        return {"en": clean, "ta": clean, "hi": clean}


def compute_text_similarity(text_a: str, text_b: str) -> float:
    tokens_a = set(re.findall(r"\w+", (text_a or "").lower()))
    tokens_b = set(re.findall(r"\w+", (text_b or "").lower()))
    if not tokens_a or not tokens_b:
        return 0.5  # Neutral when descriptions are brief/empty
    inter = len(tokens_a & tokens_b)
    union = len(tokens_a | tokens_b)
    return round(inter / float(union), 4)
