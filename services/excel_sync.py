"""Transaction-safe Excel-to-SQLite synchronization engine for COLLEGENTRA."""
from __future__ import annotations

import csv
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from sqlalchemy import delete, select, update

from database.db import DatabaseManager
from models.career import Career, CourseCareer
from models.college import (
    Accreditation,
    AdmissionRoute,
    Campus,
    College,
    CutoffRecord,
    DataUpdate,
    Department,
    EligibilityRule,
    EntranceExam,
    Facility,
    FeeRecord,
    HostelCost,
    PlacementReport,
    Recruiter,
    Scholarship,
    Source,
    StateUT,
    University,
    VerificationRecord,
)
from models.course import (
    Branch,
    CollegeCourse,
    Course,
    CourseEligibility,
    CourseFamily,
    CourseRelationship,
    Curriculum,
    Degree,
    LearningModule,
    Specialization,
    Subject,
)
from services.excel_validator import ExcelValidator, ValidationResult, slugify


@dataclass
class SyncSummary:
    batch_id: str
    status: str  # success / dry_run / report_only / failed / rolled_back
    workbook_path: Path
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    duplicate_count: int = 0
    missing_relationship_count: int = 0
    skipped_invalid: int = 0
    error_count: int = 0
    warning_count: int = 0
    total_worksheets: int = 0
    total_rows_read: int = 0
    potential_deletions: int = 0
    potential_deletion_details: dict[str, list[str]] = field(default_factory=dict)
    pruned_records: int = 0
    backup_path: Path | None = None
    report_txt_path: Path | None = None
    errors_xlsx_path: Path | None = None
    history_csv_path: Path | None = None
    per_sheet_counts: dict[str, dict[str, int]] = field(default_factory=dict)
    message: str = ""
    validation: ValidationResult | None = None


SHEET_TO_MODEL = {
    "States_UTs": (StateUT, "state_id"),
    "Sources": (Source, "source_id"),
    "Universities": (University, "university_id"),
    "Degrees": (Degree, "degree_id"),
    "Course_Families": (CourseFamily, "family_id"),
    "Courses": (Course, "course_id"),
    "Specializations": (Specialization, "specialization_id"),
    "Course_Relationships": (CourseRelationship, "rel_id"),
    "Learning_Modules": (LearningModule, "module_id"),
    "Course_Eligibility": (CourseEligibility, "course_elig_id"),
    "Branches": (Branch, "branch_id"),
    "Careers": (Career, "career_id"),
    "Course_Careers": (CourseCareer, "course_career_id"),
    "Entrance_Exams": (EntranceExam, "exam_id"),
    "Colleges": (College, "college_id"),
    "Campuses": (Campus, "campus_id"),
    "Departments": (Department, "department_id"),
    "College_Courses": (CollegeCourse, "college_course_id"),
    "Admission_Routes": (AdmissionRoute, "route_id"),
    "Cutoffs": (CutoffRecord, "cutoff_id"),
    "Eligibility": (EligibilityRule, "eligibility_id"),
    "Fees": (FeeRecord, "fee_id"),
    "Hostel": (HostelCost, "hostel_id"),
    "Placements": (PlacementReport, "placement_id"),
    "Recruiters": (Recruiter, "recruiter_id"),
    "Facilities": (Facility, "facility_id"),
    "Accreditations": (Accreditation, "accreditation_id"),
    "Scholarships": (Scholarship, "scholarship_id"),
    "Subjects": (Subject, "subject_id"),
    "Curricula": (Curriculum, "curriculum_id"),
    "Verification_Log": (VerificationRecord, "verification_id"),
}

SYNC_ORDER = [
    "States_UTs",
    "Sources",
    "Universities",
    "Degrees",
    "Course_Families",
    "Courses",
    "Specializations",
    "Course_Relationships",
    "Learning_Modules",
    "Course_Eligibility",
    "Branches",
    "Careers",
    "Course_Careers",
    "Entrance_Exams",
    "Colleges",
    "Campuses",
    "Departments",
    "College_Courses",
    "Admission_Routes",
    "Cutoffs",
    "Eligibility",
    "Fees",
    "Hostel",
    "Placements",
    "Recruiters",
    "Facilities",
    "Accreditations",
    "Scholarships",
    "Subjects",
    "Curricula",
    "Verification_Log",
]


