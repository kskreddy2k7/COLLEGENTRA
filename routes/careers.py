"""Career Explorer routes (/careers, /careers/<slug>)."""
from __future__ import annotations

from flask import Blueprint, abort, current_app, render_template, request
from flask_login import current_user
from sqlalchemy import select

from models.user import SavedCareer
from routes import get_db
from services.career_service import (
    get_career_detail,
    list_career_categories,
    list_career_ecosystem,
    search_careers,
)

careers_bp = Blueprint("careers", __name__)


@careers_bp.route("/careers")
def careers_index():
    db = get_db()
    q = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    careers = search_careers(
        session=db,
        db_path=current_app.config["DATABASE_PATH"],
        query=q,
        category=category,
    )
    categories = list_career_categories(db)
    ecosystem = list_career_ecosystem(db)
    return render_template(
        "careers/index.html",
        careers=careers,
        categories=categories,
        ecosystem=ecosystem,
        has_filter=bool(q or category),
        q=q,
        selected_category=category,
    )


@careers_bp.route("/careers/<slug>")
def career_detail(slug: str):
    db = get_db()
    detail = get_career_detail(db, slug)
    if not detail:
        abort(404)
    is_saved = False
    if current_user.is_authenticated:
        from services.supabase_client import is_supabase_enabled, sb_list_saved_careers
        if is_supabase_enabled():
            saved_rows = sb_list_saved_careers(str(current_user.user_id))
            is_saved = any(r.get("career_id") == detail["career"].career_id for r in saved_rows)
        else:
            is_saved = (
                db.execute(
                    select(SavedCareer).where(
                        SavedCareer.user_id == current_user.user_id,
                        SavedCareer.career_id == detail["career"].career_id,
                    )
                ).scalar_one_or_none()
                is not None
            )
    return render_template("careers/detail.html", **detail, is_saved=is_saved)
