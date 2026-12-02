"""Course Explorer and Course Comparison routes (/courses, /courses/<slug>, /compare/courses)."""
from __future__ import annotations

from flask import Blueprint, abort, current_app, render_template, request, session
from flask_login import current_user
from sqlalchemy import select

from models.user import SavedCourse
from routes import get_db
from services.course_service import (
    compare_courses,
    get_course_detail,
    get_explore_map_data,
    list_course_categories,
    list_course_families,
    list_degrees,
    search_courses,
)

courses_bp = Blueprint("courses", __name__)


@courses_bp.route("/explore")
def explore_map():
    db = get_db()
    map_data = get_explore_map_data(db)
    focus_family = request.args.get("family", "").strip()
    return render_template("explore.html", focus_family=focus_family, **map_data)


@courses_bp.route("/courses")
def courses_index():
    db = get_db()
    q = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    degree = request.args.get("degree", "").strip()
    family_slug = request.args.get("family", "").strip()

    courses = search_courses(
        session=db,
        db_path=current_app.config["DATABASE_PATH"],
        query=q,
        category=category,
        degree=degree,
        family_slug=family_slug,
    )
    categories = list_course_categories(db)
    families = list_course_families(db)
    degrees = list_degrees(db)
    map_data = get_explore_map_data(db)
    return render_template(
        "courses/index.html",
        courses=courses,
        categories=categories,
        families=families,
        degrees=degrees,
        q=q,
        selected_category=category,
        selected_degree=degree,
        selected_family=family_slug,
        has_active_filter=bool(q or category or degree or family_slug),
        family_nodes=map_data["family_nodes"],
    )


@courses_bp.route("/courses/<slug>")
def course_detail(slug: str):
    db = get_db()
    detail = get_course_detail(db, slug)
    if not detail:
        abort(404)
    cid = detail["course"].course_id
    if current_user.is_authenticated or current_app.config.get("TESTING") or "recent_courses" in session:
        recent = [x for x in session.get("recent_courses", []) if x != cid]
        session["recent_courses"] = [cid, *recent][:5]
    is_saved = False
    if current_user.is_authenticated:
        from services.supabase_client import is_supabase_enabled, sb_list_saved_courses
        if is_supabase_enabled():
            saved_rows = sb_list_saved_courses(str(current_user.user_id))
            is_saved = any(r.get("course_id") == detail["course"].course_id for r in saved_rows)
        else:
            is_saved = (
                db.execute(
                    select(SavedCourse).where(
                        SavedCourse.user_id == current_user.user_id,
                        SavedCourse.course_id == detail["course"].course_id,
                    )
                ).scalar_one_or_none()
                is not None
            )
    return render_template("courses/detail.html", **detail, is_saved=is_saved)


@courses_bp.route("/compare/courses")
def compare_courses_view():
    db = get_db()
    all_courses = search_courses(db)
    selected_slugs = [
        request.args.get(f"c{i}", "").strip()
        for i in range(1, 5)
        if request.args.get(f"c{i}", "").strip()
    ]
    if not selected_slugs:
        # Sensible starter pair for immediate educational value
        selected_slugs = [
            "computer-science-and-engineering",
            "electronics-and-communication-engineering",
        ]
    compared = compare_courses(db, selected_slugs)
    return render_template(
        "courses/compare.html",
        all_courses=all_courses,
        compared=compared,
        selected_slugs=selected_slugs,
    )
