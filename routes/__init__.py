"""Shared request/session helpers and Blueprint registration for COLLEGENTRA."""
from __future__ import annotations

import secrets
from functools import wraps

from flask import abort, current_app, g, request, session
from sqlalchemy.orm import Session


def get_db() -> Session:
    """Get or create a per-request SQLAlchemy Session."""
    if "db_session" not in g:
        g.db_session = current_app.extensions["db_manager"].session()
    return g.db_session


def get_sqlite_user_id(user) -> int | None:
    """Return an integer SQLite user_id only when using legacy SQLite users (never UUID strings)."""
    if not getattr(user, "is_authenticated", False):
        return None
    uid = getattr(user, "user_id", None)
    return uid if isinstance(uid, int) else None


PUBLIC_CACHEABLE_PREFIXES = (
    "/",
    "/degrees",
    "/courses",
    "/careers",
    "/colleges",
    "/compare",
    "/admissions",
    "/scholarships",
    "/explore",
    "/about",
)


def get_csrf_token() -> str:
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_urlsafe(32)
    return session["_csrf_token"]


def optional_csrf_token() -> str:
    """Defer session cookie writes on anonymous read-only public catalog pages for Vercel CDN caching."""
    if "_csrf_token" in session:
        return session["_csrf_token"]
    if current_app.config.get("TESTING"):
        return get_csrf_token()
    path = request.path or ""
    if request.method == "GET" and (
        path == "/"
        or any(path.startswith(p) for p in PUBLIC_CACHEABLE_PREFIXES if p != "/")
    ):
        return ""
    return get_csrf_token()


def validate_csrf() -> None:
    if not current_app.config.get("WTF_CSRF_ENABLED", True):
        return
    token = session.get("_csrf_token")
    submitted = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
    if not token or not submitted or not secrets.compare_digest(str(token), str(submitted)):
        abort(400, description="Invalid or missing CSRF token.")


def csrf_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            validate_csrf()
        return fn(*args, **kwargs)

    return wrapper
