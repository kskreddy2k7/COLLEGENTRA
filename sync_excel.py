"""CLI entry point for COLLEGENTRA Google Sheets & Excel synchronization."""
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="COLLEGENTRA Google Sheets & Excel Synchronization Tool")
    parser.add_argument(
        "--workbook",
        type=Path,
        default=None,
        help="Optional local Excel workbook path (defaults to public Google Sheets XLSX export).",
    )
    parser.add_argument(
        "--google-sheets",
        action="store_true",
        help=f"Explicitly sync from Google Sheets public XLSX export (ID: {Config.GOOGLE_SHEETS_ID}).",
    )
    parser.add_argument(
        "--spreadsheet-id",
        type=str,
        default=Config.GOOGLE_SHEETS_ID,
        help="Override Google Sheets Spreadsheet ID.",
    )
    parser.add_argument(
        "--export-url",
        type=str,
        default=None,
        help="Override Google Sheets XLSX export URL.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Download, validate, and preview without modifying SQLite.")
    parser.add_argument("--report", action="store_true", help="Generate validation report only.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Abort and roll back entire import if any row has validation errors.",
    )
    parser.add_argument(
        "--prune-stale-public",
        action="store_true",
        help="Explicitly remove stale public college/reference rows missing from the synced workbook (preserves all user data).",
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

    if args.workbook and not args.google_sheets:
        workbook_path = args.workbook
        if not workbook_path.exists():
            print(f"[ERROR] Local workbook not found at: {workbook_path}")
            return 1
        summary = sync_workbook(
            workbook_path=workbook_path,
            db_manager=db_manager,
            reports_dir=Config.SYNC_REPORTS_DIR,
            backups_dir=Config.DB_BACKUPS_DIR,
            dry_run=args.dry_run,
            report_only=args.report,
            strict=args.strict,
            prune_stale_public=args.prune_stale_public,
        )
    else:
        resolved_id = (args.spreadsheet_id or Config.GOOGLE_SHEETS_ID).strip()
        resolved_export_url = (
            args.export_url.strip()
            if args.export_url
            else (
                Config.GOOGLE_SHEETS_EXPORT_URL
                if resolved_id == Config.GOOGLE_SHEETS_ID
                else f"https://docs.google.com/spreadsheets/d/{resolved_id}/export?format=xlsx"
            )
        )
        summary = sync_google_sheets(
            spreadsheet_id=resolved_id,
            db_manager=db_manager,
            reports_dir=Config.SYNC_REPORTS_DIR,
            backups_dir=Config.DB_BACKUPS_DIR,
            dry_run=args.dry_run,
            report_only=args.report,
            strict=args.strict,
            timeout=Config.SYNC_TIMEOUT_SECONDS,
            export_url=resolved_export_url,
            prune_stale_public=args.prune_stale_public,
        )

    print(f"Batch ID      : {summary.batch_id}")
    print(f"Status        : {summary.status}")
    print(f"Worksheets    : {summary.total_worksheets}")
    print(f"Rows Read     : {summary.total_rows_read}")
    print(f"New / Insert  : {summary.inserted}")
    print(f"Updated       : {summary.updated}")
    print(f"Unchanged     : {summary.unchanged}")
    print(f"Potential Del : {summary.potential_deletions}")
    if summary.pruned_records:
        print(f"Pruned Stale  : {summary.pruned_records}")
    print(f"Duplicates    : {summary.duplicate_count}")
    print(f"Missing FKs   : {summary.missing_relationship_count}")
    print(f"Skipped(Err)  : {summary.skipped_invalid}")
    print(f"Errors        : {summary.error_count} | Warnings: {summary.warning_count}")
    print(f"Message       : {summary.message}")
    print(f"Report        : {summary.report_txt_path}")
    print(f"Issues        : {summary.errors_xlsx_path}")
    return 0 if summary.status in {"success", "dry_run", "report_only"} else 1


if __name__ == "__main__":
    sys.exit(main())
