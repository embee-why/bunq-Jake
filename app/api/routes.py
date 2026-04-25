from fastapi import APIRouter, UploadFile, File, Form, HTTPException
from fastapi.responses import JSONResponse
from app.services.claim_orchestrator import process_claim

router = APIRouter()

@router.post("/claims/submit")
async def submit_claim(
    image: UploadFile = File(...),
    consent_ref: str = Form(...),
    repair_shop_iban: str = Form(default="NL91ABNA0417164300"),
):
    if image.content_type not in ("image/jpeg", "image/png", "image/webp"):
        raise HTTPException(400, "Unsupported image type. Use JPEG, PNG, or WebP.")

    image_bytes = await image.read()
    if len(image_bytes) > 20 * 1024 * 1024:
        raise HTTPException(400, "Image too large. Max 20MB.")

    claim = await process_claim(
        image_bytes=image_bytes,
        media_type=image.content_type,
        consent_ref=consent_ref,
        repair_shop_iban=repair_shop_iban,
    )
    return JSONResponse(content=claim.model_dump(), status_code=200)

@router.get("/claims/{claim_id}/explain")
async def get_explanation(claim_id: str):
    # TODO: fetch from database; returning mock for now
    return {"claim_id": claim_id, "message": "Retrieve from your claim store"}

@router.get("/health")
async def health():
    return {"status": "ok"}
