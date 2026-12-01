"""Admissions, entrance exams, state counselling portals, and scholarships service."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.college import AdmissionRoute, EntranceExam, Scholarship, StateUT


def get_admissions_overview(session: Session, state_filter: str = "") -> dict:
    exams = list(session.execute(select(EntranceExam).order_by(EntranceExam.level, EntranceExam.exam_name)).scalars().all())
    routes = list(session.execute(select(AdmissionRoute).order_by(AdmissionRoute.route_category)).scalars().all())
    states_stmt = select(StateUT).order_by(StateUT.state_name)
    if state_filter:
        states_stmt = states_stmt.where(StateUT.state_name.ilike(f"%{state_filter}%"))
    states = list(session.execute(states_stmt).scalars().all())
    return {
        "exams": exams,
        "routes": routes,
        "states": states,
    }


def list_scholarships(session: Session, state_filter: str = "", provider_filter: str = "") -> list[Scholarship]:
    stmt = select(Scholarship)
    if state_filter:
        stmt = stmt.where(Scholarship.state.ilike(f"%{state_filter}%"))
    if provider_filter:
        stmt = stmt.where(Scholarship.provider.ilike(f"%{provider_filter}%"))
    stmt = stmt.order_by(Scholarship.scholarship_name)
    return list(session.execute(stmt).scalars().all())
