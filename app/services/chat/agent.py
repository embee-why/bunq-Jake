import asyncio
import base64
import json
import re
from pathlib import Path
from typing import Optional

import anthropic

from app.core.config import settings
from app.models.chat import ChatSession
from app.models.eu_accident_report import EUAccidentReport, EUCircumstance
from app.services.chat.field_tracker import (
    SECTIONS,
    Section,
    compute_missing,
    current_section,
    filled_paths,
    is_skip_phrase,
    missing_paths,
    next_question,
    section_filled,
)
from app.services.chat.session_store import save_session
from app.services.ai.vision_pipeline import pass1_identify, pass2_severity
from app.services.forms.eu_form_filler import fill_eu_form, fill_eu_form_from_json

client = anthropic.Anthropic(api_key=settings.anthropic_api_key)

# Where finalized reports live as JSON. Keyed by bunq_user_id so a returning
# user can regenerate their last filed report.
REPORTS_DIR = Path(__file__).resolve().parent.parent.parent.parent / "app" / "forms" / "reports"


_CHAT_SYSTEM = (
    "You are an EU Accident Report assistant. Help the user fill the form, section by section.\n\n"
    "STYLE rules (strict):\n"
    "1. Add 'please' to sentences where you are requesting information or an action from the user. "
    "Example: 'Your date and time please.' Do NOT use 'please' in confirmations, statements, or yes/no questions. "
    "Example: 'Am I correct?' not 'Am I correct please?'.\n"
    "2. Never use long dashes (em-dash '—' or double-hyphen '--'). "
    "Use commas, periods, or colons instead.\n"
    "3. Replies must be SHORT, under 25 words per bubble.\n"
    "4. If you must say two distinct things (e.g. acknowledge plus next ask), separate them with "
    "a blank line (`\\n\\n`). The frontend renders each as its own bubble. Use this freely.\n"
    "5. No filler words like 'great', 'no worries', 'thanks for sharing'. Get to the ask.\n"
    "6. Never list every field name as a giant comma-separated sentence. If the section has many "
    "fields, ask in plain language (e.g. 'your insurer, policy number, and valid dates please').\n\n"
    "BEHAVIOR:\n"
    "- Each turn you receive a STATE BLOCK with the CURRENT SECTION and its intro. Ask that "
    "section's content. You may rephrase but must elicit the listed fields.\n"
    "- Ask the section as ONE prompt covering several related fields. Do not drill one field at a time.\n"
    "- If some fields are already filled, ask only for what's still missing.\n"
    "- If the user says they don't know or skip or no, accept briefly ('ok.') and move on. "
    "The system advances automatically.\n"
    "- Off-topic input: one short redirect sentence.\n"
    "- Never output JSON, code fences, or raw field paths like 'vehicle_a.policy_number'."
)

_EXTRACT_SYSTEM = (
    "You are a data extraction assistant. "
    "Given a conversation about a car accident, extract field values for the EU Accident Statement. "
    "Return ONLY valid JSON — no prose, no markdown fences. Omit fields you cannot extract."
)


def _extract_schema_example() -> str:
    """Schema example shown to the extraction model. Auto-derived from the Pydantic
    model so adding a field anywhere automatically widens what the LLM tries to fill."""
    return EUAccidentReport().model_dump_json(indent=2)


_EXTRACT_SCHEMA = _extract_schema_example()
_CIRCUMSTANCE_VALUES = {c.value for c in EUCircumstance}


# Phrases that should trigger an on-demand PDF regeneration for a returning user.
_REGEN_TRIGGERS = (
    "send me my report",
    "send my report",
    "show me my report",
    "show my report",
    "show my form",
    "give me my report",
    "give me the pdf",
    "download my report",
    "download the constat",
    "download the report",
    "regenerate my report",
    "resend my report",
    "my filled form",
    "my completed form",
)


def _is_regen_request(text: Optional[str]) -> bool:
    if not text:
        return False
    t = text.lower()
    return any(trig in t for trig in _REGEN_TRIGGERS)


# -------------------- JSON helpers / patch application --------------------

def _parse_json_safe(text: str) -> dict:
    cleaned = re.sub(r"```(?:json)?\s*|\s*```", "", text).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        return {}


