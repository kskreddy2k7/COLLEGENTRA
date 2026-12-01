"""Degree, course, branch, subject, curriculum, and visual learning ORM models."""
from __future__ import annotations

from sqlalchemy import Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database.db import Base


class DegreeType(Base):
    __tablename__ = "degree_types"

    degree_type_id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    level: Mapped[str | None] = mapped_column(String)
    description: Mapped[str | None] = mapped_column(Text)


class Degree(Base):
    __tablename__ = "degrees"

    degree_id: Mapped[str] = mapped_column(String, primary_key=True)
    slug: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    short_name: Mapped[str] = mapped_column(String, nullable=False)
    degree_type_id: Mapped[str | None] = mapped_column(ForeignKey("degree_types.degree_type_id"))
    category: Mapped[str | None] = mapped_column(String)
    typical_duration: Mapped[str | None] = mapped_column(String)
    duration_varies_note: Mapped[str | None] = mapped_column(Text)
    simple_explanation: Mapped[str | None] = mapped_column(Text)
    what_it_teaches: Mapped[str | None] = mapped_column(Text)
    eligibility_summary: Mapped[str | None] = mapped_column(Text)
    entrance_exams_summary: Mapped[str | None] = mapped_column(Text)
    subjects_summary: Mapped[str | None] = mapped_column(Text)
    practical_learning: Mapped[str | None] = mapped_column(Text)
    career_possibilities: Mapped[str | None] = mapped_column(Text)
    higher_education_options: Mapped[str | None] = mapped_column(Text)
    advantages: Mapped[str | None] = mapped_column(Text)
    limitations: Mapped[str | None] = mapped_column(Text)
    example_roles: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, default=100)


class CourseFamily(Base):
    __tablename__ = "course_families"

    family_id: Mapped[str] = mapped_column(String, primary_key=True)
    slug: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    short_name: Mapped[str] = mapped_column(String, nullable=False)
    tagline: Mapped[str | None] = mapped_column(Text)
    concept_hook: Mapped[str | None] = mapped_column(Text)
    illustration_key: Mapped[str | None] = mapped_column(String)
    cluster_tree_json: Mapped[str | None] = mapped_column(Text)
    learning_sequence_json: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, default=100)


class Course(Base):
    __tablename__ = "courses"

    course_id: Mapped[str] = mapped_column(String, primary_key=True)
    slug: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    course_name: Mapped[str] = mapped_column(String, nullable=False)
    short_name: Mapped[str | None] = mapped_column(String)
    degree_id: Mapped[str | None] = mapped_column(ForeignKey("degrees.degree_id"))
    degree_label: Mapped[str | None] = mapped_column(String)
    family_id: Mapped[str | None] = mapped_column(ForeignKey("course_families.family_id"))
    sub_cluster: Mapped[str | None] = mapped_column(String)
    category: Mapped[str | None] = mapped_column(String)
    concept_hook: Mapped[str | None] = mapped_column(Text)
    simple_explanation: Mapped[str | None] = mapped_column(Text)
    real_world_example: Mapped[str | None] = mapped_column(Text)
    what_students_learn: Mapped[str | None] = mapped_column(Text)
    core_subjects: Mapped[str | None] = mapped_column(Text)
    practical_labs: Mapped[str | None] = mapped_column(Text)
    sample_projects: Mapped[str | None] = mapped_column(Text)
    tools_and_languages: Mapped[str | None] = mapped_column(Text)
    equipment_and_software: Mapped[str | None] = mapped_column(Text)
    math_physics_requirement: Mapped[str | None] = mapped_column(Text)
    difficulty_and_challenges: Mapped[str | None] = mapped_column(Text)
    skills_developed: Mapped[str | None] = mapped_column(Text)
    possible_roles: Mapped[str | None] = mapped_column(Text)
    daily_responsibilities: Mapped[str | None] = mapped_column(Text)
    higher_education: Mapped[str | None] = mapped_column(Text)
    advantages: Mapped[str | None] = mapped_column(Text)
    limitations: Mapped[str | None] = mapped_column(Text)
    who_might_enjoy: Mapped[str | None] = mapped_column(Text)
    world_diagram_json: Mapped[str | None] = mapped_column(Text)
    learning_sequence_json: Mapped[str | None] = mapped_column(Text)
    roadmap_json: Mapped[str | None] = mapped_column(Text)
    related_slugs: Mapped[str | None] = mapped_column(Text)
    is_featured: Mapped[int] = mapped_column(Integer, default=0)


