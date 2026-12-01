"""Admissions, entrance examinations, and scholarships routes (/admissions, /scholarships)."""
from __future__ import annotations

from flask import Blueprint, render_template, request

from routes import get_db
from services.admission_service import get_admissions_overview, list_scholarships

admissions_bp = Blueprint("admissions", __name__)


@admissions_bp.route("/admissions")
def admissions_index():
    db = get_db()
    state_q = request.args.get("state", "").strip()
    overview = get_admissions_overview(db, state_filter=state_q)
    return render_template("admissions/index.html", state_q=state_q, **overview)


@admissions_bp.route("/scholarships")
def scholarships_index():
    db = get_db()
    state_q = request.args.get("state", "").strip()
    provider_q = request.args.get("provider", "").strip()
    scholarships = list_scholarships(db, state_filter=state_q, provider_filter=provider_q)
    return render_template(
        "admissions/scholarships.html",
        scholarships=scholarships,
        state_q=state_q,
        provider_q=provider_q,
    )
