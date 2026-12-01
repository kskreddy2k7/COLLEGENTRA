"""Education Hub routes (/degrees, /degrees/<slug>)."""
from __future__ import annotations

from flask import Blueprint, abort, render_template

from routes import get_db
from services.course_service import get_degree_by_slug, get_degrees_taxonomy, list_degrees

education_bp = Blueprint("education", __name__)


@education_bp.route("/degrees")
def degrees_index():
    db = get_db()
    degrees = list_degrees(db)
    taxonomy = get_degrees_taxonomy(db)
    return render_template("education/degrees.html", degrees=degrees, taxonomy=taxonomy)


@education_bp.route("/degrees/<slug>")
def degree_detail(slug: str):
    db = get_db()
    degree, courses, dtype, related_degrees = get_degree_by_slug(db, slug)
    if not degree:
        abort(404)
    all_degrees = list_degrees(db)
    return render_template(
        "education/degree_detail.html",
        degree=degree,
        courses=courses,
        degree_type=dtype,
        related_degrees=related_degrees,
        all_degrees=all_degrees,
    )
