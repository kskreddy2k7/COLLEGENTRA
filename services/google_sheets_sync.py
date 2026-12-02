"""Read-only Google Sheets public XLSX export synchronization for COLLEGENTRA (no GCP/OAuth/JSON credentials)."""
from __future__ import annotations

import csv
import io
import json
import logging
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

import openpyxl
import pandas as pd
import requests

from database.db import DatabaseManager
from models.college import DataUpdate
from services.excel_sync import SyncSummary, sync_frames
from services.excel_validator import ValidationIssue, ValidationResult

logger = logging.getLogger(__name__)

_SYNC_LOCK = threading.Lock()


def is_sync_in_progress() -> bool:
    """Return True if another Google Sheets synchronization is currently executing."""
    return _SYNC_LOCK.locked()


# Legacy tab -> gid mapping retained only for backwards compatibility with older sheet fixtures.
DEFAULT_GOOGLE_SHEET_GIDS: dict[str, str] = {
    "READ_ME": "495669626",
    "STATES_UTS": "1579869840",
    "COURSE_CATEGORIES": "1663989315",
    "SOURCES_LOG": "1000459026",
    "INSTITUTIONS": "181865348",
    "CAMPUSES": "1203443458",
    "ALL_INDIA_COLLEGE_MASTER": "1403984791",
    "PROGRAMMES": "1156604265",
    "FEES": "936792901",
    "ENTRANCE_EXAMS": "84861471",
    "ADMISSION_ROUTES": "1096634257",
    "CUTOFFS": "360647080",
    "SCHOLARSHIPS": "596190259",
    "PLACEMENTS": "765525562",
    "HOSTEL_FACILITIES": "1727628083",
    "ACCREDITATIONS": "1757104489",
    "FACILITIES": "1847252639",
    "RECRUITERS": "2055542141",
    "CURRICULUM": "50154938",
    "VERIFICATION_LOG": "1358430282",
    "DATA_DICTIONARY": "833553384",
    "SYNC_HISTORY": "1888447223",
}


