"""Global support requests, feedback, moderated reviews, feature suggestions, and announcements ORM models."""
from __future__ import annotations

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database.db import Base


class SupportRequest(Base):
    __tablename__ = "support_requests"

    request_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"))
    name: Mapped[str | None] = mapped_column(String)
    email: Mapped[str | None] = mapped_column(String)
    visitor_role: Mapped[str] = mapped_column(String, default="Student")
    category: Mapped[str] = mapped_column(String, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    page_url: Mapped[str | None] = mapped_column(String)
    page_title: Mapped[str | None] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default="New")
    admin_notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)


class FeedbackSubmission(Base):
    __tablename__ = "feedback_submissions"

    feedback_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"))
    visitor_role: Mapped[str] = mapped_column(String, default="Student")
    is_anonymous: Mapped[int] = mapped_column(Integer, default=1)
    display_name: Mapped[str | None] = mapped_column(String)
    rating: Mapped[int | None] = mapped_column(Integer)
    liked_text: Mapped[str | None] = mapped_column(Text)
    confused_text: Mapped[str | None] = mapped_column(Text)
    improved_text: Mapped[str | None] = mapped_column(Text)
    feature_request_text: Mapped[str | None] = mapped_column(Text)
    mobile_easy: Mapped[str | None] = mapped_column(String)
    page_context: Mapped[str | None] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default="New")
    admin_notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str | None] = mapped_column(String)


class PublicReview(Base):
    __tablename__ = "public_reviews"

    review_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"))
    display_name: Mapped[str] = mapped_column(String, nullable=False)
    is_anonymous: Mapped[int] = mapped_column(Integer, default=0)
    visitor_role: Mapped[str] = mapped_column(String, default="Student")
    email_private: Mapped[str | None] = mapped_column(String)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    experience_text: Mapped[str] = mapped_column(Text, nullable=False)
    what_was_useful: Mapped[str | None] = mapped_column(Text)
    what_could_improve: Mapped[str | None] = mapped_column(Text)
    moderation_status: Mapped[str] = mapped_column(String, default="pending")
    reviewed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"))
    reviewed_at: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class FeatureSuggestion(Base):
    __tablename__ = "feature_suggestions"

    suggestion_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"))
    submitter_name: Mapped[str | None] = mapped_column(String)
    submitter_email: Mapped[str | None] = mapped_column(String)
    visitor_role: Mapped[str] = mapped_column(String, default="Student")
    category: Mapped[str] = mapped_column(String, nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    details: Mapped[str] = mapped_column(Text, nullable=False)
    page_context: Mapped[str | None] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default="Received")
    admin_notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)


class PlatformAnnouncement(Base):
    __tablename__ = "platform_announcements"

    announcement_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String, nullable=False)
    optional_link: Mapped[str | None] = mapped_column(String)
    publication_status: Mapped[str] = mapped_column(String, default="draft")
    published_date: Mapped[str | None] = mapped_column(String)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"))
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)
