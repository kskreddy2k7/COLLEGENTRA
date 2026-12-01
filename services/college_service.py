"""College discovery, multi-facet filtering, sorting, pagination, and profile services."""
from __future__ import annotations

import json
import math
import sqlite3
from pathlib import Path
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from models.college import (
    Accreditation,
    AdmissionRoute,
    Campus,
    College,
    CutoffRecord,
    Department,
    EntranceExam,
    Facility,
    FeeRecord,
    HostelCost,
    PlacementReport,
    Recruiter,
    Scholarship,
    Source,
    University,
    VerificationRecord,
)
from models.course import CollegeCourse


def _build_exclusion_clause(excluded_types: list[str]):
    """Build SQLAlchemy exclusion filter for IIT/NIT/IIIT (configurable)."""
    if not excluded_types:
        return None
    clauses = []
    for t in excluded_types:
        token = t.strip().upper()
        if not token:
            continue
        clauses.append(func.upper(func.coalesce(College.institution_type, "")) == token)
        clauses.append(College.college_name.ilike(f"{token} %"))
        if token == "IIT":
            clauses.append(College.college_name.ilike("%Indian Institute of Technology%"))
        elif token == "NIT":
            clauses.append(College.college_name.ilike("%National Institute of Technology%"))
        elif token == "IIIT":
            clauses.append(College.college_name.ilike("%Indian Institute of Information Technology%"))
            clauses.append(College.college_name.ilike("%International Institute of Information Technology%"))
    if not clauses:
        return None
    return ~or_(*clauses)


def get_filter_options(session: Session, excluded_types: list[str] | None = None) -> dict[str, list[str]]:
    excl = _build_exclusion_clause(excluded_types or [])
    base = select(College)
    if excl is not None:
        base = base.where(excl)

    colleges = session.execute(base).scalars().all()
    states = sorted({c.state for c in colleges if c.state})
    inst_types = sorted({c.institution_type for c in colleges if c.institution_type})
    mgmt_types = sorted({c.management_type for c in colleges if c.management_type})
    tiers = sorted({c.collegentra_tier for c in colleges if c.collegentra_tier})
    verif_statuses = sorted({c.verification_status for c in colleges if c.verification_status})
    accreditations = sorted({c.accreditation for c in colleges if c.accreditation})

    cc_rows = session.execute(select(CollegeCourse)).scalars().all()
    degrees = sorted({cc.degree for cc in cc_rows if cc.degree})
    courses = sorted({cc.course_name for cc in cc_rows if cc.course_name})
    branches = sorted({cc.branch_name for cc in cc_rows if cc.branch_name})
    exams = sorted({cc.entrance_exam for cc in cc_rows if cc.entrance_exam})
    routes = sorted({cc.admission_route for cc in cc_rows if cc.admission_route})

    return {
        "states": states,
        "institution_types": inst_types,
        "management_types": mgmt_types,
        "tiers": tiers,
        "verification_statuses": verif_statuses,
        "accreditations": accreditations,
        "degrees": degrees,
        "courses": courses,
        "branches": branches,
        "exams": exams,
        "routes": routes,
    }


