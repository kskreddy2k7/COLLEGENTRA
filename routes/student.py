"""Student account dashboard, profile management, saved journeys, and RLS/IDOR-safe endpoints."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import select

from models.career import Career
from models.college import College, StateUT
from models.course import Course
from models.user import (
    ApplicationTracker,
    ComparisonItem,
    ComparisonSession,
    SavedCareer,
    SavedCollege,
    SavedCourse,
    StudentPreference,
    StudentProfile,
    User,
)
from routes import csrf_required, get_db
from services.auth_service import (
    compute_profile_completion,
    hash_password,
    safe_next_or_default,
    utc_now_iso,
    validate_password_strength,
    validate_phone_number,
    verify_password,
)
from services.supabase_client import (
    is_supabase_enabled,
    sb_add_application,
    sb_delete_all_user_data,
    sb_delete_application,
    sb_delete_comparison,
    sb_get_discovery_preferences,
    sb_get_profile,
    sb_list_applications,
    sb_list_comparisons,
    sb_list_saved_careers,
    sb_list_saved_colleges,
    sb_list_saved_courses,
    sb_login_user,
    sb_logout_user,
    sb_remove_career,
    sb_remove_college,
    sb_remove_course,
    sb_save_career,
    sb_save_college,
    sb_save_course,
    sb_update_application,
    sb_update_password_with_session,
    sb_upsert_profile,
)

student_bp = Blueprint("student", __name__)


def _enrich_saved_colleges(db, sb_rows: list[dict]) -> list[tuple[object, object]]:
    ids = [r["college_id"] for r in sb_rows if r.get("college_id")]
    found = db.execute(select(College).where(College.college_id.in_(ids))).scalars().all() if ids else []
    by_id = {c.college_id: c for c in found}
    out = []
    for r in sb_rows:
        cid = r["college_id"]
        col = by_id.get(cid) or SimpleNamespace(
            college_id=cid,
            slug=r.get("college_slug") or cid,
            college_name=r.get("college_name") or cid,
            state=r.get("state"),
            city=r.get("city"),
            institution_type=None,
        )
        out.append((col, SimpleNamespace(**r)))
    return out


def _enrich_saved_courses(db, sb_rows: list[dict]) -> list[tuple[object, object]]:
    ids = [r["course_id"] for r in sb_rows if r.get("course_id")]
    found = db.execute(select(Course).where(Course.course_id.in_(ids))).scalars().all() if ids else []
    by_id = {c.course_id: c for c in found}
    out = []
    for r in sb_rows:
        cid = r["course_id"]
        course = by_id.get(cid) or SimpleNamespace(
            course_id=cid,
            slug=r.get("course_slug") or cid,
            course_name=r.get("course_name") or cid,
            category="Course",
            degree_label="UG",
            simple_explanation="",
            short_name=r.get("course_name") or cid,
        )
        out.append((course, SimpleNamespace(**r)))
    return out


def _enrich_saved_careers(db, sb_rows: list[dict]) -> list[tuple[object, object]]:
    ids = [r["career_id"] for r in sb_rows if r.get("career_id")]
    found = db.execute(select(Career).where(Career.career_id.in_(ids))).scalars().all() if ids else []
    by_id = {c.career_id: c for c in found}
    out = []
    for r in sb_rows:
        cid = r["career_id"]
        career = by_id.get(cid) or SimpleNamespace(
            career_id=cid,
            slug=r.get("career_slug") or cid,
            title=r.get("career_title") or cid,
            category="Career",
            tagline="",
        )
        out.append((career, SimpleNamespace(**r)))
    return out


@student_bp.route("/my-future")
@login_required
def my_future():
    db = get_db()
    discovery_prefs = None

    if is_supabase_enabled():
        uid = str(current_user.user_id)
        sc_pairs = _enrich_saved_courses(db, sb_list_saved_courses(uid))
        scar_pairs = _enrich_saved_careers(db, sb_list_saved_careers(uid))
        scol_pairs = _enrich_saved_colleges(db, sb_list_saved_colleges(uid))
        saved_courses = [p[0] for p in sc_pairs]
        saved_careers = [p[0] for p in scar_pairs]
        saved_colleges = [p[0] for p in scol_pairs]
        applications = sb_list_applications(uid)
        comparisons = [SimpleNamespace(**c) for c in sb_list_comparisons(uid)]
        profile = sb_get_profile(uid)
        discovery_prefs = sb_get_discovery_preferences(uid)
    else:
        saved_courses = db.execute(
            select(Course)
            .join(SavedCourse, SavedCourse.course_id == Course.course_id)
            .where(SavedCourse.user_id == current_user.user_id)
        ).scalars().all()
        saved_careers = db.execute(
            select(Career)
            .join(SavedCareer, SavedCareer.career_id == Career.career_id)
            .where(SavedCareer.user_id == current_user.user_id)
        ).scalars().all()
        saved_colleges = db.execute(
            select(College)
            .join(SavedCollege, SavedCollege.college_id == College.college_id)
            .where(SavedCollege.user_id == current_user.user_id)
        ).scalars().all()
        applications = db.execute(
            select(ApplicationTracker).where(ApplicationTracker.user_id == current_user.user_id)
        ).scalars().all()
        comparisons = db.execute(
            select(ComparisonSession).where(ComparisonSession.user_id == current_user.user_id)
        ).scalars().all()
        profile = db.execute(
            select(StudentProfile).where(StudentProfile.user_id == current_user.user_id)
        ).scalar_one_or_none()

    completion = compute_profile_completion(current_user, profile)

    recent_ids = session.get("recent_courses", [])
    recent_courses = []
    if recent_ids:
        found = db.execute(select(Course).where(Course.course_id.in_(recent_ids))).scalars().all()
        by_id = {c.course_id: c for c in found}
        recent_courses = [by_id[cid] for cid in recent_ids if cid in by_id]

    next_steps: list[dict[str, str]] = []
    if profile and profile.preferred_state:
        next_steps.append(
            {
                "title": f"Colleges in {profile.preferred_state}",
                "desc": "Browse verified colleges matching your preferred location.",
                "url": url_for("colleges.colleges_index", state=profile.preferred_state),
            }
        )
    if profile and profile.preferred_course:
        next_steps.append(
            {
                "title": f"Search {profile.preferred_course}",
                "desc": "Read course lessons, subjects, and linked careers.",
                "url": url_for("courses.courses_index", q=profile.preferred_course),
            }
        )
    if profile and profile.preferred_degree:
        next_steps.append(
            {
                "title": f"Explore {profile.preferred_degree} guide",
                "desc": "Check duration, eligibility, and admission routes.",
                "url": url_for("education.degrees_index"),
            }
        )
    if not next_steps:
        if saved_courses:
            next_steps.append(
                {
                    "title": f"Find colleges offering {saved_courses[0].short_name or saved_courses[0].course_name}",
                    "desc": "Connect your saved course to real Indian colleges.",
                    "url": url_for("colleges.colleges_index", course=saved_courses[0].course_name),
                }
            )
        else:
            next_steps.append(
                {
                    "title": "Run 5-Step Guided Discovery",
                    "desc": "Match your interests and budget to courses and verified colleges.",
                    "url": url_for("home.discover"),
                }
            )
            next_steps.append(
                {
                    "title": "Complete Optional Profile",
                    "desc": "Tell us your preferred state, stream, or budget to tailor recommendations.",
                    "url": url_for("student.my_profile"),
                }
            )

    return render_template(
        "student/dashboard.html",
        saved_courses=saved_courses,
        saved_careers=saved_careers,
        saved_colleges=saved_colleges,
        applications=applications,
        comparisons=comparisons,
        profile=profile,
        completion=completion,
        recent_courses=recent_courses,
        next_steps=next_steps,
        discovery_prefs=discovery_prefs,
    )


@student_bp.route("/my-future/courses")
@login_required
def my_courses():
    db = get_db()
    if is_supabase_enabled():
        rows = _enrich_saved_courses(db, sb_list_saved_courses(str(current_user.user_id)))
    else:
        rows = db.execute(
            select(Course, SavedCourse)
            .join(SavedCourse, SavedCourse.course_id == Course.course_id)
            .where(SavedCourse.user_id == current_user.user_id)
            .order_by(SavedCourse.saved_at.desc())
        ).all()
    return render_template("student/saved_courses.html", rows=rows)


@student_bp.route("/my-future/courses/save", methods=["POST"])
@login_required
@csrf_required
def save_course():
    db = get_db()
    course_id = request.form.get("course_id", "").strip()
    next_url = safe_next_or_default(request.form.get("next"), url_for("student.my_courses"))
    course = db.get(Course, course_id)
    if course:
        if is_supabase_enabled():
            sb_save_course(str(current_user.user_id), course, request.form.get("notes", "").strip() or None)
            flash(f"Saved {course.course_name} to My Future Space.", "success")
        else:
            exists = db.execute(
                select(SavedCourse).where(
                    SavedCourse.user_id == current_user.user_id,
                    SavedCourse.course_id == course_id,
                )
            ).scalar_one_or_none()
            if not exists:
                db.add(
                    SavedCourse(
                        user_id=current_user.user_id,
                        course_id=course_id,
                        notes=request.form.get("notes", "").strip() or None,
                        saved_at=utc_now_iso(),
                    )
                )
                db.commit()
                flash(f"Saved {course.course_name} to My Future Space.", "success")
    return redirect(next_url)


@student_bp.route("/my-future/courses/remove", methods=["POST"])
@login_required
@csrf_required
def remove_course():
    db = get_db()
    course_id = request.form.get("course_id", "").strip()
    if is_supabase_enabled():
        sb_remove_course(str(current_user.user_id), course_id)
        flash("Removed course from saved list.", "success")
    else:
        rec = db.execute(
            select(SavedCourse).where(
                SavedCourse.user_id == current_user.user_id,
                SavedCourse.course_id == course_id,
            )
        ).scalar_one_or_none()
        if rec:
            db.delete(rec)
            db.commit()
            flash("Removed course from saved list.", "success")
    return redirect(safe_next_or_default(request.form.get("next"), url_for("student.my_courses")))


@student_bp.route("/my-future/careers")
@login_required
def my_careers():
    db = get_db()
    if is_supabase_enabled():
        rows = _enrich_saved_careers(db, sb_list_saved_careers(str(current_user.user_id)))
    else:
        rows = db.execute(
            select(Career, SavedCareer)
            .join(SavedCareer, SavedCareer.career_id == Career.career_id)
            .where(SavedCareer.user_id == current_user.user_id)
            .order_by(SavedCareer.saved_at.desc())
        ).all()
    return render_template("student/saved_careers.html", rows=rows)


@student_bp.route("/my-future/careers/save", methods=["POST"])
@login_required
@csrf_required
def save_career():
    db = get_db()
    career_id = request.form.get("career_id", "").strip()
    next_url = safe_next_or_default(request.form.get("next"), url_for("student.my_careers"))
    career = db.get(Career, career_id)
    if career:
        if is_supabase_enabled():
            sb_save_career(str(current_user.user_id), career)
            flash(f"Saved {career.title} to My Future Space.", "success")
        else:
            exists = db.execute(
                select(SavedCareer).where(
                    SavedCareer.user_id == current_user.user_id,
                    SavedCareer.career_id == career_id,
                )
            ).scalar_one_or_none()
            if not exists:
                db.add(
                    SavedCareer(
                        user_id=current_user.user_id,
                        career_id=career_id,
                        saved_at=utc_now_iso(),
                    )
                )
                db.commit()
                flash(f"Saved {career.title} to My Future Space.", "success")
    return redirect(next_url)


@student_bp.route("/my-future/careers/remove", methods=["POST"])
@login_required
@csrf_required
def remove_career():
    db = get_db()
    career_id = request.form.get("career_id", "").strip()
    if is_supabase_enabled():
        sb_remove_career(str(current_user.user_id), career_id)
        flash("Removed career from saved list.", "success")
    else:
        rec = db.execute(
            select(SavedCareer).where(
                SavedCareer.user_id == current_user.user_id,
                SavedCareer.career_id == career_id,
            )
        ).scalar_one_or_none()
        if rec:
            db.delete(rec)
            db.commit()
            flash("Removed career from saved list.", "success")
    return redirect(safe_next_or_default(request.form.get("next"), url_for("student.my_careers")))


@student_bp.route("/my-future/colleges")
@login_required
def my_colleges():
    from services.college_service import enrich_colleges

    db = get_db()
    if is_supabase_enabled():
        rows = _enrich_saved_colleges(db, sb_list_saved_colleges(str(current_user.user_id)))
    else:
        rows = db.execute(
            select(College, SavedCollege)
            .join(SavedCollege, SavedCollege.college_id == College.college_id)
            .where(SavedCollege.user_id == current_user.user_id)
            .order_by(SavedCollege.saved_at.desc())
        ).all()
    saved_items = enrich_colleges(db, [col for col, _ in rows]) if rows else []
    return render_template("student/saved_colleges.html", rows=rows, saved_items=saved_items)


@student_bp.route("/my-future/colleges/save", methods=["POST"])
@login_required
@csrf_required
def save_college():
    db = get_db()
    college_id = request.form.get("college_id", "").strip()
    next_url = safe_next_or_default(request.form.get("next"), url_for("student.my_colleges"))
    col = db.get(College, college_id)
    if col:
        saved_ok = False
        if is_supabase_enabled():
            sb_save_college(str(current_user.user_id), col, request.form.get("notes", "").strip() or None)
            flash(f"Saved {col.college_name} to My Future Space.", "success")
            saved_ok = True
        else:
            exists = db.execute(
                select(SavedCollege).where(
                    SavedCollege.user_id == current_user.user_id,
                    SavedCollege.college_id == college_id,
                )
            ).scalar_one_or_none()
            if not exists:
                db.add(
                    SavedCollege(
                        user_id=current_user.user_id,
                        college_id=college_id,
                        notes=request.form.get("notes", "").strip() or None,
                        saved_at=utc_now_iso(),
                    )
                )
                db.commit()
                flash(f"Saved {col.college_name} to My Future Space.", "success")
                saved_ok = True
        if saved_ok:
            session.setdefault("_ga_pending_events", []).append(
                {
                    "event": "save_college",
                    "params": {
                        "college_id": col.college_id,
                        "college_tier": col.collegentra_tier or "",
                    },
                }
            )
    return redirect(next_url)


@student_bp.route("/my-future/colleges/remove", methods=["POST"])
@login_required
@csrf_required
def remove_college():
    db = get_db()
    college_id = request.form.get("college_id", "").strip()
    if is_supabase_enabled():
        sb_remove_college(str(current_user.user_id), college_id)
        flash("Removed college from saved list.", "success")
    else:
        rec = db.execute(
            select(SavedCollege).where(
                SavedCollege.user_id == current_user.user_id,
                SavedCollege.college_id == college_id,
            )
        ).scalar_one_or_none()
        if rec:
            db.delete(rec)
            db.commit()
            flash("Removed college from saved list.", "success")
    return redirect(safe_next_or_default(request.form.get("next"), url_for("student.my_colleges")))


@student_bp.route("/my-future/comparisons")
@login_required
def my_comparisons():
    db = get_db()
    enriched = []
    if is_supabase_enabled():
        sb_sessions = sb_list_comparisons(str(current_user.user_id))
        all_cids = [it["college_id"] for cs in sb_sessions for it in cs.get("items", [])]
        found = db.execute(select(College).where(College.college_id.in_(all_cids))).scalars().all() if all_cids else []
        by_id = {c.college_id: c for c in found}
        for cs in sb_sessions:
            cols = []
            for it in cs.get("items", []):
                cid = it["college_id"]
                cols.append(
                    by_id.get(cid)
                    or SimpleNamespace(
                        college_id=cid,
                        slug=it.get("college_slug") or cid,
                        college_name=it.get("college_name") or cid,
                        state=None,
                    )
                )
            enriched.append(
                {
                    "session": SimpleNamespace(**cs),
                    "colleges": cols,
                    "weights": {},
                }
            )
    else:
        sessions = db.execute(
            select(ComparisonSession)
            .where(ComparisonSession.user_id == current_user.user_id)
            .order_by(ComparisonSession.created_at.desc())
        ).scalars().all()
        for cs in sessions:
            items = db.execute(
                select(College)
                .join(ComparisonItem, ComparisonItem.college_id == College.college_id)
                .where(ComparisonItem.comparison_id == cs.comparison_id)
                .order_by(ComparisonItem.position)
            ).scalars().all()
            enriched.append(
                {
                    "session": cs,
                    "colleges": items,
                    "weights": json.loads(cs.weights_json) if cs.weights_json else {},
                }
            )
    return render_template("student/saved_comparisons.html", comparisons=enriched)


@student_bp.route("/my-future/comparisons/<int:comparison_id>/delete", methods=["POST"])
@login_required
@csrf_required
def delete_comparison(comparison_id: int):
    db = get_db()
    if is_supabase_enabled():
        if not sb_delete_comparison(str(current_user.user_id), comparison_id):
            abort(404)
        flash("Saved comparison removed.", "success")
        return redirect(url_for("student.my_comparisons"))

    rec = db.execute(
        select(ComparisonSession).where(
            ComparisonSession.comparison_id == comparison_id,
            ComparisonSession.user_id == current_user.user_id,
        )
    ).scalar_one_or_none()
    if not rec:
        abort(404)
    db.delete(rec)
    db.commit()
    flash("Saved comparison removed.", "success")
    return redirect(url_for("student.my_comparisons"))


@student_bp.route("/my-future/applications", methods=["GET", "POST"])
@login_required
@csrf_required
def my_applications():
    db = get_db()
    if request.method == "POST":
        college_id = request.form.get("college_id", "").strip() or None
        college_name_custom = request.form.get("college_name_custom", "").strip() or None
        if college_id and not db.get(College, college_id):
            college_id = None
        if not college_id and not college_name_custom:
            flash("Enter or choose a college name to track.", "error")
        else:
            payload = {
                "college_id": college_id,
                "college_name_custom": college_name_custom,
                "course_name": request.form.get("course_name", "").strip() or None,
                "admission_route": request.form.get("admission_route", "").strip() or None,
                "status": request.form.get("status", "Researching").strip(),
                "deadline_date": request.form.get("deadline_date", "").strip() or None,
                "notes": request.form.get("notes", "").strip() or None,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            if is_supabase_enabled():
                sb_add_application(str(current_user.user_id), payload)
            else:
                db.add(ApplicationTracker(user_id=current_user.user_id, **payload))
                db.commit()
            flash("Application tracker entry added.", "success")
        return redirect(url_for("student.my_applications"))

    if is_supabase_enabled():
        apps = sb_list_applications(str(current_user.user_id))
    else:
        apps = db.execute(
            select(ApplicationTracker)
            .where(ApplicationTracker.user_id == current_user.user_id)
            .order_by(ApplicationTracker.updated_at.desc())
        ).scalars().all()
    colleges = db.execute(select(College).order_by(College.college_name)).scalars().all()
    col_map = {c.college_id: c for c in colleges}
    return render_template("student/applications.html", applications=apps, colleges=colleges, col_map=col_map)


@student_bp.route("/my-future/applications/update", methods=["POST"])
@login_required
@csrf_required
def update_application():
    db = get_db()
    app_id = request.form.get("application_id", type=int)
    if not app_id:
        abort(404)
    if is_supabase_enabled():
        ok = sb_update_application(
            str(current_user.user_id),
            app_id,
            request.form.get("status", "Researching").strip(),
            request.form.get("notes"),
        )
        if not ok:
            abort(404)
        flash("Application status updated.", "success")
        return redirect(url_for("student.my_applications"))

    rec = db.execute(
        select(ApplicationTracker).where(
            ApplicationTracker.application_id == app_id,
            ApplicationTracker.user_id == current_user.user_id,
        )
    ).scalar_one_or_none()
    if not rec:
        abort(404)
    rec.status = request.form.get("status", rec.status).strip()
    rec.notes = request.form.get("notes", rec.notes)
    rec.updated_at = utc_now_iso()
    db.commit()
    flash("Application status updated.", "success")
    return redirect(url_for("student.my_applications"))


@student_bp.route("/my-future/applications/delete", methods=["POST"])
@login_required
@csrf_required
def delete_application():
    db = get_db()
    app_id = request.form.get("application_id", type=int)
    if not app_id:
        abort(404)
    if is_supabase_enabled():
        if not sb_delete_application(str(current_user.user_id), app_id):
            abort(404)
        flash("Application entry deleted.", "success")
        return redirect(url_for("student.my_applications"))

    rec = db.execute(
        select(ApplicationTracker).where(
            ApplicationTracker.application_id == app_id,
            ApplicationTracker.user_id == current_user.user_id,
        )
    ).scalar_one_or_none()
    if not rec:
        abort(404)
    db.delete(rec)
    db.commit()
    flash("Application entry deleted.", "success")
    return redirect(url_for("student.my_applications"))


@student_bp.route("/my-future/profile", methods=["GET", "POST"])
@login_required
@csrf_required
def my_profile():
    db = get_db()
    states = db.execute(select(StateUT).order_by(StateUT.state_name)).scalars().all()

    if is_supabase_enabled():
        uid = str(current_user.user_id)
        profile = sb_get_profile(uid)
        pref = None

        if request.method == "POST":
            ok_phone, phone_val = validate_phone_number(request.form.get("phone_number", ""))
            if not ok_phone:
                flash(phone_val or "Invalid phone number.", "error")
                return redirect(url_for("student.my_profile"))
            new_name = request.form.get("full_name", "").strip() or current_user.full_name
            budget_raw = request.form.get("budget_max_annual", "").strip()
            try:
                budget_num = float(budget_raw) if budget_raw else None
            except ValueError:
                budget_num = None

            sb_upsert_profile(
                uid,
                {
                    "full_name": new_name,
                    "email": current_user.email,
                    "phone_number": phone_val,
                    "education_stage": request.form.get("education_stage", "").strip() or None,
                    "class_12_year": request.form.get("class_12_year", "").strip() or None,
                    "stream": request.form.get("stream", "").strip() or None,
                    "preferred_degree": request.form.get("preferred_degree", "").strip() or None,
                    "preferred_course": request.form.get("preferred_course", "").strip() or None,
                    "preferred_study_area": request.form.get("preferred_study_area", "").strip() or None,
                    "preferred_state": request.form.get("preferred_state", "").strip() or None,
                    "preferred_city": request.form.get("preferred_city", "").strip() or None,
                    "budget_max_annual": budget_num,
                    "college_preference": request.form.get("college_preference", "").strip() or None,
                    "hostel_preference": request.form.get("hostel_preference", "").strip() or None,
                    "entrance_situation": request.form.get("entrance_situation", "").strip() or None,
                    "priority_focus": request.form.get("priority_focus", "").strip() or None,
                },
            )
            flash("Your profile has been updated.", "success")
            return redirect(url_for("student.my_profile"))

        completion = compute_profile_completion(current_user, profile)
        return render_template(
            "student/profile.html",
            profile=profile,
            pref=pref,
            states=states,
            completion=completion,
        )

    user = db.get(User, current_user.user_id)
    profile = db.execute(
        select(StudentProfile).where(StudentProfile.user_id == current_user.user_id)
    ).scalar_one_or_none()
    pref = db.execute(
        select(StudentPreference).where(StudentPreference.user_id == current_user.user_id)
    ).scalar_one_or_none()

    if request.method == "POST":
        now = utc_now_iso()
        new_name = request.form.get("full_name", "").strip()
        if new_name:
            user.full_name = new_name
        ok_phone, phone_val = validate_phone_number(request.form.get("phone_number", ""))
        if not ok_phone:
            flash(phone_val or "Invalid phone number.", "error")
            return redirect(url_for("student.my_profile"))
        user.phone_number = phone_val
        user.updated_at = now

        if not profile:
            profile = StudentProfile(user_id=current_user.user_id, created_at=now)
            db.add(profile)
        profile.education_stage = request.form.get("education_stage", "").strip() or None
        profile.class_12_year = request.form.get("class_12_year", "").strip() or None
        profile.stream = request.form.get("stream", "").strip() or None
        profile.preferred_degree = request.form.get("preferred_degree", "").strip() or None
        profile.preferred_course = request.form.get("preferred_course", "").strip() or None
        profile.preferred_study_area = request.form.get("preferred_study_area", "").strip() or None
        profile.preferred_state = request.form.get("preferred_state", "").strip() or None
        profile.preferred_city = request.form.get("preferred_city", "").strip() or None
        budget_raw = request.form.get("budget_max_annual", "").strip()
        try:
            profile.budget_max_annual = float(budget_raw) if budget_raw else None
        except ValueError:
            profile.budget_max_annual = None
        profile.college_preference = request.form.get("college_preference", "").strip() or None
        profile.hostel_preference = request.form.get("hostel_preference", "").strip() or None
        profile.entrance_situation = request.form.get("entrance_situation", "").strip() or None
        profile.priority_focus = request.form.get("priority_focus", "").strip() or None
        profile.updated_at = now

        if not pref:
            pref = StudentPreference(user_id=current_user.user_id)
            db.add(pref)
        pref.weight_placements = request.form.get("weight_placements", type=int) or 25
        pref.weight_fees = request.form.get("weight_fees", type=int) or 25
        pref.weight_academics = request.form.get("weight_academics", type=int) or 20
        pref.weight_location = request.form.get("weight_location", type=int) or 15
        pref.weight_facilities = request.form.get("weight_facilities", type=int) or 15
        pref.updated_at = now

        db.commit()
        flash("Your profile and Decision Studio priorities have been updated.", "success")
        return redirect(url_for("student.my_profile"))

    completion = compute_profile_completion(user, profile)
    return render_template(
        "student/profile.html",
        profile=profile,
        pref=pref,
        states=states,
        completion=completion,
    )


@student_bp.route("/my-future/password", methods=["POST"])
@login_required
@csrf_required
def change_password():
    current_pw = request.form.get("current_password", "")
    new_pw = request.form.get("new_password", "")
    confirm_pw = request.form.get("confirm_password", "")

    if new_pw != confirm_pw:
        flash("New passwords do not match.", "error")
        return redirect(url_for("student.my_profile"))
    ok_pw, pw_msg = validate_password_strength(new_pw)
    if not ok_pw:
        flash(pw_msg, "error")
        return redirect(url_for("student.my_profile"))

    if is_supabase_enabled():
        verified_user, _err = sb_login_user(current_user.email, current_pw)
        if not verified_user:
            flash("Your current password is incorrect.", "error")
            return redirect(url_for("student.my_profile"))
        ok, msg = sb_update_password_with_session(new_pw)
        flash(msg, "success" if ok else "error")
        return redirect(url_for("student.my_profile"))

    db = get_db()
    user = db.get(User, current_user.user_id)
    if not user or not verify_password(user.password_hash, current_pw):
        flash("Your current password is incorrect.", "error")
        return redirect(url_for("student.my_profile"))

    user.password_hash = hash_password(new_pw)
    user.session_version = (user.session_version or 1) + 1
    user.updated_at = utc_now_iso()
    db.commit()
    login_user(user)
    flash("Your password has been changed safely.", "success")
    return redirect(url_for("student.my_profile"))


@student_bp.route("/my-future/delete-account", methods=["POST"])
@login_required
@csrf_required
def delete_account():
    confirm_pw = request.form.get("current_password", "")
    if is_supabase_enabled():
        verified_user, _err = sb_login_user(current_user.email, confirm_pw)
        if not verified_user:
            flash("Please enter your current password to confirm deleting your saved data.", "error")
            return redirect(url_for("student.my_profile"))
        sb_delete_all_user_data(str(current_user.user_id))
        sb_logout_user()
        logout_user()
        session.clear()
        flash("Your saved COLLEGENTRA data has been permanently removed and you have been signed out.", "info")
        return redirect(url_for("home.home"))

    db = get_db()
    user = db.get(User, current_user.user_id)
    if not user or not verify_password(user.password_hash, confirm_pw):
        flash("Please enter your current password to confirm account deletion.", "error")
        return redirect(url_for("student.my_profile"))

    db.delete(user)
    db.commit()
    logout_user()
    session.clear()
    flash("Your COLLEGENTRA account and saved personal data have been permanently deleted.", "info")
    return redirect(url_for("home.home"))
