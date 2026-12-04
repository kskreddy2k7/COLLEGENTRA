"""Official Supabase Auth & Row-Level-Security (RLS) Postgres service for COLLEGENTRA.

Uses ONLY SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY (never secret or service_role keys).
Never stores user passwords locally; all auth tokens are validated server-side with Supabase.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

from flask import current_app, g, session
from flask_login import UserMixin
from supabase import Client, ClientOptions, create_client

logger = logging.getLogger(__name__)


class SupabaseUser(UserMixin):
    """Authenticated user backed by a verified Supabase Auth JWT and RLS profile."""

    def __init__(
        self,
        *,
        user_id: str,
        email: str,
        full_name: str = "",
        phone_number: str | None = None,
        role: str = "student",
        email_verified: bool = False,
        created_at: str = "",
    ) -> None:
        self.user_id = str(user_id)
        self.id = str(user_id)
        self.email = (email or "").strip()
        self.full_name = (full_name or "").strip() or self.email.split("@")[0] or "Student"
        self.phone_number = phone_number
        self.role = role if role in {"student", "parent", "admin"} else "student"
        self.email_verified = bool(email_verified)
        self.account_status = "active"
        self.session_version = 1
        self.created_at = created_at

    @property
    def is_active(self) -> bool:
        return True

    def get_id(self) -> str:
        return str(self.user_id)


def is_supabase_enabled() -> bool:
    return bool(
        current_app.config.get("SUPABASE_ENABLED")
        and current_app.config.get("SUPABASE_URL")
        and current_app.config.get("SUPABASE_PUBLISHABLE_KEY")
    )


def create_supabase_client(access_token: str | None = None) -> Client:
    """Create an isolated per-request Supabase client using only the publishable key."""
    url = str(current_app.config["SUPABASE_URL"]).rstrip("/")
    key = str(current_app.config["SUPABASE_PUBLISHABLE_KEY"])
    options = ClientOptions(auto_refresh_token=False, persist_session=False)
    client = create_client(url, key, options=options)
    if access_token:
        client.postgrest.auth(access_token)
    return client


def _friendly_supabase_error(exc: Exception, default_msg: str) -> str:
    msg = str(exc).strip()
    lower = msg.lower()
    if "email not confirmed" in lower:
        return "Please verify your email address before signing in. Check your inbox or request a new link below."
    if "invalid login credentials" in lower:
        return "Invalid email or password. Please check your details and try again."
    if "user already registered" in lower or "already been registered" in lower:
        return "An account with this email already exists. Please sign in instead."
    if "password should be at least" in lower or "weak password" in lower:
        return "Password does not meet security requirements (minimum 8 characters with letter and number)."
    if "rate limit" in lower or "too many requests" in lower:
        return "Too many requests right now. Please wait a short while and try again."
    if "invalid" in lower and "email" in lower:
        return "Please enter a valid email address."
    return msg if len(msg) <= 180 and "api_key" not in lower else default_msg


def _extract_user_fields(sb_user: Any, profile_row: dict[str, Any] | None = None) -> SupabaseUser:
    meta = getattr(sb_user, "user_metadata", None) or {}
    uid = str(getattr(sb_user, "id", ""))
    email = getattr(sb_user, "email", "") or (profile_row.get("email") if profile_row else "") or ""
    confirmed_at = getattr(sb_user, "email_confirmed_at", None) or getattr(sb_user, "confirmed_at", None)
    profile_name = (profile_row or {}).get("full_name") or ""
    meta_name = meta.get("full_name") or ""
    profile_role = (profile_row or {}).get("role")
    meta_role = meta.get("role") if meta.get("role") in {"student", "parent"} else "student"
    role = profile_role if profile_role in {"student", "parent", "admin"} else meta_role
    phone = (profile_row or {}).get("phone_number") or meta.get("phone_number")
    created_at = str(getattr(sb_user, "created_at", "") or (profile_row or {}).get("created_at") or "")
    return SupabaseUser(
        user_id=uid,
        email=email,
        full_name=profile_name or meta_name,
        phone_number=phone,
        role=role,
        email_verified=bool(confirmed_at),
        created_at=created_at,
    )


def _fetch_or_seed_profile(client: Client, sb_user: Any) -> dict[str, Any] | None:
    uid = str(getattr(sb_user, "id", ""))
    if not uid:
        return None
    try:
        resp = (
            client.table("student_profiles")
            .select("*")
            .eq("user_id", uid)
            .limit(1)
            .execute()
        )
        rows = getattr(resp, "data", None) or []
        if rows:
            return rows[0]
        meta = getattr(sb_user, "user_metadata", None) or {}
        role = meta.get("role") if meta.get("role") in {"student", "parent"} else "student"
        seed = {
            "user_id": uid,
            "full_name": (meta.get("full_name") or "").strip(),
            "email": getattr(sb_user, "email", None),
            "phone_number": meta.get("phone_number") or None,
            "role": role,
            "education_stage": meta.get("education_stage") or None,
        }
        up = client.table("student_profiles").upsert(seed, on_conflict="user_id").execute()
        up_rows = getattr(up, "data", None) or []
        return up_rows[0] if up_rows else seed
    except Exception as exc:
        logger.warning("Could not load Supabase student_profiles row for %s: %s", uid, exc)
        return None


def store_supabase_session(access_token: str, refresh_token: str, user_id: str) -> None:
    session["sb_access_token"] = access_token
    session["sb_refresh_token"] = refresh_token
    session["sb_user_id"] = str(user_id)
    session.modified = True


def clear_supabase_session() -> None:
    for k in ("sb_access_token", "sb_refresh_token", "sb_user_id"):
        session.pop(k, None)
    session.modified = True
    g.pop("_sb_user", None)
    g.pop("_sb_client", None)


def get_rls_client() -> Client | None:
    """Return the per-request authenticated Supabase client bound to the student's JWT."""
    if hasattr(g, "_sb_client") and g._sb_client is not None:
        return g._sb_client
    access_token = session.get("sb_access_token")
    if not access_token:
        return None
    client = create_supabase_client(access_token=access_token)
    g._sb_client = client
    return client


