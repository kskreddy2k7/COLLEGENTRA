"""College Decision Studio comparison and plain-language trade-off service."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.college import (
    Accreditation,
    College,
    FeeRecord,
    HostelCost,
    PlacementReport,
    Recruiter,
)
from models.course import CollegeCourse


DEFAULT_WEIGHTS = {
    "placements": 30,
    "fees": 25,
    "academics": 20,
    "location": 15,
    "facilities": 10,
}


def normalize_weights(raw: dict[str, Any] | None) -> dict[str, int]:
    raw = raw or {}
    parsed = {}
    for key, default_val in DEFAULT_WEIGHTS.items():
        try:
            val = max(0, min(100, int(raw.get(key, default_val))))
        except (TypeError, ValueError):
            val = default_val
        parsed[key] = val
    total = sum(parsed.values())
    if total == 0:
        return dict(DEFAULT_WEIGHTS)
    return parsed


def build_college_comparison(
    session: Session,
    college_slugs_or_ids: list[str],
    weights: dict[str, Any] | None = None,
    preferred_state: str = "",
) -> dict[str, Any]:
    clean = [s.strip() for s in college_slugs_or_ids if s and s.strip()][:4]
    norm_weights = normalize_weights(weights)

    columns: list[dict[str, Any]] = []
    for token in clean:
        col = session.execute(
            select(College).where((College.slug == token) | (College.college_id == token))
        ).scalar_one_or_none()
        if not col:
            continue

        ccs = list(
            session.execute(select(CollegeCourse).where(CollegeCourse.college_id == col.college_id)).scalars().all()
        )
        fees = list(session.execute(select(FeeRecord).where(FeeRecord.college_id == col.college_id)).scalars().all())
        hostels = list(session.execute(select(HostelCost).where(HostelCost.college_id == col.college_id)).scalars().all())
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

        tuition_values = [f.tuition_fee_annual for f in fees if f.tuition_fee_annual is not None]
        if not tuition_values:
            tuition_values = [cc.tuition_fee for cc in ccs if cc.tuition_fee is not None]
        min_tuition = min(tuition_values) if tuition_values else None
        max_tuition = max(tuition_values) if tuition_values else None

        # Total estimated cost ONLY where sufficient verified/published fee + hostel components exist
        total_est = None
        if fees and fees[0].total_estimated_annual is not None:
            total_est = fees[0].total_estimated_annual
        elif min_tuition is not None and hostels and hostels[0].annual_hostel_fee is not None:
            total_est = min_tuition + hostels[0].annual_hostel_fee + (hostels[0].mess_fee_annual or 0)

        latest_pl = placements[0] if placements else None
        missing_fields = []
        if min_tuition is None:
            missing_fields.append("Tuition fees")
        if total_est is None:
            missing_fields.append("Total estimated annual cost")
        if not latest_pl or latest_pl.median_salary is None:
            missing_fields.append("Verified median salary")
        if not col.accreditation and not accreds:
            missing_fields.append("Accreditation details")

        columns.append(
            {
                "college": col,
                "courses": ccs,
                "course_count": len(ccs),
                "eligibilities": sorted({cc.eligibility for cc in ccs if cc.eligibility})[:3],
                "min_tuition": min_tuition,
                "max_tuition": max_tuition,
                "total_estimated_annual": total_est,
                "hostels": hostels,
                "accreditations": accreds,
                "latest_placement": latest_pl,
                "recruiters": [r.company_name for r in recruiters[:8]],
                "missing_fields": missing_fields,
            }
        )

    tradeoffs: list[str] = []
    if len(columns) >= 2:
        # Compare fees transparently
        with_fees = [c for c in columns if c["min_tuition"] is not None]
        if len(with_fees) >= 2:
            cheapest = min(with_fees, key=lambda x: x["min_tuition"])
            costliest = max(with_fees, key=lambda x: x["min_tuition"])
            if cheapest["college"].college_id != costliest["college"].college_id:
                diff = costliest["min_tuition"] - cheapest["min_tuition"]
                tradeoffs.append(
                    f"Fee difference: {cheapest['college'].college_name} starts at ₹{int(cheapest['min_tuition']):,}/year "
                    f"compared to ₹{int(costliest['min_tuition']):,}/year at {costliest['college'].college_name} "
                    f"(a ₹{int(diff):,}/year difference in listed tuition)."
                )
        elif len(with_fees) < len(columns):
            missing_names = [c["college"].college_name for c in columns if c["min_tuition"] is None]
            tradeoffs.append(
                f"Fee comparison is incomplete because tuition data is not published for: {', '.join(missing_names)}."
            )

        # Compare verified median placement transparently
        with_median = [
            c for c in columns
            if c["latest_placement"] and c["latest_placement"].median_salary is not None
        ]
        if len(with_median) >= 2:
            highest_med = max(with_median, key=lambda x: x["latest_placement"].median_salary)
            lowest_med = min(with_median, key=lambda x: x["latest_placement"].median_salary)
            if highest_med["college"].college_id != lowest_med["college"].college_id:
                tradeoffs.append(
                    f"Median salary context: {highest_med['college'].college_name} reports a median of "
                    f"₹{int(highest_med['latest_placement'].median_salary):,} "
                    f"(batch/report {highest_med['latest_placement'].graduating_batch or highest_med['latest_placement'].reporting_year}), "
                    f"while {lowest_med['college'].college_name} reports ₹{int(lowest_med['latest_placement'].median_salary):,}."
                )
        elif len(columns) >= 2:
            tradeoffs.append(
                "Placement comparison requires checking missing or unverified placement reports before drawing conclusions."
            )

        # Highlight top priority weight
        top_priority = max(norm_weights.items(), key=lambda kv: kv[1])
        if preferred_state:
            in_state = [
                c["college"].college_name
                for c in columns
                if c["college"].state and preferred_state.lower() in c["college"].state.lower()
            ]
            if in_state:
                tradeoffs.append(f"Location preference ({preferred_state}): matches {', '.join(in_state)}.")
        tradeoffs.append(
            f"Your highest comparison weight right now is '{top_priority[0].title()}' ({top_priority[1]} points). "
            "COLLEGENTRA shows side-by-side verified facts and trade-offs instead of hiding behind an arbitrary single score."
        )

    return {
        "columns": columns,
        "weights": norm_weights,
        "tradeoffs": tradeoffs,
    }
