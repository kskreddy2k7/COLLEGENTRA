"""College discovery, multi-facet filtering, sorting, pagination, and profile services."""
from __future__ import annotations

import json
import math
import re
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
    college_ids = {c.college_id for c in colleges}
    states = sorted({c.state for c in colleges if c.state})
    districts = sorted({c.district for c in colleges if c.district})
    inst_types = sorted({c.institution_type for c in colleges if c.institution_type})
    mgmt_types = sorted({c.management_type for c in colleges if c.management_type})
    tiers = sorted({c.collegentra_tier for c in colleges if c.collegentra_tier})
    verif_statuses = sorted({c.verification_status for c in colleges if c.verification_status})
    accreditations = sorted({c.accreditation for c in colleges if c.accreditation})

    cc_stmt = select(CollegeCourse)
    dept_stmt = select(Department)
    if college_ids:
        cc_stmt = cc_stmt.where(CollegeCourse.college_id.in_(college_ids))
        dept_stmt = dept_stmt.where(Department.college_id.in_(college_ids))

    cc_rows = session.execute(cc_stmt).scalars().all() if college_ids else []
    dept_rows = session.execute(dept_stmt).scalars().all() if college_ids else []
    degrees = sorted({cc.degree for cc in cc_rows if cc.degree})
    courses = sorted({cc.course_name for cc in cc_rows if cc.course_name})
    branches = sorted({cc.branch_name for cc in cc_rows if cc.branch_name})
    departments = sorted(
        {d.department_name for d in dept_rows if d.department_name}
        | {cc.department_name for cc in cc_rows if cc.department_name}
    )

    exam_tokens: set[str] = set()
    for ex_row in session.execute(select(EntranceExam)).scalars().all():
        if ex_row.short_name:
            exam_tokens.add(ex_row.short_name.strip())
    for cc in cc_rows:
        if cc.entrance_exam:
            for part in cc.entrance_exam.split(";")[0].split("/"):
                tok = part.strip()
                if tok and len(tok) <= 32 and "merit" not in tok.lower() and "other" not in tok.lower():
                    exam_tokens.add(tok)

    routes = sorted({cc.admission_route for cc in cc_rows if cc.admission_route})

    return {
        "states": states,
        "districts": districts,
        "departments": departments,
        "institution_types": inst_types,
        "management_types": mgmt_types,
        "tiers": tiers,
        "verification_statuses": verif_statuses,
        "accreditations": accreditations,
        "degrees": degrees,
        "courses": courses,
        "branches": branches,
        "exams": sorted(exam_tokens),
        "routes": routes,
    }


def parse_nirf_ranks(
    nirf_category: str | None,
    fallback_rank: int | None = None,
    nirf_year: str | None = None,
) -> dict[str, Any]:
    """Extract separate verified NIRF University and NIRF Engineering ranks without mixing them."""
    text = (nirf_category or "").strip()
    univ_rank: int | None = None
    eng_rank: int | None = None
    if text:
        u_match = re.search(r"University\s*#(\d+)", text, re.IGNORECASE)
        e_match = re.search(r"Engineering\s*#(\d+)", text, re.IGNORECASE)
        if u_match:
            univ_rank = int(u_match.group(1))
        if e_match:
            eng_rank = int(e_match.group(1))
        # Fallback if category says Overall/University without explicit Engineering
        if univ_rank is None and eng_rank is None and fallback_rank is not None:
            if "engineering" in text.lower():
                eng_rank = fallback_rank
            else:
                univ_rank = fallback_rank
    elif fallback_rank is not None:
        univ_rank = fallback_rank

    year_val = nirf_year
    if not year_val and text:
        ym = re.search(r"20\d{2}", text)
        if ym:
            year_val = ym.group(0)

    return {
        "nirf_university_rank": univ_rank,
        "nirf_engineering_rank": eng_rank,
        "nirf_year": year_val,
    }


