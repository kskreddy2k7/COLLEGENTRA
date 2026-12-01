"""Read-only Google Sheets CSV export synchronisation for COLLEGENTRA (no GCP/OAuth/JSON credentials)."""
from __future__ import annotations

import io
import logging
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from urllib.parse import quote
from urllib.request import Request, urlopen

import pandas as pd

from database.db import DatabaseManager
from models.college import DataUpdate
from services.excel_sync import SyncSummary, sync_frames
from services.excel_validator import ValidationIssue, ValidationResult

logger = logging.getLogger(__name__)

# Verified tab -> gid mapping for COLLEGENTRA_ALL_INDIA_COMPLETE_DATABASE (1gGH1QDXEV6UivSCk91fXUSZtDRNbXYOd)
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


def default_http_fetch(url: str, timeout: int = 25) -> tuple[bytes, str]:
    import time

    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            req = Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (compatible; COLLEGENTRA-ReadOnlySync/1.0)",
                    "Accept": "*/*",
                },
            )
            with urlopen(req, timeout=timeout) as resp:
                content_type = (resp.headers.get("Content-Type") or "").lower()
                return resp.read(), content_type
        except Exception as exc:
            last_exc = exc
            if attempt < 2:
                time.sleep(0.8 * (attempt + 1))
    assert last_exc is not None
    raise last_exc


def discover_google_sheet_gids(
    spreadsheet_id: str,
    timeout: int = 25,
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
    timeout: int = 25,
    fetcher: Callable[[str, int], tuple[bytes, str]] = default_http_fetch,
) -> pd.DataFrame:
    """Fetch a single tab via Google Sheets read-only CSV export by gid (fallback gviz by sheet)."""
    export_url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?format=csv&gid={gid}"
    raw_bytes, content_type = fetcher(export_url, timeout)
    head_text = raw_bytes[:200].decode("utf-8", errors="ignore").lstrip().lower()
    if "text/html" in content_type or head_text.startswith("<!doctype html") or head_text.startswith("<html"):
        # Fallback to public gviz CSV export by sheet name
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
    timeout: int = 25,
    fetcher: Callable[[str, int], tuple[bytes, str]] = default_http_fetch,
) -> dict[str, pd.DataFrame]:
    """Read-only XLSX export fallback for Excel-backed Google Sheets files (no credentials required)."""
    xlsx_url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?format=xlsx"
    raw_bytes, content_type = fetcher(xlsx_url, timeout)
    head_text = raw_bytes[:250].decode("utf-8", errors="ignore").lstrip().lower()
    if "text/html" in content_type or head_text.startswith("<!doctype html") or head_text.startswith("<html"):
        raise RuntimeError(
            "Google Spreadsheet is private or returned an HTML sign-in page instead of spreadsheet data. "
            "Share the spreadsheet with 'Anyone with the link can view' for read-only sync."
        )
    excel_file = pd.ExcelFile(io.BytesIO(raw_bytes), engine="openpyxl")
    frames: dict[str, pd.DataFrame] = {}
    for sheet_name in excel_file.sheet_names:
        df = pd.read_excel(excel_file, sheet_name=sheet_name, dtype=object)
        df = df.where(pd.notna(df), None)
        frames[str(sheet_name)] = df
    return frames


def sync_google_sheets(
    spreadsheet_id: str,
    db_manager: DatabaseManager,
    reports_dir: Path,
    backups_dir: Path,
    *,
    dry_run: bool = False,
    report_only: bool = False,
    strict: bool = False,
    timeout: int = 25,
    tab_gids: dict[str, str] | None = None,
    fetcher: Callable[[str, int], tuple[bytes, str]] = default_http_fetch,
) -> SyncSummary:
    """Read-only fetch of Google Sheets CSV or XLSX export followed by transactional SQLite sync."""
    db_manager.init_schema()
    source_label = Path(f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit")
    batch_id = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6]
    started_at = datetime.now(timezone.utc).isoformat()

    try:
        raw_frames: dict[str, pd.DataFrame] = {}
        resolved_gids = dict(tab_gids or {})
        if not resolved_gids:
            try:
                discovered = discover_google_sheet_gids(spreadsheet_id, timeout=timeout, fetcher=fetcher)
                resolved_gids = discovered or {}
            except Exception as disc_exc:
                logger.info("HTMLView GID discovery unavailable (%s); trying read-only XLSX export.", disc_exc)
                resolved_gids = {}

        if not resolved_gids:
            try:
                raw_frames = fetch_google_sheet_xlsx_frames(spreadsheet_id, timeout=timeout, fetcher=fetcher)
            except Exception as xlsx_exc:
                if spreadsheet_id == "1gGH1QDXEV6UivSCk91fXUSZtDRNbXYOd":
                    resolved_gids = dict(DEFAULT_GOOGLE_SHEET_GIDS)
                else:
                    raise xlsx_exc

        if resolved_gids and not raw_frames:
            for tab_name, gid in resolved_gids.items():
                raw_frames[tab_name] = fetch_google_sheet_tab_csv(
                    spreadsheet_id=spreadsheet_id,
                    tab_name=tab_name,
                    gid=gid,
                    timeout=timeout,
                    fetcher=fetcher,
                )
    except Exception as exc:
        logger.warning("Google Sheets fetch failed safely; preserving last SQLite DB: %s", exc)
        reports_dir.mkdir(parents=True, exist_ok=True)
        txt_path = reports_dir / "sync_report.txt"
        msg = (
            f"Google Sheets read-only sync failed ({exc}). "
            "Existing SQLite database was kept completely untouched."
        )
        txt_path.write_text(
            "============================================================\n"
            "COLLEGENTRA GOOGLE SHEETS SYNC REPORT\n"
            "============================================================\n"
            f"Batch ID : {batch_id}\n"
            f"Source   : {source_label}\n"
            "Status   : failed\n"
            f"Message  : {msg}\n",
            encoding="utf-8",
        )
        with db_manager.session() as log_session:
            log_session.add(
                DataUpdate(
                    batch_id=batch_id,
                    started_at=started_at,
                    completed_at=datetime.now(timezone.utc).isoformat(),
                    source_file=str(source_label),
                    status="failed",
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
            status="failed",
            workbook_path=source_label,
            error_count=1,
            report_txt_path=txt_path,
            message=msg,
            validation=ValidationResult(
                workbook_path=source_label,
                issues=[ValidationIssue("ERROR", "GoogleSheets", None, None, None, msg)],
            ),
        )

    return sync_frames(
        raw_frames=raw_frames,
        source_label=source_label,
        db_manager=db_manager,
        reports_dir=reports_dir,
        backups_dir=backups_dir,
        dry_run=dry_run,
        report_only=report_only,
        strict=strict,
    )
