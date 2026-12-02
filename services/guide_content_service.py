"""Local cached educational knowledge base loader, FTS5 indexer, and smart prompt helper."""
from __future__ import annotations

import json
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

KB_JSON_PATH = Path(__file__).resolve().parent.parent / "data" / "guide_faq" / "education_kb.json"

DEFAULT_SUGGESTED_QUESTIONS: list[str] = [
    "What courses can I choose after Class 12?",
    "Explain B.Tech and B.Sc.",
    "Which engineering branches are available?",
    "How do I select a good college?",
    "What entrance exams should I write?",
    "What is counselling?",
    "How can I get scholarships?",
    "What should I compare before joining a college?",
    "What should I check before choosing a college?",
]


@lru_cache(maxsize=1)
def load_kb_entries() -> list[dict[str, Any]]:
    """Load and cache curated 17-category educational knowledge entries from local JSON."""
    if not KB_JSON_PATH.exists():
        return []
    try:
        data = json.loads(KB_JSON_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def ensure_kb_fts_indexed(session: Session) -> None:
    """Ensure SQLite FTS5 guide_kb_fts virtual table is populated for the active database."""
    entries = load_kb_entries()
    if not entries:
        return
    try:
        count = session.execute(text("SELECT COUNT(*) FROM guide_kb_fts")).scalar() or 0
        if count == len(entries):
            return
        session.execute(text("DELETE FROM guide_kb_fts"))
        for item in entries:
            session.execute(
                text(
                    "INSERT INTO guide_kb_fts(faq_id, category, title, keywords, body) "
                    "VALUES (:faq_id, :category, :title, :keywords, :body)"
                ),
                {
                    "faq_id": item.get("id", ""),
                    "category": item.get("category", ""),
                    "title": item.get("title", ""),
                    "keywords": ", ".join(item.get("keywords", []) + item.get("phrases", [])),
                    "body": item.get("answer_markdown", ""),
                },
            )
        session.flush()
    except Exception:
        # FTS5 fallback remains seamlessly handled by in-memory weighted scorer
        pass


def get_kb_by_id(faq_id: str) -> dict[str, Any] | None:
    for item in load_kb_entries():
        if item.get("id") == faq_id:
            return item
    return None


def get_context_suggestions(
    *,
    context_page: str = "",
    follow_ups: list[str] | None = None,
) -> list[str]:
    """Return 3–4 concise context-aware follow-up questions."""
    if follow_ups:
        return [q for q in follow_ups if q][:4]
    ctx = (context_page or "").lower()
    if "/colleges" in ctx or "/compare" in ctx:
        return [
            "Compare VIT and SRM for CSE.",
            "What is the fee for VIT CSE?",
            "How do I select a good college?",
            "What are placement packages?",
        ]
    if "/admissions" in ctx:
        return [
            "What is counselling?",
            "What entrance exams should I write?",
            "How can I get scholarships?",
        ]
    if "/courses" in ctx or "/degrees" in ctx:
        return [
            "What is B.Tech?",
            "Difference between B.Tech and B.Sc.",
            "What is the difference between B.Tech CSE and AI & ML?",
            "Which course should I choose?",
        ]
    if "/scholarships" in ctx:
        return [
            "How can I get scholarships?",
            "What is the fee for VIT CSE?",
            "How do I select a good college?",
        ]
    return DEFAULT_SUGGESTED_QUESTIONS[:4]


def rebuild_guide_fts_file(db_path: Path) -> None:
    """Helper for CLI/build scripts to sync guide_kb_fts directly on a sqlite file."""
    entries = load_kb_entries()
    if not entries or not db_path.exists():
        return
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS guide_kb_fts USING fts5(faq_id UNINDEXED, category, title, keywords, body)"
        )
        conn.execute("DELETE FROM guide_kb_fts")
        conn.executemany(
            "INSERT INTO guide_kb_fts(faq_id, category, title, keywords, body) VALUES (?, ?, ?, ?, ?)",
            [
                (
                    e.get("id", ""),
                    e.get("category", ""),
                    e.get("title", ""),
                    ", ".join(e.get("keywords", []) + e.get("phrases", [])),
                    e.get("answer_markdown", ""),
                )
                for e in entries
            ],
        )
        conn.commit()
    finally:
        conn.close()
