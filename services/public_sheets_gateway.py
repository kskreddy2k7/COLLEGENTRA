"""Public read-only Google Sheets published CSV gateway with strict allowlist, validation, and fallback cache."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import pandas as pd
from sqlalchemy import func, select

from database.db import DatabaseManager
from models.college import (
    Accreditation,
    AdmissionRoute,
    College,
    CutoffRecord,
    EntranceExam,
    FeeRecord,
    PlacementReport,
    Scholarship,
)
from models.course import CollegeCourse, Course
from services.curated_master_adapter import (
    _is_sentinel_text,
    _parse_int_clean,
    _parse_numeric_clean,
)
from services.excel_sync import sync_frames
from services.google_sheets_sync import (
    default_http_fetch,
    fetch_google_sheet_tab_csv,
    is_sync_in_progress,
)

logger = logging.getLogger(__name__)

# Strict allowlist of published public/reference tabs and verified GIDs for 1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw.
# Never accept arbitrary spreadsheet IDs, URLs, or GIDs from public visitors.
ALLOWLISTED_WORKSHEETS: dict[str, str] = {
    "COLLEGE_MASTER": "1316777430",
    "FEATURED_FIRST_PAGE": "239492785",
    "COURSE_CATEGORIES": "1351894728",
    "NON_ENGINEERING_GUIDE": "525273973",
    "FEE_RECORDS_2026_27": "1471603185",
    "FEE_UPDATES_2027_28": "1819203050",
    "PLACEMENT_HISTORY": "1436406006",
    "NIRF_2025_RANKS": "899051844",
    "SCHOLARSHIPS": "491366252",
    "ENTRANCE_EXAMS": "333479853",
    "STATE_UT_COVERAGE": "969855838",
    "COMPARISON_READINESS": "1505270142",
    "RESEARCH_UPDATES": "581121849",
    "SOURCE_REGISTER": "226742284",
    "TIER_GUIDE": "479768043",
}

REQUIRED_TAB_HEADERS: dict[str, tuple[str, ...]] = {
    "COLLEGE_MASTER": ("institution_id", "institution_name"),
    "FEATURED_FIRST_PAGE": ("institution_id", "college_name"),
    "COURSE_CATEGORIES": ("category_name",),
    "NON_ENGINEERING_GUIDE": ("degree",),
    "FEE_RECORDS_2026_27": ("institution", "academic_year", "fee_type", "amount_inr"),
    "FEE_UPDATES_2027_28": ("institution", "academic_year", "fee_type", "amount_inr"),
    "PLACEMENT_HISTORY": ("institution", "graduating_batch"),
    "NIRF_2025_RANKS": ("institution", "nirf_category", "rank"),
    "SCHOLARSHIPS": ("institution", "scholarship_name"),
    "ENTRANCE_EXAMS": ("exam_or_admission_route",),
    "STATE_UT_COVERAGE": ("state_ut",),
    "COMPARISON_READINESS": ("institution_id",),
    "RESEARCH_UPDATES": ("institution_or_authority", "researched_finding"),
    "SOURCE_REGISTER": ("source_id", "official_url"),
    "TIER_GUIDE": ("collegentra_tier",),
}

DOMAIN_TO_TABS: dict[str, tuple[str, ...]] = {
    "colleges": ("COLLEGE_MASTER", "FEATURED_FIRST_PAGE", "NIRF_2025_RANKS"),
    "courses": ("COURSE_CATEGORIES", "NON_ENGINEERING_GUIDE"),
    "fees": ("FEE_RECORDS_2026_27", "FEE_UPDATES_2027_28"),
    "admissions": ("ENTRANCE_EXAMS", "RESEARCH_UPDATES"),
    "cutoffs": ("COLLEGE_MASTER",),
    "scholarships": ("SCHOLARSHIPS",),
    "placements": ("PLACEMENT_HISTORY",),
}

_REFRESH_LOCK = threading.Lock()


def _clean_text(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, float) and pd.isna(val):
        return None
    text = str(val).strip()
    if not text or _is_sentinel_text(text):
        return None
    return text


def _valid_http_url(val: Any) -> str | None:
    text = _clean_text(val)
    if text and text.startswith(("http://", "https://")):
        return text
    return None


def fetch_allowlisted_csv_tab(
    sheet_key: str,
    spreadsheet_id: str,
    *,
    timeout: int = 12,
    fetcher: Callable[[str, int], tuple[bytes, str]] = default_http_fetch,
) -> pd.DataFrame:
    """Download and header-validate a single allowlisted Google Sheets worksheet via published CSV."""
    key = str(sheet_key or "").strip().upper()
    if key not in ALLOWLISTED_WORKSHEETS:
        raise ValueError(f"Worksheet '{sheet_key}' is not in the approved public allowlist.")

    gid = ALLOWLISTED_WORKSHEETS[key]
    df = fetch_google_sheet_tab_csv(
        spreadsheet_id=spreadsheet_id,
        tab_name=key,
        gid=gid,
        timeout=timeout,
        fetcher=fetcher,
    )
    if df is None or df.empty:
        return pd.DataFrame()

    cols_norm = {str(c).strip().lower() for c in df.columns}
    expected = REQUIRED_TAB_HEADERS.get(key, ())
    if expected and not any(col in cols_norm for col in expected):
        raise ValueError(
            f"Worksheet '{key}' failed header validation: missing expected column(s) {expected}."
        )
    return df


def _rows_dicts(df: pd.DataFrame | None) -> list[dict[str, Any]]:
    if df is None or df.empty:
        return []
    return [{str(k).strip().lower(): v for k, v in row.items()} for row in df.to_dict(orient="records")]


def _validate_and_normalize_domain(
    domain: str,
    tab_frames: dict[str, pd.DataFrame],
    db_manager: DatabaseManager | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Validate and normalize fetched worksheet frames cleanly for one public API domain."""
    warnings: list[str] = []
    records: list[dict[str, Any]] = []

    if domain == "colleges":
        seen_ids: set[str] = set()
        featured_by_id: dict[str, dict[str, Any]] = {}
        for rec in _rows_dicts(tab_frames.get("FEATURED_FIRST_PAGE")):
            fid = _clean_text(rec.get("institution_id"))
            if fid:
                featured_by_id[fid] = rec
        nirf_by_inst: dict[str, list[dict[str, Any]]] = {}
        for rec in _rows_dicts(tab_frames.get("NIRF_2025_RANKS")):
            inst = _clean_text(rec.get("institution"))
            cat = _clean_text(rec.get("nirf_category"))
            rank_val = _parse_int_clean(rec.get("rank"))
            if inst and cat:
                nirf_by_inst.setdefault(inst.lower(), []).append(
                    {
                        "category": cat,
                        "rank": rank_val,
                        "year": _parse_int_clean(rec.get("rank_year")) or 2025,
                        "score": _parse_numeric_clean(rec.get("score_if_published")),
                        "source_url": _valid_http_url(rec.get("official_rank_source")),
                    }
                )
        for rec in _rows_dicts(tab_frames.get("COLLEGE_MASTER")):
            cid = _clean_text(rec.get("institution_id"))
            cname = _clean_text(rec.get("institution_name"))
            if not cid or not cname:
                warnings.append("Skipped COLLEGE_MASTER row missing institution_id or institution_name.")
                continue
            if cid in seen_ids:
                warnings.append(f"Duplicate institution_id '{cid}' ignored.")
                continue
            seen_ids.add(cid)
            feat = featured_by_id.get(cid, {})
            raw_is_feat = _clean_text(rec.get("is_featured")) or _clean_text(rec.get("featured"))
            feat_order = _parse_int_clean(rec.get("featured_order")) or _parse_int_clean(feat.get("featured_order"))
            if raw_is_feat is not None:
                is_feat = raw_is_feat.lower() in {"1", "true", "yes", "y", "featured"}
            else:
                is_feat = bool(cid in featured_by_id or feat_order is not None)
            if not is_feat:
                feat_order = None
            tier_val = (_clean_text(rec.get("collegentra_tier")) or "").upper() or None
            nirf_sum = _clean_text(rec.get("nirf_2025_rank_and_category"))
            nirf_m = re.search(r"#(\d+)", nirf_sum or "")
            records.append(
                {
                    "college_id": cid,
                    "college_name": cname,
                    "city": _clean_text(rec.get("city_or_campus")),
                    "state": _clean_text(rec.get("state_ut")),
                    "tier": tier_val,
                    "institution_type": _clean_text(rec.get("institution_type")),
                    "nirf_summary": nirf_sum,
                    "nirf_rank": int(nirf_m.group(1)) if nirf_m else None,
                    "official_website": _valid_http_url(rec.get("official_website")),
                    "admissions_website": _valid_http_url(rec.get("admissions_website")),
                    "primary_source_url": _valid_http_url(rec.get("primary_source_url")),
                    "courses_summary": _clean_text(rec.get("main_nonmedical_ug_areas_to_explore")),
                    "entrance_routes": _clean_text(rec.get("entrance_exam_or_admission_route")),
                    "verification_status": _clean_text(rec.get("overall_verification_status")) or "Partially verified",
                    "last_verified_date": _clean_text(rec.get("last_checked_date")) or "2026-12-02",
                    "is_featured": is_feat,
                    "featured_order": feat_order,
                    "featured_label": _clean_text(rec.get("featured_label")) or _clean_text(feat.get("collegentra_tier")) or ("Featured National Institution" if is_feat else None),
                    "featured_reason": _clean_text(rec.get("featured_reason")) or _clean_text(feat.get("why_featured")),
                    "course_strengths": _clean_text(rec.get("course_strengths")) or _clean_text(feat.get("main_ug_areas_to_explore")) or _clean_text(rec.get("main_nonmedical_ug_areas_to_explore")),
                    "nirf_ranks": nirf_by_inst.get(cname.lower(), []),
                }
            )
        records.sort(
            key=lambda r: (
                not r.get("is_featured"),
                r.get("featured_order") if r.get("featured_order") is not None else 999999,
                {"TIER 1": 1, "TIER 2": 2, "TIER 3": 3}.get((r.get("tier") or "").upper(), 9),
                (r.get("college_name") or "").lower(),
            )
        )

    elif domain == "courses":
        for rec in _rows_dicts(tab_frames.get("COURSE_CATEGORIES")):
            cname = _clean_text(rec.get("category_name")) or next((_clean_text(v) for v in rec.values() if _clean_text(v)), None)
            if cname:
                records.append(
                    {
                        "category": cname,
                        "degree_type": _clean_text(rec.get("typical_degrees")) or _clean_text(rec.get("example_degrees")),
                        "summary": _clean_text(rec.get("what_students_learn")) or _clean_text(rec.get("notes")),
                        "source_tab": "COURSE_CATEGORIES",
                    }
                )
        for rec in _rows_dicts(tab_frames.get("NON_ENGINEERING_GUIDE")):
            deg = _clean_text(rec.get("degree"))
            if deg:
                records.append(
                    {
                        "category": _clean_text(rec.get("field")) or deg,
                        "degree_type": deg,
                        "summary": _clean_text(rec.get("what_you_learn")) or _clean_text(rec.get("career_paths")),
                        "source_tab": "NON_ENGINEERING_GUIDE",
                    }
                )

    elif domain == "fees":
        seen_fee_sigs: dict[str, int] = {}
        for tab_name, is_2027 in (("FEE_RECORDS_2026_27", False), ("FEE_UPDATES_2027_28", True)):
            for rec in _rows_dicts(tab_frames.get(tab_name)):
                inst = _clean_text(rec.get("institution"))
                prog = _clean_text(rec.get("programme_or_branch" if is_2027 else "programme_or_fee_group"))
                if not inst or not prog:
                    warnings.append(f"Skipped {tab_name} fee row missing institution or programme.")
                    continue
                acad_year = _clean_text(rec.get("academic_year")) or ("2027-28" if is_2027 else "2026-27")
                campus = _clean_text(rec.get("campus_scope" if is_2027 else "campus"))
                branch = _clean_text(rec.get("admission_quota" if is_2027 else "branch_or_category"))
                fee_type = _clean_text(rec.get("fee_type")) or "Tuition"
                period = _clean_text(rec.get("fee_period")) or "Per annum"
                # Crucial rule: blank/sentinel stays None; genuine numeric 0 stays 0.0
                amount = _parse_numeric_clean(rec.get("amount_inr"))
                if amount is not None and amount < 0:
                    warnings.append(f"Rejected negative fee for '{inst}' ({prog}).")
                    continue
                sig = f"{inst}|{campus}|{acad_year}|{prog}|{branch}|{fee_type}|{period}"
                seen_fee_sigs[sig] = seen_fee_sigs.get(sig, 0) + 1
                records.append(
                    {
                        "fee_key": f"{sig}#{seen_fee_sigs[sig]}",
                        "institution": inst,
                        "campus": campus,
                        "academic_year": acad_year,
                        "programme": prog,
                        "category": branch,
                        "fee_type": fee_type,
                        "fee_period": period,
                        "amount_inr": amount,
                        "notes": _clean_text(rec.get("notes" if is_2027 else "additional_conditions")),
                        "official_source_url": _valid_http_url(rec.get("official_source_url")),
                        "verification_status": _clean_text(rec.get("verification_status")) or "Verified",
                        "last_verified": _clean_text(rec.get("last_verified")),
                    }
                )

    elif domain == "admissions":
        seen_exams: set[str] = set()
        for rec in _rows_dicts(tab_frames.get("ENTRANCE_EXAMS")):
            ename = _clean_text(rec.get("exam_or_admission_route"))
            if not ename:
                continue
            key = ename.lower()
            if key in seen_exams:
                continue
            seen_exams.add(key)
            records.append(
                {
                    "exam_name": ename,
                    "used_for": _clean_text(rec.get("used_for_examples")),
                    "student_note": _clean_text(rec.get("student_note")),
                    "cycle_note": _clean_text(rec.get("cycle_note")),
                    "official_url": _valid_http_url(rec.get("official_portal_url")),
                }
            )

    elif domain == "scholarships":
        seen_sch: set[str] = set()
        for rec in _rows_dicts(tab_frames.get("SCHOLARSHIPS")):
            inst = _clean_text(rec.get("institution"))
            sname = _clean_text(rec.get("scholarship_name"))
            if not inst or not sname:
                continue
            acad_yr = _clean_text(rec.get("academic_year"))
            qual = _clean_text(rec.get("qualifying_rank_or_score"))
            sig = f"{inst}|{sname}|{qual}|{acad_yr}".lower()
            if sig in seen_sch:
                continue
            seen_sch.add(sig)
            records.append(
                {
                    "institution": inst,
                    "campus_scope": _clean_text(rec.get("campus_scope")),
                    "scholarship_name": sname,
                    "programme_scope": _clean_text(rec.get("programme_scope")),
                    "academic_year": acad_yr,
                    "required_exam": _clean_text(rec.get("exam_or_merit_basis")),
                    "qualifying_rank_or_score": qual,
                    "scholarship_percent": _parse_numeric_clean(rec.get("scholarship_percent")),
                    "tuition_after_waiver_inr": _parse_numeric_clean(rec.get("published_yearly_tuition_after_waiver_inr")),
                    "eligibility": _clean_text(rec.get("eligibility_and_conditions")),
                    "renewal_conditions": _clean_text(rec.get("renewal_conditions")),
                    "official_source_url": _valid_http_url(rec.get("official_source_url")),
                }
            )

    elif domain == "placements":
        seen_pl: set[str] = set()
        for rec in _rows_dicts(tab_frames.get("PLACEMENT_HISTORY")):
            inst = _clean_text(rec.get("institution"))
            batch = _clean_text(rec.get("graduating_batch"))
            if not inst or not batch:
                warnings.append("Skipped PLACEMENT_HISTORY row missing institution or graduating_batch.")
                continue
            prog_scope = _clean_text(rec.get("programme_scope"))
            sig = f"{inst}|{batch}|{prog_scope}".lower()
            if sig in seen_pl:
                continue
            seen_pl.add(sig)
            med_inr = _parse_numeric_clean(rec.get("median_salary_inr"))
            if med_inr is None:
                med_lpa = _parse_numeric_clean(rec.get("median_salary_lpa"))
                if med_lpa is not None:
                    med_inr = round(med_lpa * 100000.0, 2)
            records.append(
                {
                    "institution": inst,
                    "campus_scope": _clean_text(rec.get("campus_scope")),
                    "programme_scope": prog_scope,
                    "graduating_batch": batch,
                    "reporting_source_year": _clean_text(rec.get("reporting_source_year")),
                    "graduated_in_minimum_time": _parse_int_clean(rec.get("graduated_in_minimum_time")),
                    "students_placed": _parse_int_clean(rec.get("students_placed")),
                    "placement_percent": _parse_numeric_clean(rec.get("placed_as_share_of_minimum_time_graduates_pct")),
                    "median_salary_inr": med_inr,
                    "official_source_url": _valid_http_url(rec.get("official_source_url")),
                    "verification_status": _clean_text(rec.get("verification_status")) or "Verified",
                }
            )

    elif domain == "cutoffs":
        if db_manager is not None:
            with db_manager.session() as session:
                cutoff_rows = list(session.execute(select(CutoffRecord)).scalars().all())
                col_map = {
                    c.college_id: c.college_name
                    for c in session.execute(select(College)).scalars().all()
                }
                for cr in cutoff_rows:
                    records.append(
                        {
                            "cutoff_id": cr.cutoff_id,
                            "institution": col_map.get(cr.college_id, cr.college_id),
                            "academic_year": cr.academic_year,
                            "category": cr.category,
                            "round_name": cr.round_name,
                            "closing_rank": cr.closing_rank,
                            "closing_score": cr.closing_score,
                            "verification_status": cr.verification_status,
                        }
                    )
        if not records:
            for rec in _rows_dicts(tab_frames.get("COLLEGE_MASTER"))[:20]:
                cid = _clean_text(rec.get("institution_id"))
                cname = _clean_text(rec.get("institution_name"))
                if cid and cname:
                    records.append(
                        {
                            "college_id": cid,
                            "institution": cname,
                            "entrance_routes": _clean_text(rec.get("entrance_exam_or_admission_route")),
                            "closing_rank": None,
                            "status": "Historical cutoffs not published in current master source; confirm on official counselling portal.",
                        }
                    )

    return records, warnings