class CourseRelationship(Base):
    __tablename__ = "course_relationships"

    rel_id: Mapped[str] = mapped_column(String, primary_key=True)
    source_course_id: Mapped[str] = mapped_column(ForeignKey("courses.course_id", ondelete="CASCADE"))
    target_course_id: Mapped[str] = mapped_column(ForeignKey("courses.course_id", ondelete="CASCADE"))
    relationship_type: Mapped[str] = mapped_column(String, nullable=False)
    explanation: Mapped[str | None] = mapped_column(Text)


class CourseEligibility(Base):
    __tablename__ = "course_eligibility"

    course_elig_id: Mapped[str] = mapped_column(String, primary_key=True)
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.course_id", ondelete="CASCADE"))
    degree_name: Mapped[str | None] = mapped_column(String)
    stream_requirement: Mapped[str | None] = mapped_column(Text)
    entrance_note: Mapped[str | None] = mapped_column(Text)
    varies_note: Mapped[str | None] = mapped_column(Text)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))


class Branch(Base):
    __tablename__ = "branches"

    branch_id: Mapped[str] = mapped_column(String, primary_key=True)
    course_id: Mapped[str | None] = mapped_column(ForeignKey("courses.course_id", ondelete="CASCADE"))
    branch_name: Mapped[str] = mapped_column(String, nullable=False)
    branch_code: Mapped[str | None] = mapped_column(String)
    description: Mapped[str | None] = mapped_column(Text)


class Specialization(Base):
    __tablename__ = "specializations"

    specialization_id: Mapped[str] = mapped_column(String, primary_key=True)
    course_id: Mapped[str | None] = mapped_column(ForeignKey("courses.course_id", ondelete="CASCADE"))
    branch_id: Mapped[str | None] = mapped_column(ForeignKey("branches.branch_id"))
    name: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)


class Subject(Base):
    __tablename__ = "subjects"

    subject_id: Mapped[str] = mapped_column(String, primary_key=True)
    course_id: Mapped[str | None] = mapped_column(ForeignKey("courses.course_id", ondelete="CASCADE"))
    subject_name: Mapped[str] = mapped_column(String, nullable=False)
    subject_code: Mapped[str | None] = mapped_column(String)
    semester: Mapped[int | None] = mapped_column(Integer)
    subject_type: Mapped[str | None] = mapped_column(String)
    simple_summary: Mapped[str | None] = mapped_column(Text)
    is_official_curriculum: Mapped[int] = mapped_column(Integer, default=0)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))


class Curriculum(Base):
    __tablename__ = "curricula"

    curriculum_id: Mapped[str] = mapped_column(String, primary_key=True)
    course_id: Mapped[str | None] = mapped_column(ForeignKey("courses.course_id", ondelete="CASCADE"))
    university_or_body: Mapped[str | None] = mapped_column(String)
    academic_year: Mapped[str | None] = mapped_column(String)
    semester_summary: Mapped[str | None] = mapped_column(Text)
    is_official: Mapped[int] = mapped_column(Integer, default=0)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))