def _collect_existing_ids_and_relations(
    db_manager: DatabaseManager,
) -> tuple[dict[str, set[str]], dict[str, Any]]:
    existing: dict[str, set[str]] = {}
    relations: dict[str, Any] = {
        "state_id_to_name": {},
        "programme_to_college": {},
        "programme_to_name": {},
        "college_id_to_state": {},
        "colleges_meta": {},
    }
    with db_manager.session() as session:
        for sheet, (model_cls, pk_attr) in SHEET_TO_MODEL.items():
            pk_col = getattr(model_cls, pk_attr)
            rows = session.execute(select(pk_col)).scalars().all()
            existing[sheet] = {str(r) for r in rows if r is not None}

        for st in session.execute(select(StateUT.state_id, StateUT.state_name)).all():
            if st[0] and st[1]:
                relations["state_id_to_name"][st[0]] = st[1]
        for cc in session.execute(
            select(CollegeCourse.college_course_id, CollegeCourse.college_id, CollegeCourse.course_name)
        ).all():
            if cc[0] and cc[1]:
                relations["programme_to_college"][cc[0]] = cc[1]
            if cc[0] and cc[2]:
                relations["programme_to_name"][cc[0]] = cc[2]
        for col in session.execute(select(College)).scalars().all():
            if col.college_id:
                if col.state:
                    relations["college_id_to_state"][col.college_id] = col.state
                relations["colleges_meta"][col.college_id] = {
                    "college_id": col.college_id,
                    "college_name": col.college_name,
                    "short_name": col.short_name,
                    "institution_type": col.institution_type,
                    "management_type": col.management_type,
                    "state": col.state,
                    "district": col.district,
                    "city": col.city,
                    "official_website": col.official_website,
                    "collegentra_tier": col.collegentra_tier,
                    "hostel_available": col.hostel_available,
                }
    return existing, relations


def _write_sync_reports(
    summary: SyncSummary,
    validation: ValidationResult,
    reports_dir: Path,
) -> tuple[Path, Path, Path]:
    reports_dir.mkdir(parents=True, exist_ok=True)
    txt_path = reports_dir / "sync_report.txt"
    xlsx_path = reports_dir / "sync_errors.xlsx"
    csv_path = reports_dir / "sync_history.csv"

    # 1. Human-readable sync_report.txt
    lines = [
        "============================================================",
        "COLLEGENTRA EXCEL SYNCHRONIZATION REPORT",
        "============================================================",
        f"Batch ID      : {summary.batch_id}",
        f"Timestamp UTC : {datetime.now(timezone.utc).isoformat()}",
        f"Workbook      : {summary.workbook_path}",
        f"Status        : {summary.status}",
        f"Backup        : {summary.backup_path or 'None (dry-run / no prior DB)'}",
        f"Worksheets    : {summary.total_worksheets}",
        f"Rows Read     : {summary.total_rows_read}",
        f"Inserted      : {summary.inserted}",
        f"Updated       : {summary.updated}",
        f"Unchanged     : {summary.unchanged}",
        f"Potential Del : {summary.potential_deletions}",
        f"Pruned Stale  : {summary.pruned_records}",
        f"Duplicates    : {summary.duplicate_count}",
        f"Missing FKs   : {summary.missing_relationship_count}",
        f"Skipped (Err) : {summary.skipped_invalid}",
        f"Errors        : {summary.error_count}",
        f"Warnings      : {summary.warning_count}",
        f"Message       : {summary.message}",
        "",
        "--- Sheet Mappings ---",
    ]
    for raw, canonical in validation.sheet_mappings.items():
        lines.append(f"  {raw} -> {canonical}")
    if validation.skipped_info_sheets:
        lines.append(f"  Info/guide sheets skipped: {', '.join(validation.skipped_info_sheets)}")
    if validation.unmapped_sheets:
        lines.append(f"  Unmapped sheets: {', '.join(validation.unmapped_sheets)}")

    if summary.potential_deletion_details:
        lines.append("")
        lines.append("--- Potential Deletions (Database rows absent from incoming sheet; preserved safely) ---")
        for sheet_name, stale_list in summary.potential_deletion_details.items():
            preview = ", ".join(stale_list[:15])
            suffix = f" ... (+{len(stale_list) - 15} more)" if len(stale_list) > 15 else ""
            lines.append(f"  {sheet_name:18s} count={len(stale_list)} ids=[{preview}{suffix}]")

    if validation.unmapped_columns:
        lines.append("")
        lines.append("--- Unmapped Columns (preserved in metadata where applicable) ---")
        for sheet, cols in validation.unmapped_columns.items():
            lines.append(f"  {sheet}: {', '.join(cols)}")

    lines.append("")
    lines.append("--- Per-Sheet Row Counts ---")
    for sheet, counts in summary.per_sheet_counts.items():
        lines.append(
            f"  {sheet:18s} valid={counts.get('valid',0)} inserted={counts.get('inserted',0)} "
            f"updated={counts.get('updated',0)} unchanged={counts.get('unchanged',0)} invalid={counts.get('invalid',0)}"
        )

    lines.append("")
    lines.append("--- Validation Issues ---")
    if not validation.issues:
        lines.append("  No errors or warnings.")
    else:
        for issue in validation.issues:
            lines.append(
                f"  [{issue.severity}] {issue.sheet} row={issue.row_number or '-'} "
                f"id={issue.record_id or '-'} field={issue.field or '-'}: {issue.message}"
            )

    txt_path.write_text("\n".join(lines), encoding="utf-8")

    # 2. sync_errors.xlsx
    wb = Workbook()
    ws = wb.active
    ws.title = "Validation_Issues"
    ws.append(["severity", "sheet", "row_number", "record_id", "field", "message"])
    for issue in validation.issues:
        ws.append(
            [
                issue.severity,
                issue.sheet,
                issue.row_number,
                issue.record_id,
                issue.field,
                issue.message,
            ]
        )
    wb.save(xlsx_path)

    # 3. sync_history.csv (append)
    write_header = not csv_path.exists()
    with csv_path.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        if write_header:
            writer.writerow(
                [
                    "timestamp_utc",
                    "batch_id",
                    "status",
                    "workbook",
                    "inserted",
                    "updated",
                    "skipped_invalid",
                    "error_count",
                    "warning_count",
                ]
            )
        writer.writerow(
            [
                datetime.now(timezone.utc).isoformat(),
                summary.batch_id,
                summary.status,
                str(summary.workbook_path),
                summary.inserted,
                summary.updated,
                summary.skipped_invalid,
                summary.error_count,
                summary.warning_count,
            ]
        )

    return txt_path, xlsx_path, csv_path


