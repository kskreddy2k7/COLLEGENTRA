"""Lightweight session conversation context persistence & follow-up topic tracking."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.user import ConversationSession, Message


def get_or_create_session(
    db: Session,
    *,
    session_id: str | None = None,
    user_id: int | None = None,
    context_page: str = "",
    reset: bool = False,
) -> ConversationSession:
    """Return an active ConversationSession or create a fresh session when starting over."""
    sid = uuid.uuid4().hex if (reset or not session_id) else str(session_id).strip()[:64]
    conv = db.get(ConversationSession, sid)
    if not conv:
        conv = ConversationSession(
            session_id=sid,
            user_id=user_id,
            context_page=context_page[:200] if context_page else None,
            context_state_json=json.dumps({}),
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        db.add(conv)
        db.flush()
    return conv


def load_session_state(conv: ConversationSession) -> dict[str, Any]:
    """Safely deserialize structured non-PII topic state for follow-up understanding."""
    raw = getattr(conv, "context_state_json", None)
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def save_session_state(conv: ConversationSession, state: dict[str, Any]) -> None:
    """Persist lightweight active topic/entity metadata without storing sensitive student data."""
    safe_state = {
        "entity_type": state.get("entity_type"),
        "entity_id": state.get("entity_id"),
        "entity_name": state.get("entity_name"),
        "entity_slug": state.get("entity_slug"),
        "last_intent": state.get("last_intent"),
        "last_category": state.get("last_category"),
        "secondary_entity_name": state.get("secondary_entity_name"),
    }
    conv.context_state_json = json.dumps(safe_state, ensure_ascii=False)


def get_last_user_question(db: Session, session_id: str) -> str | None:
    """Fetch the most recent prior user message for handoff carry-forward."""
    row = (
        db.execute(
            select(Message)
            .where(Message.session_id == session_id, Message.sender == "user")
            .order_by(Message.message_id.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    return row.content if row else None


def record_turn(
    db: Session,
    *,
    conv: ConversationSession,
    user_text: str,
    assistant_text: str,
    citations: list[dict[str, str]],
) -> None:
    """Persist sanitized user & assistant messages for the active session."""
    now = datetime.now(timezone.utc).isoformat()
    db.add(Message(session_id=conv.session_id, sender="user", content=user_text, created_at=now))
    db.add(
        Message(
            session_id=conv.session_id,
            sender="assistant",
            content=assistant_text,
            citations_json=json.dumps(citations, ensure_ascii=False),
            created_at=datetime.now(timezone.utc).isoformat(),
        )
    )
    db.commit()
