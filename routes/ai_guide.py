"""COLLEGENTRA AI Guide routes (/ai-guide, /api/ai-guide/ask)."""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify, render_template, request
from flask_login import current_user

from routes import get_db, get_sqlite_user_id, validate_csrf
from services.ai_service import ask_ai_guide
from services.guide_content_service import DEFAULT_SUGGESTED_QUESTIONS, get_context_suggestions

ai_guide_bp = Blueprint("ai_guide", __name__)


@ai_guide_bp.route("/ai-guide")
def ai_guide_page():
    context_page = request.args.get("context", "").strip()
    initial_q = request.args.get("q", "").strip()
    return render_template(
        "ai/guide.html",
        context_page=context_page,
        initial_q=initial_q,
        starter_prompts=DEFAULT_SUGGESTED_QUESTIONS,
        quick_prompts=get_context_suggestions(context_page=context_page),
        ai_configured=False,
    )


@ai_guide_bp.route("/api/ai-guide/ask", methods=["POST"])
def ai_guide_ask():
    validate_csrf()
    data = request.get_json(silent=True) or {}
    question = (data.get("question") or "").strip()
    if not question:
        return jsonify({"error": "Please type a question to explore."}), 400
    if len(question) > 1500:
        return jsonify({"error": "Question is too long (max 1500 characters)."}), 400

    db = get_db()
    user_id = get_sqlite_user_id(current_user)
    reply = ask_ai_guide(
        session=db,
        question=question,
        session_id=data.get("session_id"),
        context_page=(data.get("context_page") or "").strip(),
        user_id=user_id,
        excluded_types=current_app.config.get("EXCLUDED_COLLEGE_TYPES", ["IIT", "NIT", "IIIT"]),
        reset_session=bool(data.get("reset")),
    )
    return jsonify(reply)
