"""Homepage and 5-step Guided College Discovery routes."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user
from sqlalchemy import select

from models.career import Career
from models.college import StateUT
from models.course import Course, Degree
from models.user import SavedCollege
from routes import csrf_required, get_db
from services.career_service import list_career_ecosystem
from services.college_service import get_featured_colleges
from services.course_service import get_explore_map_data
from services.recommendation_service import normalize_discovery_answers, run_guided_discovery
from services.supabase_client import (
    is_supabase_enabled,
    sb_clear_discovery_preferences,
    sb_get_discovery_preferences,
    sb_list_saved_colleges,
    sb_save_discovery_preferences,
)

home_bp = Blueprint("home", __name__)


def _restore_sb_discovery_to_session() -> dict | None:
    if not (current_user.is_authenticated and is_supabase_enabled()):
        return None
    prefs = sb_get_discovery_preferences(str(current_user.user_id))
    if not prefs:
        return None
    raw = {
        "study_area": prefs.get("study_area") or "",
        "state": prefs.get("state") or "",
        "anywhere": "1" if prefs.get("anywhere") else "",
        "budget_max": prefs.get("budget_max") or "any",
        "entrance": prefs.get("entrance") or "",
        "exam_name": prefs.get("exam_name") or "",
        "priorities": list(prefs.get("priorities_json") or ["balance"]),
    }
    answers = normalize_discovery_answers(raw)
    restored = {
        "result_id": "sb-saved",
        "status": "SUBMITTED",
        "answers": answers,
        "submitted_at": prefs.get("updated_at") or "",
    }
    session["guided_discovery"] = restored
    session.modified = True
    return restored


@home_bp.route("/")
def home():
    import time
    cache_ttl = 300
    cached = current_app.extensions.get("public_home_cache")
    if cached and (time.monotonic() - cached["ts"] < cache_ttl) and not current_app.config.get("TESTING"):
        return render_template("index.html", **cached["ctx"])

    db = get_db()
    explore_data = get_explore_map_data(db)
    career_ecosystem = list_career_ecosystem(db)[:4]
    excluded_types = current_app.config.get("EXCLUDED_COLLEGE_TYPES", ["IIT", "NIT", "IIIT"])
    featured_colleges = get_featured_colleges(db, excluded_types=excluded_types, limit=4)
    ctx = {
        "family_nodes": explore_data["family_nodes"],
        "total_courses": explore_data["total_courses"],
        "career_ecosystem": career_ecosystem,
        "featured_colleges": featured_colleges,
    }
    if not current_app.config.get("TESTING"):
        db.expunge_all()
        current_app.extensions["public_home_cache"] = {"ts": time.monotonic(), "ctx": ctx}
    return render_template("index.html", **ctx)


@home_bp.route("/settings")
def settings_page():
    """Public Language, Learning Experience & Accessibility preferences page (no login required)."""
    return render_template("settings.html")


@home_bp.route("/api/guidance", methods=["POST"])
def guidance():
    data = request.get_json(silent=True) or {}
    stage = data.get("stage", "completed")
    interest = data.get("interest", "not-sure")
    route = data.get("route", "explore")
    suggestions = {
        "computers": [
            {"name": "Computer Science & Engineering", "slug": "computer-science-and-engineering"},
            {"name": "Information Technology", "slug": "information-technology"},
            {"name": "AI & Data Science", "slug": "ai-and-data-science"},
        ],
        "electronics": [
            {"name": "Electronics & Communication Engineering", "slug": "electronics-and-communication-engineering"},
            {"name": "Electrical & Electronics Engineering", "slug": "electrical-and-electronics-engineering"},
            {"name": "Embedded Systems", "slug": "embedded-systems"},
        ],
        "machines": [
            {"name": "Mechanical Engineering", "slug": "mechanical-engineering"},
            {"name": "Mechatronics", "slug": "mechatronics"},
            {"name": "Automobile Engineering", "slug": "automobile-engineering"},
        ],
        "design": [
            {"name": "Architecture (B.Arch)", "slug": "barch-architecture"},
            {"name": "Product & UX Design (B.Des)", "slug": "bdes-design"},
            {"name": "Civil Engineering", "slug": "civil-engineering"},
        ],
        "business": [
            {"name": "Business Administration (BBA)", "slug": "bba-management"},
            {"name": "Commerce & Finance (B.Com)", "slug": "bcom-commerce"},
            {"name": "CS & Business Systems", "slug": "computer-science-and-business-systems"},
        ],
        "science": [
            {"name": "B.Sc Mathematics & Statistics", "slug": "bsc-math-stats"},
            {"name": "B.Sc Physics", "slug": "bsc-physics"},
            {"name": "Data Science", "slug": "data-science"},
        ],
        "not-sure": [
            {"name": "Explore degree basics first", "slug": None, "url": "/degrees"},
            {"name": "Compare different course families", "slug": None, "url": "/courses"},
            {"name": "Try the 5-step guided discovery", "slug": None, "url": "/discover"},
        ],
    }
    chosen = suggestions.get(interest, suggestions["not-sure"])
    return jsonify(
        {
            "stage": stage,
            "route": route,
            "message": "These are starting points to explore, not a final aptitude result or admission recommendation.",
            "suggestions": [item["name"] for item in chosen],
            "links": [
                {
                    "name": item["name"],
                    "url": item.get("url") or f"/courses/{item['slug']}",
                }
                for item in chosen
            ],
        }
    )


@home_bp.route("/discover", methods=["GET", "POST"])
def discover():
    db = get_db()
    if request.method == "POST":
        answers = normalize_discovery_answers(request.form)
        session["guided_discovery"] = {
            "result_id": uuid.uuid4().hex[:10],
            "status": "SUBMITTED",
            "answers": answers,
            "submitted_at": datetime.now(timezone.utc).isoformat(),
        }
        session.modified = True
        if current_user.is_authenticated and is_supabase_enabled():
            sb_save_discovery_preferences(str(current_user.user_id), answers)
        return redirect(url_for("home.discover_results"), code=303)

    states = list(db.execute(select(StateUT).order_by(StateUT.state_name)).scalars().all())
    saved_state = session.get("guided_discovery") or _restore_sb_discovery_to_session() or {}
    saved_answers = saved_state.get("answers")
    is_edit = request.args.get("edit") == "1"

    if saved_answers:
        answers = normalize_discovery_answers(saved_answers)
        wizard_status = "IN_PROGRESS"
        saved_state["status"] = "IN_PROGRESS"
        session["guided_discovery"] = saved_state
        session.modified = True
        has_saved_results = not is_edit and bool(saved_state.get("result_id"))
    else:
        answers = {
            "study_area": "",
            "state": "",
            "city": "",
            "anywhere": "1",
            "budget_max": "any",
            "entrance": "",
            "exam_name": "",
            "priority": "balance",
            "priorities": ["balance"],
        }
        wizard_status = "NOT_STARTED"
        has_saved_results = False

    return render_template(
        "discover.html",
        states=states,
        answers=answers,
        wizard_status=wizard_status,
        has_saved_results=has_saved_results,
        is_edit=is_edit,
    )


@home_bp.route("/discover/results", methods=["GET"])
def discover_results():
    state_data = session.get("guided_discovery") or _restore_sb_discovery_to_session() or {}
    raw_answers = state_data.get("answers")
    if not raw_answers:
        return redirect(url_for("home.discover"))

    db = get_db()
    answers = normalize_discovery_answers(raw_answers)
    results = run_guided_discovery(
        session=db,
        answers=answers,
        excluded_types=current_app.config.get("EXCLUDED_COLLEGE_TYPES", ["IIT", "NIT", "IIIT"]),
    )
    state_data["status"] = results["status"]
    state_data["answers"] = answers
    session["guided_discovery"] = state_data
    session.modified = True

    saved_ids: set[str] = set()
    if current_user.is_authenticated:
        if is_supabase_enabled():
            saved_ids = {r["college_id"] for r in sb_list_saved_colleges(str(current_user.user_id))}
        else:
            saved_ids = set(
                db.execute(
                    select(SavedCollege.college_id).where(SavedCollege.user_id == current_user.user_id)
                )
                .scalars()
                .all()
            )

    return render_template(
        "discover_results.html",
        results=results,
        answers=answers,
        wizard_status=results["status"],
        result_id=state_data.get("result_id", ""),
        submitted_at=state_data.get("submitted_at", ""),
        saved_ids=saved_ids,
    )


@home_bp.route("/discover/adjust", methods=["POST"])
@csrf_required
def discover_adjust():
    state_data = session.get("guided_discovery") or {}
    raw_answers = dict(state_data.get("answers") or {})
    if not raw_answers:
        return redirect(url_for("home.discover"))

    action = (request.form.get("action") or "").strip().lower()
    if action == "broaden_location":
        raw_answers["anywhere"] = "1"
        raw_answers["state"] = ""
        raw_answers["city"] = ""
    elif action == "broaden_budget":
        raw_answers["budget_max"] = "any"

    state_data["answers"] = normalize_discovery_answers(raw_answers)
    state_data["status"] = "SUBMITTED"
    session["guided_discovery"] = state_data
    session.modified = True
    if current_user.is_authenticated and is_supabase_enabled():
        sb_save_discovery_preferences(str(current_user.user_id), state_data["answers"])
    return redirect(url_for("home.discover_results"), code=303)


@home_bp.route("/discover/reset", methods=["POST"])
@csrf_required
def discover_reset():
    session.pop("guided_discovery", None)
    session.modified = True
    if current_user.is_authenticated and is_supabase_enabled():
        sb_clear_discovery_preferences(str(current_user.user_id))
    return redirect(url_for("home.discover"), code=303)