def _sqlite_fallback_for_domain(domain: str, db_manager: DatabaseManager) -> list[dict[str, Any]]:
    """Provide verified SQLite catalog records cleanly if live Google Sheets is unavailable and no cache exists."""
    with db_manager.session() as session:
        if domain == "colleges":
            rows = [
                {
                    "college_id": c.college_id,
                    "slug": c.slug,
                    "college_name": c.college_name,
                    "city": c.city,
                    "state": c.state,
                    "tier": c.collegentra_tier,
                    "institution_type": c.institution_type,
                    "nirf_rank": c.nirf_rank,
                    "nirf_summary": c.nirf_category,
                    "official_website": c.official_website,
                    "admissions_website": c.admission_website,
                    "entrance_routes": c.entrance_routes_summary,
                    "verification_status": c.verification_status,
                    "last_verified_date": c.last_verified_date,
                    "is_featured": bool(c.is_featured),
                    "featured_order": c.featured_order,
                    "featured_label": c.featured_label,
                    "featured_reason": c.featured_reason,
                    "course_strengths": c.course_strengths or c.departments_summary,
                    "tier_reason": c.tier_reason,
                    "nirf_category": c.nirf_category,
                    "nirf_year": c.nirf_year,
                    "image_url": c.image_url,
                }
                for c in session.execute(select(College)).scalars().all()
            ]
            rows.sort(
                key=lambda r: (
                    not r.get("is_featured"),
                    r.get("featured_order") if r.get("featured_order") is not None else 999999,
                    {"TIER 1": 1, "TIER 2": 2, "TIER 3": 3}.get((r.get("tier") or "").upper(), 9),
                    (r.get("college_name") or "").lower(),
                )
            )
            return rows
        if domain == "courses":
            return [
                {
                    "course_id": c.course_id,
                    "course_name": c.course_name,
                    "degree": c.degree_label,
                    "category": c.category,
                    "simple_explanation": c.simple_explanation,
                }
                for c in session.execute(select(Course).order_by(Course.course_name)).scalars().all()
            ]
        if domain == "fees":
            col_map = {c.college_id: c.college_name for c in session.execute(select(College)).scalars().all()}
            return [
                {
                    "fee_id": f.fee_id,
                    "institution": col_map.get(f.college_id, f.college_id),
                    "campus": f.campus_name,
                    "academic_year": f.academic_year,
                    "programme": f.course_name,
                    "category": f.fee_category,
                    "fee_type": f.fee_type,
                    "amount_inr": f.tuition_fee_annual,
                    "hostel_fee": f.hostel_fee,
                    "official_source_url": f.fee_document_url,
                }
                for f in session.execute(select(FeeRecord)).scalars().all()
            ]
        if domain == "admissions":
            return [
                {
                    "exam_id": e.exam_id,
                    "exam_name": e.exam_name,
                    "overview": e.overview,
                    "exam_cycle": e.exam_cycle,
                    "official_url": e.official_website,
                }
                for e in session.execute(select(EntranceExam)).scalars().all()
            ]
        if domain == "scholarships":
            return [
                {
                    "scholarship_id": s.scholarship_id,
                    "scholarship_name": s.scholarship_name,
                    "provider": s.provider,
                    "academic_year": s.academic_year,
                    "benefit_summary": s.benefit_summary,
                    "amount": s.amount,
                    "official_url": s.official_url,
                }
                for s in session.execute(select(Scholarship)).scalars().all()
            ]
        if domain == "placements":
            col_map = {c.college_id: c.college_name for c in session.execute(select(College)).scalars().all()}
            return [
                {
                    "placement_id": p.placement_id,
                    "institution": col_map.get(p.college_id, p.college_id),
                    "programme_scope": p.programme_name,
                    "graduating_batch": p.graduating_batch,
                    "reporting_source_year": p.reporting_year,
                    "median_salary_inr": p.median_salary,
                    "placement_percent": p.placement_percentage,
                    "official_source_url": p.nirf_placement_url,
                }
                for p in session.execute(select(PlacementReport)).scalars().all()
            ]
        if domain == "cutoffs":
            return [
                {
                    "cutoff_id": cr.cutoff_id,
                    "college_id": cr.college_id,
                    "academic_year": cr.academic_year,
                    "closing_rank": cr.closing_rank,
                }
                for cr in session.execute(select(CutoffRecord)).scalars().all()
            ]
    return []


