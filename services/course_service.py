"""Degree, course family, course world, typed relationship, curriculum, and visual learning services."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from models.career import Career, CourseCareer
from models.college import College
from models.course import (
    Branch,
    CollegeCourse,
    Course,
    CourseEligibility,
    CourseFamily,
    CourseRelationship,
    Curriculum,
    Degree,
    DegreeType,
    LearningModule,
    Lesson,
    Project,
    Specialization,
    Subject,
)


def list_degrees(session: Session) -> list[Degree]:
    return list(session.execute(select(Degree).order_by(Degree.sort_order, Degree.name)).scalars().all())


def get_degrees_taxonomy(session: Session) -> list[dict[str, Any]]:
    dtypes = list(session.execute(select(DegreeType)).scalars().all())
    degrees = list_degrees(session)
    courses = list(session.execute(select(Course)).scalars().all())

    courses_by_deg: dict[str, list[Course]] = {}
    for c in courses:
        if c.degree_id:
            courses_by_deg.setdefault(c.degree_id, []).append(c)

    by_type: dict[str, list[dict[str, Any]]] = {}
    for d in degrees:
        by_type.setdefault(d.degree_type_id or "OTHER", []).append(
            {
                "degree": d,
                "course_count": len(courses_by_deg.get(d.degree_id, [])),
                "sample_courses": courses_by_deg.get(d.degree_id, [])[:4],
            }
        )

    taxonomy = []
    for dt in dtypes:
        degs = by_type.get(dt.degree_type_id, [])
        if degs:
            taxonomy.append({"degree_type": dt, "degrees": degs})
    return taxonomy


def get_degree_by_slug(session: Session, slug: str) -> tuple[Degree | None, list[Course], DegreeType | None, list[Degree]]:
    degree = session.execute(select(Degree).where(Degree.slug == slug)).scalar_one_or_none()
    if not degree:
        return None, [], None, []
    courses = list(
        session.execute(select(Course).where(Course.degree_id == degree.degree_id).order_by(Course.course_name))
        .scalars()
        .all()
    )
    dtype = session.get(DegreeType, degree.degree_type_id) if degree.degree_type_id else None
    related_degrees = list(
        session.execute(
            select(Degree)
            .where(Degree.degree_type_id == degree.degree_type_id, Degree.degree_id != degree.degree_id)
            .order_by(Degree.sort_order)
        )
        .scalars()
        .all()
    )
    return degree, courses, dtype, related_degrees


def list_course_families(session: Session) -> list[CourseFamily]:
    return list(session.execute(select(CourseFamily).order_by(CourseFamily.sort_order)).scalars().all())


def list_course_categories(session: Session) -> list[str]:
    cats = session.execute(select(Course.category).distinct().where(Course.category.is_not(None))).scalars().all()
    return sorted(set(c for c in cats if c))


def get_explore_map_data(session: Session) -> dict[str, Any]:
    """Return full hierarchical visual map data for /explore across all 10 non-medical families."""
    families = list_course_families(session)
    courses = list(session.execute(select(Course).order_by(Course.is_featured.desc(), Course.course_name)).scalars().all())
    relationships = list(session.execute(select(CourseRelationship)).scalars().all())
    careers = list(session.execute(select(Career)).scalars().all())
    cc_links = list(session.execute(select(CourseCareer)).scalars().all())

    course_by_id = {c.course_id: c for c in courses}
    course_by_slug = {c.slug: c for c in courses}
    career_by_id = {car.career_id: car for car in careers}

    careers_for_course: dict[str, list[dict[str, str]]] = {}
    for link in cc_links:
        car = career_by_id.get(link.career_id)
        if car:
            careers_for_course.setdefault(link.course_id, []).append(
                {"title": car.title, "slug": car.slug}
            )

    rel_for_course: dict[str, list[dict[str, str]]] = {}
    for r in relationships:
        src = course_by_id.get(r.source_course_id)
        tgt = course_by_id.get(r.target_course_id)
        if src and tgt:
            rel_for_course.setdefault(src.course_id, []).append(
                {
                    "slug": tgt.slug,
                    "name": tgt.short_name or tgt.course_name,
                    "full_name": tgt.course_name,
                    "type": r.relationship_type,
                    "explanation": r.explanation or "",
                }
            )
            rel_for_course.setdefault(tgt.course_id, []).append(
                {
                    "slug": src.slug,
                    "name": src.short_name or src.course_name,
                    "full_name": src.course_name,
                    "type": r.relationship_type,
                    "explanation": r.explanation or "",
                }
            )

    family_nodes: list[dict[str, Any]] = []
    for fam in families:
        fam_courses = [c for c in courses if c.family_id == fam.family_id]
        cluster_tree = json.loads(fam.cluster_tree_json) if fam.cluster_tree_json else {}
        clusters_out = []
        placed_slugs = set()
        for cluster_name, slug_list in cluster_tree.items():
            c_items = []
            for s in slug_list:
                c_obj = course_by_slug.get(s)
                if c_obj:
                    placed_slugs.add(s)
                    c_items.append(c_obj)
            if c_items:
                clusters_out.append({"name": cluster_name, "courses": c_items})

        leftover = [c for c in fam_courses if c.slug not in placed_slugs]
        if leftover:
            clusters_out.append({"name": "Additional Programmes", "courses": leftover})

        family_nodes.append(
            {
                "family": fam,
                "course_count": len(fam_courses),
                "clusters": clusters_out,
                "learning_sequence": json.loads(fam.learning_sequence_json) if fam.learning_sequence_json else [],
                "courses": fam_courses,
            }
        )

    return {
        "family_nodes": family_nodes,
        "total_courses": len(courses),
        "total_families": len(families),
        "rel_for_course": rel_for_course,
        "careers_for_course": careers_for_course,
    }


def search_courses(
    session: Session,
    db_path: Path | None = None,
    query: str = "",
    category: str = "",
    degree: str = "",
    family_slug: str = "",
) -> list[Course]:
    stmt = select(Course)
    q = (query or "").strip()

    if q and db_path and db_path.exists():
        matched_ids: list[str] = []
        tokens = [t.replace('"', "") for t in q.split() if t.strip()]
        if tokens:
            fts_query = " ".join(f'"{t}"*' for t in tokens)
            try:
                conn = sqlite3.connect(db_path)
                cur = conn.cursor()
                cur.execute("SELECT course_id FROM courses_fts WHERE courses_fts MATCH ?", (fts_query,))
                matched_ids = [r[0] for r in cur.fetchall()]
                conn.close()
            except sqlite3.Error:
                matched_ids = []
        if matched_ids:
            stmt = stmt.where(Course.course_id.in_(matched_ids))
        else:
            like = f"%{q}%"
            stmt = stmt.where(
                or_(
                    Course.course_name.ilike(like),
                    Course.short_name.ilike(like),
                    Course.simple_explanation.ilike(like),
                    Course.core_subjects.ilike(like),
                    Course.tools_and_languages.ilike(like),
                    Course.sub_cluster.ilike(like),
                )
            )
    elif q:
        like = f"%{q}%"
        stmt = stmt.where(
            or_(
                Course.course_name.ilike(like),
                Course.short_name.ilike(like),
                Course.simple_explanation.ilike(like),
                Course.core_subjects.ilike(like),
            )
        )

    if category:
        stmt = stmt.where(Course.category == category)
    if family_slug:
        fam = session.execute(select(CourseFamily).where(CourseFamily.slug == family_slug)).scalar_one_or_none()
        if fam:
            stmt = stmt.where(Course.family_id == fam.family_id)
    if degree:
        stmt = stmt.where(or_(Course.degree_label.ilike(f"%{degree}%"), Course.degree_id == degree))

    stmt = stmt.order_by(Course.is_featured.desc(), Course.course_name.asc())
    return list(session.execute(stmt).scalars().all())


def _serialize_lessons(lessons_raw: list[Lesson]) -> list[dict[str, Any]]:
    out = []
    for l in lessons_raw:
        out.append(
            {
                "lesson_id": l.lesson_id,
                "title": l.title,
                "topic_key": l.topic_key,
                "simple_explanation": l.simple_explanation,
                "visual_diagram_type": l.visual_diagram_type,
                "visual_nodes": json.loads(l.visual_nodes_json) if l.visual_nodes_json else [],
                "real_life_application": l.real_life_application,
                "practical_example": l.practical_example,
                "activity_question": l.activity_question,
                "activity_options": json.loads(l.activity_options_json) if l.activity_options_json else [],
                "activity_answer": l.activity_answer,
                "activity_explanation": l.activity_explanation,
                "related_career_slug": l.related_career_slug,
            }
        )
    return out


def get_course_detail(session: Session, slug: str) -> dict[str, Any] | None:
    course = session.execute(select(Course).where(Course.slug == slug)).scalar_one_or_none()
    if not course:
        return None

    degree = session.get(Degree, course.degree_id) if course.degree_id else None
    family = session.get(CourseFamily, course.family_id) if course.family_id else None
    branches = list(
        session.execute(select(Branch).where(Branch.course_id == course.course_id)).scalars().all()
    )
    specializations = list(
        session.execute(select(Specialization).where(Specialization.course_id == course.course_id)).scalars().all()
    )
    course_eligibility = session.execute(
        select(CourseEligibility).where(CourseEligibility.course_id == course.course_id)
    ).scalar_one_or_none()

    subjects = list(
        session.execute(
            select(Subject).where(Subject.course_id == course.course_id).order_by(Subject.semester, Subject.subject_name)
        )
        .scalars()
        .all()
    )
    official_subjects = [s for s in subjects if s.is_official_curriculum == 1]
    illustrative_subjects = [s for s in subjects if s.is_official_curriculum != 1]

    curricula = list(
        session.execute(select(Curriculum).where(Curriculum.course_id == course.course_id)).scalars().all()
    )
    projects = list(
        session.execute(select(Project).where(Project.course_id == course.course_id)).scalars().all()
    )
    modules = list(
        session.execute(
            select(LearningModule)
            .where(LearningModule.course_id == course.course_id)
            .order_by(LearningModule.order_index)
        )
        .scalars()
        .all()
    )
    lessons_raw = list(
        session.execute(
            select(Lesson)
            .where(Lesson.course_id == course.course_id)
            .order_by(Lesson.order_index)
        )
        .scalars()
        .all()
    )
    lessons_source_label = course.short_name or course.course_name
    if not lessons_raw and family:
        # Provide the family's core visual learning map (never CSE's map for non-CSE families!)
        fam_course_ids = [
            cid
            for cid in session.execute(
                select(Course.course_id).where(Course.family_id == family.family_id)
            ).scalars().all()
        ]
        if fam_course_ids:
            lessons_raw = list(
                session.execute(
                    select(Lesson)
                    .where(Lesson.course_id.in_(fam_course_ids))
                    .order_by(Lesson.order_index)
                )
                .scalars()
                .all()
            )[:8]
            lessons_source_label = f"{family.short_name} Foundation"

    lessons = _serialize_lessons(lessons_raw)

    career_links = session.execute(
        select(Career, CourseCareer.relevance_note)
        .join(CourseCareer, CourseCareer.career_id == Career.career_id)
        .where(CourseCareer.course_id == course.course_id)
    ).all()

    # Typed relationships (bidirectional)
    rels_raw = session.execute(
        select(CourseRelationship).where(
            or_(
                CourseRelationship.source_course_id == course.course_id,
                CourseRelationship.target_course_id == course.course_id,
            )
        )
    ).scalars().all()
    typed_relationships: list[dict[str, Any]] = []
    seen_targets: set[str] = set()
    for r in rels_raw:
        other_id = r.target_course_id if r.source_course_id == course.course_id else r.source_course_id
        if other_id in seen_targets:
            continue
        other = session.get(Course, other_id)
        if other:
            seen_targets.add(other_id)
            typed_relationships.append(
                {
                    "course": other,
                    "relationship_type": r.relationship_type,
                    "explanation": r.explanation,
                }
            )

    related_courses: list[Course] = []
    if course.related_slugs:
        slugs = [s.strip() for s in course.related_slugs.split(",") if s.strip()]
        if slugs:
            related_courses = list(
                session.execute(select(Course).where(Course.slug.in_(slugs))).scalars().all()
            )

    world_diagram = json.loads(course.world_diagram_json) if course.world_diagram_json else None
    learning_sequence = json.loads(course.learning_sequence_json) if course.learning_sequence_json else []
    roadmap = json.loads(course.roadmap_json) if course.roadmap_json else []

    offering_stmt = (
        select(College, CollegeCourse)
        .join(CollegeCourse, CollegeCourse.college_id == College.college_id)
        .where(
            or_(
                CollegeCourse.course_id == course.course_id,
                CollegeCourse.course_name.ilike(f"%{course.course_name}%"),
                CollegeCourse.course_name.ilike(f"%{course.short_name}%") if course.short_name else False,
            )
        )
        .order_by(College.collegentra_tier.asc(), College.college_name.asc())
    )
    offering_raw = session.execute(offering_stmt).all()
    seen_col_campus: set[tuple[str, str]] = set()
    offering_colleges: list[tuple[College, CollegeCourse]] = []
    for col, cc in offering_raw:
        sig = (col.college_id, (cc.campus_name or col.city or "").lower())
        if sig in seen_col_campus:
            continue
        seen_col_campus.add(sig)
        offering_colleges.append((col, cc))
        if len(offering_colleges) >= 36:
            break

    return {
        "course": course,
        "degree": degree,
        "family": family,
        "branches": branches,
        "specializations": specializations,
        "course_eligibility": course_eligibility,
        "official_subjects": official_subjects,
        "illustrative_subjects": illustrative_subjects,
        "curricula": curricula,
        "projects": projects,
        "modules": modules,
        "lessons": lessons,
        "lessons_source_label": lessons_source_label,
        "career_links": career_links,
        "typed_relationships": typed_relationships,
        "related_courses": related_courses,
        "world_diagram": world_diagram,
        "learning_sequence": learning_sequence,
        "roadmap": roadmap,
        "offering_colleges": offering_colleges,
    }


def compare_courses(session: Session, slugs: list[str]) -> list[Course]:
    clean = [s.strip() for s in slugs if s and s.strip()][:4]
    if not clean:
        return []
    courses = list(session.execute(select(Course).where(Course.slug.in_(clean))).scalars().all())
    by_slug = {c.slug: c for c in courses}
    return [by_slug[s] for s in clean if s in by_slug]
