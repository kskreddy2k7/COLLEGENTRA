"""Career, skills, degrees, and salary ORM models."""
from __future__ import annotations

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database.db import Base


class Career(Base):
    __tablename__ = "careers"

    career_id: Mapped[str] = mapped_column(String, primary_key=True)
    slug: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    category: Mapped[str | None] = mapped_column(String)
    tagline: Mapped[str | None] = mapped_column(String)
    what_they_do: Mapped[str | None] = mapped_column(Text)
    daily_responsibilities: Mapped[str | None] = mapped_column(Text)
    tools_and_tech: Mapped[str | None] = mapped_column(Text)
    technical_skills: Mapped[str | None] = mapped_column(Text)
    professional_skills: Mapped[str | None] = mapped_column(Text)
    learning_pathways: Mapped[str | None] = mapped_column(Text)
    industries: Mapped[str | None] = mapped_column(Text)
    higher_studies: Mapped[str | None] = mapped_column(Text)
    salary_note: Mapped[str | None] = mapped_column(Text)
    is_featured: Mapped[int] = mapped_column(Integer, default=0)


class CareerSkill(Base):
    __tablename__ = "career_skills"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    career_id: Mapped[str] = mapped_column(ForeignKey("careers.career_id", ondelete="CASCADE"))
    skill_name: Mapped[str] = mapped_column(String, nullable=False)
    skill_type: Mapped[str | None] = mapped_column(String)


class CareerDegree(Base):
    __tablename__ = "career_degrees"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    career_id: Mapped[str] = mapped_column(ForeignKey("careers.career_id", ondelete="CASCADE"))
    degree_id: Mapped[str | None] = mapped_column(ForeignKey("degrees.degree_id", ondelete="CASCADE"))
    degree_name: Mapped[str] = mapped_column(String, nullable=False)
    pathway_note: Mapped[str | None] = mapped_column(Text)


class CourseCareer(Base):
    __tablename__ = "course_careers"

    course_career_id: Mapped[str] = mapped_column(String, primary_key=True)
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.course_id", ondelete="CASCADE"))
    career_id: Mapped[str] = mapped_column(ForeignKey("careers.career_id", ondelete="CASCADE"))
    relevance_note: Mapped[str | None] = mapped_column(Text)


class SalaryRecord(Base):
    __tablename__ = "salary_records"

    salary_id: Mapped[str] = mapped_column(String, primary_key=True)
    career_id: Mapped[str] = mapped_column(ForeignKey("careers.career_id", ondelete="CASCADE"))
    experience_level: Mapped[str | None] = mapped_column(String)
    salary_range_inr: Mapped[str | None] = mapped_column(String)
    reporting_year: Mapped[str | None] = mapped_column(String)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))
    verification_status: Mapped[str] = mapped_column(String, default="Not verified")