def _inspect_or_apply_row(
    model_cls: Any,
    pk_attr: str,
    row: dict[str, Any],
    sheet: str,
    session: Any,
    apply_changes: bool = True,
) -> tuple[bool, bool, bool]:
    """Compare or upsert a single validated row. Returns (inserted, updated, unchanged)."""
    pk_val = row[pk_attr]
    instance = session.get(model_cls, pk_val)
    if instance is None and sheet == "States_UTs" and row.get("state_name"):
        # Match pre-seeded state rows (e.g. STATE-AP vs ST-AP) by unique state_name
        from sqlalchemy import func

        instance = session.execute(
            select(StateUT).where(func.lower(StateUT.state_name) == row["state_name"].lower())
        ).scalar_one_or_none()
    is_new = instance is None
    if is_new:
        if not apply_changes:
            return True, False, False
        instance = model_cls(**{pk_attr: pk_val})

    valid_cols = {c.key for c in model_cls.__table__.columns}
    changed = is_new

    for key, val in row.items():
        if key.startswith("__") or key == pk_attr or key not in valid_cols:
            continue
        # Never overwrite valid database values with blank incoming cells
        if val is None:
            continue
        current_val = getattr(instance, key, None)
        if current_val != val:
            changed = True
            if apply_changes:
                setattr(instance, key, val)

    if sheet == "Colleges":
        if apply_changes:
            if not getattr(instance, "slug", None):
                instance.slug = slugify(f"{instance.college_name}-{instance.college_id}")
            if not getattr(instance, "verification_status", None):
                instance.verification_status = "Awaiting verification"
        if "__extra_meta__" in row:
            serialized_meta = json.dumps(row["__extra_meta__"], ensure_ascii=False)
            if getattr(instance, "extra_metadata_json", None) != serialized_meta:
                changed = True
                if apply_changes:
                    instance.extra_metadata_json = serialized_meta

    if sheet == "Courses" and apply_changes and not getattr(instance, "slug", None):
        instance.slug = slugify(f"{instance.course_name}-{instance.course_id}")
    if sheet == "Careers" and apply_changes and not getattr(instance, "slug", None):
        instance.slug = slugify(f"{instance.title}-{instance.career_id}")

    if is_new and apply_changes:
        session.add(instance)
    if is_new:
        return True, False, False
    if changed:
        return False, True, False
    return False, False, True