def get_public_data_slice(
    domain: str,
    *,
    db_manager: DatabaseManager,
    reports_dir: Path,
    spreadsheet_id: str,
    timeout: int = 12,
    ttl_seconds: int = 300,
    force: bool = False,
    fetcher: Callable[[str, int], tuple[bytes, str]] = default_http_fetch,
) -> dict[str, Any]:
    """Serve validated, cacheable JSON for a specific public data domain with resilient last-good fallback."""
    if domain not in DOMAIN_TO_TABS:
        raise KeyError(f"Unsupported public data domain: {domain}")

    cache_dir = Path(reports_dir) / "live_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{domain}.json"

    cached_payload: dict[str, Any] | None = None
    if cache_file.exists():
        try:
            cached_payload = json.loads(cache_file.read_text(encoding="utf-8"))
        except Exception:
            cached_payload = None

    now_epoch = time.time()
    if (
        not force
        and cached_payload
        and (now_epoch - float(cached_payload.get("fetched_epoch", 0)) < ttl_seconds)
    ):
        return {**cached_payload, "cached": True}

    tabs_needed = DOMAIN_TO_TABS[domain]
    tab_frames: dict[str, pd.DataFrame] = {}
    try:
        for tab_key in tabs_needed:
            tab_frames[tab_key] = fetch_allowlisted_csv_tab(
                tab_key, spreadsheet_id, timeout=timeout, fetcher=fetcher
            )
        records, warnings = _validate_and_normalize_domain(domain, tab_frames, db_manager=db_manager)
        if not records and cached_payload and domain != "cutoffs":
            raise ValueError(f"Normalized dataset for '{domain}' was unexpectedly empty.")

        digest_src = json.dumps(records, sort_keys=True, ensure_ascii=False, default=str)
        version = hashlib.sha256(digest_src.encode("utf-8")).hexdigest()[:12]
        payload = {
            "domain": domain,
            "source": "google_sheets_published_csv",
            "spreadsheet_id": spreadsheet_id,
            "allowlisted_tabs": list(tabs_needed),
            "version": version,
            "last_refreshed_utc": datetime.now(timezone.utc).isoformat(),
            "fetched_epoch": now_epoch,
            "ttl_seconds": ttl_seconds,
            "count": len(records),
            "warnings": warnings[:10],
            "stale_fallback": False,
            "cached": False,
            "records": records,
        }
        cache_file.write_text(json.dumps(payload, ensure_ascii=False, default=str), encoding="utf-8")
        return payload
    except Exception as exc:
        logger.warning("Public sheets domain '%s' refresh failed cleanly; retaining fallback: %s", domain, exc)
        if cached_payload:
            return {
                **cached_payload,
                "stale_fallback": True,
                "cached": True,
            }
        db_records = _sqlite_fallback_for_domain(domain, db_manager)
        digest_src = json.dumps(db_records, sort_keys=True, ensure_ascii=False, default=str)
        return {
            "domain": domain,
            "source": "sqlite_last_verified_fallback",
            "spreadsheet_id": spreadsheet_id,
            "allowlisted_tabs": list(tabs_needed),
            "version": hashlib.sha256(digest_src.encode("utf-8")).hexdigest()[:12],
            "last_refreshed_utc": datetime.now(timezone.utc).isoformat(),
            "fetched_epoch": now_epoch,
            "ttl_seconds": ttl_seconds,
            "count": len(db_records),
            "warnings": [],
            "stale_fallback": True,
            "cached": False,
            "records": db_records,
        }