def restore_authenticated_user(expected_user_id: str | None = None) -> SupabaseUser | None:
    """Validate access_token server-side with Supabase Auth, refreshing via refresh_token if expired."""
    if hasattr(g, "_sb_user"):
        cached = g._sb_user
        if cached and expected_user_id and str(cached.user_id) != str(expected_user_id):
            return None
        return cached

    access_token = session.get("sb_access_token")
    refresh_token = session.get("sb_refresh_token")
    if not access_token and not refresh_token:
        g._sb_user = None
        return None

    client = create_supabase_client(access_token=access_token)
    sb_user = None
    active_access = access_token

    if access_token:
        try:
            u_resp = client.auth.get_user(access_token)
            sb_user = getattr(u_resp, "user", None)
        except Exception:
            sb_user = None

    if sb_user is None and refresh_token:
        try:
            r_resp = client.auth.refresh_session(refresh_token)
            r_sess = getattr(r_resp, "session", None)
            sb_user = getattr(r_resp, "user", None) or getattr(r_sess, "user", None)
            if r_sess and getattr(r_sess, "access_token", None):
                active_access = r_sess.access_token
                new_refresh = getattr(r_sess, "refresh_token", None) or refresh_token
                uid = str(getattr(sb_user, "id", session.get("sb_user_id", "")))
                store_supabase_session(active_access, new_refresh, uid)
                client = create_supabase_client(access_token=active_access)
        except Exception:
            sb_user = None

    if sb_user is None:
        clear_supabase_session()
        g._sb_user = None
        return None

    uid = str(getattr(sb_user, "id", ""))
    if expected_user_id and uid != str(expected_user_id):
        g._sb_user = None
        return None

    if active_access:
        client.postgrest.auth(active_access)
    g._sb_client = client
    profile_row = _fetch_or_seed_profile(client, sb_user)
    user_obj = _extract_user_fields(sb_user, profile_row)
    g._sb_user = user_obj
    return user_obj