def _backfill_programme_tuition(session: Any) -> None:
    """Propagate lowest positive annual tuition from fee_records onto linked college_courses."""
    fee_rows = session.execute(
        select(FeeRecord.college_course_id, FeeRecord.tuition_fee_annual).where(
            FeeRecord.college_course_id.is_not(None),
            FeeRecord.tuition_fee_annual.is_not(None),
        )
    ).all()
    by_prog: dict[str, list[float]] = {}
    for cc_id, amount in fee_rows:
        if cc_id and amount is not None:
            by_prog.setdefault(cc_id, []).append(float(amount))
    for cc_id, amounts in by_prog.items():
        positives = [a for a in amounts if a > 0]
        target_fee = min(positives) if positives else min(amounts)
        cc_obj = session.get(CollegeCourse, cc_id)
        if cc_obj and cc_obj.tuition_fee != target_fee:
            cc_obj.tuition_fee = target_fee


PUBLIC_CATALOG_SHEETS_REVERSE = (
    "Verification_Log",
    "Scholarships",
    "Accreditations",
    "Placements",
    "Fees",
    "Cutoffs",
    "Admission_Routes",
    "College_Courses",
    "Campuses",
    "Colleges",
    "Entrance_Exams",
    "Sources",
)


def _compute_potential_deletions(
    session: Any,
    validation: ValidationResult,
) -> tuple[int, dict[str, list[str]]]:
    """Identify existing public-catalog rows missing from incoming normalized sheets without deleting them."""
    details: dict[str, list[str]] = {}
    total = 0
    for sheet in PUBLIC_CATALOG_SHEETS_REVERSE:
        rows = validation.normalized_sheets.get(sheet, [])
        if not rows or sheet not in SHEET_TO_MODEL:
            continue
        model_cls, pk_attr = SHEET_TO_MODEL[sheet]
        incoming_pks = {r[pk_attr] for r in rows if r.get(pk_attr) is not None}
        pk_col = getattr(model_cls, pk_attr)
        existing_pks = [str(x) for x in session.execute(select(pk_col)).scalars().all() if x is not None]
        stale = [pk for pk in existing_pks if pk not in incoming_pks]
        if stale:
            details[sheet] = stale
            total += len(stale)
    return total, details


def _prune_stale_public_records(session: Any, validation: ValidationResult) -> int:
    """Explicitly remove stale public college/reference rows after incoming rows are committed safely.

    Never deletes private user accounts, saved items, comparisons, support logs, or curriculum tables.
    """
    from models.user import ApplicationTracker, ComparisonItem, SavedCollege

    college_rows = validation.normalized_sheets.get("Colleges", [])
    if not college_rows:
        return 0

    incoming_colleges_by_name = {
        str(r.get("college_name") or "").strip().lower(): r["college_id"]
        for r in college_rows
        if r.get("college_name") and r.get("college_id")
    }
    incoming_college_ids = {r["college_id"] for r in college_rows if r.get("college_id")}
    existing_colleges = session.execute(select(College.college_id, College.college_name)).all()
    stale_college_ids = [cid for cid, _ in existing_colleges if cid not in incoming_college_ids]

    for old_cid, old_name in existing_colleges:
        if old_cid not in stale_college_ids:
            continue
        new_cid = incoming_colleges_by_name.get(str(old_name or "").strip().lower())
        if new_cid and new_cid != old_cid:
            # Remap user references where the institution name matches cleanly
            for saved in session.execute(
                select(SavedCollege).where(SavedCollege.college_id == old_cid)
            ).scalars().all():
                dup = session.execute(
                    select(SavedCollege).where(
                        SavedCollege.user_id == saved.user_id,
                        SavedCollege.college_id == new_cid,
                    )
                ).scalar_one_or_none()
                if dup is None:
                    saved.college_id = new_cid
            session.execute(
                update(ApplicationTracker)
                .where(ApplicationTracker.college_id == old_cid)
                .values(college_id=new_cid)
            )
            for item in session.execute(
                select(ComparisonItem).where(ComparisonItem.college_id == old_cid)
            ).scalars().all():
                dup_item = session.execute(
                    select(ComparisonItem).where(
                        ComparisonItem.comparison_id == item.comparison_id,
                        ComparisonItem.college_id == new_cid,
                    )
                ).scalar_one_or_none()
                if dup_item is None:
                    item.college_id = new_cid

    pruned = 0
    if stale_college_ids:
        for aux_model in (HostelCost, Facility, EligibilityRule, Recruiter):
            session.execute(delete(aux_model).where(aux_model.college_id.in_(stale_college_ids)))

    for sheet in PUBLIC_CATALOG_SHEETS_REVERSE:
        rows = validation.normalized_sheets.get(sheet, [])
        if not rows or sheet not in SHEET_TO_MODEL:
            continue
        model_cls, pk_attr = SHEET_TO_MODEL[sheet]
        incoming_pks = {r[pk_attr] for r in rows if r.get(pk_attr) is not None}
        pk_col = getattr(model_cls, pk_attr)
        res = session.execute(delete(model_cls).where(pk_col.not_in(incoming_pks)))
        pruned += int(res.rowcount or 0)
    return pruned


