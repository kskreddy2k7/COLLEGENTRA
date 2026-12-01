"""COLLEGENTRA AI Guide routes (/ai-guide, /api/ai-guide/ask)."""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify, render_template, request
from flask_login import current_user

from routes import get_db, validate_csrf
from services.ai_service import ask_ai_guide

ai_guide_bp = Blueprint("ai_guide", __name__)


@ai_guide_bp.route("/ai-guide")
def ai_guide_page():
    context_page = request.args.get("context", "").strip()
    initial_q = request.args.get("q", "").strip()
    ai_configured = bool(current_app.config.get("AI_PROVIDER") and current_app.config.get("AI_API_KEY"))
    return render_template(
        "ai/guide.html",
        context_page=context_page,
        initial_q=initial_q,
        ai_configured=ai_configured,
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
    user_id = current_user.user_id if current_user.is_authenticated else None
    reply = ask_ai_guide(
        session=db,
        question=question,
        session_id=data.get("session_id"),
        context_page=(data.get("context_page") or "").strip(),
        user_id=user_id,
        excluded_types=current_app.config.get("EXCLUDED_COLLEGE_TYPES", ["IIT", "NIT", "IIIT"]),
        ai_provider=current_app.config.get("AI_PROVIDER", ""),
        ai_api_key=current_app.config.get("AI_API_KEY", ""),
        ai_model=current_app.config.get("AI_MODEL", ""),
    )
    return jsonify(reply)
