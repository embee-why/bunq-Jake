from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime
import uuid
from app.models.eu_accident_report import EUAccidentReport


class ChatSession(BaseModel):
    session_id: str = Field(
        default_factory=lambda: f"ses_{uuid.uuid4().hex[:12]}"
    )
    created_at_utc: str = Field(
        default_factory=lambda: datetime.utcnow().isoformat() + "Z"
    )
    # Raw Anthropic message dicts — includes image content blocks when present
    messages: list[dict] = []

    # EU report being built incrementally
    report: EUAccidentReport = Field(default_factory=EUAccidentReport)

    # Remaining required fields (dot-path strings)
    missing_fields: list[str] = []

    # Section keys the user explicitly skipped — current_section() will not return these.
    skipped_sections: list[str] = []

    completed: bool = False
    linked_claim_id: Optional[str] = None

    # Transient: holds the freshly generated PDF only between finalize_session
    # and the route handler that base64-encodes it into the response. Excluded
    # from any JSON serialization so it never leaks to disk.
    report_pdf_bytes: Optional[bytes] = Field(default=None, exclude=True, repr=False)

    # Marker for the chat to detect "send me my report" regenerations and
    # piggy-back the PDF on the next response. Same lifetime as report_pdf_bytes.
    pending_pdf_b64: Optional[str] = Field(default=None, exclude=True, repr=False)