class CollegeCourse(Base):
    __tablename__ = "college_courses"

    college_course_id: Mapped[str] = mapped_column(String, primary_key=True)
    college_id: Mapped[str] = mapped_column(ForeignKey("colleges.college_id", ondelete="CASCADE"))
    campus_id: Mapped[str | None] = mapped_column(ForeignKey("campuses.campus_id"))
    course_id: Mapped[str | None] = mapped_column(ForeignKey("courses.course_id"))
    branch_id: Mapped[str | None] = mapped_column(ForeignKey("branches.branch_id"))
    degree: Mapped[str | None] = mapped_column(String)
    course_name: Mapped[str] = mapped_column(String, nullable=False)
    department_name: Mapped[str | None] = mapped_column(String)
    campus_name: Mapped[str | None] = mapped_column(String)
    branch_name: Mapped[str | None] = mapped_column(String)
    specialization: Mapped[str | None] = mapped_column(String)
    category_id: Mapped[str | None] = mapped_column(String)
    duration: Mapped[str | None] = mapped_column(String)
    fee_group: Mapped[str | None] = mapped_column(String)
    remarks: Mapped[str | None] = mapped_column(Text)
    eligibility: Mapped[str | None] = mapped_column(Text)
    subject_requirements: Mapped[str | None] = mapped_column(Text)
    min_marks: Mapped[str | None] = mapped_column(String)
    offered_currently: Mapped[str | None] = mapped_column(String)
    entrance_exam: Mapped[str | None] = mapped_column(String)
    admission_route: Mapped[str | None] = mapped_column(String)
    annual_intake: Mapped[int | None] = mapped_column(Integer)
    tuition_fee: Mapped[float | None] = mapped_column(Float)
    academic_year: Mapped[str | None] = mapped_column(String)
    source_url: Mapped[str | None] = mapped_column(String)
    last_verified_date: Mapped[str | None] = mapped_column(String)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))
    verification_status: Mapped[str] = mapped_column(String, default="Awaiting verification")


class LearningModule(Base):
    __tablename__ = "learning_modules"

    module_id: Mapped[str] = mapped_column(String, primary_key=True)
    course_id: Mapped[str | None] = mapped_column(ForeignKey("courses.course_id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String, nullable=False)
    slug: Mapped[str] = mapped_column(String, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    order_index: Mapped[int] = mapped_column(Integer, default=1)


class Lesson(Base):
    __tablename__ = "lessons"

    lesson_id: Mapped[str] = mapped_column(String, primary_key=True)
    module_id: Mapped[str | None] = mapped_column(
        ForeignKey("learning_modules.module_id", ondelete="CASCADE")
    )
    course_id: Mapped[str | None] = mapped_column(ForeignKey("courses.course_id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String, nullable=False)
    topic_key: Mapped[str | None] = mapped_column(String)
    simple_explanation: Mapped[str | None] = mapped_column(Text)
    visual_diagram_type: Mapped[str | None] = mapped_column(String)
    visual_nodes_json: Mapped[str | None] = mapped_column(Text)
    real_life_application: Mapped[str | None] = mapped_column(Text)
    practical_example: Mapped[str | None] = mapped_column(Text)
    activity_question: Mapped[str | None] = mapped_column(Text)
    activity_options_json: Mapped[str | None] = mapped_column(Text)
    activity_answer: Mapped[str | None] = mapped_column(String)
    activity_explanation: Mapped[str | None] = mapped_column(Text)
    related_career_slug: Mapped[str | None] = mapped_column(String)
    order_index: Mapped[int] = mapped_column(Integer, default=1)


class Project(Base):
    __tablename__ = "projects"

    project_id: Mapped[str] = mapped_column(String, primary_key=True)
    course_id: Mapped[str | None] = mapped_column(ForeignKey("courses.course_id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String, nullable=False)
    difficulty: Mapped[str | None] = mapped_column(String)
    description: Mapped[str | None] = mapped_column(Text)
    tools_used: Mapped[str | None] = mapped_column(String)


class LearningResource(Base):
    __tablename__ = "learning_resources"

    resource_id: Mapped[str] = mapped_column(String, primary_key=True)
    course_id: Mapped[str | None] = mapped_column(ForeignKey("courses.course_id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String, nullable=False)
    resource_type: Mapped[str | None] = mapped_column(String)
    url: Mapped[str | None] = mapped_column(String)
    notes: Mapped[str | None] = mapped_column(Text)