# ---------------------------------------------------------------------------
# Auth Actions (Sign Up, Email Verification, Sign In, Password Reset, Sign Out)
# ---------------------------------------------------------------------------

def sb_register_user(
    *,
    full_name: str,
    email: str,
    password: str,
    role: str = "student",
    phone_number: str | None = None,
    education_stage: str | None = None,
    email_redirect_to: str | None = None,
) -> dict[str, Any]:
    client = create_supabase_client()
    clean_role = role if role in {"student", "parent"} else "student"
    options: dict[str, Any] = {
        "data": {
            "full_name": full_name.strip(),
            "role": clean_role,
            "phone_number": (phone_number or "").strip(),
            "education_stage": (education_stage or "").strip(),
        }
    }
    if email_redirect_to:
        options["email_redirect_to"] = email_redirect_to

    try:
        res = client.auth.sign_up({"email": email, "password": password, "options": options})
    except Exception as exc:
        return {"user": None, "session_active": False, "error": _friendly_supabase_error(exc, "Could not create your account.")}

    sb_user = getattr(res, "user", None)
    sb_sess = getattr(res, "session", None)
    # Note: Supabase returns user with empty identities if email already exists & enumeration protection is enabled
    identities = getattr(sb_user, "identities", None)
    if sb_user is not None and identities is not None and len(identities) == 0:
        return {
            "user": None,
            "session_active": False,
            "error": "An account with this email already exists. Please sign in or reset your password.",
        }

    if sb_sess and getattr(sb_sess, "access_token", None):
        access = sb_sess.access_token
        refresh = getattr(sb_sess, "refresh_token", "") or ""
        uid = str(getattr(sb_user, "id", ""))
        store_supabase_session(access, refresh, uid)
        authed_client = create_supabase_client(access_token=access)
        g._sb_client = authed_client
        prof = _fetch_or_seed_profile(authed_client, sb_user)
        u_obj = _extract_user_fields(sb_user, prof)
        g._sb_user = u_obj
        return {"user": u_obj, "session_active": True, "email_confirmation_required": False, "error": None}

    if sb_user:
        return {"user": _extract_user_fields(sb_user), "session_active": False, "email_confirmation_required": True, "error": None}
    return {"user": None, "session_active": False, "error": "Could not register account right now."}


def sb_resend_verification(email: str, email_redirect_to: str | None = None) -> tuple[bool, str]:
    client = create_supabase_client()
    payload: dict[str, Any] = {"type": "signup", "email": email.strip().lower()}
    if email_redirect_to:
        payload["options"] = {"email_redirect_to": email_redirect_to}
    try:
        client.auth.resend(payload)
        return True, "If an unverified account exists for that email, a fresh verification link has been sent."
    except Exception as exc:
        return False, _friendly_supabase_error(exc, "Could not resend verification email right now.")


def sb_login_user(email: str, password: str) -> tuple[SupabaseUser | None, str | None]:
    client = create_supabase_client()
    try:
        res = client.auth.sign_in_with_password({"email": email.strip().lower(), "password": password})
    except Exception as exc:
        return None, _friendly_supabase_error(exc, "Invalid email or password.")

    sb_user = getattr(res, "user", None)
    sb_sess = getattr(res, "session", None)
    if not sb_user or not sb_sess or not getattr(sb_sess, "access_token", None):
        return None, "Invalid email or password."

    access = sb_sess.access_token
    refresh = getattr(sb_sess, "refresh_token", "") or ""
    uid = str(getattr(sb_user, "id", ""))
    store_supabase_session(access, refresh, uid)

    authed_client = create_supabase_client(access_token=access)
    g._sb_client = authed_client
    prof = _fetch_or_seed_profile(authed_client, sb_user)
    user_obj = _extract_user_fields(sb_user, prof)
    g._sb_user = user_obj
    return user_obj, None


