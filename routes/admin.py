"""Administrator-only data synchronisation routes (/admin/sync)."""
from __future__ import annotations

import json
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, select

from models.college import Campus, College, DataUpdate, EntranceExam, FeeRecord, Scholarship
from models.course import CollegeCourse
from models.support import (
    FeatureSuggestion,
    FeedbackSubmission,
    PlatformAnnouncement,
    PublicReview,
    SupportRequest,
)
from routes import csrf_required, get_db
from services.excel_sync import sync_workbook
from services.google_sheets_sync import DEFAULT_GOOGLE_SHEET_GIDS, is_sync_in_progress, sync_google_sheets
from services.public_sheets_gateway import (
    get_freshness_status,
    invalidate_live_cache,
    maybe_auto_refresh_from_sheets,
)
from services.supabase_client import (
    is_supabase_enabled,
    sb_list_feedback_submissions,
    sb_update_feedback_submission,
)
from services.support_service import (
    ANNOUNCEMENT_CATEGORIES,
    FEEDBACK_STATUSES,
    SUGGESTION_STATUSES,
    VISITOR_ROLES,
    build_feedback_inbox,
    create_announcement,
    moderate_review,
    update_feedback_submission,
    update_suggestion_status,
)

admin_bp = Blueprint("admin", __name__)


def _require_admin() -> None:
    if not current_user.is_authenticated or getattr(current_user, "role", "") != "admin":
        abort(403)


@admin_bp.route("/admin/sync")
@login_required
def sync_dashboard():
    _require_admin()
    db = get_db()
    updates = list(
        db.execute(select(DataUpdate).order_by(DataUpdate.update_id.desc()).limit(15))
        .scalars()
        .all()
    )
    last_success = db.execute(
        select(DataUpdate)
        .where(DataUpdate.status == "success")
        .order_by(DataUpdate.update_id.desc())
        .limit(1)
    ).scalar_one_or_none()

    last_attempt = updates[0] if updates else None

    counts = {
        "colleges": db.execute(select(func.count(College.college_id))).scalar() or 0,
        "campuses": db.execute(select(func.count(Campus.campus_id))).scalar() or 0,
        "programmes": db.execute(select(func.count(CollegeCourse.college_course_id))).scalar() or 0,
        "fees": db.execute(select(func.count(FeeRecord.fee_id))).scalar() or 0,
        "exams": db.execute(select(func.count(EntranceExam.exam_id))).scalar() or 0,
        "scholarships": db.execute(select(func.count(Scholarship.scholarship_id))).scalar() or 0,
    }

    db_path_str = str(current_app.config.get("DATABASE_PATH", ""))
    is_ephemeral_db = bool(current_app.config.get("IS_VERCEL") or "/tmp" in db_path_str or "\\tmp" in db_path_str)

    reports_dir = Path(current_app.config["SYNC_REPORTS_DIR"])
    report_path = reports_dir / "sync_report.txt"
    errors_xlsx_path = reports_dir / "sync_errors.xlsx"
    status_json_path = reports_dir / "google_sheet_status.json"
    report_preview = report_path.read_text(encoding="utf-8") if report_path.exists() else ""
    sheet_status = {}
    if status_json_path.exists():
        try:
            sheet_status = json.loads(status_json_path.read_text(encoding="utf-8"))
        except Exception:
            sheet_status = {}

    excel_path = Path(current_app.config["EXCEL_MASTER_PATH"])
    fallback_excel = Path(current_app.config["BASE_DIR"]) / "data" / "templates" / "COLLEGENTRA_ALL_INDIA_COMPLETE_DATABASE.xlsx"

    return render_template(
        "admin/sync.html",
        updates=updates,
        last_success=last_success,
        last_attempt=last_attempt,
        counts=counts,
        is_ephemeral_db=is_ephemeral_db,
        report_preview=report_preview,
        has_report=report_path.exists(),
        has_errors_xlsx=errors_xlsx_path.exists(),
        sheet_status=sheet_status,
        freshness_meta=get_freshness_status(db_manager=current_app.extensions["db_manager"], reports_dir=reports_dir),
        sync_in_progress=is_sync_in_progress(),
        spreadsheet_id=current_app.config.get("GOOGLE_SHEETS_ID") or current_app.config.get("GOOGLE_SHEETS_SPREADSHEET_ID", ""),
        export_url=current_app.config.get("GOOGLE_SHEETS_EXPORT_URL", ""),
        spreadsheet_url=current_app.config.get("GOOGLE_SHEETS_URL", ""),
        tab_gids=DEFAULT_GOOGLE_SHEET_GIDS,
        excel_path=excel_path if excel_path.exists() else fallback_excel,
        excel_exists=excel_path.exists() or fallback_excel.exists(),
    )


