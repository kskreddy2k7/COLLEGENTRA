"""CLI entry point for COLLEGENTRA Excel and read-only Google Sheets synchronization."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import select

from config import Config
from database.db import DatabaseManager
from models.user import User
from services.excel_sync import sync_workbook
from services.excel_template import create_master_template
from services.google_sheets_sync import sync_google_sheets


def _resolve_default_workbook() -> Path:
    candidates = [
        Config.EXCEL_MASTER_PATH,
        Config.BASE_DIR / "data" / "COLLEGENTRA_ALL_INDIA_COMPLETE_DATABASE.xlsx",
        Config.BASE_DIR / "data" / "templates" / "COLLEGENTRA_ALL_INDIA_COMPLETE_DATABASE.xlsx",
        Config.EXCEL_FALLBACK_PATH,
    ]
    for path in candidates:
        if path.exists():
            return path
    return Config.EXCEL_MASTER_PATH


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="COLLEGENTRA Excel & Google Sheets Synchronization Tool")
    parser.add_argument(
        "--workbook",
        type=Path,
        default=None,
        help=f"Path to master Excel workbook (default: {Config.EXCEL_MASTER_PATH})",
    )
    parser.add_argument(
        "--google-sheets",
        action="store_true",
        help=f"Read-only sync from Google Sheets CSV export (ID: {Config.GOOGLE_SHEETS_SPREADSHEET_ID}).",
    )
    parser.add_argument(
        "--spreadsheet-id",
        type=str,
        default=Config.GOOGLE_SHEETS_SPREADSHEET_ID,
        help="Override Google Sheets Spreadsheet ID when using --google-sheets.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Validate and preview without modifying SQLite.")
    parser.add_argument("--report", action="store_true", help="Generate validation report only.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Abort and roll back entire import if any row has validation errors.",
    )
    parser.add_argument(
        "--create-template",
        action="store_true",
        help="Generate the empty master Excel template at data/templates/collegentra_master_template.xlsx.",
    )
    parser.add_argument(
        "--make-admin",
        type=str,
        default=None,
        help="Promote an existing registered account email to administrator for /admin/sync access.",
    )
    args = parser.parse_args(argv)

    if args.create_template:
        out = create_master_template(Config.EXCEL_TEMPLATE_PATH)
        print(f"Created COLLEGENTRA master Excel template at: {out}")
        return 0

    db_manager = DatabaseManager(Config.DATABASE_PATH)
    if args.make_admin:
        db_manager.init_schema()
        with db_manager.session() as session:
            user = session.execute(
                select(User).where(User.email == args.make_admin.strip().lower())
            ).scalar_one_or_none()
            if not user:
                print(f"[ERROR] No account found for email: {args.make_admin}")
                return 1
            user.role = "admin"
            session.commit()
            print(f"[OK] Promoted {user.full_name} ({user.email}) to administrator.")
            return 0

    if args.google_sheets:
        summary = sync_google_sheets(
            spreadsheet_id=args.spreadsheet_id,
            db_manager=db_manager,
            reports_dir=Config.SYNC_REPORTS_DIR,
            backups_dir=Config.DB_BACKUPS_DIR,
            dry_run=args.dry_run,
            report_only=args.report,
            strict=args.strict,
            timeout=Config.GOOGLE_SHEETS_TIMEOUT_SECONDS,
        )
    else:
        workbook_path = args.workbook or _resolve_default_workbook()
        if not workbook_path.exists():
            template_path = create_master_template(Config.EXCEL_TEMPLATE_PATH)
            print(f"[INFO] Master Excel workbook not found at: {workbook_path}")
            print(f"[INFO] An empty master Excel template is ready at: {template_path}")
            print(f"[ACTION] Place your workbook at {workbook_path} or run `python sync_excel.py --google-sheets`.")
            return 1

        summary = sync_workbook(
            workbook_path=workbook_path,
            db_manager=db_manager,
            reports_dir=Config.SYNC_REPORTS_DIR,
            backups_dir=Config.DB_BACKUPS_DIR,
            dry_run=args.dry_run,
            report_only=args.report,
            strict=args.strict,
        )

    print(f"Batch ID     : {summary.batch_id}")
    print(f"Status       : {summary.status}")
    print(f"New / Insert : {summary.inserted}")
    print(f"Updated      : {summary.updated}")
    print(f"Unchanged    : {summary.unchanged}")
    print(f"Duplicates   : {summary.duplicate_count}")
    print(f"Missing FKs  : {summary.missing_relationship_count}")
    print(f"Skipped(Err) : {summary.skipped_invalid}")
    print(f"Errors       : {summary.error_count} | Warnings: {summary.warning_count}")
    print(f"Message      : {summary.message}")
    print(f"Report       : {summary.report_txt_path}")
    print(f"Issues       : {summary.errors_xlsx_path}")
    return 0 if summary.status in {"success", "dry_run", "report_only"} else 1


if __name__ == "__main__":
    sys.exit(main())
