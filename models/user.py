"""Student accounts, saved journeys, decision studio, and AI guide ORM models."""
from __future__ import annotations

from flask_login import UserMixin
from sqlalchemy import Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from database.db import Base


class User(UserMixin, Base):
    __tablename__ = "users"

    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    full_name: Mapped[str] = mapped_column(String, nullable=False)
    email: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    phone_number: Mapped[str | None] = mapped_column(String)
    role: Mapped[str] = mapped_column(String, default="student")
    email_verified: Mapped[int] = mapped_column(Integer, default=0)
    account_status: Mapped[str] = mapped_column(String, default="active")
    session_version: Mapped[int] = mapped_column(Integer, default=1)
    accepted_terms_at: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str | None] = mapped_column(String)
    last_login_at: Mapped[str | None] = mapped_column(String)

    @property
    def is_active(self) -> bool:
        return self.account_status == "active"

    def get_id(self) -> str:
        return f"{self.user_id}:{self.session_version or 1}"


class StudentProfile(Base):
    __tablename__ = "student_profiles"

    profile_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), unique=True
    )
    education_stage: Mapped[str | None] = mapped_column(String)
    stream: Mapped[str | None] = mapped_column(String)
    class_12_year: Mapped[str | None] = mapped_column(String)
    preferred_degree: Mapped[str | None] = mapped_column(String)
    preferred_course: Mapped[str | None] = mapped_column(String)
    preferred_study_area: Mapped[str | None] = mapped_column(String)
    preferred_state: Mapped[str | None] = mapped_column(String)
    preferred_city: Mapped[str | None] = mapped_column(String)
    budget_max_annual: Mapped[float | None] = mapped_column(Float)
    college_preference: Mapped[str | None] = mapped_column(String)
    hostel_preference: Mapped[str | None] = mapped_column(String)
    entrance_situation: Mapped[str | None] = mapped_column(String)
    priority_focus: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[str | None] = mapped_column(String)
    updated_at: Mapped[str | None] = mapped_column(String)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    token_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    expires_at: Mapped[str] = mapped_column(String, nullable=False)
    used_at: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class SavedCourse(Base):
    __tablename__ = "saved_courses"
    __table_args__ = (UniqueConstraint("user_id", "course_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"))
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.course_id", ondelete="CASCADE"))
    notes: Mapped[str | None] = mapped_column(Text)
    saved_at: Mapped[str] = mapped_column(String, nullable=False)


class SavedCareer(Base):
    __tablename__ = "saved_careers"
    __table_args__ = (UniqueConstraint("user_id", "career_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"))
    career_id: Mapped[str] = mapped_column(ForeignKey("careers.career_id", ondelete="CASCADE"))
    notes: Mapped[str | None] = mapped_column(Text)
    saved_at: Mapped[str] = mapped_column(String, nullable=False)


class SavedCollege(Base):
    __tablename__ = "saved_colleges"
    __table_args__ = (UniqueConstraint("user_id", "college_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"))
    college_id: Mapped[str] = mapped_column(ForeignKey("colleges.college_id", ondelete="CASCADE"))
    notes: Mapped[str | None] = mapped_column(Text)
    saved_at: Mapped[str] = mapped_column(String, nullable=False)


class ApplicationTracker(Base):
    __tablename__ = "application_tracker"

    application_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"))
    college_id: Mapped[str | None] = mapped_column(
        ForeignKey("colleges.college_id", ondelete="SET NULL")
    )
    college_name_custom: Mapped[str | None] = mapped_column(String)
    course_name: Mapped[str | None] = mapped_column(String)
    admission_route: Mapped[str | None] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default="Researching")
    deadline_date: Mapped[str | None] = mapped_column(String)
    notes: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)


class ComparisonSession(Base):
    __tablename__ = "comparison_sessions"

    comparison_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String, nullable=False)
    weights_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class ComparisonItem(Base):
    __tablename__ = "comparison_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    comparison_id: Mapped[int] = mapped_column(
        ForeignKey("comparison_sessions.comparison_id", ondelete="CASCADE")
    )
    college_id: Mapped[str] = mapped_column(ForeignKey("colleges.college_id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer, default=1)


class StudentPreference(Base):
    __tablename__ = "student_preferences"

    pref_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), unique=True
    )
    weight_placements: Mapped[int] = mapped_column(Integer, default=25)
    weight_fees: Mapped[int] = mapped_column(Integer, default=25)
    weight_academics: Mapped[int] = mapped_column(Integer, default=20)
    weight_location: Mapped[int] = mapped_column(Integer, default=15)
    weight_facilities: Mapped[int] = mapped_column(Integer, default=15)
    updated_at: Mapped[str | None] = mapped_column(String)


class ConversationSession(Base):
    __tablename__ = "conversation_sessions"

    session_id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"))
    context_page: Mapped[str | None] = mapped_column(String)
    context_state_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class Message(Base):
    __tablename__ = "messages"

    message_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("conversation_sessions.session_id", ondelete="CASCADE")
    )
    sender: Mapped[str] = mapped_column(String, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    citations_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"

    doc_id: Mapped[str] = mapped_column(String, primary_key=True)
    layer: Mapped[str] = mapped_column(String, nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    slug: Mapped[str | None] = mapped_column(String)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source_ref: Mapped[str | None] = mapped_column(String)
