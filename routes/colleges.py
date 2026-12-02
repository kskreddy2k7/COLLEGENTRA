"""College Discovery and College Profile routes (/colleges, /colleges/<slug>)."""
from __future__ import annotations

from flask import Blueprint, abort, current_app, jsonify, render_template, request
from flask_login import current_user
from sqlalchemy import select

from models.user import SavedCollege, StudentPreference
from routes import get_db
from services.college_service import (
    get_college_profile,
    get_college_suggestions,
    get_featured_colleges,
    get_filter_options,
    search_colleges,
)

colleges_bp = Blueprint("colleges", __name__)


@colleges_bp.route("/api/colleges/suggest")
def college_suggest():
    db = get_db()
    q = request.args.get("q", "").strip()
    excluded_types = current_app.config.get("EXCLUDED_COLLEGE_TYPES", ["IIT", "NIT", "IIIT"])
    return jsonify({"suggestions": get_college_suggestions(db, q, excluded_types=excluded_types)})


@colleges_bp.route("/colleges")
def colleges_index():
    db = get_db()
    excluded_types = current_app.config.get("EXCLUDED_COLLEGE_TYPES", ["IIT", "NIT", "IIIT"])
    filters = {
        "q": request.args.get("q", "").strip(),
        "state": request.args.get("state", "").strip(),
        "city": request.args.get("city", "").strip(),
        "district": request.args.get("district", "").strip(),
        "department": (request.args.get("department") or request.args.get("course_category") or "").strip(),
        "course": request.args.get("course", "").strip(),
        "branch": request.args.get("branch", "").strip(),
        "degree": request.args.get("degree", "").strip(),
        "institution_type": request.args.get("institution_type", "").strip(),
        "management_type": request.args.get("management_type", "").strip(),
        "tier": request.args.get("tier", "").strip(),
        "university": request.args.get("university", "").strip(),
        "entrance_exam": request.args.get("entrance_exam", "").strip(),
        "admission_route": request.args.get("admission_route", "").strip(),
        "fee_max": request.args.get("fee_max", "").strip(),
        "hostel": request.args.get("hostel", "").strip(),
        "placement_available": request.args.get("placement_available", "").strip(),
        "accreditation": request.args.get("accreditation", "").strip(),
        "verification_status": request.args.get("verification_status", "").strip(),
    }
    sort_by = (request.args.get("sort") or "recommended").strip() or "recommended"
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1

    from services.supabase_client import is_supabase_enabled, sb_list_saved_colleges
    sb_active = is_supabase_enabled()

    preferences = None
    if current_user.is_authenticated and not sb_active:
        pref = db.execute(
            select(StudentPreference).where(StudentPreference.user_id == current_user.user_id)
        ).scalar_one_or_none()
        if pref:
            preferences = {
                "placements": pref.weight_placements,
                "fees": pref.weight_fees,
                "academics": pref.weight_academics,
                "location": pref.weight_location,
                "facilities": pref.weight_facilities,
            }

    active_filter_count = sum(1 for v in filters.values() if v)
    featured_colleges = []
    featured_exclude_ids: set[str] | None = None
    if active_filter_count == 0 and sort_by == "recommended":
        featured_colleges = get_featured_colleges(db, excluded_types=excluded_types, limit=4)
        featured_exclude_ids = {fc["college"].college_id for fc in featured_colleges}

    results = search_colleges(
        session=db,
        db_path=current_app.config["DATABASE_PATH"],
        excluded_types=excluded_types,
        filters=filters,
        sort_by=sort_by,
        page=page,
        per_page=current_app.config.get("COLLEGES_PER_PAGE", 12),
        preferences=preferences,
        exclude_college_ids=featured_exclude_ids,
    )
    options = get_filter_options(db, excluded_types=excluded_types)

    saved_ids: set[str] = set()
    if current_user.is_authenticated:
        if sb_active:
            saved_ids = {r["college_id"] for r in sb_list_saved_colleges(str(current_user.user_id))}
        else:
            saved_ids = set(
                db.execute(
                    select(SavedCollege.college_id).where(SavedCollege.user_id == current_user.user_id)
                )
                .scalars()
                .all()
            )

    raw_back = request.full_path.rstrip("?")
    # Strip partial=1 from back links so returning from a college profile opens the full page cleanly
    if "partial=" in raw_back:
        from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
        parsed = urlparse(raw_back)
        clean_qs = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True) if k != "partial"]
        raw_back = urlunparse(parsed._replace(query=urlencode(clean_qs)))
    back_query_url = raw_back if raw_back.startswith("/colleges") else "/colleges"
    total_directory_colleges = results["total"] + (len(featured_colleges) if featured_exclude_ids else 0)
    template_ctx = {
        "results": results,
        "featured_colleges": featured_colleges,
        "total_directory_colleges": total_directory_colleges,
        "options": options,
        "filters": filters,
        "active_filter_count": active_filter_count,
        "back_query_url": back_query_url,
        "sort_by": sort_by,
        "excluded_types": excluded_types,
        "saved_ids": saved_ids,
        "master_excel_path": current_app.config["EXCEL_MASTER_PATH"],
    }
    if request.args.get("partial") == "1" or request.headers.get("X-Requested-With") == "fetch":
        return render_template("colleges/_results_fragment.html", **template_ctx)
    return render_template("colleges/index.html", **template_ctx)


@colleges_bp.route("/colleges/<slug>")
def college_detail(slug: str):
    db = get_db()
    profile = get_college_profile(db, slug)
    if not profile:
        abort(404)
    back_url = request.args.get("back", "").strip()
    if not back_url.startswith("/colleges"):
        back_url = ""
    is_saved = False
    if current_user.is_authenticated:
        from services.supabase_client import is_supabase_enabled, sb_list_saved_colleges
        if is_supabase_enabled():
            is_saved = any(r.get("college_id") == profile["college"].college_id for r in sb_list_saved_colleges(str(current_user.user_id)))
        else:
            is_saved = (
                db.execute(
                    select(SavedCollege).where(
                        SavedCollege.user_id == current_user.user_id,
                        SavedCollege.college_id == profile["college"].college_id,
                    )
                ).scalar_one_or_none()
                is not None
            )
    return render_template("colleges/detail.html", **profile, is_saved=is_saved, back_url=back_url)
