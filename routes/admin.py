"""Administrator-only data synchronisation routes (/admin/sync)."""
from __future__ import annotations

from pathlib import Path

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, select

from models.college import Campus, College, DataUpdate, EntranceExam, FeeRecord, Scholarship
from models.course import CollegeCourse
from routes import csrf_required, get_db
from services.excel_sync import sync_workbook
from services.google_sheets_sync import DEFAULT_GOOGLE_SHEET_GIDS, sync_google_sheets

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

    report_path = Path(current_app.config["SYNC_REPORTS_DIR"]) / "sync_report.txt"
    report_preview = report_path.read_text(encoding="utf-8") if report_path.exists() else ""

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
        spreadsheet_id=current_app.config.get("GOOGLE_SHEETS_SPREADSHEET_ID", ""),
        spreadsheet_url=current_app.config.get("GOOGLE_SHEETS_URL", ""),
        tab_gids=DEFAULT_GOOGLE_SHEET_GIDS,
        excel_path=excel_path if excel_path.exists() else fallback_excel,
        excel_exists=excel_path.exists() or fallback_excel.exists(),
    )


@admin_bp.route("/admin/sync/run", methods=["POST"])
@login_required
@csrf_required
def run_manual_sync():
    _require_admin()
    source = request.form.get("source", "google").strip().lower()
    mode = request.form.get("mode", "dry_run").strip().lower()
    dry_run = mode == "dry_run"

    db_manager = current_app.extensions["db_manager"]
    reports_dir = Path(current_app.config["SYNC_REPORTS_DIR"])
    backups_dir = Path(current_app.config["DB_BACKUPS_DIR"])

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
        summary = sync_google_sheets(
            spreadsheet_id=current_app.config["GOOGLE_SHEETS_SPREADSHEET_ID"],
            db_manager=db_manager,
            reports_dir=reports_dir,
            backups_dir=backups_dir,
            dry_run=dry_run,
            timeout=current_app.config.get("GOOGLE_SHEETS_TIMEOUT_SECONDS", 25),
        )

    cat = "success" if summary.status in {"success", "dry_run"} else "error"
    flash(f"[{summary.status.upper()}] {summary.message}", cat)
    return redirect(url_for("admin.sync_dashboard"))
