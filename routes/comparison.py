"""College Decision Studio routes (/compare/colleges)."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import select

from models.college import College
from models.user import ComparisonItem, ComparisonSession, StudentPreference, StudentProfile
from routes import csrf_required, get_db
from services.college_service import _build_exclusion_clause
from services.comparison_service import DEFAULT_WEIGHTS, build_college_comparison, normalize_weights

comparison_bp = Blueprint("comparison", __name__)


@comparison_bp.route("/compare/colleges")
def compare_colleges():
    db = get_db()
    excluded = current_app.config.get("EXCLUDED_COLLEGE_TYPES", ["IIT", "NIT", "IIIT"])
    excl_clause = _build_exclusion_clause(excluded)
    stmt = select(College).order_by(College.college_name)
    if excl_clause is not None:
        stmt = stmt.where(excl_clause)
    available_colleges = list(db.execute(stmt).scalars().all())

    selected = [
        request.args.get(f"c{i}", "").strip()
        for i in range(1, 5)
        if request.args.get(f"c{i}", "").strip()
    ]
    if not selected and available_colleges:
        selected = [c.slug for c in available_colleges[:2]]

    weights = dict(DEFAULT_WEIGHTS)
    preferred_state = ""
    if current_user.is_authenticated:
        pref = db.execute(
            select(StudentPreference).where(StudentPreference.user_id == current_user.user_id)
        ).scalar_one_or_none()
        if pref:
            weights = {
                "placements": pref.weight_placements,
                "fees": pref.weight_fees,
                "academics": pref.weight_academics,
                "location": pref.weight_location,
                "facilities": pref.weight_facilities,
            }
        prof = db.execute(
            select(StudentProfile).where(StudentProfile.user_id == current_user.user_id)
        ).scalar_one_or_none()
        if prof and prof.preferred_state:
            preferred_state = prof.preferred_state

    # Override weights from query params if supplied
    for k in DEFAULT_WEIGHTS:
        if f"w_{k}" in request.args:
            weights[k] = request.args.get(f"w_{k}")

    comparison = build_college_comparison(
        session=db,
        college_slugs_or_ids=selected,
        weights=weights,
        preferred_state=preferred_state,
    )
    return render_template(
        "decision_studio/compare_colleges.html",
        available_colleges=available_colleges,
        selected_slugs=selected,
        comparison=comparison,
    )


@comparison_bp.route("/compare/colleges/save", methods=["POST"])
@login_required
@csrf_required
def save_comparison():
    db = get_db()
    title = request.form.get("title", "").strip() or "My College Comparison"
    slugs = [
        request.form.get(f"c{i}", "").strip()
        for i in range(1, 5)
        if request.form.get(f"c{i}", "").strip()
    ]
    weights = normalize_weights(
        {k: request.form.get(f"w_{k}") for k in DEFAULT_WEIGHTS}
    )

    colleges = []
    for s in slugs:
        col = db.execute(
            select(College).where((College.slug == s) | (College.college_id == s))
        ).scalar_one_or_none()
        if col:
            colleges.append(col)

    if not colleges:
        flash("Select at least one valid college before saving a comparison.", "warning")
        return redirect(url_for("comparison.compare_colleges"))

    comp_session = ComparisonSession(
        user_id=current_user.user_id,
        title=title,
        weights_json=json.dumps(weights),
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    db.add(comp_session)
    db.flush()
    for idx, col in enumerate(colleges, start=1):
        db.add(
            ComparisonItem(
                comparison_id=comp_session.comparison_id,
                college_id=col.college_id,
                position=idx,
            )
        )
    db.commit()
    flash("Comparison saved to your My Future Space.", "success")
    return redirect(url_for("student.my_comparisons"))
