import base64
import asyncio
from app.models.claim import Claim, AiAssessment, StorageRefs, GdprBlock, FraudSignals, DamageRegion, CostEstimate, TruthMetadata
from app.services.exif_extractor import extract_truth_metadata
from app.services.ai.vision_pipeline import pass1_identify, pass2_severity, pass3_fraud
from app.services.fraud.weather_validator import get_weather_at_incident, check_weather_damage_mismatch
from app.services.fraud.image_integrity import compute_hashes, stock_photo_risk, ai_generated_risk, register_hash
from app.services.aws.client import AWSClient
from app.core.config import settings

def _hitl_check(claim: Claim) -> tuple[bool, str | None]:
    ai = claim.ai_assessment
    triggers = [
        (ai.estimated_repair_cost_eur.max > settings.hitl_cost_threshold_eur, "cost_exceeds_threshold"),
        (ai.severity_score >= 7,                                               "severity_high_risk"),
        (ai.total_loss_flag,                                                   "total_loss_declared"),
        (ai.confidence < 0.75,                                                 "low_ai_confidence"),
        (ai.fraud_signals.recommendation != "PASS",                           "fraud_signal_detected"),
        ("single_angle_photo" in ai.uncertainty_flags,                        "insufficient_evidence"),
        (ai.fraud_signals.ai_generated_probability > 0.15,                    "possible_ai_generated"),
    ]
    fired = [(r, msg) for r, msg in triggers if r]
    return (True, fired[0][1]) if fired else (False, None)

def _build_explainability(claim: Claim) -> dict:
    ai = claim.ai_assessment
    obj = ai.object_details
    dmg = ai.damage_regions[0] if ai.damage_regions else None
    return {
        "l1_user_facing": (
            f"Your {obj.get('make', '')} {obj.get('model', '')} shows "
            f"{dmg.damage_type if dmg else 'unknown'} damage rated {ai.severity_score}/10. "
            f"Estimated repair: €{ai.estimated_repair_cost_eur.min}–€{ai.estimated_repair_cost_eur.max}. "
            f"{ai.explainability_statement}"
        ),
        "l2_adjuster": {
            "severity_score": ai.severity_score,
            "criteria": ai.severity_criteria_applied,
            "confidence": ai.confidence,
            "uncertainty_flags": ai.uncertainty_flags,
            "cost_basis": ai.estimated_repair_cost_eur.basis,
        },
        "l3_audit": {
            "model_id": ai.model_used,
            "system_prompt_version": "v1.0.0",
            "gdpr_ref": claim.gdpr.data_subject_consent_ref,
        }
    }

async def process_claim(
    image_bytes: bytes,
    media_type: str,
    consent_ref: str,
    repair_shop_iban: str = "NL91ABNA0417164300",
    repair_shop_name: str = "Demo Repair BV",
) -> Claim:

    image_b64 = base64.b64encode(image_bytes).decode()

    # --- Step 1: EXIF + hashes in parallel (both read image_bytes independently) ---
    exif, hashes = await asyncio.gather(
        asyncio.to_thread(extract_truth_metadata, image_bytes),
        asyncio.to_thread(compute_hashes, image_bytes),
    )

    # --- Step 2: Weather + pass1 in parallel (weather needs exif; pass1 only needs image) ---
    weather, p1 = await asyncio.gather(
        get_weather_at_incident(exif),
        asyncio.to_thread(pass1_identify, image_b64, media_type),
    )

    # --- Step 3: pass2 + pass3 in parallel (pass2 needs p1; pass3 needs weather) ---
    p2, p3 = await asyncio.gather(
        asyncio.to_thread(pass2_severity, image_b64, p1, media_type),
        asyncio.to_thread(pass3_fraud, image_b64, weather, media_type),
    )

    # --- Step 4: Fraud scoring ---
    exif_flags = exif.flags.model_dump()   # compute once, reuse below
    stock = stock_photo_risk(exif_flags, p3, hashes)
    ai_gen = ai_generated_risk(p3, exif_flags)
    damage_type = p1.get("damage_regions", [{}])[0].get("damage_type", "")
    weather_mismatch = check_weather_damage_mismatch(weather, damage_type)

    fraud_rec = p3.get("recommendation", "PASS")
    if stock["flag"] or ai_gen["action"] == "REJECT":
        fraud_rec = "REJECT"
    elif weather_mismatch or ai_gen["action"] == "HITL":
        fraud_rec = "REVIEW"

    # --- Step 5: Build claim ---
    cost_raw = p2.get("estimated_repair_cost_eur", {})
    regions = [
        DamageRegion(**r) for r in p1.get("damage_regions", [])
        if all(k in r for k in ("location", "damage_type", "area_percentage"))
    ]

    claim = Claim(
        gdpr=GdprBlock(data_subject_consent_ref=consent_ref),
        truth_metadata=exif,
        ai_assessment=AiAssessment(
            model_used=settings.claude_model,
            object_type=p1.get("object_type", ""),
            object_details=p1.get("object_details", {}),
            damage_regions=regions,
            severity_score=p2.get("severity_score", 0),
            severity_criteria_applied=p2.get("severity_criteria_applied", []),
            estimated_repair_cost_eur=CostEstimate(
                min=cost_raw.get("min", 0),
                max=cost_raw.get("max", 0),
                basis=cost_raw.get("basis", "EU repair market Q1-2026")
            ),
            explainability_statement=p2.get("explainability_statement", ""),
            total_loss_flag=p2.get("total_loss_flag", False),
            confidence=p2.get("confidence", 0.0),
            uncertainty_flags=p2.get("uncertainty_flags", []),
            fraud_signals=FraudSignals(
                recommendation=fraud_rec,
                ai_generated_probability=p3.get("ai_generated_probability", 0.0),
                weather_damage_mismatch=weather_mismatch,
                stock_photo_indicators=stock["signals"],
                stock_photo_risk_score=stock["stock_photo_risk_score"],
                ai_generated_risk=ai_gen["ai_generated_risk"],
            )
        ),
        weather_context=weather,
        fraud_detail={"stock": stock, "ai_gen": ai_gen},
    )

    # --- Step 6: Hard reject ---
    if fraud_rec == "REJECT":
        claim.workflow_state = "rejected_fraud"
        return claim

    # --- Step 7: HITL check ---
    claim.hitl_required, claim.hitl_trigger_reason = _hitl_check(claim)
    claim.explainability = _build_explainability(claim)

    # --- Step 8: HITL check ---
    claim.hitl_required, claim.hitl_trigger_reason = _hitl_check(claim)
    claim.explainability = _build_explainability(claim)

    if not claim.hitl_required:
        claim.workflow_state = "auto_approved"
    else:
        claim.workflow_state = "pending_human_review"

    # --- Step 10: Register image hash to prevent re-submission ---
    await asyncio.to_thread(register_hash, hashes)

    # --- Step 11: Persist full claim JSON to S3 for Athena ---
    try:
        aws = AWSClient()
        await asyncio.to_thread(
            aws.save_json,
            f"claims/{claim.claim_id}.json",
            claim.model_dump(),
        )
    except Exception:
        pass

    return claim