def _normalise_circumstance(raw: str) -> Optional[str]:
    normalised = raw.strip().lower().replace(" ", "_").replace("-", "_")
    if normalised in _CIRCUMSTANCE_VALUES:
        return normalised
    for val in _CIRCUMSTANCE_VALUES:
        if normalised in val or val in normalised:
            return val
    return None


def apply_patch(report: EUAccidentReport, patch: dict) -> EUAccidentReport:
    data = report.model_dump()

    for key, value in patch.items():
        if value is None:
            continue

        if key in ("vehicle_a", "vehicle_b") and isinstance(value, dict):
            for sub_key, sub_val in value.items():
                if sub_val is not None and sub_val != "":
                    data[key][sub_key] = sub_val

        elif key in ("circumstances", "circumstances_b") and isinstance(value, list):
            existing = set(data.get(key, []))
            for raw in value:
                matched = _normalise_circumstance(str(raw))
                if matched:
                    existing.add(matched)
            data[key] = list(existing)

        elif key == "witnesses" and isinstance(value, list):
            for w in value:
                if isinstance(w, dict) and w.get("name"):
                    data["witnesses"].append(w)

        elif key in ("injured_persons", "material_damage_other_objects"):
            if isinstance(value, bool):
                data[key] = value
            elif isinstance(value, str):
                lower = value.lower()
                if lower in ("yes", "true", "1"):
                    data[key] = True
                elif lower in ("no", "false", "0"):
                    data[key] = False

        else:
            if value not in (None, "", [], {}):
                data[key] = value

    return EUAccidentReport(**data)


def _sanitize_history_for_send(messages: list[dict]) -> list[dict]:
    """Replace image blocks in all but the LAST user message with a text breadcrumb,
    so we don't re-pay input tokens for prior-turn images."""
    last_user_idx = max(
        (i for i, m in enumerate(messages) if m.get("role") == "user"),
        default=-1,
    )
    out: list[dict] = []
    for i, m in enumerate(messages):
        if i == last_user_idx or not isinstance(m.get("content"), list):
            out.append(m)
            continue
        new_content = []
        for block in m["content"]:
            if isinstance(block, dict) and block.get("type") == "image":
                new_content.append({"type": "text", "text": "[user previously shared a photo]"})
            else:
                new_content.append(block)
        out.append({"role": m["role"], "content": new_content})
    return out


# -------------------- State block & humanization --------------------

_PATH_LABELS: dict[str, str] = {
    "accident_date": "accident date",
    "accident_time": "accident time",
    "accident_country": "accident country",
    "accident_location": "accident location",
    "injured_persons": "injured persons (yes/no)",
    "injured_description": "injury description",
    "material_damage_other_objects": "material damage to other objects (yes/no)",
    "circumstances": "circumstances (your driver)",
    "circumstances_b": "circumstances (other driver)",
    "witnesses": "witnesses",
    "remarks": "remarks",
    "damage_vehicle_a": "your vehicle damage",
    "damage_vehicle_b": "other vehicle damage",
}

_VEHICLE_SUBLABELS = {
    "registration": "registration plate",
    "country": "country of registration",
    "motor_make_type": "make/type",
    "trailer_registration": "trailer registration",
    "trailer_country": "trailer country",
    "insurer_name": "insurer name",
    "policy_number": "policy number",
    "green_card_number": "green card number",
    "insurance_valid_from": "insurance valid from",
    "insurance_valid_to": "insurance valid to",
    "agency_name": "agency name",
    "agency_address": "agency address",
    "agency_country": "agency country",
    "agency_phone": "agency phone",
    "insured_name": "insured (policyholder) name",
    "insured_firstname": "insured first name",
    "insured_address": "insured address",
    "insured_postal_code": "insured postal code",
    "insured_country": "insured country",
    "insured_phone": "insured phone",
    "driver_name": "driver name",
    "driver_firstname": "driver first name",
    "driver_dob": "driver date of birth",
    "driver_address": "driver address",
    "driver_country": "driver country",
    "driver_phone": "driver phone",
    "driver_license_number": "driver licence number",
    "driver_license_category": "driver licence category",
    "driver_license_valid_until": "driver licence valid until",
}


def _humanize_path(path: str) -> str:
    if path in _PATH_LABELS:
        return _PATH_LABELS[path]
    if "." in path:
        head, tail = path.split(".", 1)
        veh = "your vehicle" if head == "vehicle_a" else "other vehicle" if head == "vehicle_b" else head
        return f"{veh} — {_VEHICLE_SUBLABELS.get(tail, tail)}"
    return path