def invalidate_live_cache(reports_dir: Path) -> None:
    cache_dir = Path(reports_dir) / "live_cache"
    if cache_dir.exists():
        for p in cache_dir.glob("*.json"):
            try:
                p.unlink()
            except OSError:
                pass


def get_freshness_status(
    db_manager: DatabaseManager,
    reports_dir: Path,
    spreadsheet_id: str = "1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw",
) -> dict[str, Any]:
    """Return administrator & visitor freshness snapshot from auto_refresh_meta.json + live DB counts."""
    meta_path = Path(reports_dir) / "auto_refresh_meta.json"
    meta: dict[str, Any] = {}
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            meta = {}

    with db_manager.session() as session:
        total_colleges = session.execute(select(func.count(College.college_id))).scalar() or 0
        verified_colleges = (
            session.execute(
                select(func.count(College.college_id)).where(
                    func.lower(func.coalesce(College.verification_status, "")) == "verified"
                )
            ).scalar()
            or 0
        )
        featured_colleges = (
            session.execute(
                select(func.count(College.college_id)).where(College.is_featured == 1)
            ).scalar()
            or 0
        )
        counts = {
            "colleges": total_colleges,
            "featured_colleges": featured_colleges,
            "verified_colleges": verified_colleges,
            "unverified_colleges": max(0, total_colleges - verified_colleges),
            "courses": session.execute(select(func.count(CollegeCourse.college_course_id))).scalar() or 0,
            "fees": session.execute(select(func.count(FeeRecord.fee_id))).scalar() or 0,
            "placements": session.execute(select(func.count(PlacementReport.placement_id))).scalar() or 0,
            "scholarships": session.execute(select(func.count(Scholarship.scholarship_id))).scalar() or 0,
            "accreditations": session.execute(select(func.count(Accreditation.accreditation_id))).scalar() or 0,
            "admissions": session.execute(select(func.count(EntranceExam.exam_id))).scalar() or 0,
        }

    last_checked_epoch = meta.get("last_checked_epoch")
    next_refresh_utc = None
    if isinstance(last_checked_epoch, (int, float)):
        next_refresh_utc = datetime.fromtimestamp(float(last_checked_epoch) + 300.0, tz=timezone.utc).isoformat()

    last_success_utc = meta.get("last_success_utc")
    if last_success_utc:
        display_updated = f"{str(last_success_utc)[:16].replace('T', ' ')} UTC"
    else:
        display_updated = "2026-12-02 · Synced Catalog"

    return {
        "connection_status": meta.get("connection_status", "Connected (Published CSV Gateway)"),
        "source_spreadsheet_id": spreadsheet_id,
        "last_success_utc": last_success_utc,
        "last_attempt_utc": meta.get("last_attempt_utc"),
        "next_refresh_utc": next_refresh_utc,
        "display_updated": display_updated,
        "version": meta.get("version") or "seed-initial",
        "counts": counts,
        "unverified_count": counts["unverified_colleges"],
        "validation_errors": meta.get("validation_errors", 0),
        "latest_result": meta.get("latest_result", "Ready for automatic 5-minute refresh"),
        "stale_fallback": bool(meta.get("stale_fallback", False)),
    }