def sb_exchange_auth_callback(
    *,
    auth_code: str = "",
    token_hash: str = "",
    otp_type: str = "",
    access_token: str = "",
    refresh_token: str = "",
) -> tuple[SupabaseUser | None, str | None]:
    """Handle PKCE ?code=, OTP ?token_hash=&type=, or verified token handoff cleanly."""
    client = create_supabase_client()
    sb_user = None
    sb_sess = None
    try:
        if auth_code:
            res = client.auth.exchange_code_for_session({"auth_code": auth_code})
            sb_user = getattr(res, "user", None)
            sb_sess = getattr(res, "session", None)
        elif token_hash and otp_type:
            res = client.auth.verify_otp({"token_hash": token_hash, "type": otp_type})
            sb_user = getattr(res, "user", None)
            sb_sess = getattr(res, "session", None)
        elif access_token:
            u_res = client.auth.get_user(access_token)
            sb_user = getattr(u_res, "user", None)
            if sb_user and refresh_token:
                store_supabase_session(access_token, refresh_token, str(sb_user.id))
                authed_client = create_supabase_client(access_token=access_token)
                g._sb_client = authed_client
                prof = _fetch_or_seed_profile(authed_client, sb_user)
                user_obj = _extract_user_fields(sb_user, prof)
                g._sb_user = user_obj
                return user_obj, None
    except Exception as exc:
        return None, _friendly_supabase_error(exc, "Verification link is invalid or expired.")

    if sb_sess and getattr(sb_sess, "access_token", None) and sb_user:
        access = sb_sess.access_token
        refresh = getattr(sb_sess, "refresh_token", "") or ""
        uid = str(getattr(sb_user, "id", ""))
        store_supabase_session(access, refresh, uid)
        authed_client = create_supabase_client(access_token=access)
        g._sb_client = authed_client
        prof = _fetch_or_seed_profile(authed_client, sb_user)
        user_obj = _extract_user_fields(sb_user, prof)
        g._sb_user = user_obj
        return user_obj, None
    return None, "Verification link is invalid or expired."


def sb_request_password_reset(email: str, redirect_to: str) -> tuple[bool, str | None]:
    client = create_supabase_client()
    try:
        client.auth.reset_password_for_email(email.strip().lower(), {"redirect_to": redirect_to})
        return True, None
    except Exception as exc:
        return False, _friendly_supabase_error(exc, "Could not send password reset email right now.")


def sb_update_password_with_session(new_password: str) -> tuple[bool, str]:
    access_token = session.get("sb_access_token")
    refresh_token = session.get("sb_refresh_token")
    if not access_token or not refresh_token:
        return False, "Your password recovery session has expired. Please request a fresh reset link."
    client = create_supabase_client()
    try:
        client.auth.set_session(access_token, refresh_token)
        res = client.auth.update_user({"password": new_password})
        sb_user = getattr(res, "user", None)
        if not sb_user:
            return False, "Could not update password."
        return True, "Your password has been updated safely."
    except Exception as exc:
        return False, _friendly_supabase_error(exc, "Could not update password. Please request a fresh reset link.")


def sb_logout_user() -> None:
    access_token = session.get("sb_access_token")
    refresh_token = session.get("sb_refresh_token")
    if access_token and refresh_token:
        try:
            client = create_supabase_client()
            client.auth.set_session(access_token, refresh_token)
            client.auth.sign_out()
        except Exception:
            pass
    clear_supabase_session()


# ---------------------------------------------------------------------------
# Private RLS-Protected Student Data Operations
# ---------------------------------------------------------------------------

def _to_profile_namespace(row: dict[str, Any] | None) -> SimpleNamespace | None:
    if not row:
        return None
    fields = {
        "user_id": row.get("user_id"),
        "full_name": row.get("full_name", ""),
        "email": row.get("email", ""),
        "phone_number": row.get("phone_number"),
        "role": row.get("role", "student"),
        "education_stage": row.get("education_stage"),
        "stream": row.get("stream"),
        "class_12_year": row.get("class_12_year"),
        "preferred_degree": row.get("preferred_degree"),
        "preferred_course": row.get("preferred_course"),
        "preferred_study_area": row.get("preferred_study_area"),
        "preferred_state": row.get("preferred_state"),
        "preferred_city": row.get("preferred_city"),
        "budget_max_annual": row.get("budget_max_annual"),
        "college_preference": row.get("college_preference"),
        "hostel_preference": row.get("hostel_preference"),
        "entrance_situation": row.get("entrance_situation"),
        "priority_focus": row.get("priority_focus"),
        "updated_at": row.get("updated_at"),
    }
    return SimpleNamespace(**fields)