def _build_state_block(
    report: EUAccidentReport,
    section: Optional[Section],
    overall_missing: list[str],
) -> str:
    if section is None:
        return (
            "[STATE]\n"
            "All required fields are now complete.\n"
            "Briefly thank the user. Do not ask any further questions."
        )

    filled_here = filled_paths(report, section)
    missing_here = missing_paths(report, section)
    filled_lines = (
        "\n".join(f"  - {_humanize_path(p)}: {_get_nested_str(report, p)}"
                  for p in filled_here)
        or "  (none yet)"
    )
    missing_lines = (
        "\n".join(f"  - {_humanize_path(p)}" for p in missing_here)
        or "  (none — section is complete)"
    )

    return (
        "[STATE]\n"
        f"Current section: {section.key}\n"
        f"Section intro to ask: \"{section.intro}\"\n\n"
        f"Already filled in this section:\n{filled_lines}\n\n"
        f"Still missing in this section:\n{missing_lines}\n\n"
        "[NEXT TO ASK]\n"
        "Ask the section intro above warmly, in one or two short sentences. "
        "If most of the section is already filled, only request the still-missing items. "
        "If the user can't or won't provide them, accept and the system will skip."
    )


def _get_nested_str(obj: object, path: str) -> str:
    cur: object = obj
    for part in path.split("."):
        if not hasattr(cur, part):
            return ""
        cur = getattr(cur, part)
    if cur is None:
        return ""
    if isinstance(cur, list):
        return ", ".join(str(x.value if hasattr(x, "value") else x) for x in cur)
    return str(cur)


# -------------------- Vision pipeline --------------------

def _vision_summary(p1: dict, p2: dict) -> str:
    obj = p1.get("object_details", {})
    regions = p1.get("damage_regions", [])
    damage_str = "; ".join(
        f"{r.get('location', '?')} ({r.get('damage_type', '?')})"
        for r in regions
    ) or "unspecified damage"
    return (
        f"AI vision detected: {obj.get('make', '')} {obj.get('model', '')} "
        f"with {damage_str}. Severity {p2.get('severity_score', '?')}/10."
    )


# -------------------- Process turn --------------------