def maybe_auto_refresh_from_sheets(
    *,
    db_manager: DatabaseManager,
    reports_dir: Path,
    backups_dir: Path,
    spreadsheet_id: str,
    timeout: int = 10,
    ttl_seconds: int = 300,
    force: bool = False,
    fetcher: Callable[[str, int], tuple[bytes, str]] = default_http_fetch,
) -> dict[str, Any]:
    """Periodically fetch validated published Google Sheets tabs and refresh active DB + caches cleanly."""
    reports_dir = Path(reports_dir)
    reports_dir.mkdir(parents=True, exist_ok=True)
    meta_path = reports_dir / "auto_refresh_meta.json"

    prev_meta: dict[str, Any] = {}
    if meta_path.exists():
        try:
            prev_meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            prev_meta = {}

    now_epoch = time.time()
    if not force and prev_meta and (now_epoch - float(prev_meta.get("last_checked_epoch", 0)) < ttl_seconds):
        return {**prev_meta, "refreshed": False}

    if is_sync_in_progress() or not _REFRESH_LOCK.acquire(blocking=False):
        return {**prev_meta, "refreshed": False}

    try:
        # Re-read inside lock to avoid thundering-herd concurrent refreshes
        if meta_path.exists() and not force:
            try:
                latest_meta = json.loads(meta_path.read_text(encoding="utf-8"))
                if now_epoch - float(latest_meta.get("last_checked_epoch", 0)) < ttl_seconds:
                    return {**latest_meta, "refreshed": False}
            except Exception:
                pass

        raw_frames: dict[str, pd.DataFrame] = {}
        with ThreadPoolExecutor(max_workers=5) as pool:
            futures = {
                pool.submit(
                    fetch_allowlisted_csv_tab,
                    tab_key,
                    spreadsheet_id,
                    timeout=timeout,
                    fetcher=fetcher,
                ): tab_key
                for tab_key in ALLOWLISTED_WORKSHEETS
            }
            for fut in as_completed(futures):
                tkey = futures[fut]
                raw_frames[tkey] = fut.result()

        # Reorder frames to canonical sheet order cleanly
        ordered_frames = {k: raw_frames[k] for k in ALLOWLISTED_WORKSHEETS if k in raw_frames}
        summary = sync_frames(
            raw_frames=ordered_frames,
            source_label=Path(f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?format=csv"),
            db_manager=db_manager,
            reports_dir=reports_dir,
            backups_dir=backups_dir,
            dry_run=False,
            prune_stale_public=False,
        )

        if summary.status != "success":
            raise RuntimeError(summary.message or "Validation prevented live data refresh.")

        invalidate_live_cache(reports_dir)
        fresh = get_freshness_status(db_manager, reports_dir)
        ver_input = f"{summary.batch_id}:{fresh['counts']}:{summary.inserted}:{summary.updated}"
        version = hashlib.sha256(ver_input.encode("utf-8")).hexdigest()[:12]
        now_iso = datetime.now(timezone.utc).isoformat()
        new_meta = {
            "connection_status": "Connected & Healthy",
            "last_checked_epoch": now_epoch,
            "last_success_utc": now_iso,
            "last_attempt_utc": now_iso,
            "version": version,
            "validation_errors": summary.error_count,
            "latest_result": summary.message,
            "stale_fallback": False,
            "counts": fresh["counts"],
            "changes_applied": bool(summary.inserted or summary.updated),
            "refreshed": True,
        }
        meta_path.write_text(json.dumps(new_meta, indent=2), encoding="utf-8")
        return new_meta
    except Exception as exc:
        logger.warning("Auto Google Sheets refresh preserved last-known-good state: %s", exc)
        now_iso = datetime.now(timezone.utc).isoformat()
        fail_meta = {
            "connection_status": "Temporarily unavailable (serving last verified dataset)",
            "last_checked_epoch": now_epoch,
            "last_success_utc": prev_meta.get("last_success_utc"),
            "last_attempt_utc": now_iso,
            "version": prev_meta.get("version") or "seed-fallback",
            "validation_errors": prev_meta.get("validation_errors", 1),
            "latest_result": f"Retained last verified dataset ({str(exc)[:180]})",
            "stale_fallback": True,
            "counts": prev_meta.get("counts", {}),
            "changes_applied": False,
            "refreshed": False,
        }
        meta_path.write_text(json.dumps(fail_meta, indent=2), encoding="utf-8")
        return fail_meta
    finally:
        _REFRESH_LOCK.release()