def enrich_colleges(
    session: Session,
    colleges: list[College],
    preferences: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Enrich any list of College rows into standardized CollegeCard view dicts."""
    college_ids = [c.college_id for c in colleges]
    camp_map: dict[str, list[Campus]] = {cid: [] for cid in college_ids}
    dept_map: dict[str, list[Department]] = {cid: [] for cid in college_ids}
    cc_map: dict[str, list[CollegeCourse]] = {cid: [] for cid in college_ids}
    pl_map: dict[str, list[PlacementReport]] = {cid: [] for cid in college_ids}
    sch_map: dict[str, list[Scholarship]] = {cid: [] for cid in college_ids}
    official_fee_map: dict[str, list[float]] = {cid: [] for cid in college_ids}
    all_fee_map: dict[str, list[float]] = {cid: [] for cid in college_ids}

    if college_ids:
        for camp in session.execute(select(Campus).where(Campus.college_id.in_(college_ids)).order_by(Campus.is_main_campus.desc())).scalars().all():
            camp_map.setdefault(camp.college_id, []).append(camp)
        for dept in session.execute(select(Department).where(Department.college_id.in_(college_ids)).order_by(Department.department_name)).scalars().all():
            dept_map.setdefault(dept.college_id, []).append(dept)
        for cc in session.execute(select(CollegeCourse).where(CollegeCourse.college_id.in_(college_ids))).scalars().all():
            cc_map.setdefault(cc.college_id, []).append(cc)
        for pr in session.execute(
            select(PlacementReport)
            .where(PlacementReport.college_id.in_(college_ids))
            .order_by(PlacementReport.reporting_year.desc())
        ).scalars().all():
            pl_map.setdefault(pr.college_id, []).append(pr)
        for sc in session.execute(
            select(Scholarship).where(Scholarship.college_id.in_(college_ids))
        ).scalars().all():
            sch_map.setdefault(sc.college_id, []).append(sc)
        for fr in session.execute(
            select(FeeRecord).where(FeeRecord.college_id.in_(college_ids))
        ).scalars().all():
            if fr.tuition_fee_annual is not None and fr.tuition_fee_annual > 0:
                amt = float(fr.tuition_fee_annual)
                all_fee_map.setdefault(fr.college_id, []).append(amt)
                is_ind = (fr.fee_type or "").lower().startswith("indicative") or (fr.verification_status or "").lower() == "indicative estimate"
                if not is_ind:
                    official_fee_map.setdefault(fr.college_id, []).append(amt)

    enriched: list[dict[str, Any]] = []
    for c in colleges:
        ccs = cc_map.get(c.college_id, [])
        camps = camp_map.get(c.college_id, [])
        depts = dept_map.get(c.college_id, [])
        dept_names = sorted({d.department_name for d in depts if d.department_name} | {cc.department_name for cc in ccs if cc.department_name})
        degrees = sorted({cc.degree for cc in ccs if cc.degree})[:3]
        specializations = sorted({cc.specialization for cc in ccs if cc.specialization})[:3]

        cc_fees = [float(cc.tuition_fee) for cc in ccs if cc.tuition_fee is not None and cc.tuition_fee > 0]
        official_fees = list(official_fee_map.get(c.college_id, [])) + cc_fees
        combined_fees = official_fees + list(all_fee_map.get(c.college_id, []))

        official_min_fee = min(official_fees) if official_fees else None
        official_max_fee = max(official_fees) if official_fees else None
        min_fee = min(combined_fees) if combined_fees else None
        max_fee = max(combined_fees) if combined_fees else None

        exam_str = c.entrance_routes_summary or "; ".join(
            sorted({cc.entrance_exam for cc in ccs if cc.entrance_exam})[:2]
        )

        prs = pl_map.get(c.college_id, [])
        latest_pr = prs[0] if prs else None
        verified_median = None
        median_year = None
        for pr in prs:
            if pr.median_salary is not None and (pr.verification_status or "").lower() in {"verified", "partially verified"}:
                verified_median = pr.median_salary
                median_year = pr.reporting_year
                break

        sch_list = sch_map.get(c.college_id, [])
        scholarship_highlight = sch_list[0].scholarship_name if sch_list else None
        nirf_parsed = parse_nirf_ranks(c.nirf_category, fallback_rank=c.nirf_rank, nirf_year=c.nirf_year)

        pref_score = 0.0
        if preferences:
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
                "campuses": camps,
                "primary_campus": camps[0].campus_name if camps else (c.city or c.college_name),
                "departments": dept_names[:4],
                "departments_count": len(dept_names),
                "degrees": degrees,
                "specializations": specializations,
                "courses_count": len(ccs),
                "course_names": sorted({cc.course_name for cc in ccs if cc.course_name})[:4],
                "official_min_fee": official_min_fee,
                "official_max_fee": official_max_fee,
                "min_fee": min_fee,
                "max_fee": max_fee,
                "entrance_summary": exam_str,
                "latest_placement": latest_pr,
                "verified_median": verified_median,
                "median_year": median_year,
                "scholarships_count": len(sch_list),
                "scholarship_highlight": scholarship_highlight,
                "nirf_university_rank": nirf_parsed["nirf_university_rank"],
                "nirf_engineering_rank": nirf_parsed["nirf_engineering_rank"],
                "nirf_year": nirf_parsed["nirf_year"],
                "pref_score": pref_score,
            }
        )
    return enriched


def get_featured_colleges(
    session: Session,
    excluded_types: list[str] | None = None,
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Return curated featured national institutions strictly ordered by featured_order then Tier."""
    res = search_colleges(
        session=session,
        db_path=None,
        excluded_types=excluded_types,
        filters={"featured_only": "1"},
        sort_by="recommended",
        page=1,
        per_page=max(1, limit),
    )
    return res["items"]


def search_colleges(
    session: Session,
    db_path: Path | None = None,
    excluded_types: list[str] | None = None,
    filters: dict[str, Any] | None = None,
    sort_by: str = "recommended",
    page: int = 1,
    per_page: int = 12,
    preferences: dict[str, int] | None = None,
    exclude_college_ids: set[str] | None = None,
) -> dict[str, Any]:
    filters = filters or {}
    stmt = select(College)

    excl = _build_exclusion_clause(excluded_types or [])
    if excl is not None:
        stmt = stmt.where(excl)

    if filters.get("featured_only"):
        stmt = stmt.where(College.is_featured == 1)

    if exclude_college_ids:
        stmt = stmt.where(~College.college_id.in_(exclude_college_ids))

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
        # Search CollegeCourse, Department, Campus, and AdmissionRoute fields across every dimension
        like = f"%{q}%"
        cc_match_ids = (
            session.execute(
                select(CollegeCourse.college_id).where(
                    or_(
                        CollegeCourse.course_name.ilike(like),
                        CollegeCourse.branch_name.ilike(like),
                        CollegeCourse.specialization.ilike(like),
                        CollegeCourse.department_name.ilike(like),
                        CollegeCourse.degree.ilike(like),
                        CollegeCourse.entrance_exam.ilike(like),
                        CollegeCourse.admission_route.ilike(like),
                    )
                )
            )
            .scalars()
            .all()
        )
        dept_match_ids = (
            session.execute(
                select(Department.college_id).where(Department.department_name.ilike(like))
            )
            .scalars()
            .all()
        )
        campus_match_ids = (
            session.execute(
                select(Campus.college_id).where(
                    or_(
                        Campus.campus_name.ilike(like),
                        Campus.city.ilike(like),
                        Campus.district.ilike(like),
                        Campus.state.ilike(like),
                    )
                )
            )
            .scalars()
            .all()
        )
        combined_ids = set(matched_ids) | set(cc_match_ids) | set(dept_match_ids) | set(campus_match_ids)
        text_or = [
            College.college_name.ilike(like),
            College.short_name.ilike(like),
            College.state.ilike(like),
            College.district.ilike(like),
            College.city.ilike(like),
            College.institution_type.ilike(like),
            College.affiliated_university_name.ilike(like),
            College.departments_summary.ilike(like),
            College.entrance_routes_summary.ilike(like),
        ]
        if combined_ids:
            text_or.append(College.college_id.in_(combined_ids))
        stmt = stmt.where(or_(*text_or))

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

    # Course / department / branch / degree / exam / route / fee_max filters
    dept_filter = (filters.get("department") or filters.get("course_category") or "").strip()
    if dept_filter:
        dept_cids = set(
            session.execute(
                select(Department.college_id).where(Department.department_name.ilike(f"%{dept_filter}%"))
            ).scalars().all()
        ) | set(
            session.execute(
                select(CollegeCourse.college_id).where(CollegeCourse.department_name.ilike(f"%{dept_filter}%"))
            ).scalars().all()
        )
        stmt = stmt.where(College.college_id.in_(dept_cids)) if dept_cids else stmt.where(College.college_id == "__NONE__")

    cc_conditions = []
    if filters.get("course"):
        course_q = f"%{filters['course'].strip()}%"
        cc_conditions.append(
            or_(
                CollegeCourse.course_name.ilike(course_q),
                CollegeCourse.branch_name.ilike(course_q),
                CollegeCourse.specialization.ilike(course_q),
            )
        )
    if filters.get("branch"):
        cc_conditions.append(CollegeCourse.branch_name.ilike(f"%{filters['branch'].strip()}%"))
    if filters.get("degree"):
        cc_conditions.append(CollegeCourse.degree.ilike(f"%{filters['degree'].strip()}%"))
    if filters.get("entrance_exam"):
        ex_q = f"%{filters['entrance_exam'].strip()}%"
        cc_conditions.append(or_(CollegeCourse.entrance_exam.ilike(ex_q), CollegeCourse.admission_route.ilike(ex_q)))
    if filters.get("admission_route"):
        cc_conditions.append(CollegeCourse.admission_route.ilike(f"%{filters['admission_route'].strip()}%"))

    if cc_conditions:
        matching_cc_colleges = (
            session.execute(select(CollegeCourse.college_id).where(and_(*cc_conditions))).scalars().all()
        )
        stmt = stmt.where(College.college_id.in_(set(matching_cc_colleges)))

    if filters.get("fee_max"):
        try:
            fee_limit = float(filters["fee_max"])
            cc_fee_cids = set(
                session.execute(
                    select(CollegeCourse.college_id).where(
                        CollegeCourse.tuition_fee.is_not(None),
                        CollegeCourse.tuition_fee > 0,
                        CollegeCourse.tuition_fee <= fee_limit,
                    )
                ).scalars().all()
            )
            fr_fee_cids = set(
                session.execute(
                    select(FeeRecord.college_id).where(
                        FeeRecord.tuition_fee_annual.is_not(None),
                        FeeRecord.tuition_fee_annual > 0,
                        FeeRecord.tuition_fee_annual <= fee_limit,
                    )
                ).scalars().all()
            )
            budget_cids = cc_fee_cids | fr_fee_cids
            stmt = stmt.where(College.college_id.in_(budget_cids)) if budget_cids else stmt.where(College.college_id == "__NONE__")
        except (TypeError, ValueError):
            pass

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
    enriched = enrich_colleges(session, colleges, preferences=preferences)

    # Sorting (never rank by highest package alone; never mix University & Engineering NIRF ranks)
    has_search_or_filter = any(
        bool(str(filters.get(k) or "").strip())
        for k in (
            "q",
            "state",
            "city",
            "district",
            "department",
            "course_category",
            "course",
            "branch",
            "degree",
            "institution_type",
            "management_type",
            "tier",
            "university",
            "entrance_exam",
            "admission_route",
            "fee_max",
            "hostel",
            "placement_available",
            "accreditation",
            "verification_status",
        )
    )
    tier_order_map = {"TIER 1": 1, "TIER 2": 2, "TIER 3": 3}
    is_eng_discovery = any(
        k in " ".join(
            [str(filters.get("department") or ""), str(filters.get("course") or ""), str(filters.get("degree") or "")]
        ).lower()
        for k in ("engineering", "b.tech", "b.e", "cse", "ece", "mechanical", "civil", "computing")
    )

    if sort_by == "recommended":
        if filters.get("featured_only"):
            enriched.sort(
                key=lambda x: (
                    x["college"].featured_order if x["college"].featured_order is not None else 999999,
                    tier_order_map.get((x["college"].collegentra_tier or "").upper(), 9),
                    x["nirf_university_rank"] if x["nirf_university_rank"] is not None else 999999,
                    x["college"].college_name.lower(),
                )
            )
        elif has_search_or_filter:
            q_low = str(filters.get("q") or "").strip().lower()
            course_low = str(filters.get("course") or "").strip().lower()
            state_low = str(filters.get("state") or "").strip().lower()

            def _relevance_key(x: dict[str, Any]):
                col = x["college"]
                cname = col.college_name.lower()
                sname = (col.short_name or "").lower()
                rel_rank = 3
                if q_low:
                    if cname.startswith(q_low) or sname.startswith(q_low):
                        rel_rank = 0
                    elif q_low in cname or q_low in sname:
                        rel_rank = 1
                    elif q_low in (col.city or "").lower() or q_low in (col.state or "").lower():
                        rel_rank = 2
                elif course_low and any(course_low in cn.lower() for cn in x.get("course_names", [])):
                    rel_rank = 0
                elif state_low and state_low in (col.state or "").lower():
                    rel_rank = 1
                t_num = tier_order_map.get((col.collegentra_tier or "").upper(), 9)
                nirf_val = x["nirf_engineering_rank"] if is_eng_discovery else x["nirf_university_rank"]
                return (
                    rel_rank,
                    t_num,
                    nirf_val if nirf_val is not None else 999999,
                    cname,
                )

            enriched.sort(key=_relevance_key)
        else:
            # Predictable default order: Tier 1 -> Tier 2 -> Tier 3, then NIRF University (or Engineering) rank, then Name A-Z
            enriched.sort(
                key=lambda x: (
                    tier_order_map.get((x["college"].collegentra_tier or "").upper(), 9),
                    (x["nirf_engineering_rank"] if is_eng_discovery else x["nirf_university_rank"]) or 999999,
                    (x["nirf_university_rank"] if x["nirf_university_rank"] is not None else 999999),
                    x["college"].college_name.lower(),
                )
            )
    elif sort_by == "tier":
        enriched.sort(
            key=lambda x: (
                tier_order_map.get((x["college"].collegentra_tier or "").upper(), 9),
                x["college"].college_name.lower(),
            )
        )
    elif sort_by in {"nirf_university", "nirf"}:
        enriched.sort(
            key=lambda x: (
                x["nirf_university_rank"] is None,
                x["nirf_university_rank"] or 999999,
                x["college"].college_name.lower(),
            )
        )
    elif sort_by == "nirf_engineering":
        enriched.sort(
            key=lambda x: (
                x["nirf_engineering_rank"] is None,
                x["nirf_engineering_rank"] or 999999,
                x["college"].college_name.lower(),
            )
        )
    elif sort_by == "fee_asc":
        enriched.sort(key=lambda x: (x["min_fee"] is None, x["min_fee"] or 0, x["college"].college_name.lower()))
    elif sort_by == "fee_desc":
        enriched.sort(key=lambda x: (x["max_fee"] is None, -(x["max_fee"] or 0), x["college"].college_name.lower()))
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

    official_fees = [
        fr for fr in fee_records
        if not ((fr.fee_type or "").lower().startswith("indicative") or (fr.verification_status or "").lower() == "indicative estimate")
    ]
    indicative_fees = [
        fr for fr in fee_records
        if (fr.fee_type or "").lower().startswith("indicative") or (fr.verification_status or "").lower() == "indicative estimate"
    ]

    institution_placements = [p for p in placements if (p["report"].scope_level or "Institution").lower() != "course" and not p["report"].programme_name]
    course_placements = [p for p in placements if p not in institution_placements]

    dept_groups: dict[str, list[CollegeCourse]] = {}
    for cc in college_courses:
        dname = cc.department_name or "General / Other Programmes"
        dept_groups.setdefault(dname, []).append(cc)

    return {
        "college": college,
        "university": university,
        "source": source,
        "sources": sources,
        "campuses": campuses,
        "departments": departments,
        "dept_groups": dept_groups,
        "facilities": facilities,
        "accreditations": accreditations,
        "college_courses": college_courses,
        "fee_records": fee_records,
        "official_fees": official_fees,
        "indicative_fees": indicative_fees,
        "hostels": hostels,
        "placements": placements,
        "institution_placements": institution_placements,
        "course_placements": course_placements,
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


def get_college_suggestions(
    session: Session,
    q: str,
    excluded_types: list[str] | None = None,
    limit: int = 8,
) -> list[dict[str, str]]:
    """Lightweight live search suggestions across colleges, cities, and offered courses."""
    clean = (q or "").strip()
    if len(clean) < 2:
        return []
    like = f"%{clean}%"
    excl = _build_exclusion_clause(excluded_types or [])
    stmt = select(College).where(
        or_(
            College.college_name.ilike(like),
            College.short_name.ilike(like),
            College.city.ilike(like),
            College.state.ilike(like),
        )
    )
    if excl is not None:
        stmt = stmt.where(excl)
    cols = list(session.execute(stmt.order_by(College.college_name).limit(limit)).scalars().all())
    return [
        {
            "label": c.college_name,
            "sub": f"{c.city or c.district or ''}, {c.state or ''} · {c.collegentra_tier or c.institution_type or ''}".strip(" ·,"),
            "url": f"/colleges/{c.slug}",
        }
        for c in cols
    ]