def _run_validated_sync(
    validation: ValidationResult,
    source_path: Path,
    db_manager: DatabaseManager,
    reports_dir: Path,
    backups_dir: Path,
    dry_run: bool = False,
    report_only: bool = False,
    strict: bool = False,
    force_rollback_test: bool = False,
    prune_stale_public: bool = False,
) -> SyncSummary:
    batch_id = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6]
    started_at = datetime.now(timezone.utc).isoformat()

    summary = SyncSummary(
        batch_id=batch_id,
        status="pending",
        workbook_path=source_path,
        duplicate_count=validation.duplicate_count,
        missing_relationship_count=validation.missing_relationship_count,
        error_count=len(validation.errors),
        warning_count=len(validation.warnings),
        total_worksheets=validation.total_worksheets,
        total_rows_read=validation.total_rows_read,
        validation=validation,
    )

    for sheet in SYNC_ORDER:
        valid_rows = validation.normalized_sheets.get(sheet, [])
        invalid_count = len(validation.invalid_row_keys.get(sheet, set()))
        if valid_rows or invalid_count:
            summary.per_sheet_counts[sheet] = {
                "valid": len(valid_rows),
                "inserted": 0,
                "updated": 0,
                "unchanged": 0,
                "invalid": invalid_count,
            }
            summary.skipped_invalid += invalid_count

    if validation.has_critical_structure_errors:
        summary.status = "failed"
        summary.message = "Critical workbook or schema error prevented synchronization."
    elif strict and validation.errors:
        summary.status = "rolled_back"
        summary.message = f"Strict mode aborted sync due to {len(validation.errors)} validation error(s)."
    elif report_only or dry_run:
        with db_manager.session() as preview_session:
            for sheet in SYNC_ORDER:
                rows = validation.normalized_sheets.get(sheet, [])
                if not rows:
                    continue
                model_cls, pk_attr = SHEET_TO_MODEL[sheet]
                for row in rows:
                    ins, upd, unc = _inspect_or_apply_row(
                        model_cls, pk_attr, row, sheet, preview_session, apply_changes=False
                    )
                    if ins:
                        summary.inserted += 1
                        summary.per_sheet_counts[sheet]["inserted"] += 1
                    elif upd:
                        summary.updated += 1
                        summary.per_sheet_counts[sheet]["updated"] += 1
                    elif unc:
                        summary.unchanged += 1
                        summary.per_sheet_counts[sheet]["unchanged"] += 1
            pot_del, pot_details = _compute_potential_deletions(preview_session, validation)
            summary.potential_deletions = pot_del
            summary.potential_deletion_details = pot_details
        summary.status = "report_only" if report_only else "dry_run"
        summary.message = (
            f"Dry run preview: {summary.inserted} new, {summary.updated} updated, "
            f"{summary.unchanged} unchanged, {summary.potential_deletions} potential deletions, "
            f"{summary.duplicate_count} duplicate, {summary.missing_relationship_count} missing relationship, "
            f"{summary.skipped_invalid} invalid skipped."
        )
    else:
        summary.backup_path = db_manager.backup(backups_dir, label="pre_sync")
        session = db_manager.session()
        try:
            for sheet in SYNC_ORDER:
                rows = validation.normalized_sheets.get(sheet, [])
                if not rows:
                    continue
                model_cls, pk_attr = SHEET_TO_MODEL[sheet]
                for row in rows:
                    ins, upd, unc = _inspect_or_apply_row(
                        model_cls, pk_attr, row, sheet, session, apply_changes=True
                    )
                    if ins:
                        summary.inserted += 1
                        summary.per_sheet_counts[sheet]["inserted"] += 1
                    elif upd:
                        summary.updated += 1
                        summary.per_sheet_counts[sheet]["updated"] += 1
                    elif unc:
                        summary.unchanged += 1
                        summary.per_sheet_counts[sheet]["unchanged"] += 1
                session.flush()

            _backfill_programme_tuition(session)

            if prune_stale_public:
                summary.pruned_records = _prune_stale_public_records(session, validation)
                session.flush()
            else:
                pot_del, pot_details = _compute_potential_deletions(session, validation)
                summary.potential_deletions = pot_del
                summary.potential_deletion_details = pot_details

            if force_rollback_test:
                raise RuntimeError("Simulated transaction failure for rollback verification.")

            session.commit()
            db_manager.rebuild_fts()
            summary.status = "success"
            prune_note = f", {summary.pruned_records} stale pruned" if prune_stale_public else ""
            summary.message = (
                f"Synchronized {summary.inserted} inserted, {summary.updated} updated, "
                f"{summary.unchanged} unchanged{prune_note}; {summary.skipped_invalid} invalid skipped."
            )
        except Exception as exc:
            session.rollback()
            summary.inserted = 0
            summary.updated = 0
            summary.unchanged = 0
            for counts in summary.per_sheet_counts.values():
                counts["inserted"] = 0
                counts["updated"] = 0
                counts["unchanged"] = 0
            summary.status = "rolled_back"
            summary.message = f"Transaction rolled back due to error: {exc}"
        finally:
            session.close()

    txt_path, xlsx_path, csv_path = _write_sync_reports(summary, validation, reports_dir)
    summary.report_txt_path = txt_path
    summary.errors_xlsx_path = xlsx_path
    summary.history_csv_path = csv_path

    with db_manager.session() as log_session:
        log_session.add(
            DataUpdate(
                batch_id=batch_id,
                started_at=started_at,
                completed_at=datetime.now(timezone.utc).isoformat(),
                source_file=str(source_path),
                status=summary.status,
                records_inserted=summary.inserted,
                records_updated=summary.updated,
                records_skipped=summary.skipped_invalid,
                error_count=summary.error_count,
                report_path=str(txt_path),
                summary=summary.message,
            )
        )
        log_session.commit()

    return summary