def default_http_fetch(url: str, timeout: int = 60) -> tuple[bytes, str]:
    """Download public Google Sheets payload via requests with retries and clear failure messages."""
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; COLLEGENTRA-ReadOnlySync/2.0)",
        "Accept": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,*/*;q=0.8",
    }
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            resp = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True)
            if resp.status_code in {401, 403}:
                raise PermissionError(
                    f"Google Sheets returned HTTP {resp.status_code}. "
                    "Ensure link sharing is set to 'Anyone with the link - Viewer'."
                )
            if resp.status_code == 404:
                raise FileNotFoundError(
                    f"Google Sheets returned HTTP 404 for {url}. Verify GOOGLE_SHEETS_ID."
                )
            if resp.status_code >= 500:
                raise RuntimeError(f"Google Sheets server error HTTP {resp.status_code}")
            resp.raise_for_status()
            content_type = (resp.headers.get("Content-Type") or "").lower()
            return resp.content, content_type
        except PermissionError:
            raise
        except FileNotFoundError:
            raise
        except Exception as exc:
            last_exc = exc
            if attempt < 2:
                time.sleep(0.8 * (attempt + 1))
    assert last_exc is not None
    raise last_exc


def validate_xlsx_bytes(raw_bytes: bytes, content_type: str = "") -> list[str]:
    """Verify downloaded payload is an actual readable XLSX workbook (not HTML login/error)."""
    if not raw_bytes:
        raise RuntimeError("Downloaded Google Sheets payload is empty.")

    head_text = raw_bytes[:400].decode("utf-8", errors="ignore").lstrip().lower()
    if (
        "text/html" in (content_type or "").lower()
        or head_text.startswith("<!doctype html")
        or head_text.startswith("<html")
        or "<head>" in head_text
        or "accounts.google.com" in head_text
    ):
        raise RuntimeError(
            "Google Spreadsheet is private or returned an HTML login/error page instead of XLSX data. "
            "Verify sharing is 'Anyone with the link - Viewer'."
        )

    if len(raw_bytes) < 64:
        raise RuntimeError("Downloaded Google Sheets payload is truncated.")

    if raw_bytes[:2] != b"PK":
        raise RuntimeError(
            "Downloaded Google Sheets file failed XLSX ZIP signature verification ('PK' header missing)."
        )

    try:
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        sheet_names = list(wb.sheetnames)
        wb.close()
    except Exception as exc:
        raise RuntimeError(f"Downloaded XLSX archive is corrupted or unreadable: {exc}") from exc

    if not sheet_names:
        raise RuntimeError("Downloaded XLSX workbook contains zero worksheets.")
    return sheet_names


def discover_google_sheet_gids(
    spreadsheet_id: str,
    timeout: int = 60,
    fetcher: Callable[[str, int], tuple[bytes, str]] = default_http_fetch,
) -> dict[str, str]:
    """Read tab names and individual tab IDs (gid) dynamically from the public htmlview endpoint."""
    htmlview_url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/htmlview"
    raw_bytes, _ct = fetcher(htmlview_url, timeout)
    html = raw_bytes.decode("utf-8", errors="ignore")
    matches = re.findall(r'items\.push\(\{name:\s*"([^"]+)"[^}]*gid=(\d+)', html)
    if matches:
        return {name: gid for name, gid in matches}
    return {}


def fetch_google_sheet_tab_csv(
    spreadsheet_id: str,
    tab_name: str,
    gid: str,
    timeout: int = 60,
    fetcher: Callable[[str, int], tuple[bytes, str]] = default_http_fetch,
) -> pd.DataFrame:
    """Fetch a single tab via Google Sheets read-only CSV export by gid (fallback gviz by sheet)."""
    export_url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?format=csv&gid={gid}"
    raw_bytes, content_type = fetcher(export_url, timeout)
    head_text = raw_bytes[:200].decode("utf-8", errors="ignore").lstrip().lower()
    if "text/html" in content_type or head_text.startswith("<!doctype html") or head_text.startswith("<html"):
        gviz_url = (
            f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/gviz/tq?tqx=out:csv&sheet="
            f"{quote(tab_name)}"
        )
        raw_bytes, content_type = fetcher(gviz_url, timeout)
        head_text = raw_bytes[:200].decode("utf-8", errors="ignore").lstrip().lower()
        if "text/html" in content_type or head_text.startswith("<!doctype html") or head_text.startswith("<html"):
            raise RuntimeError(
                f"Google Sheets returned HTML instead of CSV for tab '{tab_name}' (gid={gid}). "
                "Verify spreadsheet sharing is set to 'Anyone with the link can view' or published to web."
            )

    text = raw_bytes.decode("utf-8-sig", errors="replace")
    if not text.strip():
        return pd.DataFrame()
    df = pd.read_csv(io.StringIO(text), dtype=object, keep_default_na=False)
    df = df.replace({"": None})
    return df


def fetch_google_sheet_xlsx_frames(
    spreadsheet_id: str,
    timeout: int = 60,
    fetcher: Callable[[str, int], tuple[bytes, str]] = default_http_fetch,
    export_url: str | None = None,
) -> dict[str, pd.DataFrame]:
    """Download public XLSX export and read all worksheet tabs with exact names and headers."""
    xlsx_url = (export_url or "").strip() or (
        f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?format=xlsx"
    )
    raw_bytes, content_type = fetcher(xlsx_url, timeout)
    validate_xlsx_bytes(raw_bytes, content_type)
    excel_file = pd.ExcelFile(io.BytesIO(raw_bytes), engine="openpyxl")
    frames: dict[str, pd.DataFrame] = {}
    for sheet_name in excel_file.sheet_names:
        df = pd.read_excel(excel_file, sheet_name=sheet_name, dtype=object)
        df = df.where(pd.notna(df), None)
        frames[str(sheet_name)] = df
    return frames


def _record_fetch_failure(
    *,
    batch_id: str,
    started_at: str,
    source_label: Path,
    db_manager: DatabaseManager,
    reports_dir: Path,
    status: str,
    msg: str,
) -> SyncSummary:
    reports_dir.mkdir(parents=True, exist_ok=True)
    txt_path = reports_dir / "sync_report.txt"
    xlsx_path = reports_dir / "sync_errors.xlsx"
    csv_path = reports_dir / "sync_history.csv"

    txt_path.write_text(
        "============================================================\n"
        "COLLEGENTRA GOOGLE SHEETS SYNC REPORT\n"
        "============================================================\n"
        f"Batch ID      : {batch_id}\n"
        f"Timestamp UTC : {datetime.now(timezone.utc).isoformat()}\n"
        f"Source        : {source_label}\n"
        f"Status        : {status}\n"
        f"Message       : {msg}\n",
        encoding="utf-8",
    )

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Validation_Issues"
    ws.append(["severity", "sheet", "row_number", "record_id", "field", "message"])
    ws.append(["ERROR", "GoogleSheets", None, None, None, msg])
    wb.save(xlsx_path)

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
        writer.writerow([datetime.now(timezone.utc).isoformat(), batch_id, status, str(source_label), 0, 0, 0, 1, 0])

    with db_manager.session() as log_session:
        log_session.add(
            DataUpdate(
                batch_id=batch_id,
                started_at=started_at,
                completed_at=datetime.now(timezone.utc).isoformat(),
                source_file=str(source_label),
                status=status,
                records_inserted=0,
                records_updated=0,
                records_skipped=0,
                error_count=1,
                report_path=str(txt_path),
                summary=msg,
            )
        )
        log_session.commit()

    return SyncSummary(
        batch_id=batch_id,
        status=status,
        workbook_path=source_label,
        error_count=1,
        report_txt_path=txt_path,
        errors_xlsx_path=xlsx_path,
        history_csv_path=csv_path,
        message=msg,
        validation=ValidationResult(
            workbook_path=source_label,
            issues=[ValidationIssue("ERROR", "GoogleSheets", None, None, None, msg)],
        ),
    )


def sync_google_sheets(
    spreadsheet_id: str,
    db_manager: DatabaseManager,
    reports_dir: Path,
    backups_dir: Path,
    *,
    dry_run: bool = False,
    report_only: bool = False,
    strict: bool = False,
    timeout: int = 60,
    tab_gids: dict[str, str] | None = None,
    fetcher: Callable[[str, int], tuple[bytes, str]] = default_http_fetch,
    export_url: str | None = None,
    prune_stale_public: bool = False,
) -> SyncSummary:
    """Read-only fetch of Google Sheets public XLSX export followed by transactional SQLite sync."""
    db_manager.init_schema()
    resolved_export_url = (export_url or "").strip() or (
        f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?format=xlsx"
    )
    source_label = Path(resolved_export_url)
    batch_id = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6]
    started_at = datetime.now(timezone.utc).isoformat()

    if not _SYNC_LOCK.acquire(blocking=False):
        return _record_fetch_failure(
            batch_id=batch_id,
            started_at=started_at,
            source_label=source_label,
            db_manager=db_manager,
            reports_dir=reports_dir,
            status="failed",
            msg="Another synchronization run is already in progress. Please wait for it to finish.",
        )

    try:
        try:
            raw_frames: dict[str, pd.DataFrame] = {}
            resolved_gids = dict(tab_gids or {})
            if resolved_gids:
                for tab_name, gid in resolved_gids.items():
                    raw_frames[tab_name] = fetch_google_sheet_tab_csv(
                        spreadsheet_id=spreadsheet_id,
                        tab_name=tab_name,
                        gid=gid,
                        timeout=timeout,
                        fetcher=fetcher,
                    )
            else:
                try:
                    raw_frames = fetch_google_sheet_xlsx_frames(
                        spreadsheet_id,
                        timeout=timeout,
                        fetcher=fetcher,
                        export_url=resolved_export_url,
                    )
                except Exception as xlsx_exc:
                    if spreadsheet_id == "1gGH1QDXEV6UivSCk91fXUSZtDRNbXYOd":
                        discovered = discover_google_sheet_gids(spreadsheet_id, timeout=timeout, fetcher=fetcher)
                        for tab_name, gid in (discovered or DEFAULT_GOOGLE_SHEET_GIDS).items():
                            raw_frames[tab_name] = fetch_google_sheet_tab_csv(
                                spreadsheet_id=spreadsheet_id,
                                tab_name=tab_name,
                                gid=gid,
                                timeout=timeout,
                                fetcher=fetcher,
                            )
                    else:
                        raise xlsx_exc
        except Exception as exc:
            logger.warning("Google Sheets fetch failed safely; preserving last SQLite DB: %s", exc)
            msg = (
                f"Google Sheets read-only sync failed ({exc}). "
                "Existing SQLite database was kept completely untouched."
            )
            return _record_fetch_failure(
                batch_id=batch_id,
                started_at=started_at,
                source_label=source_label,
                db_manager=db_manager,
                reports_dir=reports_dir,
                status="failed",
                msg=msg,
            )

        summary = sync_frames(
            raw_frames=raw_frames,
            source_label=source_label,
            db_manager=db_manager,
            reports_dir=reports_dir,
            backups_dir=backups_dir,
            dry_run=dry_run,
            report_only=report_only,
            strict=strict,
            prune_stale_public=prune_stale_public,
        )
        if summary.status == "success":
            reports_dir.mkdir(parents=True, exist_ok=True)
            meta_path = reports_dir / "google_sheet_status.json"
            meta: dict[str, Any] = {
                "spreadsheet_id": spreadsheet_id,
                "export_url": resolved_export_url,
                "worksheet_count": len(raw_frames),
                "worksheet_names": list(raw_frames.keys()),
                "total_rows_read": sum(len(df) for df in raw_frames.values() if df is not None),
                "synced_at_utc": datetime.now(timezone.utc).isoformat(),
                "batch_id": summary.batch_id,
            }
            meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return summary
    finally:
        _SYNC_LOCK.release()