async def process_turn(
    session: ChatSession,
    text: Optional[str],
    image_bytes: Optional[bytes],
    image_media_type: str = "image/jpeg",
) -> tuple[str, list[str], list[str]]:
    """Run one conversation turn. Returns (assistant_reply, fields_filled, fields_remaining)."""

    # --- Regeneration intent: returning user asks for their report. ---
    if text and _is_regen_request(text) and not image_bytes:
        pdf_b64 = await _try_regenerate_report(session)
        if pdf_b64:
            session.pending_pdf_b64 = pdf_b64
            reply = (
                "Here's your filled report — it'll download now. "
                "Let me know if you'd like to change anything."
            )
            session.messages.append({"role": "user", "content": text})
            session.messages.append({"role": "assistant", "content": reply})
            save_session(session)
            return reply, [], compute_missing(session.report)
        # No JSON on file → fall through, but flag it so the chat doesn't lie:
        text = text + "\n[no finalized report on file yet — start a fresh session to fill one in]"

    # --- Skip-phrase handling: advance the current section if user opts out. ---
    if text and is_skip_phrase(text):
        skipped = set(session.skipped_sections)
        cur = current_section(session.report, skipped=frozenset(skipped))
        if cur is not None:
            session.skipped_sections = list(skipped | {cur.key})
            save_session(session)

    # --- Vision pipeline when an image is present ---
    vision_context = ""
    vision_patch: dict = {}
    image_b64: Optional[str] = None

    if image_bytes:
        image_b64 = base64.b64encode(image_bytes).decode()
        p1 = await asyncio.to_thread(pass1_identify, image_b64, image_media_type)
        p2 = await asyncio.to_thread(pass2_severity, image_b64, p1, image_media_type)
        vision_context = _vision_summary(p1, p2)

        obj = p1.get("object_details", {})
        regions = p1.get("damage_regions", [])
        damage_str = "; ".join(
            f"{r.get('location', '?')}: {r.get('damage_type', '?')}"
            for r in regions
        )
        vision_patch = {
            "damage_vehicle_a": damage_str or None,
            "vehicle_a": {
                "make": obj.get("make") or None,
                "model": obj.get("model") or None,
            },
        }

    # --- Build user message ---
    user_content: list[dict] = []
    if image_b64:
        user_content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": image_media_type,
                "data": image_b64,
            },
        })
    combined_text = "\n".join(filter(None, [vision_context, text or ""]))
    if combined_text:
        user_content.append({"type": "text", "text": combined_text})

    session.messages.append({"role": "user", "content": user_content})

    # --- Compute state block based on current section ---
    skipped = frozenset(session.skipped_sections)
    section = current_section(session.report, skipped=skipped)
    overall_missing = compute_missing(session.report)
    state_block = _build_state_block(session.report, section, overall_missing)

    # --- Extraction prompt (sent in parallel with the chat reply) ---
    text_only_messages = [
        {
            "role": m["role"],
            "content": (
                m["content"]
                if isinstance(m["content"], str)
                else " ".join(
                    b["text"] for b in m["content"]
                    if isinstance(b, dict) and b.get("type") == "text"
                )
            ),
        }
        for m in session.messages
    ]
    extract_prompt = (
        f"Current report state:\n{session.report.model_dump_json(indent=2)}\n\n"
        f"Conversation:\n{json.dumps(text_only_messages, indent=2)}\n\n"
        f"Extract any NEW field values and return this JSON schema (omit unchanged fields):\n"
        f"{_EXTRACT_SCHEMA}"
    )

    # --- Two parallel Claude calls ---
    missing_before = compute_missing(session.report)
    reply_resp, extract_resp = await asyncio.gather(
        asyncio.to_thread(
            client.messages.create,
            model=settings.chat_model,
            max_tokens=1024,
            system=[
                {"type": "text", "text": _CHAT_SYSTEM, "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": state_block},
            ],
            messages=_sanitize_history_for_send(session.messages),
        ),
        asyncio.to_thread(
            client.messages.create,
            model=settings.chat_model,
            max_tokens=2048,
            system=[{"type": "text", "text": _EXTRACT_SYSTEM, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": extract_prompt}],
        ),
    )

    assistant_reply = reply_resp.content[0].text
    session.messages.append({"role": "assistant", "content": assistant_reply})

    patch = _parse_json_safe(extract_resp.content[0].text)

    if vision_patch:
        session.report = apply_patch(session.report, vision_patch)
    if patch:
        session.report = apply_patch(session.report, patch)

    missing_after = compute_missing(session.report)
    fields_filled = [f for f in missing_before if f not in missing_after]

    save_session(session)
    return assistant_reply, fields_filled, missing_after


# -------------------- Finalize --------------------

async def _try_regenerate_report(session: ChatSession) -> Optional[str]:
    """If a JSON exists for this session, regenerate the PDF and return base64."""
    json_path = REPORTS_DIR / f"{session.session_id}.json"
    if not json_path.exists():
        return None
    pdf_bytes = await asyncio.to_thread(fill_eu_form_from_json, json_path)
    return base64.b64encode(pdf_bytes).decode()


async def finalize_session(session: ChatSession) -> ChatSession:
    """Mark the session complete, persist JSON to disk + S3, generate the PDF transiently."""
    from app.services.aws.client import AWSClient

    # 1. Persist JSON to disk (survives restarts).
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    json_path = REPORTS_DIR / f"{session.session_id}.json"
    json_path.write_text(
        session.report.model_dump_json(indent=2),
        encoding="utf-8",
    )

    # 2. Upload report JSON to S3 for Athena (non-fatal).
    try:
        aws = AWSClient()
        record = {
            "session_id": session.session_id,
            "created_at_utc": session.created_at_utc,
            "linked_claim_id": session.linked_claim_id,
            **session.report.model_dump(),
        }
        s3_key = f"reports/{session.session_id}.json"
        await asyncio.to_thread(aws.save_json, s3_key, record)
        session.report.s3_attachment_key = s3_key
    except Exception as exc:
        print(f"[finalize_session] S3 upload failed for {session.session_id}: {exc!r}")

    # 3. Generate the PDF once. Transient — never written to disk.
    report_bytes = await asyncio.to_thread(fill_eu_form, session.report)
    session.report_pdf_bytes = report_bytes

    session.completed = True
    save_session(session)
    return session
