import json
import re
import anthropic
from app.core.config import settings
from app.services.ai.prompts import SYSTEM_PROMPT, PASS1_PROMPT, pass2_prompt, pass3_prompt

client = anthropic.Anthropic(api_key=settings.anthropic_api_key)


def _parse_json(text: str, fallback: dict | None = None) -> dict:
    cleaned = re.sub(r"```(?:json)?\s*|\s*```", "", text).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        return fallback if fallback is not None else {}


def _make_message(image_b64: str, media_type: str, text_prompt: str) -> list:
    return [{
        "role": "user",
        "content": [
            {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": image_b64}},
            {"type": "text", "text": text_prompt}
        ]
    }]


def _cached_system() -> list:
    return [{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}]


def pass1_identify(image_b64: str, media_type: str = "image/jpeg") -> dict:
    resp = client.messages.create(
        model=settings.claude_model,
        max_tokens=1024,
        system=_cached_system(),
        messages=_make_message(image_b64, media_type, PASS1_PROMPT)
    )
    return _parse_json(resp.content[0].text, fallback={
        "object_type": "unknown",
        "object_details": {},
        "damage_regions": [],
        "image_quality": {"resolution": "low", "lighting": "poor", "angle_coverage": "single", "obstructions": []},
        "scene_context": "",
        "confidence": 0.0,
    })


def pass2_severity(image_b64: str, pass1_result: dict, media_type: str = "image/jpeg") -> dict:
    resp = client.messages.create(
        model=settings.claude_model,
        max_tokens=1024,
        system=_cached_system(),
        messages=_make_message(image_b64, media_type, pass2_prompt(pass1_result))
    )
    return _parse_json(resp.content[0].text, fallback={
        "severity_score": 0,
        "severity_criteria_applied": [],
        "hidden_damage_likely": False,
        "estimated_repair_cost_eur": {"min": 0, "max": 0, "basis": "EU repair market 2026"},
        "total_loss_flag": False,
        "explainability_statement": "Assessment could not be completed.",
        "confidence": 0.0,
        "uncertainty_flags": ["parse_error"],
    })


def pass3_fraud(image_b64: str, weather_context: dict, media_type: str = "image/jpeg") -> dict:
    resp = client.messages.create(
        model=settings.claude_model,
        max_tokens=768,
        system=_cached_system(),
        messages=_make_message(image_b64, media_type, pass3_prompt(weather_context))
    )
    return _parse_json(resp.content[0].text, fallback={
        "stock_photo_indicators": [],
        "staging_indicators": [],
        "ai_generated_indicators": [],
        "weather_damage_mismatch": False,
        "weather_mismatch_explanation": None,
        "ai_generated_probability": 0.0,
        "recommendation": "REVIEW",
        "rejection_reasons": ["parse_error"],
    })
