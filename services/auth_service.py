"""Authentication, password security, rate limiting, and personal action replay services."""
from __future__ import annotations

import hashlib
import logging
import os
import re
import secrets
import smtplib
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Any
from urllib.parse import urlsplit

from flask import current_app
from sqlalchemy import select
from sqlalchemy.orm import Session
from werkzeug.security import check_password_hash, generate_password_hash

from models.career import Career
from models.college import College
from models.course import Course
from models.user import (
    PasswordResetToken,
    SavedCareer,
    SavedCollege,
    SavedCourse,
    StudentPreference,
    StudentProfile,
    User,
)

logger = logging.getLogger(__name__)

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$")
PHONE_REGEX = re.compile(r"^[+\d\s()-]{7,20}$")

SMART_PROMPTS: dict[str, dict[str, str]] = {
    "save_course": {
        "kicker": "SAVE COURSE DISCOVERY",
        "title": "Keep this course in your future list.",
        "subtitle": "Sign in to save this discovery and return to it whenever you want.",
    },
    "save_college": {
        "kicker": "BOOKMARK COLLEGE",
        "title": "Found a college you like?",
        "subtitle": "Create your free account to save colleges and compare your favourites later.",
    },
    "save_career": {
        "kicker": "SAVE CAREER PATHWAY",
        "title": "Keep this career path in mind.",
        "subtitle": "Sign in to save careers and revisit the degrees, skills, and courses behind them.",
    },
    "save_comparison": {
        "kicker": "SAVE DECISION STUDIO SHORTLIST",
        "title": "Save this comparison for later.",
        "subtitle": "Sign in to keep your custom priority weights and shortlisted colleges together.",
    },
    "my_future": {
        "kicker": "MY FUTURE SPACE",
        "title": "Your journey, all in one place.",
        "subtitle": "Sign in to revisit saved courses, colleges, preferences and applications.",
    },
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_email(raw: str | None) -> str:
    return (raw or "").strip().lower()


def is_valid_email(email: str) -> bool:
    if not email or len(email) > 254:
        return False
    return EMAIL_REGEX.match(email) is not None


def validate_phone_number(raw: str | None) -> tuple[bool, str | None]:
    cleaned = (raw or "").strip()
    if not cleaned:
        return True, None
    if PHONE_REGEX.match(cleaned) is None:
        return False, "Please enter a valid phone number (7–20 digits) or leave it blank."
    return True, cleaned


def validate_password_strength(password: str) -> tuple[bool, str]:
    if not password or len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if not any(ch.isalpha() for ch in password) or not any(ch.isdigit() for ch in password):
        return False, "Password must include at least one letter and one number."
    return True, ""


def hash_password(password: str) -> str:
    return generate_password_hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    if not password_hash or not password:
        return False
    return check_password_hash(password_hash, password)


def hash_reset_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def is_safe_next_url(target: str | None) -> bool:
    """Allow only relative internal paths; reject external URLs and protocol-relative tricks."""
    if not target:
        return False
    candidate = target.strip()
    if not candidate.startswith("/") or candidate.startswith("//") or candidate.startswith("/\\"):
        return False
    if "\\" in candidate or any(ord(ch) < 32 for ch in candidate):
        return False
    parsed = urlsplit(candidate)
    if parsed.scheme or parsed.netloc:
        return False
    return True


def safe_next_or_default(target: str | None, default: str) -> str:
    return target.strip() if is_safe_next_url(target) else default


class InMemoryRateLimiter:
    """Thread-safe sliding-window rate limiter scoped per app instance."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def allow(self, action: str, identifier: str, max_attempts: int, window_seconds: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - max(1, window_seconds)
        key = (action, identifier or "anonymous")
        with self._lock:
            bucket = self._events[key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= max_attempts:
                retry_after = max(1, int(bucket[0] + window_seconds - now))
                return False, retry_after
            bucket.append(now)
            return True, 0


def check_rate_limit(action: str, client_key: str, max_attempts: int) -> tuple[bool, int]:
    limiter = current_app.extensions.setdefault("auth_rate_limiter", InMemoryRateLimiter())
    window = int(current_app.config.get("AUTH_RATE_LIMIT_WINDOW_SECONDS", 300))
    return limiter.allow(action, client_key, max_attempts, window)


def register_student_account(
    db: Session,
    *,
    full_name: str,
    email: str,
    password: str,
    role: str = "student",
    phone_number: str | None = None,
    education_stage: str | None = None,
    accepted_terms: bool = True,
) -> tuple[User | None, str | None]:
    clean_name = full_name.strip()
    clean_email = normalize_email(email)
    clean_role = role.strip() if role and role.strip() in {"student", "parent"} else "student"

    if not clean_name or len(clean_name) < 2:
        return None, "Please enter your full name."
    if not is_valid_email(clean_email):
        return None, "Please enter a valid email address."
    ok_pw, pw_msg = validate_password_strength(password)
    if not ok_pw:
        return None, pw_msg
    ok_phone, clean_phone_or_err = validate_phone_number(phone_number)
    if not ok_phone:
        return None, clean_phone_or_err
    if not accepted_terms:
        return None, "Please accept the Privacy Policy and Terms of Use to create an account."

    existing = db.execute(select(User).where(User.email == clean_email)).scalar_one_or_none()
    if existing:
        return None, "An account with this email already exists. Please sign in instead."

    now = utc_now_iso()
    user = User(
        full_name=clean_name,
        email=clean_email,
        password_hash=hash_password(password),
        phone_number=clean_phone_or_err,
        role=clean_role,
        email_verified=0,
        account_status="active",
        session_version=1,
        accepted_terms_at=now if accepted_terms else None,
        created_at=now,
        updated_at=now,
        last_login_at=now,
    )
    db.add(user)
    db.flush()
    db.add(
        StudentProfile(
            user_id=user.user_id,
            education_stage=(education_stage or "").strip() or None,
            created_at=now,
            updated_at=now,
        )
    )
    db.add(StudentPreference(user_id=user.user_id, updated_at=now))
    db.commit()
    return user, None


def authenticate_user(db: Session, email: str, password: str) -> User | None:
    clean_email = normalize_email(email)
    if not clean_email or not password:
        return None
    user = db.execute(select(User).where(User.email == clean_email)).scalar_one_or_none()
    if not user or user.account_status != "active":
        return None
    if not verify_password(user.password_hash, password):
        return None
    user.last_login_at = utc_now_iso()
    db.commit()
    return user


def create_password_reset_token(db: Session, email: str) -> tuple[str | None, User | None]:
    clean_email = normalize_email(email)
    if not is_valid_email(clean_email):
        return None, None
    user = db.execute(select(User).where(User.email == clean_email)).scalar_one_or_none()
    if not user or user.account_status != "active":
        return None, None

    now_dt = datetime.now(timezone.utc)
    expiry_mins = int(current_app.config.get("RESET_TOKEN_EXPIRY_MINUTES", 30))
    raw_token = secrets.token_urlsafe(32)
    token_rec = PasswordResetToken(
        user_id=user.user_id,
        token_hash=hash_reset_token(raw_token),
        expires_at=(now_dt + timedelta(minutes=expiry_mins)).isoformat(),
        created_at=now_dt.isoformat(),
    )
    db.add(token_rec)
    db.commit()
    return raw_token, user


def verify_reset_token(db: Session, raw_token: str) -> PasswordResetToken | None:
    if not raw_token:
        return None
    digest = hash_reset_token(raw_token.strip())
    rec = db.execute(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == digest)
    ).scalar_one_or_none()
    if not rec or rec.used_at is not None:
        return None
    try:
        exp = datetime.fromisoformat(rec.expires_at)
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    if datetime.now(timezone.utc) >= exp:
        return None
    return rec


def consume_reset_token_and_set_password(
    db: Session, raw_token: str, new_password: str
) -> tuple[bool, str]:
    ok_pw, pw_msg = validate_password_strength(new_password)
    if not ok_pw:
        return False, pw_msg
    rec = verify_reset_token(db, raw_token)
    if not rec:
        return False, "This password reset link is invalid, expired, or has already been used."
    user = db.get(User, rec.user_id)
    if not user or user.account_status != "active":
        return False, "This account is no longer active."

    now = utc_now_iso()
    user.password_hash = hash_password(new_password)
    user.session_version = (user.session_version or 1) + 1
    user.updated_at = now
    rec.used_at = now

    # Mark any other open tokens for this user as consumed
    others = db.execute(
        select(PasswordResetToken).where(
            PasswordResetToken.user_id == user.user_id,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.token_id != rec.token_id,
        )
    ).scalars().all()
    for other in others:
        other.used_at = now

    db.commit()
    return True, "Your password has been updated. Please sign in with your new password."


def send_password_reset_email(user_email: str, reset_url: str) -> dict[str, Any]:
    smtp_host = current_app.config.get("SMTP_HOST", "")
    smtp_from = current_app.config.get("SMTP_FROM", "") or "no-reply@collegentra.in"
    if not smtp_host:
        is_local_dev = bool(
            current_app.debug or os.environ.get("FLASK_ENV", "").lower() == "development"
        )
        logger.info("Password reset requested while SMTP is not configured (local_dev=%s)", is_local_dev)
        return {
            "sent": False,
            "local_dev": is_local_dev,
            "dev_reset_url": reset_url if is_local_dev else None,
        }

    msg = EmailMessage()
    msg["Subject"] = "Reset your COLLEGENTRA password"
    msg["From"] = smtp_from
    msg["To"] = user_email
    msg.set_content(
        "Hello,\n\n"
        "We received a request to reset your COLLEGENTRA account password.\n"
        f"Use the single-use link below within {current_app.config.get('RESET_TOKEN_EXPIRY_MINUTES', 30)} minutes:\n\n"
        f"{reset_url}\n\n"
        "If you did not request this, you can safely ignore this email.\n"
    )
    smtp_port = int(current_app.config.get("SMTP_PORT", 587))
    smtp_user = current_app.config.get("SMTP_USER", "")
    smtp_password = current_app.config.get("SMTP_PASSWORD", "")
    use_tls = bool(current_app.config.get("SMTP_USE_TLS", True))
    with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as client:
        if use_tls:
            client.starttls()
        if smtp_user and smtp_password:
            client.login(smtp_user, smtp_password)
        client.send_message(msg)
    return {"sent": True, "local_dev": False, "dev_reset_url": None}


def execute_pending_action(db: Session, user: Any, pending: dict[str, Any] | None) -> tuple[str | None, str | None]:
    """Complete a deferred personal save action after login/registration."""
    if not pending or not isinstance(pending, dict):
        return None, None
    intent = str(pending.get("intent", "")).strip()
    target_id = str(pending.get("target_id", "")).strip()
    next_url = pending.get("next")
    safe_redirect = next_url if is_safe_next_url(next_url) else None
    now = utc_now_iso()

    from services.supabase_client import is_supabase_enabled, sb_save_career, sb_save_college, sb_save_course
    use_sb = is_supabase_enabled()

    if intent == "save_course" and target_id:
        course = db.get(Course, target_id)
        if course:
            if use_sb:
                sb_save_course(str(user.user_id), course)
            else:
                exists = db.execute(
                    select(SavedCourse).where(
                        SavedCourse.user_id == user.user_id,
                        SavedCourse.course_id == target_id,
                    )
                ).scalar_one_or_none()
                if not exists:
                    db.add(SavedCourse(user_id=user.user_id, course_id=target_id, saved_at=now))
                    db.commit()
            return safe_redirect, f"Saved {course.course_name} to My Future Space."

    if intent == "save_college" and target_id:
        col = db.get(College, target_id)
        if col:
            if use_sb:
                sb_save_college(str(user.user_id), col)
            else:
                exists = db.execute(
                    select(SavedCollege).where(
                        SavedCollege.user_id == user.user_id,
                        SavedCollege.college_id == target_id,
                    )
                ).scalar_one_or_none()
                if not exists:
                    db.add(SavedCollege(user_id=user.user_id, college_id=target_id, saved_at=now))
                    db.commit()
            return safe_redirect, f"Saved {col.college_name} to My Future Space."

    if intent == "save_career" and target_id:
        career = db.get(Career, target_id)
        if career:
            if use_sb:
                sb_save_career(str(user.user_id), career)
            else:
                exists = db.execute(
                    select(SavedCareer).where(
                        SavedCareer.user_id == user.user_id,
                        SavedCareer.career_id == target_id,
                    )
                ).scalar_one_or_none()
                if not exists:
                    db.add(SavedCareer(user_id=user.user_id, career_id=target_id, saved_at=now))
                    db.commit()
            return safe_redirect, f"Saved {career.title} to My Future Space."

    return safe_redirect, None


def compute_profile_completion(user: User, profile: StudentProfile | None) -> dict[str, Any]:
    """Summarize profile completion and suggest optional next steps from explicit preferences only."""
    checkpoints = [
        ("education_stage", "Current education stage", getattr(profile, "education_stage", None)),
        ("stream", "Academic stream (MPC / Commerce / Arts)", getattr(profile, "stream", None)),
        ("class_12_year", "Class 12 completion year", getattr(profile, "class_12_year", None)),
        ("preferred_degree", "Preferred degree", getattr(profile, "preferred_degree", None)),
        ("preferred_course", "Preferred course or branch", getattr(profile, "preferred_course", None)),
        ("preferred_state", "Preferred state", getattr(profile, "preferred_state", None)),
        ("preferred_city", "Preferred city", getattr(profile, "preferred_city", None)),
        ("budget_max_annual", "Annual budget range", getattr(profile, "budget_max_annual", None)),
        ("college_preference", "College type preference", getattr(profile, "college_preference", None)),
        ("hostel_preference", "Hostel preference", getattr(profile, "hostel_preference", None)),
        ("entrance_situation", "Entrance exam situation", getattr(profile, "entrance_situation", None)),
    ]
    filled = [label for _key, label, val in checkpoints if val is not None and str(val).strip() != ""]
    missing = [label for _key, label, val in checkpoints if val is None or str(val).strip() == ""]
    percent = round((len(filled) / len(checkpoints)) * 100) if checkpoints else 0
    return {
        "percent": percent,
        "filled_count": len(filled),
        "total_count": len(checkpoints),
        "missing": missing[:3],
    }
