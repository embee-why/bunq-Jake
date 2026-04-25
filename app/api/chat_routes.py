import base64
import asyncio
from typing import Optional

from fastapi import APIRouter, Form, HTTPException, UploadFile, File
from fastapi.responses import JSONResponse

from app.services.chat import session_store, agent
from app.services.chat.field_tracker import compute_missing, next_question
from app.services.chat.video_extractor import extract_best_frame

chat_router = APIRouter(prefix="/chat", tags=["chat"])

_ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
_ALLOWED_VIDEO_TYPES = {"video/mp4", "video/quicktime", "video/x-msvideo"}


@chat_router.post("/sessions")
async def create_session(
    linked_claim_id: Optional[str] = Form(default=None),
):
    """Start a new EU accident report session."""
    session = session_store.create_session(
        linked_claim_id=linked_claim_id,
    )
    session.missing_fields = compute_missing(session.report)
    nq = next_question(session.report)
    # Two short bubbles separated by \n\n (the frontend splits on it).
    opening = "Hi, I'll help you fill in the EU accident report please.\n\n" + (nq[1] if nq else "")
    session_store.save_session(session)
    return {"session_id": session.session_id, "message": opening}


@chat_router.post("/sessions/{session_id}/message")
async def send_message(
    session_id: str,
    text: Optional[str] = Form(default=None),
    image: Optional[UploadFile] = File(default=None),
    video: Optional[UploadFile] = File(default=None),
):
    """Send a text message and/or upload an image or video."""
    if not text and not image and not video:
        raise HTTPException(400, "Provide at least one of: text, image, video")

    session = session_store.get_session(session_id)
    if session.completed:
        raise HTTPException(400, "This session is already completed")

    image_bytes: Optional[bytes] = None
    media_type = "image/jpeg"

    # Video → extract best frame → treat as image
    if video:
        if video.content_type not in _ALLOWED_VIDEO_TYPES:
            raise HTTPException(400, f"Unsupported video type: {video.content_type}")
        video_bytes = await video.read()
        try:
            image_bytes = extract_best_frame(video_bytes)
        except ValueError as exc:
            # Non-fatal: warn but continue with text only
            text = (text or "") + f"\n[Video could not be processed: {exc}. Please send a still photo.]"

    # Image
    if image and not image_bytes:
        if image.content_type not in _ALLOWED_IMAGE_TYPES:
            raise HTTPException(400, f"Unsupported image type: {image.content_type}")
        image_bytes = await image.read()
        media_type = image.content_type

    # Run agent turn
    reply, filled, remaining = await agent.process_turn(
        session=session,
        text=text,
        image_bytes=image_bytes,
        image_media_type=media_type,
    )

    # Finalize if all required fields are now present
    report_payload: Optional[dict] = None
    report_pdf_b64: Optional[str] = None
    if not remaining:
        session = await agent.finalize_session(session)
        report_payload = session.report.model_dump()
        if session.report_pdf_bytes:
            report_pdf_b64 = base64.b64encode(session.report_pdf_bytes).decode()
            # Drop the bytes from the in-memory session — the response is the
            # only delivery; the server doesn't keep the PDF around.
            session.report_pdf_bytes = None

    # Returning user asked the chatbot to resend their report — agent stashed
    # the regenerated PDF on session.pending_pdf_b64. Pop it onto the response.
    if session.pending_pdf_b64 and report_pdf_b64 is None:
        report_pdf_b64 = session.pending_pdf_b64
        session.pending_pdf_b64 = None

    return JSONResponse({
        "session_id": session_id,
        "assistant_reply": reply,
        "fields_filled": filled,
        "fields_remaining": remaining,
        "completed": session.completed,
        "report": report_payload,
        "report_pdf_b64": report_pdf_b64,
    })


@chat_router.get("/sessions/{session_id}")
async def get_session(session_id: str):
    """Return full session state (for debugging)."""
    session = session_store.get_session(session_id)
    return session.model_dump(exclude={"messages"})


@chat_router.get("/sessions/{session_id}/report")
async def get_report(session_id: str):
    """Return the current (partial or complete) EU accident report."""
    session = session_store.get_session(session_id)
    missing = compute_missing(session.report)
    return {
        "session_id": session_id,
        "completed": session.completed,
        "missing_fields": missing,
        "report": session.report.model_dump(),
    }
