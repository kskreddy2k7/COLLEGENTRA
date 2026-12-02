"""Guided 5-step student discovery and transparent college/course matching service."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from models.college import (
    AdmissionRoute,
    Campus,
    College,
    Department,
    FeeRecord,
    HostelCost,
    PlacementReport,
    Source,
)
from models.course import CollegeCourse, Course
from services.college_service import _build_exclusion_clause

STUDY_AREA_META: dict[str, dict[str, Any]] = {
    "engineering": {
        "label": "Engineering & Technology",
        "course_categories": [
            "Computers",
            "Electronics",
            "Mechanical & Manufacturing",
            "Infrastructure & Core",
            "Chemical & Materials",
        ],
        "department_names": {
            "Computing",
            "Electronics",
            "Machines & Robotics",
            "Infrastructure",
            "Materials & Process",
        },
        "keywords": ("b.tech", "b.e", "engineering", "cse", "ece", "eee", "mechanical", "civil", "chemical", "aerospace"),
    },
    "computing": {
        "label": "Computer Applications & IT",
        "course_categories": ["Computers", "Science & Computing"],
        "department_names": {"Computing"},
        "keywords": ("bca", "computer", "cse", "it", "ai", "data", "software", "cyber", "ict", "computing"),
    },
    "science": {
        "label": "Science & Mathematics",
        "course_categories": ["Science & Computing", "Chemical & Materials"],
        "department_names": {"Pure Science"},
        "keywords": ("b.sc", "m.sc", "physics", "chemistry", "mathematics", "statistics", "biotech", "science"),
    },
    "business": {
        "label": "Business & Commerce",
        "course_categories": ["Business & Commerce"],
        "department_names": {"Business & Finance"},
        "keywords": ("bba", "b.com", "bms", "management", "finance", "commerce", "economics", "business"),
    },
    "architecture": {
        "label": "Architecture & Planning",
        "course_categories": ["Architecture & Design", "Infrastructure & Core"],
        "department_names": {"Design & Built Space", "Infrastructure"},
        "keywords": ("b.arch", "b.plan", "architecture", "planning", "civil"),
    },
    "design": {
        "label": "Design & Creative Arts",
        "course_categories": ["Architecture & Design"],
        "department_names": {"Design & Built Space"},
        "keywords": ("b.des", "design", "ux", "fashion", "interior"),
    },
    "agriculture": {
        "label": "Agriculture & Earth Sciences",
        "course_categories": ["Agriculture & Allied"],
        "department_names": {"Agriculture & Earth"},
        "keywords": ("agriculture", "horticulture", "forestry", "agribusiness", "food technology"),
    },
    "law-humanities": {
        "label": "Law, Media & Humanities",
        "course_categories": ["Law, Humanities & Education", "Law & Humanities"],
        "department_names": {"Law, Media & Society"},
        "keywords": ("law", "llb", "media", "journalism", "arts", "humanities", "psychology", "liberal"),
    },
    "not-sure": {
        "label": "Open / All Non-Medical Areas",
        "course_categories": [
            "Computers",
            "Electronics",
            "Mechanical & Manufacturing",
            "Infrastructure & Core",
            "Chemical & Materials",
            "Science & Computing",
            "Business & Commerce",
            "Architecture & Design",
            "Agriculture & Allied",
            "Law, Humanities & Education",
        ],
        "department_names": set(),
        "keywords": (),
    },
}

BUDGET_LABELS: dict[str, str] = {
    "50000": "Up to ₹50,000 / year",
    "125000": "Up to ₹1.25 Lakh / year",
    "250000": "Up to ₹2.5 Lakh / year",
    "500000": "Up to ₹5 Lakh / year",
    "any": "Open / Any budget",
}

ENTRANCE_LABELS: dict[str, str] = {
    "taken": "Already taken an entrance exam",
    "planning": "Planning to take an entrance exam",
    "eapcet": "EAPCET / State CET",
    "jee": "JEE Main",
    "other": "Other examination (CUET / NATA / UCEED / University test)",
    "no-exam": "Haven't taken any entrance exam",
    "exploring": "Not sure yet",
}

PRIORITY_LABELS: dict[str, str] = {
    "fees": "Affordable fees",
    "placements": "Placement information",
    "academics": "Academic quality",
    "location": "Preferred location",
    "hostel": "Hostel and facilities",
    "internships": "Practical & Project Exposure",
    "balance": "Balanced choice",
}


def normalize_discovery_answers(raw: Any) -> dict[str, Any]:
    """Sanitize incoming 5-step discovery answers into consistent fields (supporting multi-select priorities)."""
    raw = raw or {}
    study_area = (raw.get("study_area") or "not-sure").strip().lower()
    if study_area not in STUDY_AREA_META:
        study_area = "not-sure"

    state = (raw.get("state") or "").strip()
    city = (raw.get("city") or "").strip()
    raw_anywhere = str(raw.get("anywhere") or "").strip().lower()
    if raw_anywhere in {"1", "true", "yes", "on"}:
        anywhere = "1"
        state = ""
        city = ""
    elif state or city:
        anywhere = ""
    else:
        anywhere = "1"

    budget_raw = str(raw.get("budget_max") or "any").strip()
    if not budget_raw:
        budget_raw = "any"

    entrance = (raw.get("entrance") or "exploring").strip().lower()
    if entrance == "not-sure":
        entrance = "exploring"
    if entrance not in ENTRANCE_LABELS:
        entrance = "exploring"
    exam_name_opt = (raw.get("exam_name") or "").strip()

    # Support multi-select checkboxes (`priorities`) AND legacy single `priority`
    raw_list: list[str] = []
    if hasattr(raw, "getlist"):
        raw_list = [str(v).strip().lower() for v in raw.getlist("priorities") if str(v).strip()]
    elif isinstance(raw.get("priorities"), list):
        raw_list = [str(v).strip().lower() for v in raw["priorities"] if str(v).strip()]
    if not raw_list and raw.get("priority"):
        raw_list = [p.strip().lower() for p in str(raw.get("priority")).split(",") if p.strip()]
    priorities = [p for p in raw_list if p in PRIORITY_LABELS] or ["balance"]

    return {
        "study_area": study_area,
        "state": state,
        "city": city,
        "anywhere": anywhere,
        "budget_max": budget_raw,
        "entrance": entrance,
        "exam_name": exam_name_opt,
        "priority": ",".join(priorities),
        "priorities": priorities,
    }


def format_discovery_summary(answers: dict[str, Any]) -> list[dict[str, str]]:
    """Convert normalized answers into structured Student Discovery Summary cards."""
    norm = normalize_discovery_answers(answers)
    if norm["anywhere"] == "1":
        loc_val = "Anywhere in India"
    elif norm["state"] and norm["city"]:
        loc_val = f"{norm['city']}, {norm['state']}"
    else:
        loc_val = norm["state"] or norm["city"] or "Anywhere in India"

    budget_val = BUDGET_LABELS.get(norm["budget_max"])
    if not budget_val:
        try:
            budget_val = f"Up to ₹{int(float(norm['budget_max'])):,} / year"
        except (TypeError, ValueError):
            budget_val = "Open / Any budget"

    entrance_val = ENTRANCE_LABELS[norm["entrance"]]
    if norm.get("exam_name"):
        entrance_val = f"{entrance_val} ({norm['exam_name']})"
    prio_labels = [PRIORITY_LABELS[p] for p in norm["priorities"] if p in PRIORITY_LABELS]

    return [
        {"step": "Step 1", "label": "Study Area", "value": STUDY_AREA_META[norm["study_area"]]["label"]},
        {"step": "Step 2", "label": "Preferred Location", "value": loc_val},
        {"step": "Step 3", "label": "Annual Tuition Budget", "value": budget_val},
        {"step": "Step 4", "label": "Entrance Examination", "value": entrance_val},
        {"step": "Step 5", "label": "Your Priorities", "value": ", ".join(prio_labels) or "Balanced choice"},
    ]


def assess_course_eligibility(
    course_offering: CollegeCourse,
    entrance_situation: str,
) -> tuple[str, str]:
    """Return (status_label, explanation). Never guarantees admission or assumes from rank alone."""
    elig_text = (course_offering.eligibility or "").strip()
    exam_text = (course_offering.entrance_exam or "").strip()
    route_text = (course_offering.admission_route or "").strip()

    if not elig_text and not exam_text and not route_text:
        return (
            "Verification Pending",
            "Official eligibility and entrance criteria for this course have not been verified in the current dataset.",
        )

    exam_lower = exam_text.lower()
    route_lower = route_text.lower()

    if entrance_situation == "no-exam":
        if any(k in route_lower for k in ("merit", "class 12", "direct merit", "counselling without")):
            return (
                "Conditional",
                f"Mentions Class 12 merit / direct institutional route ({route_text or 'check rules'}), subject to marks eligibility ({elig_text or 'verify official criteria'}).",
            )
        if exam_text and "none" not in exam_lower and "merit" not in exam_lower:
            return (
                "Not eligible",
                f"This listing specifies {exam_text}. Check whether an institutional Class 12 merit route is offered.",
            )
        return (
            "Conditional",
            f"Subject to published Class 12 subject & percentage requirements ({elig_text or 'verify with institution'}).",
        )

    if entrance_situation in {"eapcet", "jee", "other"}:
        token = {"eapcet": "eapcet", "jee": "jee", "other": ""}[entrance_situation]
        if token and token in exam_lower:
            return (
                "Conditional",
                f"Accepts {exam_text}. Final eligibility depends on Class 12 requirements ({elig_text or 'check official portal'}) and seat allotment.",
            )
        if not exam_text:
            return ("Verification Pending", "Entrance exam requirement is not published for this course.")
        return (
            "Conditional",
            f"Listed entrance exam: {exam_text}. Check whether your exam score or merit route is accepted officially.",
        )

    return (
        "Conditional",
        f"Verify Class 12 eligibility ({elig_text or 'see prospectus'}) and admission route ({exam_text or route_text or 'Not Published'}).",
    )


def _course_matches_study_area(cc: CollegeCourse, area_key: str) -> bool:
    if area_key == "not-sure":
        return True
    meta = STUDY_AREA_META[area_key]
    if cc.department_name and cc.department_name in meta["department_names"]:
        return True
    haystack = f"{cc.course_name or ''} {cc.branch_name or ''} {cc.degree or ''} {cc.specialization or ''}".lower()
    return any(
        (re.search(rf"\b{re.escape(kw)}\b", haystack) if len(kw) <= 3 else (kw in haystack))
        for kw in meta["keywords"]
    )


def _college_matches_study_area(
    ccs: list[CollegeCourse],
    depts: list[Department],
    area_key: str,
) -> tuple[bool, list[CollegeCourse]]:
    if area_key == "not-sure":
        return True, ccs
    meta = STUDY_AREA_META[area_key]
    matched_ccs = [cc for cc in ccs if _course_matches_study_area(cc, area_key)]
    dept_match = any(d.department_name in meta["department_names"] for d in depts if d.department_name)
    if matched_ccs or dept_match:
        return True, matched_ccs or ccs
    # Exclude institutions that explicitly list programmes/departments only in unrelated fields
    return False, []


def _extract_fee_summary(
    ccs: list[CollegeCourse],
    fees: list[FeeRecord],
    college: College,
) -> dict[str, Any]:
    """Compute strictly separated Official Fee vs Indicative Estimate summary."""
    official_amounts: list[float] = [
        float(cc.tuition_fee) for cc in ccs if cc.tuition_fee is not None and cc.tuition_fee > 0
    ]
    indicative_amounts: list[float] = []
    fee_year = next((f.academic_year for f in fees if f.academic_year), None) or (
        next((cc.academic_year for cc in ccs if cc.academic_year), None)
    )

    for fr in fees:
        is_ind = (fr.fee_type or "").lower().startswith("indicative") or (
            fr.verification_status or ""
        ).lower() == "indicative estimate"
        if fr.tuition_fee_annual is not None and fr.tuition_fee_annual > 0:
            if is_ind:
                indicative_amounts.append(float(fr.tuition_fee_annual))
            else:
                official_amounts.append(float(fr.tuition_fee_annual))

    if official_amounts:
        return {
            "label": "Official Fee",
            "min_annual": min(official_amounts),
            "max_annual": max(official_amounts),
            "year": fee_year,
            "note": None,
        }
    if indicative_amounts or college.indicative_fee_range:
        return {
            "label": "Indicative Estimate",
            "min_annual": min(indicative_amounts) if indicative_amounts else None,
            "max_annual": max(indicative_amounts) if indicative_amounts else None,
            "year": fee_year or "2026-27",
            "note": college.indicative_fee_range,
        }
    return {
        "label": "Not Published",
        "min_annual": None,
        "max_annual": None,
        "year": fee_year,
        "note": None,
    }


def _extract_admission_summary(
    college: College,
    ccs: list[CollegeCourse],
    routes: list[AdmissionRoute],
    entrance: str,
) -> dict[str, Any]:
    """Separate accepted exams from counselling vs institutional admission routes."""
    exams: list[str] = []
    if college.entrance_routes_summary:
        exams.append(college.entrance_routes_summary)
    for cc in ccs:
        if cc.entrance_exam and cc.entrance_exam not in exams:
            exams.append(cc.entrance_exam)

    route_types: list[str] = []
    for r in routes:
        rc = (r.route_category or "").strip()
        if rc and rc not in route_types:
            route_types.append(rc)
    for cc in ccs:
        ar = (cc.admission_route or "").strip()
        if ar and ar not in route_types:
            route_types.append(ar)

    elig_notes = [r.eligibility for r in routes if r.eligibility] + [cc.eligibility for cc in ccs if cc.eligibility]
    joined_exam = " ".join(exams + route_types).lower()

    track_match = False
    if entrance == "eapcet" and "eapcet" in joined_exam:
        track_match = True
    elif entrance == "jee" and "jee" in joined_exam:
        track_match = True
    elif entrance == "other" and any(k in joined_exam for k in ("bitsat", "viteee", "srmjeee", "met", "aeee", "kiitee", "cuet", "nata", "uceed", "university")):
        track_match = True
    elif entrance == "no-exam" and any(k in joined_exam for k in ("merit", "class 12", "direct")):
        track_match = True

    return {
        "exams_text": "; ".join(exams[:2]) if exams else "Not Published",
        "routes_text": ", ".join(route_types[:3]) if route_types else "Check Official Prospectus",
        "eligibility_text": elig_notes[0] if elig_notes else "Verify Class 12 subject & marks rules officially",
        "track_match": track_match,
    }


def run_guided_discovery(
    session: Session,
    answers: dict[str, Any],
    excluded_types: list[str] | None = None,
) -> dict[str, Any]:
    """Filter courses and rank colleges transparently using all 5 student answers."""
    norm = normalize_discovery_answers(answers)
    study_area = norm["study_area"]
    state_pref = norm["state"]
    city_pref = norm["city"]
    anywhere = norm["anywhere"] == "1"
    entrance = norm["entrance"]
    exam_name = (norm.get("exam_name") or "").strip().lower()
    priorities = set(norm.get("priorities") or ["balance"])
    priority = norm["priority"]

    try:
        budget_max = float(norm["budget_max"]) if norm["budget_max"] not in ("", "any") else None
    except (TypeError, ValueError):
        budget_max = None

    excl = _build_exclusion_clause(excluded_types or [])
    count_stmt = select(func.count(College.college_id))
    if excl is not None:
        count_stmt = count_stmt.where(excl)
    total_colleges_in_db = int(session.execute(count_stmt).scalar() or 0)

    # 1. Recommended Courses for Step 1 Study Area
    area_meta = STUDY_AREA_META[study_area]
    courses = list(
        session.execute(
            select(Course)
            .where(Course.category.in_(area_meta["course_categories"]))
            .order_by(Course.is_featured.desc(), Course.course_name)
            .limit(8)
        )
        .scalars()
        .all()
    )

    # 2. Candidate Colleges matching Location (Step 2)
    stmt = select(College)
    if excl is not None:
        stmt = stmt.where(excl)

    if not anywhere:
        if state_pref:
            stmt = stmt.where(College.state.ilike(f"%{state_pref}%"))
        if city_pref:
            like_city = f"%{city_pref}%"
            campus_city_cids = set(
                session.execute(
                    select(Campus.college_id).where(
                        or_(Campus.city.ilike(like_city), Campus.district.ilike(like_city), Campus.campus_name.ilike(like_city))
                    )
                )
                .scalars()
                .all()
            )
            cond = or_(
                College.city.ilike(like_city),
                College.district.ilike(like_city),
                College.college_id.in_(campus_city_cids) if campus_city_cids else False,
            )
            stmt = stmt.where(cond)

    colleges = list(session.execute(stmt).scalars().all())
    cids = [c.college_id for c in colleges]

    # Preload related records cleanly
    cc_map: dict[str, list[CollegeCourse]] = {}
    dept_map: dict[str, list[Department]] = {}
    fee_map: dict[str, list[FeeRecord]] = {}
    route_map: dict[str, list[AdmissionRoute]] = {}
    place_map: dict[str, list[PlacementReport]] = {}
    hostel_map: dict[str, list[HostelCost]] = {}
    src_ids: set[str] = {c.source_id for c in colleges if c.source_id}

    if cids:
        for row in session.execute(select(CollegeCourse).where(CollegeCourse.college_id.in_(cids))).scalars().all():
            cc_map.setdefault(row.college_id, []).append(row)
        for row in session.execute(select(Department).where(Department.college_id.in_(cids))).scalars().all():
            dept_map.setdefault(row.college_id, []).append(row)
        for row in session.execute(select(FeeRecord).where(FeeRecord.college_id.in_(cids))).scalars().all():
            fee_map.setdefault(row.college_id, []).append(row)
        for row in session.execute(select(AdmissionRoute).where(AdmissionRoute.college_id.in_(cids))).scalars().all():
            route_map.setdefault(row.college_id, []).append(row)
        for row in session.execute(select(PlacementReport).where(PlacementReport.college_id.in_(cids))).scalars().all():
            place_map.setdefault(row.college_id, []).append(row)
        for row in session.execute(select(HostelCost).where(HostelCost.college_id.in_(cids))).scalars().all():
            hostel_map.setdefault(row.college_id, []).append(row)

    src_map = {
        s.source_id: s for s in session.execute(select(Source).where(Source.source_id.in_(src_ids))).scalars().all()
    } if src_ids else {}

    restrictive_factors: list[str] = []
    if not anywhere:
        restrictive_factors.append(f"Location filter ({city_pref + ', ' if city_pref else ''}{state_pref or 'selected city'})")
    if budget_max is not None:
        restrictive_factors.append(f"Annual tuition ceiling (₹{int(budget_max):,}/yr)")
    if study_area != "not-sure":
        restrictive_factors.append(f"Study area ({area_meta['label']})")

    matches: list[dict[str, Any]] = []
    for col in colleges:
        ccs = cc_map.get(col.college_id, [])
        depts = dept_map.get(col.college_id, [])
        fees = fee_map.get(col.college_id, [])
        routes = route_map.get(col.college_id, [])
        pls = place_map.get(col.college_id, [])
        hostels = hostel_map.get(col.college_id, [])

        # A. Study area filter
        area_ok, matched_ccs = _college_matches_study_area(ccs, depts, study_area)
        if not area_ok:
            continue

        # C. Budget filter
        fee_info = _extract_fee_summary(matched_ccs or ccs, fees, col)
        min_known_fee = fee_info["min_annual"]
        if budget_max is not None and min_known_fee is not None and min_known_fee > budget_max:
            continue

        # D. Entrance & Eligibility
        sample_cc = matched_ccs[0] if matched_ccs else (ccs[0] if ccs else None)
        elig_track = (
            "eapcet" if "eapcet" in exam_name else (
                "jee" if "jee" in exam_name else (
                    "other" if exam_name else entrance
                )
            )
        )
        if sample_cc:
            elig_status, elig_note = assess_course_eligibility(sample_cc, elig_track)
        else:
            elig_status, elig_note = (
                "Verification Pending",
                "Detailed course eligibility has not been published for this institution yet.",
            )
        adm_info = _extract_admission_summary(col, matched_ccs or ccs, routes, elig_track)

        # E. Exploratory Priority Score (multi-select support, transparent, non-official)
        score = 50.0
        if study_area != "not-sure" and matched_ccs:
            score += min(15.0, len(matched_ccs) * 3.0)
        if adm_info["track_match"] or (exam_name and exam_name in adm_info["exams_text"].lower()):
            score += 12.0
        if (col.verification_status or "").lower() == "verified":
            score += 6.0

        has_median = any(p.median_salary is not None for p in pls)
        if "fees" in priorities:
            if min_known_fee is not None:
                score += max(0.0, (500000.0 - min_known_fee) / 500000.0) * 20.0
            if (col.management_type or "").lower() == "government":
                score += 10.0
        if "placements" in priorities:
            if has_median:
                score += 20.0
            if col.nirf_rank:
                score += max(2.0, (120 - min(col.nirf_rank, 120)) / 10.0)
        if "academics" in priorities:
            if col.naac_grade or col.accreditation:
                score += 12.0
            if col.nirf_rank:
                score += max(4.0, (120 - min(col.nirf_rank, 120)) / 8.0)
            score += min(10.0, len(depts) * 2.0)
        if "location" in priorities:
            if not anywhere and city_pref and col.city and city_pref.lower() in col.city.lower():
                score += 18.0
            if not anywhere and state_pref and col.state and state_pref.lower() in col.state.lower():
                score += 12.0
        if "hostel" in priorities:
            if (col.hostel_available or "").lower() == "yes" or hostels:
                score += 20.0
        if "balance" in priorities or not (priorities & {"fees", "placements", "academics", "location", "hostel"}):
            if min_known_fee is not None and min_known_fee <= 300000:
                score += 8.0
            if col.naac_grade or col.nirf_rank:
                score += 10.0
            if has_median:
                score += 8.0

        reasons: list[str] = []
        if study_area != "not-sure":
            reasons.append(f"Offers programmes relevant to {area_meta['label']}")
        if not anywhere and state_pref and col.state and state_pref.lower() in col.state.lower():
            reasons.append(f"Located in {col.city or col.district or ''}, {col.state}".strip(" ,"))
        if fee_info["label"] == "Official Fee" and min_known_fee is not None:
            reasons.append(f"Official annual tuition from ₹{int(min_known_fee):,}")
        elif fee_info["label"] == "Indicative Estimate":
            reasons.append(f"Indicative tuition estimate: {fee_info['note'] or 'see official site'}")
        else:
            reasons.append("Tuition fee is Not Published — verify directly")
        if adm_info["track_match"]:
            reasons.append(f"Accepts {adm_info['exams_text']}")
        if priority == "hostel" and ((col.hostel_available or "").lower() == "yes" or hostels):
            reasons.append("Hostel facilities recorded")

        v_raw = (col.verification_status or "Verification Pending").strip()
        verif_display = "Verification Pending" if v_raw.lower() in {"awaiting verification", "not verified", ""} else v_raw

        src_obj = src_map.get(col.source_id) if col.source_id else None
        matches.append(
            {
                "college": col,
                "sample_course": sample_cc,
                "programmes": sorted({cc.course_name for cc in (matched_ccs or ccs) if cc.course_name})[:4],
                "departments": sorted({d.department_name for d in depts if d.department_name})[:4],
                "fee_info": fee_info,
                "admission_info": adm_info,
                "eligibility_status": elig_status,
                "eligibility_note": elig_note,
                "verif_display": verif_display,
                "source_title": src_obj.source_title if src_obj else None,
                "source_url": src_obj.source_url if src_obj else None,
                "exploratory_score": round(score, 1),
                "reasons": reasons,
            }
        )

    matches.sort(key=lambda m: (-m["exploratory_score"], m["college"].college_name.lower()))
    top_matches = matches[:24]
    if top_matches:
        from services.college_service import enrich_colleges

        enriched_map = {
            e["college"].college_id: e
            for e in enrich_colleges(session, [m["college"] for m in top_matches])
        }
        for m in top_matches:
            extra = enriched_map.get(m["college"].college_id, {})
            for k in (
                "campuses",
                "primary_campus",
                "departments_count",
                "degrees",
                "specializations",
                "courses_count",
                "course_names",
                "official_min_fee",
                "official_max_fee",
                "min_fee",
                "max_fee",
                "entrance_summary",
                "verified_median",
                "median_year",
                "scholarships_count",
                "scholarship_highlight",
                "nirf_university_rank",
                "nirf_engineering_rank",
                "nirf_year",
            ):
                if k in extra:
                    m[k] = extra[k]

    if total_colleges_in_db == 0:
        state_status = "DATA_NOT_AVAILABLE"
    elif not matches:
        state_status = "NO_MATCHES"
    else:
        state_status = "RESULTS_AVAILABLE"

    return {
        "status": state_status,
        "answers": norm,
        "summary_cards": format_discovery_summary(norm),
        "suggested_courses": courses,
        "college_matches": matches[:24],
        "total_colleges_matched": len(matches),
        "total_colleges_in_db": total_colleges_in_db,
        "restrictive_factors": restrictive_factors,
        "disclaimer": (
            "These results are intended to help you explore suitable options. They do not guarantee "
            "admission or confirm eligibility. Always verify current fees, eligibility, deadlines and "
            "admission requirements through the institution's official website."
        ),
    }