@admin_bp.route("/admin/sync/report")
@login_required
def download_sync_report():
    _require_admin()
    report_path = Path(current_app.config["SYNC_REPORTS_DIR"]) / "sync_report.txt"
    if not report_path.exists():
        abort(404)
    return send_file(report_path, as_attachment=True, download_name="sync_report.txt", mimetype="text/plain")


@admin_bp.route("/admin/sync/errors")
@login_required
def download_sync_errors():
    _require_admin()
    errors_path = Path(current_app.config["SYNC_REPORTS_DIR"]) / "sync_errors.xlsx"
    if not errors_path.exists():
        abort(404)
    return send_file(
        errors_path,
        as_attachment=True,
        download_name="sync_errors.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@admin_bp.route("/admin/sync/run", methods=["POST"])
@login_required
@csrf_required
def run_manual_sync():
    _require_admin()
    if is_sync_in_progress():
        flash("A synchronization run is already in progress. Please wait for it to finish.", "error")
        return redirect(url_for("admin.sync_dashboard"))

    source = request.form.get("source", "google").strip().lower()
    mode = request.form.get("mode", "dry_run").strip().lower()
    dry_run = mode == "dry_run"

    db_manager = current_app.extensions["db_manager"]
    reports_dir = Path(current_app.config["SYNC_REPORTS_DIR"])
    backups_dir = Path(current_app.config["DB_BACKUPS_DIR"])

    if source == "live_gateway":
        spreadsheet_id = current_app.config.get("GOOGLE_SHEETS_ID") or current_app.config["GOOGLE_SHEETS_SPREADSHEET_ID"]
        res = maybe_auto_refresh_from_sheets(
            db_manager=db_manager,
            reports_dir=reports_dir,
            backups_dir=backups_dir,
            spreadsheet_id=spreadsheet_id,
            timeout=current_app.config.get("SYNC_TIMEOUT_SECONDS", 20),
            ttl_seconds=current_app.config.get("AUTO_REFRESH_SECONDS", 300),
            force=True,
        )
        if not res.get("stale_fallback"):
            current_app.extensions.pop("public_home_cache", None)
            invalidate_live_cache(reports_dir)
            flash(f"[REFRESHED v{res.get('version')}] {res.get('latest_result')}", "success")
        else:
            flash(f"[FALLBACK KEPT] {res.get('latest_result')}", "error")
        return redirect(url_for("admin.sync_dashboard"))

    if source == "excel":
        candidate = Path(current_app.config["EXCEL_MASTER_PATH"])
        if not candidate.exists():
            alt = Path(current_app.config["BASE_DIR"]) / "data" / "templates" / "COLLEGENTRA_ALL_INDIA_COMPLETE_DATABASE.xlsx"
            if alt.exists():
                candidate = alt
        if not candidate.exists():
            flash("Master Excel file was not found in data/. Place the file or use Google Sheets sync.", "error")
            return redirect(url_for("admin.sync_dashboard"))
        summary = sync_workbook(
            workbook_path=candidate,
            db_manager=db_manager,
            reports_dir=reports_dir,
            backups_dir=backups_dir,
            dry_run=dry_run,
        )
    else:
        spreadsheet_id = current_app.config.get("GOOGLE_SHEETS_ID") or current_app.config["GOOGLE_SHEETS_SPREADSHEET_ID"]
        summary = sync_google_sheets(
            spreadsheet_id=spreadsheet_id,
            db_manager=db_manager,
            reports_dir=reports_dir,
            backups_dir=backups_dir,
            dry_run=dry_run,
            timeout=current_app.config.get("SYNC_TIMEOUT_SECONDS") or current_app.config.get("GOOGLE_SHEETS_TIMEOUT_SECONDS", 60),
            export_url=current_app.config.get("GOOGLE_SHEETS_EXPORT_URL"),
        )

    if summary.status == "success":
        current_app.extensions.pop("public_home_cache", None)
        invalidate_live_cache(reports_dir)
    cat = "success" if summary.status in {"success", "dry_run"} else "error"
    flash(f"[{summary.status.upper()}] {summary.message}", cat)
    return redirect(url_for("admin.sync_dashboard"))


@admin_bp.route("/admin/feedback")
@login_required
def feedback_inbox_redirect():
    _require_admin()
    return redirect(url_for("admin.support_console", **request.args.to_dict(flat=True)) + "#feedback-inbox")


@admin_bp.route("/admin/support")
@login_required
def support_console():
    _require_admin()
    db = get_db()
    requests_list = list(
        db.execute(select(SupportRequest).order_by(SupportRequest.request_id.desc()).limit(50))
        .scalars()
        .all()
    )

    fb_filters = {
        "q": request.args.get("fb_q", "").strip(),
        "role": request.args.get("fb_role", "").strip(),
        "rating": request.args.get("fb_rating", "").strip(),
        "anon": request.args.get("fb_anon", "").strip(),
        "status": request.args.get("fb_status", "").strip(),
        "date_from": request.args.get("fb_from", "").strip(),
        "date_to": request.args.get("fb_to", "").strip(),
        "sort": request.args.get("fb_sort", "newest").strip().lower() or "newest",
        "page": request.args.get("fb_page", 1, type=int) or 1,
    }

    feedback_load_error = None
    if is_supabase_enabled():
        raw_feedback, sb_err = sb_list_feedback_submissions()
        if sb_err or raw_feedback is None:
            feedback_load_error = sb_err or "Could not load feedback from Supabase."
            raw_feedback = []
    else:
        raw_feedback = list(
            db.execute(select(FeedbackSubmission).order_by(FeedbackSubmission.feedback_id.desc()))
            .scalars()
            .all()
        )

    feedback_inbox = build_feedback_inbox(
        raw_feedback,
        q=fb_filters["q"],
        role=fb_filters["role"],
        rating=fb_filters["rating"],
        anon=fb_filters["anon"],
        status=fb_filters["status"],
        date_from=fb_filters["date_from"],
        date_to=fb_filters["date_to"],
        sort=fb_filters["sort"],
        page=fb_filters["page"],
        per_page=10,
    )

    reviews_list = list(
        db.execute(select(PublicReview).order_by(PublicReview.review_id.desc()).limit(50))
        .scalars()
        .all()
    )
    suggestions_list = list(
        db.execute(select(FeatureSuggestion).order_by(FeatureSuggestion.suggestion_id.desc()).limit(50))
        .scalars()
        .all()
    )
    announcements_list = list(
        db.execute(select(PlatformAnnouncement).order_by(PlatformAnnouncement.announcement_id.desc()).limit(50))
        .scalars()
        .all()
    )
    return render_template(
        "admin/support.html",
        support_requests=requests_list,
        feedback_inbox=feedback_inbox,
        feedback_list=feedback_inbox["entries"],
        feedback_filters=fb_filters,
        feedback_statuses=FEEDBACK_STATUSES,
        feedback_visitor_roles=VISITOR_ROLES,
        feedback_load_error=feedback_load_error,
        feedback_storage="Supabase Postgres (Durable)" if is_supabase_enabled() else "Local SQLite",
        reviews=reviews_list,
        suggestions=suggestions_list,
        announcements=announcements_list,
        suggestion_statuses=SUGGESTION_STATUSES,
        announcement_categories=ANNOUNCEMENT_CATEGORIES,
    )


@admin_bp.route("/admin/feedback/<int:feedback_id>/update", methods=["POST"])
@login_required
@csrf_required
def admin_update_feedback(feedback_id: int):
    _require_admin()
    status = request.form.get("status", "").strip()
    admin_notes = (request.form.get("admin_notes") or "").strip()[:2000]
    if status not in FEEDBACK_STATUSES:
        flash("Invalid feedback status selected.", "error")
    elif is_supabase_enabled():
        ok, err = sb_update_feedback_submission(
            feedback_id,
            status=status,
            admin_notes=admin_notes or None,
        )
        if ok:
            flash(f"Feedback #{feedback_id} updated to '{status}'.", "success")
        else:
            flash(err or "Could not update feedback submission.", "error")
    else:
        db = get_db()
        ok, err = update_feedback_submission(
            db,
            feedback_id,
            status=status,
            admin_notes=admin_notes,
        )
        if ok:
            flash(f"Feedback #{feedback_id} updated to '{status}'.", "success")
        else:
            flash(err or "Could not update feedback submission.", "error")

    redirect_params = {
        k: request.form.get(k, "").strip()
        for k in ("fb_q", "fb_role", "fb_rating", "fb_anon", "fb_status", "fb_from", "fb_to", "fb_sort", "fb_page")
        if request.form.get(k, "").strip()
    }
    return redirect(url_for("admin.support_console", **redirect_params) + "#feedback-inbox")


@admin_bp.route("/admin/support/request/<int:request_id>/status", methods=["POST"])
@login_required
@csrf_required
def update_support_request_status(request_id: int):
    _require_admin()
    db = get_db()
    rec = db.get(SupportRequest, request_id)
    if rec:
        new_status = request.form.get("status", "Reviewed").strip()
        if new_status in {"New", "Reviewed", "Responded", "Resolved"}:
            rec.status = new_status
        rec.admin_notes = (request.form.get("admin_notes") or "").strip()[:1000] or None
        from datetime import datetime, timezone
        rec.updated_at = datetime.now(timezone.utc).isoformat()
        db.commit()
        flash("Support request updated.", "success")
    return redirect(url_for("admin.support_console"))


@admin_bp.route("/admin/reviews/<int:review_id>/moderate", methods=["POST"])
@login_required
@csrf_required
def admin_moderate_review(review_id: int):
    _require_admin()
    db = get_db()
    action = request.form.get("action", "").strip().lower()
    if moderate_review(db, review_id, action, current_user.user_id):
        flash(f"Review #{review_id} marked '{action}'.", "success")
    else:
        flash("Invalid moderation action or review not found.", "error")
    return redirect(url_for("admin.support_console"))


@admin_bp.route("/admin/suggestions/<int:suggestion_id>/status", methods=["POST"])
@login_required
@csrf_required
def admin_update_suggestion(suggestion_id: int):
    _require_admin()
    db = get_db()
    status = request.form.get("status", "").strip()
    notes = request.form.get("admin_notes", "")
    if update_suggestion_status(db, suggestion_id, status, notes):
        flash(f"Suggestion #{suggestion_id} updated to '{status}'.", "success")
    else:
        flash("Could not update suggestion status.", "error")
    return redirect(url_for("admin.support_console"))


@admin_bp.route("/admin/announcements/create", methods=["POST"])
@login_required
@csrf_required
def admin_create_announcement():
    _require_admin()
    db = get_db()
    ann, err = create_announcement(
        db,
        title=request.form.get("title", ""),
        description=request.form.get("description", ""),
        category=request.form.get("category", ""),
        optional_link=request.form.get("optional_link", ""),
        published_date=request.form.get("published_date", ""),
        publication_status=request.form.get("publication_status", "published"),
        admin_user_id=current_user.user_id,
    )
    if err or not ann:
        flash(err or "Could not create announcement.", "error")
    else:
        flash(f"Announcement '{ann.title}' saved ({ann.publication_status}).", "success")
    return redirect(url_for("admin.support_console"))


@admin_bp.route("/admin/announcements/<int:announcement_id>/status", methods=["POST"])
@login_required
@csrf_required
def admin_toggle_announcement(announcement_id: int):
    _require_admin()
    db = get_db()
    ann = db.get(PlatformAnnouncement, announcement_id)
    new_status = request.form.get("publication_status", "").strip()
    if ann and new_status in {"draft", "published", "archived"}:
        from datetime import datetime, timezone
        ann.publication_status = new_status
        if new_status == "published" and not ann.published_date:
            ann.published_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        ann.updated_at = datetime.now(timezone.utc).isoformat()
        db.commit()
        flash(f"Announcement #{announcement_id} updated to {new_status}.", "success")
    return redirect(url_for("admin.support_console"))
