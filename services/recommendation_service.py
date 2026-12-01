"""Guided 5-step student discovery and explainable eligibility/college matching service."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.college import College
from models.course import CollegeCourse, Course
from services.college_service import _build_exclusion_clause


STUDY_AREA_TO_CATEGORIES: dict[str, list[str]] = {
    "engineering": ["Computers", "Electronics", "Mechanical & Manufacturing", "Infrastructure & Core"],
    "science": ["Science & Computing"],
    "computing": ["Computers", "Science & Computing"],
    "business": ["Business & Commerce"],
    "architecture": ["Architecture & Design"],
    "design": ["Architecture & Design"],
    "not-sure": [
        "Computers",
        "Electronics",
        "Mechanical & Manufacturing",
        "Infrastructure & Core",
        "Science & Computing",
        "Business & Commerce",
        "Architecture & Design",
        "Agriculture & Allied",
    ],
}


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
            "Not verified",
            "Official eligibility and entrance criteria for this course have not been verified in the current dataset.",
        )

    exam_lower = exam_text.lower()
    route_lower = route_text.lower()

    if entrance_situation == "no-exam":
        if any(k in route_lower for k in ("merit", "class 12", "direct merit", "counselling without")):
            return (
                "Conditional",
                f"Course mentions merit/institutional route ({route_text or 'check rules'}), subject to meeting Class 12 marks ({elig_text or 'verify official eligibility'}).",
            )
        if exam_text and "none" not in exam_lower and "merit" not in exam_lower:
            return (
                "Not eligible",
                f"This listing specifies {exam_text}. Explore merit-based routes or check if the institution accepts Class 12 merit.",
            )
        return (
            "Conditional",
            f"Subject to published Class 12 subject & percentage requirements ({elig_text or 'verify with institution'}).",
        )

    if entrance_situation in {"eapcet", "jee", "other"}:
        key_map = {"eapcet": "eapcet", "jee": "jee", "other": ""}
        token = key_map[entrance_situation]
        if token and token in exam_lower:
            return (
                "Conditional",
                f"Matches your exam track ({exam_text}). Final eligibility depends on Class 12 subjects/percentage ({elig_text or 'check rules'}) and official counselling cutoffs.",
            )
        if not exam_text:
            return (
                "Not verified",
                "Entrance exam requirement is not published for this course.",
            )
        return (
            "Conditional",
            f"Listed exam is {exam_text}; check whether your score or Class 12 merit route is accepted under current official rules.",
        )

    # Exploring options
    return (
        "Conditional",
        f"Verify academic prerequisites ({elig_text or 'Class 12 subject rules'}) and entrance/merit route ({exam_text or route_text or 'not published'}).",
    )


def run_guided_discovery(
    session: Session,
    answers: dict[str, Any],
    excluded_types: list[str] | None = None,
) -> dict[str, Any]:
    """Filter courses and colleges transparently using the 5-step guided answers."""
    study_area = (answers.get("study_area") or "not-sure").lower()
    state_pref = (answers.get("state") or "").strip()
    city_pref = (answers.get("city") or "").strip()
    anywhere = bool(answers.get("anywhere")) or (not state_pref and not city_pref)
    budget_max_raw = answers.get("budget_max")
    try:
        budget_max = float(budget_max_raw) if budget_max_raw not in (None, "", "any") else None
    except (TypeError, ValueError):
        budget_max = None
    entrance = (answers.get("entrance") or "exploring").lower()
    priority = (answers.get("priority") or "balance").lower()

    # 1. Suggest relevant Courses
    target_categories = STUDY_AREA_TO_CATEGORIES.get(study_area, STUDY_AREA_TO_CATEGORIES["not-sure"])
    courses = list(
        session.execute(
            select(Course)
            .where(Course.category.in_(target_categories))
            .order_by(Course.is_featured.desc(), Course.course_name)
            .limit(8)
        )
        .scalars()
        .all()
    )

    # 2. Filter Colleges from SQLite (respecting IIT/NIT/IIIT exclusion)
    stmt = select(College)
    excl = _build_exclusion_clause(excluded_types or [])
    if excl is not None:
        stmt = stmt.where(excl)

    if not anywhere:
        if state_pref:
            stmt = stmt.where(College.state.ilike(f"%{state_pref}%"))
        if city_pref:
            stmt = stmt.where(College.city.ilike(f"%{city_pref}%"))

    colleges = list(session.execute(stmt).scalars().all())
    matches: list[dict[str, Any]] = []

    for col in colleges:
        ccs = list(
            session.execute(select(CollegeCourse).where(CollegeCourse.college_id == col.college_id))
            .scalars()
            .all()
        )
        # Filter by budget if specified and fee is known; keep unpublished fees separately noted
        relevant_ccs = ccs
        if budget_max is not None and ccs:
            within = [cc for cc in ccs if cc.tuition_fee is None or cc.tuition_fee <= budget_max]
            if not within:
                continue
            relevant_ccs = within

        best_cc = relevant_ccs[0] if relevant_ccs else None
        if best_cc:
            elig_status, elig_note = assess_course_eligibility(best_cc, entrance)
        else:
            elig_status, elig_note = (
                "Not verified",
                "Course offerings and eligibility are awaiting import/verification for this institution.",
            )

        reasons = []
        if not anywhere and state_pref and col.state and state_pref.lower() in col.state.lower():
            reasons.append(f"Located in {col.state}")
        if budget_max is not None and best_cc and best_cc.tuition_fee is not None:
            reasons.append(f"Listed tuition ₹{int(best_cc.tuition_fee):,}/yr within your budget")
        elif budget_max is not None:
            reasons.append("Tuition fee is not yet published — verify directly")
        if priority == "hostel" and (col.hostel_available or "").lower() == "yes":
            reasons.append("Hostel availability recorded")
        if priority == "fees" and (col.management_type or "").lower() == "government":
            reasons.append("Government institution (typically lower statutory tuition)")

        matches.append(
            {
                "college": col,
                "sample_course": best_cc,
                "eligibility_status": elig_status,
                "eligibility_note": elig_note,
                "reasons": reasons or ["Matches your open exploration filters"],
            }
        )

    return {
        "answers": answers,
        "suggested_courses": courses,
        "college_matches": matches[:20],
        "total_colleges_matched": len(matches),
        "disclaimer": (
            "Guided discovery narrows down options for exploration only. "
            "It never guarantees admission, and final eligibility must be checked against official annual counselling rules."
        ),
    }