def search_colleges(
    session: Session,
    db_path: Path | None = None,
    excluded_types: list[str] | None = None,
    filters: dict[str, Any] | None = None,
    sort_by: str = "name",
    page: int = 1,
    per_page: int = 12,
    preferences: dict[str, int] | None = None,
) -> dict[str, Any]:
    filters = filters or {}
    stmt = select(College)

    excl = _build_exclusion_clause(excluded_types or [])
    if excl is not None:
        stmt = stmt.where(excl)

    q = (filters.get("q") or "").strip()
    if q:
        matched_ids: list[str] = []
        if db_path and db_path.exists():
            tokens = [t.replace('"', "") for t in q.split() if t.strip()]
            if tokens:
                fts_q = " ".join(f'"{t}"*' for t in tokens)
                try:
                    conn = sqlite3.connect(db_path)
                    cur = conn.cursor()
                    cur.execute("SELECT college_id FROM colleges_fts WHERE colleges_fts MATCH ?", (fts_q,))
                    matched_ids = [r[0] for r in cur.fetchall()]
                    conn.close()
                except sqlite3.Error:
                    matched_ids = []
        # Also search CollegeCourse fields so searching by course/branch/exam/route works cleanly
        cc_match_ids = (
            session.execute(
                select(CollegeCourse.college_id).where(
                    or_(
                        CollegeCourse.course_name.ilike(f"%{q}%"),
                        CollegeCourse.branch_name.ilike(f"%{q}%"),
                        CollegeCourse.degree.ilike(f"%{q}%"),
                        CollegeCourse.entrance_exam.ilike(f"%{q}%"),
                        CollegeCourse.admission_route.ilike(f"%{q}%"),
                    )
                )
            )
            .scalars()
            .all()
        )
        combined_ids = set(matched_ids) | set(cc_match_ids)
        like = f"%{q}%"
        if combined_ids:
            stmt = stmt.where(
                or_(
                    College.college_id.in_(combined_ids),
                    College.college_name.ilike(like),
                    College.short_name.ilike(like),
                    College.state.ilike(like),
                    College.district.ilike(like),
                    College.city.ilike(like),
                    College.affiliated_university_name.ilike(like),
                )
            )
        else:
            stmt = stmt.where(
                or_(
                    College.college_name.ilike(like),
                    College.short_name.ilike(like),
                    College.state.ilike(like),
                    College.district.ilike(like),
                    College.city.ilike(like),
                    College.institution_type.ilike(like),
                    College.affiliated_university_name.ilike(like),
                )
            )

    if filters.get("state"):
        stmt = stmt.where(College.state.ilike(f"%{filters['state'].strip()}%"))
    if filters.get("city"):
        stmt = stmt.where(College.city.ilike(f"%{filters['city'].strip()}%"))
    if filters.get("district"):
        stmt = stmt.where(College.district.ilike(f"%{filters['district'].strip()}%"))
    if filters.get("institution_type"):
        stmt = stmt.where(College.institution_type == filters["institution_type"])
    if filters.get("management_type"):
        stmt = stmt.where(College.management_type == filters["management_type"])
    if filters.get("tier"):
        stmt = stmt.where(College.collegentra_tier == filters["tier"])
    if filters.get("university"):
        stmt = stmt.where(College.affiliated_university_name.ilike(f"%{filters['university'].strip()}%"))
    if filters.get("hostel") == "yes":
        stmt = stmt.where(func.lower(func.coalesce(College.hostel_available, "")).in_(["yes", "available", "true"]))
    if filters.get("accreditation"):
        stmt = stmt.where(College.accreditation.ilike(f"%{filters['accreditation'].strip()}%"))
    if filters.get("verification_status"):
        stmt = stmt.where(College.verification_status == filters["verification_status"])

    # Course / branch / degree / exam / route / fee_max filters via CollegeCourse & FeeRecord
    cc_conditions = []
    if filters.get("course"):
        cc_conditions.append(CollegeCourse.course_name.ilike(f"%{filters['course'].strip()}%"))
    if filters.get("branch"):
        cc_conditions.append(CollegeCourse.branch_name.ilike(f"%{filters['branch'].strip()}%"))
    if filters.get("degree"):
        cc_conditions.append(CollegeCourse.degree.ilike(f"%{filters['degree'].strip()}%"))
    if filters.get("entrance_exam"):
        cc_conditions.append(CollegeCourse.entrance_exam.ilike(f"%{filters['entrance_exam'].strip()}%"))
    if filters.get("admission_route"):
        cc_conditions.append(CollegeCourse.admission_route.ilike(f"%{filters['admission_route'].strip()}%"))
    if filters.get("fee_max"):
        try:
            fee_limit = float(filters["fee_max"])
            cc_conditions.append(CollegeCourse.tuition_fee <= fee_limit)
        except (TypeError, ValueError):
            pass

    if cc_conditions:
        matching_cc_colleges = (
            session.execute(select(CollegeCourse.college_id).where(and_(*cc_conditions))).scalars().all()
        )
        stmt = stmt.where(College.college_id.in_(set(matching_cc_colleges)))

    if filters.get("placement_available") == "yes":
        pl_colleges = (
            session.execute(
                select(PlacementReport.college_id).where(
                    or_(
                        PlacementReport.median_salary.is_not(None),
                        PlacementReport.average_salary.is_not(None),
                        PlacementReport.placement_percentage.is_not(None),
                    )
                )
            )
            .scalars()
            .all()
        )
        stmt = stmt.where(College.college_id.in_(set(pl_colleges)))

    colleges = list(session.execute(stmt).scalars().all())
    college_ids = [c.college_id for c in colleges]

    # Preload summary metrics (min tuition fee, latest verified median salary, course count)
    cc_map: dict[str, list[CollegeCourse]] = {cid: [] for cid in college_ids}
    if college_ids:
        for cc in session.execute(select(CollegeCourse).where(CollegeCourse.college_id.in_(college_ids))).scalars().all():
            cc_map.setdefault(cc.college_id, []).append(cc)

    pl_map: dict[str, list[PlacementReport]] = {cid: [] for cid in college_ids}
    if college_ids:
        for pr in session.execute(
            select(PlacementReport)
            .where(PlacementReport.college_id.in_(college_ids))
            .order_by(PlacementReport.reporting_year.desc())
        ).scalars().all():
            pl_map.setdefault(pr.college_id, []).append(pr)

    fee_map: dict[str, list[float]] = {cid: [] for cid in college_ids}
    if college_ids:
        for fr in session.execute(
            select(FeeRecord).where(FeeRecord.college_id.in_(college_ids))
        ).scalars().all():
            if fr.tuition_fee_annual is not None and fr.tuition_fee_annual > 0:
                fee_map.setdefault(fr.college_id, []).append(float(fr.tuition_fee_annual))

    enriched: list[dict[str, Any]] = []
    for c in colleges:
        ccs = cc_map.get(c.college_id, [])
        fees = [cc.tuition_fee for cc in ccs if cc.tuition_fee is not None and cc.tuition_fee > 0]
        fees.extend(fee_map.get(c.college_id, []))
        min_fee = min(fees) if fees else None
        max_fee = max(fees) if fees else None

        prs = pl_map.get(c.college_id, [])
        latest_pr = prs[0] if prs else None
        verified_median = None
        median_year = None
        for pr in prs:
            if pr.median_salary is not None and (pr.verification_status or "").lower() in {"verified", "partially verified"}:
                verified_median = pr.median_salary
                median_year = pr.reporting_year
                break

        pref_score = 0.0
        if preferences:
            # Transparent heuristic only used when user explicitly selects "Student Preferences" sort
            w_pl = preferences.get("placements", 25)
            w_fee = preferences.get("fees", 25)
            w_acad = preferences.get("academics", 20)
            w_fac = preferences.get("facilities", 15)
            pl_part = (min(verified_median or 0, 2000000) / 2000000.0) * w_pl if verified_median else 0
            fee_part = (max(0, 500000 - (min_fee or 500000)) / 500000.0) * w_fee if min_fee is not None else 0
            acad_part = w_acad if c.accreditation else 0
            fac_part = w_fac if (c.hostel_available or "").lower() == "yes" else 0
            pref_score = pl_part + fee_part + acad_part + fac_part

        enriched.append(
            {
                "college": c,
                "courses_count": len(ccs),
                "course_names": sorted({cc.course_name for cc in ccs if cc.course_name})[:4],
                "min_fee": min_fee,
                "max_fee": max_fee,
                "latest_placement": latest_pr,
                "verified_median": verified_median,
                "median_year": median_year,
                "pref_score": pref_score,
            }
        )

    # Sorting (never rank by highest package alone)
    if sort_by == "fee_asc":
        enriched.sort(key=lambda x: (x["min_fee"] is None, x["min_fee"] or 0, x["college"].college_name.lower()))
    elif sort_by == "fee_desc":
        enriched.sort(key=lambda x: (x["max_fee"] is None, -(x["max_fee"] or 0), x["college"].college_name.lower()))
    elif sort_by == "nirf":
        enriched.sort(key=lambda x: (x["college"].nirf_rank is None, x["college"].nirf_rank or 999999, x["college"].college_name.lower()))
    elif sort_by == "median_placement":
        enriched.sort(key=lambda x: (x["verified_median"] is None, -(x["verified_median"] or 0), x["college"].college_name.lower()))
    elif sort_by == "preference":
        enriched.sort(key=lambda x: (-x["pref_score"], x["college"].college_name.lower()))
    else:
        enriched.sort(key=lambda x: x["college"].college_name.lower())

    total = len(enriched)
    total_pages = max(1, math.ceil(total / per_page))
    page = max(1, min(page, total_pages))
    start = (page - 1) * per_page
    items = enriched[start : start + per_page]

    return {
        "items": items,
        "total": total,
        "page": page,
        "per_page": per_page,
        "total_pages": total_pages,
    }


