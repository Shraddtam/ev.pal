"""
Multimodal EV dashboard/charger fault diagnosis service.

Uses Gemini Vision strictly to extract observed warning icons, LED colors,
and error text from an uploaded photo, then maps those observations through
a deterministic fault-code knowledge table + OEM Manuals RAG so safety advice,
severity, and issue pre-fills remain grounded and auditable.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.config import settings
from app.services import policy_rag

_FAULT_RULES: list[dict[str, Any]] = [
    {
        "keywords": ("hv", "high voltage", "isolation", "turtle", "limp"),
        "category": "battery",
        "severity": "critical",
        "safe_to_drive": False,
        "suggested_title": "High-voltage / limp-mode warning alert",
        "guidance": "Pull over safely, switch ignition OFF for 5 minutes, and avoid highway driving if the red HV or turtle icon persists. Arrange authorized EV flatbed assistance.",
    },
    {
        "keywords": ("earthing", "ground", "earth fault", "rccb", "neutral"),
        "category": "charging",
        "severity": "medium",
        "safe_to_drive": True,
        "suggested_title": "Home charger earthing / ground fault",
        "guidance": "Stop using the current socket/extension. Verify home earthing resistance (< 5 ohms) and dedicated 16A/32A MCB + RCCB before retrying.",
    },
    {
        "keywords": ("ccs2", "communication", "handshake", "timeout", "cp/pp", "amber", "blinking", "charger"),
        "category": "charging",
        "severity": "medium",
        "safe_to_drive": True,
        "suggested_title": "Charger handshake / charging session interruption",
        "guidance": "Inspect connector pins for moisture or dust, support the CCS2 gun during lock-in, or allow the pack to cool for 15–20 minutes if ambient temperature exceeds 40°C.",
    },
    {
        "keywords": ("12v", "aux", "auxiliary", "ready mode"),
        "category": "software_infotainment",
        "severity": "medium",
        "safe_to_drive": False,
        "suggested_title": "12V auxiliary battery / READY-mode fault",
        "guidance": "Have the 12V auxiliary battery resting voltage checked (healthy is 12.4–12.7 V); a weak 12V battery often prevents HV contactors from closing.",
    },
    {
        "keywords": ("thermal", "overheat", "coolant", "ac", "hvac", "motor temp"),
        "category": "hvac_thermal",
        "severity": "high",
        "safe_to_drive": False,
        "suggested_title": "Thermal / coolant or motor overheat warning",
        "guidance": "Park in shade and allow powertrain/battery cooling for 20 minutes. If the warning returns on flat roads, schedule a coolant & thermal-valve inspection.",
    },
    {
        "keywords": ("brake", "abs", "regen", "tpms", "tyre"),
        "category": "brakes_suspension",
        "severity": "high",
        "safe_to_drive": False,
        "suggested_title": "Brake / ABS / Regen or Tyre warning alert",
        "guidance": "Check tyre pressures visually and test braking gently at low speed. Avoid steep descents with reduced regen or ABS warnings.",
    },
]


def match_deterministic_fault(observed_text: str) -> dict[str, Any]:
    lower = (observed_text or "").lower()
    for rule in _FAULT_RULES:
        if any(kw in lower for kw in rule["keywords"]):
            return {
                "category": rule["category"],
                "severity": rule["severity"],
                "safe_to_drive": rule["safe_to_drive"],
                "suggested_title": rule["suggested_title"],
                "guidance": rule["guidance"],
            }
    return {
        "category": "other",
        "severity": "medium",
        "safe_to_drive": True,
        "suggested_title": "Unclassified dashboard / EV alert",
        "guidance": "Capture the odometer reading and ambient conditions, then export a PDF report in My Vehicle for your service advisor.",
    }


def diagnose_vehicle_image(
    *,
    image_bytes: bytes | None = None,
    mime_type: str = "image/jpeg",
    user_note: str = "",
) -> dict[str, Any]:
    """Extract visual fault clues (via Gemini Vision if image+key present) and ground via rules + Manuals RAG."""
    observed_summary = user_note.strip()
    extracted_codes: list[str] = []
    vision_used = False

    if image_bytes and settings.gemini_api_key:
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(
                api_key=settings.gemini_api_key,
                http_options=types.HttpOptions(timeout=int(settings.llm_timeout_s * 1000)),
            )
            prompt = (
                "Inspect this EV dashboard or charger photo. Extract ONLY what is visibly shown: "
                "warning icon names, LED colors (e.g., blinking amber, red HV icon), error codes, "
                "and any readable text on screen. Return JSON: "
                '{"observed_summary": "...", "codes": ["..."]}. '
                f"Owner note: {user_note or 'none'}"
            )
            resp = client.models.generate_content(
                model=settings.gemini_model,
                contents=[
                    types.Part.from_bytes(data=image_bytes, mime_type=mime_type or "image/jpeg"),
                    types.Part.from_text(text=prompt),
                ],
            )
            raw_text = (resp.text or "").strip()
            match = re.search(r"\{.*\}", raw_text, re.DOTALL)
            if match:
                parsed = json.loads(match.group(0))
                obs = str(parsed.get("observed_summary") or "").strip()
                if obs:
                    observed_summary = f"{obs} {user_note}".strip()
                codes = parsed.get("codes") or []
                if isinstance(codes, list):
                    extracted_codes = [str(c) for c in codes if str(c).strip()]
                vision_used = True
        except Exception:
            vision_used = False

    combined_query = " ".join([observed_summary, *extracted_codes]).strip() or "dashboard warning fault"
    rule_match = match_deterministic_fault(combined_query)
    manual_hits = policy_rag.retrieve(combined_query, top_k=2, collection="manuals")

    return {
        "vision_used": vision_used,
        "observed_summary": observed_summary or "Uploaded photo analyzed via deterministic fault rules.",
        "extracted_codes": extracted_codes,
        "diagnosis": rule_match,
        "manual_references": manual_hits,
        "suggested_issue": {
            "title": rule_match["suggested_title"],
            "category": rule_match["category"],
            "severity": rule_match["severity"],
            "warning_lights": ", ".join(extracted_codes) if extracted_codes else None,
            "symptoms": observed_summary or rule_match["suggested_title"],
        },
    }