def sync_workbook(
    workbook_path: Path,
    db_manager: DatabaseManager,
    reports_dir: Path,
    backups_dir: Path,
    dry_run: bool = False,
    report_only: bool = False,
    strict: bool = False,
    force_rollback_test: bool = False,
    prune_stale_public: bool = False,
) -> SyncSummary:
    """Validate and synchronize a local Excel master workbook into SQLite safely."""
    db_manager.init_schema()
    existing_ids, existing_relations = _collect_existing_ids_and_relations(db_manager)
    validator = ExcelValidator(existing_ids=existing_ids, existing_relations=existing_relations)
    validation = validator.validate(workbook_path)
    return _run_validated_sync(
        validation=validation,
        source_path=workbook_path,
        db_manager=db_manager,
        reports_dir=reports_dir,
        backups_dir=backups_dir,
        dry_run=dry_run,
        report_only=report_only,
        strict=strict,
        force_rollback_test=force_rollback_test,
        prune_stale_public=prune_stale_public,
    )


def sync_frames(
    raw_frames: dict[str, Any],
    source_label: Path,
    db_manager: DatabaseManager,
    reports_dir: Path,
    backups_dir: Path,
    dry_run: bool = False,
    report_only: bool = False,
    strict: bool = False,
    prune_stale_public: bool = False,
) -> SyncSummary:
    """Validate and synchronize normalized DataFrames (e.g. from Google Sheets CSV export) into SQLite."""
    db_manager.init_schema()
    existing_ids, existing_relations = _collect_existing_ids_and_relations(db_manager)
    validator = ExcelValidator(existing_ids=existing_ids, existing_relations=existing_relations)
    validation = validator.validate_frames(raw_frames, source_path=source_label)
    return _run_validated_sync(
        validation=validation,
        source_path=source_label,
        db_manager=db_manager,
        reports_dir=reports_dir,
        backups_dir=backups_dir,
        dry_run=dry_run,
        report_only=report_only,
        strict=strict,
        prune_stale_public=prune_stale_public,
    )