def sb_get_profile(uid: str) -> SimpleNamespace | None:
    client = get_rls_client()
    if not client:
        return None
    resp = client.table("student_profiles").select("*").eq("user_id", uid).limit(1).execute()
    rows = getattr(resp, "data", None) or []
    return _to_profile_namespace(rows[0]) if rows else None


def sb_upsert_profile(uid: str, updates: dict[str, Any]) -> SimpleNamespace | None:
    client = get_rls_client()
    if not client:
        return None
    payload = {"user_id": uid, **updates, "updated_at": datetime.now(timezone.utc).isoformat()}
    resp = client.table("student_profiles").upsert(payload, on_conflict="user_id").execute()
    rows = getattr(resp, "data", None) or []
    return _to_profile_namespace(rows[0]) if rows else None


def sb_list_saved_colleges(uid: str) -> list[dict[str, Any]]:
    client = get_rls_client()
    if not client:
        return []
    resp = client.table("saved_colleges").select("*").eq("user_id", uid).order("saved_at", desc=True).execute()
    return list(getattr(resp, "data", None) or [])


def sb_save_college(uid: str, college: Any, notes: str | None = None) -> None:
    client = get_rls_client()
    if not client:
        return
    payload = {
        "user_id": uid,
        "college_id": college.college_id,
        "college_slug": college.slug,
        "college_name": college.college_name,
        "state": college.state,
        "city": college.city,
        "notes": notes,
        "saved_at": datetime.now(timezone.utc).isoformat(),
    }
    client.table("saved_colleges").upsert(payload, on_conflict="user_id,college_id").execute()


def sb_remove_college(uid: str, college_id: str) -> None:
    client = get_rls_client()
    if not client:
        return
    client.table("saved_colleges").delete().eq("user_id", uid).eq("college_id", college_id).execute()


def sb_list_saved_courses(uid: str) -> list[dict[str, Any]]:
    client = get_rls_client()
    if not client:
        return []
    resp = client.table("saved_courses").select("*").eq("user_id", uid).order("saved_at", desc=True).execute()
    return list(getattr(resp, "data", None) or [])


def sb_save_course(uid: str, course: Any, notes: str | None = None) -> None:
    client = get_rls_client()
    if not client:
        return
    payload = {
        "user_id": uid,
        "course_id": course.course_id,
        "course_slug": course.slug,
        "course_name": course.course_name,
        "notes": notes,
        "saved_at": datetime.now(timezone.utc).isoformat(),
    }
    client.table("saved_courses").upsert(payload, on_conflict="user_id,course_id").execute()


def sb_remove_course(uid: str, course_id: str) -> None:
    client = get_rls_client()
    if not client:
        return
    client.table("saved_courses").delete().eq("user_id", uid).eq("course_id", course_id).execute()


def sb_list_saved_careers(uid: str) -> list[dict[str, Any]]:
    client = get_rls_client()
    if not client:
        return []
    resp = client.table("saved_careers").select("*").eq("user_id", uid).order("saved_at", desc=True).execute()
    return list(getattr(resp, "data", None) or [])


def sb_save_career(uid: str, career: Any, notes: str | None = None) -> None:
    client = get_rls_client()
    if not client:
        return
    payload = {
        "user_id": uid,
        "career_id": career.career_id,
        "career_slug": career.slug,
        "career_title": career.title,
        "notes": notes,
        "saved_at": datetime.now(timezone.utc).isoformat(),
    }
    client.table("saved_careers").upsert(payload, on_conflict="user_id,career_id").execute()


def sb_remove_career(uid: str, career_id: str) -> None:
    client = get_rls_client()
    if not client:
        return
    client.table("saved_careers").delete().eq("user_id", uid).eq("career_id", career_id).execute()


