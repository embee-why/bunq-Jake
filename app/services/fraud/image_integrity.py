import hashlib
import imagehash
import io
from PIL import Image
from pathlib import Path
from app.core.config import settings

# Resolved once at import time; mkdir is idempotent
_HASH_DB: Path = Path(settings.claim_hash_db_path)
_HASH_DB.mkdir(parents=True, exist_ok=True)


def compute_hashes(image_bytes: bytes) -> dict:
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")  # normalise RGBA/P → RGB
    return {
        "sha256": hashlib.sha256(image_bytes).hexdigest(),
        "phash": str(imagehash.phash(img, hash_size=16)),   # 256-bit — far fewer collisions than default 64-bit
        "dhash": str(imagehash.dhash(img, hash_size=16)),
    }

def check_duplicate(hashes: dict) -> bool:
    return (_HASH_DB / f"{hashes['sha256']}.seen").exists()

def register_hash(hashes: dict) -> None:
    (_HASH_DB / f"{hashes['sha256']}.seen").touch()

def stock_photo_risk(exif_flags: dict, pass3_result: dict, hashes: dict) -> dict:
    score = 0
    signals = []

    if exif_flags.get("gps_missing") and exif_flags.get("timestamp_missing"):
        score += 25
        signals.append("no_exif_metadata")

    if exif_flags.get("software_edit_detected"):
        score += 20
        signals.append("software_edit_detected")

    if check_duplicate(hashes):
        score += 40
        signals.append("duplicate_image_hash")

    indicators = pass3_result.get("stock_photo_indicators", [])
    score += len(indicators) * 10
    signals.extend(indicators)

    return {
        "stock_photo_risk_score": min(score, 100),
        "signals": signals,
        "flag": score >= 40
    }

def ai_generated_risk(pass3_result: dict, exif_flags: dict) -> dict:
    prob = pass3_result.get("ai_generated_probability", 0.0)
    score = 0
    if prob > 0.20:
        score += 40
    if exif_flags.get("gps_missing") and not exif_flags.get("software_edit_detected"):
        score += 20  # No GPS + no software flag = suspiciously clean
    if prob > 0.40:
        score += 20

    level = "HIGH" if score >= 50 else "MEDIUM" if score >= 25 else "LOW"
    action = "REJECT" if score >= 50 else "HITL" if score >= 25 else "PASS"
    return {"ai_generated_risk": level, "fraud_score": score, "action": action, "ai_generated_probability": prob}
