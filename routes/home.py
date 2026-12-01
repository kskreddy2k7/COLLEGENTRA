"""Homepage and 5-step Guided College Discovery routes."""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify, render_template, request
from sqlalchemy import select

from models.career import Career
from models.college import StateUT
from models.course import Course, Degree
from routes import get_db
from services.career_service import list_career_ecosystem
from services.course_service import get_explore_map_data
from services.recommendation_service import run_guided_discovery

home_bp = Blueprint("home", __name__)


@home_bp.route("/")
def home():
    db = get_db()
    featured_degrees = list(
        db.execute(select(Degree).order_by(Degree.sort_order).limit(6)).scalars().all()
    )
    featured_courses = list(
        db.execute(select(Course).where(Course.is_featured == 1).limit(6)).scalars().all()
    )
    featured_careers = list(
        db.execute(select(Career).where(Career.is_featured == 1).limit(6)).scalars().all()
    )
    explore_data = get_explore_map_data(db)
    career_ecosystem = list_career_ecosystem(db)[:4]
    return render_template(
        "index.html",
        featured_degrees=featured_degrees,
        featured_courses=featured_courses,
        featured_careers=featured_careers,
        family_nodes=explore_data["family_nodes"],
        total_courses=explore_data["total_courses"],
        career_ecosystem=career_ecosystem,
    )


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
    states = list(db.execute(select(StateUT).order_by(StateUT.state_name)).scalars().all())
    results = None
    answers = {
        "study_area": request.values.get("study_area", "not-sure"),
        "state": request.values.get("state", ""),
        "city": request.values.get("city", ""),
        "anywhere": request.values.get("anywhere", "1" if not request.values.get("state") and not request.values.get("city") else ""),
        "budget_max": request.values.get("budget_max", ""),
        "entrance": request.values.get("entrance", "exploring"),
        "priority": request.values.get("priority", "balance"),
    }
    if request.method == "POST" or request.args.get("submitted") == "1":
        results = run_guided_discovery(
            session=db,
            answers=answers,
            excluded_types=current_app.config.get("EXCLUDED_COLLEGE_TYPES", []),
        )
    return render_template("discover.html", states=states, answers=answers, results=results)