def sb_get_discovery_preferences(uid: str) -> dict[str, Any] | None:
    client = get_rls_client()
    if not client:
        return None
    resp = client.table("guided_discovery_preferences").select("*").eq("user_id", uid).limit(1).execute()
    rows = getattr(resp, "data", None) or []
    return rows[0] if rows else None


def sb_save_discovery_preferences(uid: str, answers: dict[str, Any]) -> None:
    client = get_rls_client()
    if not client:
        return
    payload = {
        "user_id": uid,
        "study_area": answers.get("study_area") or "",
        "state": answers.get("state") or "",
        "anywhere": bool(answers.get("anywhere") == "1"),
        "budget_max": str(answers.get("budget_max") or "any"),
        "entrance": answers.get("entrance") or "",
        "exam_name": answers.get("exam_name") or "",
        "priorities_json": list(answers.get("priorities") or []),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    client.table("guided_discovery_preferences").upsert(payload, on_conflict="user_id").execute()


def sb_clear_discovery_preferences(uid: str) -> None:
    client = get_rls_client()
    if not client:
        return
    client.table("guided_discovery_preferences").delete().eq("user_id", uid).execute()


def sb_list_comparisons(uid: str) -> list[dict[str, Any]]:
    client = get_rls_client()
    if not client:
        return []
    sess_resp = (
        client.table("comparison_sessions")
        .select("*")
        .eq("user_id", uid)
        .order("created_at", desc=True)
        .execute()
    )
    sessions_list = list(getattr(sess_resp, "data", None) or [])
    if not sessions_list:
        return []
    items_resp = (
        client.table("comparison_items")
        .select("*")
        .eq("user_id", uid)
        .order("position")
        .execute()
    )
    items_by_comp: dict[int, list[dict[str, Any]]] = {}
    for it in (getattr(items_resp, "data", None) or []):
        items_by_comp.setdefault(int(it["comparison_id"]), []).append(it)
    for s_row in sessions_list:
        s_row["items"] = items_by_comp.get(int(s_row["comparison_id"]), [])
    return sessions_list


def sb_save_comparison(uid: str, title: str, colleges_list: list[Any]) -> int | None:
    client = get_rls_client()
    if not client:
        return None
    sess_resp = (
        client.table("comparison_sessions")
        .insert(
            {
                "user_id": uid,
                "title": title,
                "college_ids_json": [c.college_id for c in colleges_list],
            }
        )
        .execute()
    )
    rows = getattr(sess_resp, "data", None) or []
    if not rows:
        return None
    comp_id = int(rows[0]["comparison_id"])
    item_rows = [
        {
            "comparison_id": comp_id,
            "user_id": uid,
            "college_id": c.college_id,
            "college_slug": c.slug,
            "college_name": c.college_name,
            "position": idx,
        }
        for idx, c in enumerate(colleges_list, start=1)
    ]
    if item_rows:
        client.table("comparison_items").insert(item_rows).execute()
    return comp_id


def sb_delete_comparison(uid: str, comparison_id: int) -> bool:
    client = get_rls_client()
    if not client:
        return False
    resp = (
        client.table("comparison_sessions")
        .delete()
        .eq("comparison_id", comparison_id)
        .eq("user_id", uid)
        .execute()
    )
    return bool(getattr(resp, "data", None))


def sb_list_applications(uid: str) -> list[SimpleNamespace]:
    client = get_rls_client()
    if not client:
        return []
    resp = (
        client.table("application_tracker")
        .select("*")
        .eq("user_id", uid)
        .order("updated_at", desc=True)
        .execute()
    )
    return [SimpleNamespace(**row) for row in (getattr(resp, "data", None) or [])]


def sb_add_application(uid: str, payload: dict[str, Any]) -> None:
    client = get_rls_client()
    if not client:
        return
    client.table("application_tracker").insert({"user_id": uid, **payload}).execute()


def sb_update_application(uid: str, app_id: int, status: str, notes: str | None) -> bool:
    client = get_rls_client()
    if not client:
        return False
    resp = (
        client.table("application_tracker")
        .update(
            {
                "status": status,
                "notes": notes,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        .eq("application_id", app_id)
        .eq("user_id", uid)
        .execute()
    )
    return bool(getattr(resp, "data", None))


def sb_delete_application(uid: str, app_id: int) -> bool:
    client = get_rls_client()
    if not client:
        return False
    resp = (
        client.table("application_tracker")
        .delete()
        .eq("application_id", app_id)
        .eq("user_id", uid)
        .execute()
    )
    return bool(getattr(resp, "data", None))


def sb_delete_all_user_data(uid: str) -> None:
    """Delete all RLS-protected private rows owned by the authenticated user."""
    client = get_rls_client()
    if not client:
        return
    for tbl in (
        "comparison_items",
        "comparison_sessions",
        "application_tracker",
        "guided_discovery_preferences",
        "saved_colleges",
        "saved_courses",
        "saved_careers",
        "student_profiles",
    ):
        try:
            client.table(tbl).delete().eq("user_id", uid).execute()
        except Exception as exc:
            logger.warning("Cleanup delete on %s failed for %s: %s", tbl, uid, exc)


def sb_create_feedback_submission(
    *,
    visitor_role: str,
    is_anonymous: bool,
    display_name: str | None,
    rating: int | None,
    liked_text: str | None,
    confused_text: str | None,
    improved_text: str | None,
    feature_request_text: str | None,
    mobile_easy: str | None,
    page_context: str | None,
    user_id: str | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Persist private feedback into Supabase Postgres via RLS (never silently fail)."""
    client = get_rls_client() if user_id else create_supabase_client()
    if not client:
        client = create_supabase_client()
    now = datetime.now(timezone.utc).isoformat()
    payload: dict[str, Any] = {
        "user_id": str(user_id) if user_id else None,
        "visitor_role": visitor_role,
        "is_anonymous": bool(is_anonymous),
        "display_name": None if is_anonymous else display_name,
        "rating": rating,
        "liked_text": liked_text,
        "confused_text": confused_text,
        "improved_text": improved_text,
        "feature_request_text": feature_request_text,
        "mobile_easy": mobile_easy,
        "page_context": page_context,
        "status": "New",
        "admin_notes": None,
        "created_at": now,
        "updated_at": now,
    }
    try:
        resp = client.table("feedback_submissions").insert(payload).execute()
        rows = getattr(resp, "data", None) or []
        if not rows:
            return None, "Could not save your feedback right now. Please try again."
        return rows[0], None
    except Exception as exc:
        logger.warning("Supabase feedback insert failed: %s", exc)
        return None, "Could not save your feedback right now. Please try again."


def sb_list_feedback_submissions() -> tuple[list[dict[str, Any]] | None, str | None]:
    """Fetch all private feedback submissions using the authenticated admin's RLS JWT."""
    client = get_rls_client()
    if not client:
        return None, "Admin Supabase session is missing or expired."
    try:
        resp = (
            client.table("feedback_submissions")
            .select("*")
            .order("created_at", desc=True)
            .execute()
        )
        return list(getattr(resp, "data", None) or []), None
    except Exception as exc:
        logger.warning("Supabase feedback inbox query failed: %s", exc)
        return None, "Could not load feedback from Supabase. Ensure migration 002_feedback_submissions.sql has been applied."


def sb_update_feedback_submission(
    feedback_id: int,
    *,
    status: str,
    admin_notes: str | None,
) -> tuple[bool, str | None]:
    """Update feedback status and internal admin notes via admin RLS policy."""
    client = get_rls_client()
    if not client:
        return False, "Admin Supabase session is missing or expired."
    try:
        resp = (
            client.table("feedback_submissions")
            .update(
                {
                    "status": status,
                    "admin_notes": admin_notes,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
            )
            .eq("feedback_id", feedback_id)
            .execute()
        )
        rows = getattr(resp, "data", None) or []
        if not rows:
            return False, "Feedback submission not found or update not permitted."
        return True, None
    except Exception as exc:
        logger.warning("Supabase feedback update failed for %s: %s", feedback_id, exc)
        return False, "Could not update feedback submission in Supabase."
