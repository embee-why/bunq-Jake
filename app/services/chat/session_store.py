from pathlib import Path

from fastapi import HTTPException

from app.models.chat import ChatSession

_sessions: dict[str, ChatSession] = {}

# Persist sessions to disk so they survive `uvicorn --reload` and server restarts.
# Transient fields on ChatSession (report_pdf_bytes, pending_pdf_b64) are marked
# exclude=True so they never hit disk.
_SESSIONS_DIR = Path(__file__).resolve().parent.parent.parent / "forms" / "sessions"


def _path_for(session_id: str) -> Path:
    return _SESSIONS_DIR / f"{session_id}.json"


def _save_to_disk(session: ChatSession) -> None:
    _SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    _path_for(session.session_id).write_text(
        session.model_dump_json(indent=2),
        encoding="utf-8",
    )


def _load_from_disk(session_id: str) -> ChatSession | None:
    p = _path_for(session_id)
    if not p.exists():
        return None
    try:
        return ChatSession.model_validate_json(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def create_session(
    linked_claim_id: str | None = None,
) -> ChatSession:
    session = ChatSession(
        linked_claim_id=linked_claim_id,
    )
    _sessions[session.session_id] = session
    _save_to_disk(session)
    return session


def get_session(session_id: str) -> ChatSession:
    session = _sessions.get(session_id)
    if session is None:
        # Server may have restarted (uvicorn --reload). Try to rehydrate from disk.
        session = _load_from_disk(session_id)
        if session is None:
            raise HTTPException(404, f"Session {session_id} not found")
        _sessions[session_id] = session
    return session


def save_session(session: ChatSession) -> None:
    _sessions[session.session_id] = session
    _save_to_disk(session)
