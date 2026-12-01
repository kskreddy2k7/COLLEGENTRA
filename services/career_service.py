"""Career discovery and detail services."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from models.career import Career, CareerDegree, CareerSkill, CourseCareer, SalaryRecord
from models.course import Course


def list_career_categories(session: Session) -> list[str]:
    cats = session.execute(select(Career.category).distinct().where(Career.category.is_not(None))).scalars().all()
    return sorted(set(c for c in cats if c))


def list_career_ecosystem(session: Session) -> list[dict[str, Any]]:
    """Group careers into domain clusters with linked courses and degrees for visual ecosystem browsing."""
    careers = list(session.execute(select(Career).order_by(Career.is_featured.desc(), Career.title)).scalars().all())
    cc_links = session.execute(
        select(CourseCareer.career_id, Course.course_name, Course.short_name, Course.slug)
        .join(Course, Course.course_id == CourseCareer.course_id)
    ).all()
    deg_links = session.execute(select(CareerDegree)).scalars().all()

    courses_by_car: dict[str, list[dict[str, str]]] = {}
    for cid, cname, short, slug in cc_links:
        courses_by_car.setdefault(cid, []).append({"name": short or cname, "slug": slug})

    degs_by_car: dict[str, list[str]] = {}
    for dl in deg_links:
        degs_by_car.setdefault(dl.career_id, []).append(dl.degree_name)

    grouped: dict[str, list[dict[str, Any]]] = {}
    for car in careers:
        cat = car.category or "Other Pathways"
        grouped.setdefault(cat, []).append(
            {
                "career": car,
                "courses": courses_by_car.get(car.career_id, [])[:5],
                "degrees": degs_by_car.get(car.career_id, [])[:4],
            }
        )
    return [{"category": cat, "items": items} for cat, items in grouped.items()]
    cats = session.execute(select(Career.category).distinct().where(Career.category.is_not(None))).scalars().all()
    return sorted(set(c for c in cats if c))


def search_careers(
    session: Session,
    db_path: Path | None = None,
    query: str = "",
    category: str = "",
) -> list[Career]:
    stmt = select(Career)
    q = (query or "").strip()
    if q and db_path and db_path.exists():
        matched_ids: list[str] = []
        tokens = [t.replace('"', "") for t in q.split() if t.strip()]
        if tokens:
            fts_query = " ".join(f'"{t}"*' for t in tokens)
            try:
                conn = sqlite3.connect(db_path)
                cur = conn.cursor()
                cur.execute("SELECT career_id FROM careers_fts WHERE careers_fts MATCH ?", (fts_query,))
                matched_ids = [r[0] for r in cur.fetchall()]
                conn.close()
            except sqlite3.Error:
                matched_ids = []
        if matched_ids:
            stmt = stmt.where(Career.career_id.in_(matched_ids))
        else:
            like = f"%{q}%"
            stmt = stmt.where(
                or_(
                    Career.title.ilike(like),
                    Career.what_they_do.ilike(like),
                    Career.tools_and_tech.ilike(like),
                    Career.industries.ilike(like),
                )
            )
    elif q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Career.title.ilike(like), Career.what_they_do.ilike(like)))

    if category:
        stmt = stmt.where(Career.category == category)

    stmt = stmt.order_by(Career.is_featured.desc(), Career.title.asc())
    return list(session.execute(stmt).scalars().all())


def get_career_detail(session: Session, slug: str) -> dict[str, Any] | None:
    career = session.execute(select(Career).where(Career.slug == slug)).scalar_one_or_none()
    if not career:
        return None
    skills = list(
        session.execute(select(CareerSkill).where(CareerSkill.career_id == career.career_id)).scalars().all()
    )
    degrees = list(
        session.execute(select(CareerDegree).where(CareerDegree.career_id == career.career_id)).scalars().all()
    )
    courses = list(
        session.execute(
            select(Course, CourseCareer.relevance_note)
            .join(CourseCareer, CourseCareer.course_id == Course.course_id)
            .where(CourseCareer.career_id == career.career_id)
        ).all()
    )
    salaries = list(
        session.execute(select(SalaryRecord).where(SalaryRecord.career_id == career.career_id)).scalars().all()
    )
    return {
        "career": career,
        "technical_skills": [s.skill_name for s in skills if s.skill_type == "technical"],
        "professional_skills": [s.skill_name for s in skills if s.skill_type == "professional"],
        "degrees": degrees,
        "courses": courses,
        "salaries": salaries,
    }
