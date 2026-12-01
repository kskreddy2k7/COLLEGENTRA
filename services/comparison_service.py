"""Factual side-by-side college comparison service (no arbitrary weighted scoring)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.college import (
    Accreditation,
    AdmissionRoute,
    Campus,
    College,
    Department,
    Facility,
    FeeRecord,
    HostelCost,
    PlacementReport,
    Recruiter,
    Source,
    University,
)
from models.course import CollegeCourse


TIER_EXPLANATIONS: dict[str, str] = {
    "TIER 1": "Well-established institution with national admission reach and multiple accredited/ranked indicators.",
    "TIER 2": "Strong regional or multi-state institution with competitive programmes and established infrastructure.",
    "TIER 3": "Established state/regional college primarily serving counselling-route or local admissions.",
}


def _clean_verification_label(raw_status: str | None) -> str:
    low = (raw_status or "").strip().lower()
    if low == "verified":
        return "Officially Verified"
    if low == "partially verified":
        return "Partially Verified"
    return "Verification Pending"


def build_college_comparison(
    session: Session,
    college_slugs_or_ids: list[str],
) -> dict[str, Any]:
    """Assemble factual side-by-side comparison columns for up to four colleges."""
    clean = [s.strip() for s in college_slugs_or_ids if s and s.strip()][:4]

    columns: list[dict[str, Any]] = []
    for token in clean:
        col = session.execute(
            select(College).where((College.slug == token) | (College.college_id == token))
        ).scalar_one_or_none()
        if not col:
            continue

        university = session.get(University, col.university_id) if col.university_id else None
        campuses = list(session.execute(select(Campus).where(Campus.college_id == col.college_id)).scalars().all())
        departments = list(
            session.execute(
                select(Department).where(Department.college_id == col.college_id).order_by(Department.department_name)
            )
            .scalars()
            .all()
        )
        ccs = list(
            session.execute(
                select(CollegeCourse).where(CollegeCourse.college_id == col.college_id).order_by(CollegeCourse.course_name)
            )
            .scalars()
            .all()
        )
        fees = list(session.execute(select(FeeRecord).where(FeeRecord.college_id == col.college_id)).scalars().all())
        routes = list(
            session.execute(select(AdmissionRoute).where(AdmissionRoute.college_id == col.college_id)).scalars().all()
        )
        hostels = list(session.execute(select(HostelCost).where(HostelCost.college_id == col.college_id)).scalars().all())
        facilities = list(session.execute(select(Facility).where(Facility.college_id == col.college_id)).scalars().all())
        accreds = list(
            session.execute(select(Accreditation).where(Accreditation.college_id == col.college_id)).scalars().all()
        )
        placements = list(
            session.execute(
                select(PlacementReport)
                .where(PlacementReport.college_id == col.college_id)
                .order_by(PlacementReport.reporting_year.desc())
            )
            .scalars()
            .all()
        )
        recruiters = list(
            session.execute(select(Recruiter).where(Recruiter.college_id == col.college_id)).scalars().all()
        )

        source_ids = {col.source_id} if col.source_id else set()
        for obj in ccs + fees + routes + hostels + accreds + placements:
            if getattr(obj, "source_id", None):
                source_ids.add(obj.source_id)
        sources = (
            list(session.execute(select(Source).where(Source.source_id.in_(source_ids))).scalars().all())
            if source_ids
            else []
        )

        # Official vs Indicative tuition separation
        official_fees: list[float] = []
        indicative_fees: list[float] = []
        official_year: str | None = None
        indicative_notes: list[str] = []

        for fr in fees:
            is_ind = (fr.fee_type or "").lower().startswith("indicative") or (
                fr.verification_status or ""
            ).lower() == "indicative estimate"
            if is_ind:
                if fr.tuition_fee_annual is not None and fr.tuition_fee_annual > 0:
                    indicative_fees.append(float(fr.tuition_fee_annual))
                if fr.fee_notes:
                    indicative_notes.append(fr.fee_notes)
            else:
                if fr.tuition_fee_annual is not None and fr.tuition_fee_annual > 0:
                    official_fees.append(float(fr.tuition_fee_annual))
                if fr.academic_year and not official_year:
                    official_year = fr.academic_year

        if not official_fees:
            cc_fees = [float(cc.tuition_fee) for cc in ccs if cc.tuition_fee is not None and cc.tuition_fee > 0]
            if cc_fees:
                official_fees.extend(cc_fees)
                if not official_year:
                    official_year = next((cc.academic_year for cc in ccs if cc.academic_year), None)

        degrees = sorted({cc.degree for cc in ccs if cc.degree})
        programmes = sorted({cc.course_name for cc in ccs if cc.course_name})
        dept_names = sorted({d.department_name for d in departments if d.department_name} | {cc.department_name for cc in ccs if cc.department_name})
        specializations = sorted(
            {cc.specialization for cc in ccs if cc.specialization}
            | {cc.branch_name for cc in ccs if cc.branch_name and cc.branch_name not in programmes}
        )

        exams_accepted = sorted(
            ({col.entrance_routes_summary} if col.entrance_routes_summary else set())
            | {cc.entrance_exam for cc in ccs if cc.entrance_exam}
        )
        route_labels = sorted(
            {r.route_category for r in routes if r.route_category}
            | {r.route_name for r in routes if r.route_name}
            | {cc.admission_route for cc in ccs if cc.admission_route}
        )

        accred_parts: list[str] = []
        if col.naac_grade:
            accred_parts.append(f"NAAC: {col.naac_grade}")
        if col.nba_accreditation:
            accred_parts.append(f"NBA: {col.nba_accreditation}")
        if col.ugc_status:
            accred_parts.append(f"UGC: {col.ugc_status}")
        if col.aicte_approval:
            accred_parts.append(f"AICTE: {col.aicte_approval}")
        if col.accreditation and col.accreditation not in " ".join(accred_parts):
            accred_parts.append(col.accreditation)
        for acc in accreds:
            txt = f"{acc.body_name}: {acc.grade_or_status}" if acc.grade_or_status else acc.body_name
            if txt not in accred_parts:
                accred_parts.append(txt)

        tier_label = (col.collegentra_tier or "").strip()
        tier_expl = col.tier_reason or TIER_EXPLANATIONS.get(tier_label.upper(), "")

        facility_names = sorted({f"{f.facility_name} ({f.availability})" if f.availability else f.facility_name for f in facilities if f.facility_name})

        columns.append(
            {
                "college": col,
                "campuses": campuses,
                "affiliation": (university.university_name if university else col.affiliated_university_name) or None,
                "degrees": degrees,
                "programmes": programmes,
                "course_count": len(ccs),
                "departments": dept_names,
                "specializations": specializations,
                "official_min_fee": min(official_fees) if official_fees else None,
                "official_max_fee": max(official_fees) if official_fees else None,
                "official_fee_year": official_year,
                "indicative_fee_range": col.indicative_fee_range or (indicative_notes[0] if indicative_notes else None),
                "indicative_min_fee": min(indicative_fees) if indicative_fees else None,
                "exams_accepted": exams_accepted,
                "admission_routes": route_labels,
                "accreditations_summary": accred_parts,
                "tier_label": tier_label or None,
                "tier_explanation": tier_expl or None,
                "latest_placement": placements[0] if placements else None,
                "placements_count": len(placements),
                "hostels": hostels,
                "facilities_list": facility_names,
                "recruiters": [r.company_name for r in recruiters[:8]],
                "verif_label": _clean_verification_label(col.verification_status),
                "sources": sources,
            }
        )

    return {"columns": columns}