def get_college_profile(session: Session, slug: str) -> dict[str, Any] | None:
    college = session.execute(select(College).where(College.slug == slug)).scalar_one_or_none()
    if not college:
        return None

    university = session.get(University, college.university_id) if college.university_id else None
    source = session.get(Source, college.source_id) if college.source_id else None
    campuses = list(session.execute(select(Campus).where(Campus.college_id == college.college_id)).scalars().all())
    departments = list(session.execute(select(Department).where(Department.college_id == college.college_id)).scalars().all())
    facilities = list(session.execute(select(Facility).where(Facility.college_id == college.college_id)).scalars().all())
    accreditations = list(
        session.execute(select(Accreditation).where(Accreditation.college_id == college.college_id)).scalars().all()
    )
    college_courses = list(
        session.execute(
            select(CollegeCourse)
            .where(CollegeCourse.college_id == college.college_id)
            .order_by(CollegeCourse.degree, CollegeCourse.course_name)
        )
        .scalars()
        .all()
    )
    fee_records = list(
        session.execute(select(FeeRecord).where(FeeRecord.college_id == college.college_id)).scalars().all()
    )
    hostels = list(
        session.execute(select(HostelCost).where(HostelCost.college_id == college.college_id)).scalars().all()
    )
    placements_raw = list(
        session.execute(
            select(PlacementReport)
            .where(PlacementReport.college_id == college.college_id)
            .order_by(PlacementReport.reporting_year.desc())
        )
        .scalars()
        .all()
    )
    placements = []
    for pr in placements_raw:
        pr_source = session.get(Source, pr.source_id) if pr.source_id else None
        placements.append({"report": pr, "source": pr_source})

    recruiters = list(
        session.execute(select(Recruiter).where(Recruiter.college_id == college.college_id)).scalars().all()
    )
    scholarships = list(
        session.execute(select(Scholarship).where(Scholarship.college_id == college.college_id)).scalars().all()
    )
    admission_routes = list(
        session.execute(select(AdmissionRoute).where(AdmissionRoute.college_id == college.college_id)).scalars().all()
    )
    cutoffs = list(
        session.execute(select(CutoffRecord).where(CutoffRecord.college_id == college.college_id)).scalars().all()
    )
    exam_ids = {r.exam_id for r in admission_routes if r.exam_id} | {c.exam_id for c in cutoffs if c.exam_id}
    entrance_exams = (
        list(session.execute(select(EntranceExam).where(EntranceExam.exam_id.in_(exam_ids))).scalars().all())
        if exam_ids
        else []
    )
    exam_map = {ex.exam_id: ex for ex in entrance_exams}
    programme_map = {cc.college_course_id: cc for cc in college_courses}

    verifications = list(
        session.execute(
            select(VerificationRecord).where(
                VerificationRecord.entity_id.in_([college.college_id, "ALL"]),
            )
        )
        .scalars()
        .all()
    )

    # Collect all referenced sources
    source_ids = {college.source_id} if college.source_id else set()
    for col_item in college_courses + fee_records + hostels + placements_raw + accreditations + admission_routes + scholarships + cutoffs:
        if getattr(col_item, "source_id", None):
            source_ids.add(col_item.source_id)
    sources = []
    if source_ids:
        sources = list(session.execute(select(Source).where(Source.source_id.in_(source_ids))).scalars().all())

    extra_meta = json.loads(college.extra_metadata_json) if college.extra_metadata_json else {}

    return {
        "college": college,
        "university": university,
        "source": source,
        "sources": sources,
        "campuses": campuses,
        "departments": departments,
        "facilities": facilities,
        "accreditations": accreditations,
        "college_courses": college_courses,
        "fee_records": fee_records,
        "hostels": hostels,
        "placements": placements,
        "recruiters": recruiters,
        "scholarships": scholarships,
        "admission_routes": admission_routes,
        "cutoffs": cutoffs,
        "entrance_exams": entrance_exams,
        "exam_map": exam_map,
        "programme_map": programme_map,
        "verifications": verifications,
        "extra_meta": extra_meta,
    }
