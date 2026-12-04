"""End-to-end tests for COLLEGENTRA Supabase Auth, email verification, password reset, RLS data isolation, and My Future."""
from __future__ import annotations

from types import SimpleNamespace

import services.supabase_client as sb_mod
from app import create_app
from models.user import User
from services.excel_sync import sync_workbook
from tests.conftest import build_test_workbook, sample_valid_workbook_rows


class _FakeResponse:
    def __init__(self, data=None, user=None, session=None):
        self.data = data
        self.user = user
        self.session = session


class _FakeTableQuery:
    """In-memory RLS-enforcing emulator for Supabase PostgREST queries bound to an auth.uid()."""

    def __init__(self, backend: _FakeSupabaseBackend, table_name: str, token: str | None):
        self.backend = backend
        self.table_name = table_name
        self.token = token
        self.action = "select"
        self.payload = None
        self.filters: list[tuple[str, object]] = []
        self.on_conflict: str | None = None

    def select(self, *_args):
        self.action = "select"
        return self

    def insert(self, payload):
        self.action = "insert"
        self.payload = payload
        return self

    def upsert(self, payload, on_conflict=None):
        self.action = "upsert"
        self.payload = payload
        self.on_conflict = on_conflict
        return self

    def update(self, payload):
        self.action = "update"
        self.payload = payload
        return self

    def delete(self):
        self.action = "delete"
        return self

    def eq(self, col, val):
        self.filters.append((col, val))
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, *_args):
        return self

    def _current_uid(self) -> str:
        uid = self.backend.tokens.get(self.token or "")
        if not uid:
            raise RuntimeError('42501: new row violates row-level security policy')
        return uid

    def execute(self):
        uid = self._current_uid()
        rows = self.backend.tables[self.table_name]

        if self.action == "select":
            # Enforce RLS: auth.uid() = user_id
            result = [
                dict(r)
                for r in rows
                if r.get("user_id") == uid
                and all(r.get(k) == v for k, v in self.filters)
            ]
            return _FakeResponse(data=result)

        if self.action == "insert":
            items = self.payload if isinstance(self.payload, list) else [self.payload]
            inserted = []
            for raw in items:
                row = dict(raw)
                row.setdefault("user_id", uid)
                if row["user_id"] != uid:
                    raise RuntimeError('42501: new row violates row-level security policy')
                pk_col = self.backend.pk_cols.get(self.table_name)
                if pk_col and pk_col not in row:
                    self.backend.seq[self.table_name] += 1
                    row[pk_col] = self.backend.seq[self.table_name]
                row.setdefault("created_at", "2026-12-01T18:00:00+00:00")
                row.setdefault("updated_at", "2026-12-01T18:00:00+00:00")
                rows.append(row)
                inserted.append(dict(row))
            return _FakeResponse(data=inserted)

        if self.action == "upsert":
            row = dict(self.payload)
            row.setdefault("user_id", uid)
            if row["user_id"] != uid:
                raise RuntimeError('42501: new row violates row-level security policy')
            conflict_cols = [c.strip() for c in (self.on_conflict or "user_id").split(",")]
            existing = next(
                (r for r in rows if r.get("user_id") == uid and all(r.get(c) == row.get(c) for c in conflict_cols)),
                None,
            )
            if existing is not None:
                existing.update(row)
                return _FakeResponse(data=[dict(existing)])
            pk_col = self.backend.pk_cols.get(self.table_name)
            if pk_col and pk_col not in row:
                self.backend.seq[self.table_name] += 1
                row[pk_col] = self.backend.seq[self.table_name]
            rows.append(row)
            return _FakeResponse(data=[dict(row)])

        if self.action == "update":
            updated = []
            for r in rows:
                if r.get("user_id") == uid and all(r.get(k) == v for k, v in self.filters):
                    r.update(self.payload)
                    updated.append(dict(r))
            return _FakeResponse(data=updated)

        if self.action == "delete":
            kept, deleted = [], []
            for r in rows:
                if r.get("user_id") == uid and all(r.get(k) == v for k, v in self.filters):
                    deleted.append(dict(r))
                else:
                    kept.append(r)
            self.backend.tables[self.table_name] = kept
            return _FakeResponse(data=deleted)

        return _FakeResponse(data=[])


class _FakeAuth:
    def __init__(self, backend: _FakeSupabaseBackend, client_ref):
        self.backend = backend
        self.client_ref = client_ref

    def sign_up(self, params: dict):
        email = params["email"].strip().lower()
        password = params["password"]
        meta = (params.get("options") or {}).get("data") or {}
        if email in self.backend.users_by_email:
            # Supabase enumeration-safe shape with empty identities
            return _FakeResponse(user=SimpleNamespace(id="dup", email=email, identities=[]), session=None)

        self.backend.user_seq += 1
        uid = f"uuid-user-{self.backend.user_seq}"
        u_rec = {
            "id": uid,
            "email": email,
            "password": password,
            "meta": dict(meta),
            "confirmed": not self.backend.require_email_confirm,
        }
        self.backend.users_by_email[email] = u_rec
        self.backend.users_by_id[uid] = u_rec
        self.backend.tables["student_profiles"].append(
            {
                "user_id": uid,
                "full_name": meta.get("full_name", ""),
                "email": email,
                "phone_number": meta.get("phone_number") or None,
                "role": meta.get("role") if meta.get("role") in {"student", "parent"} else "student",
                "education_stage": meta.get("education_stage") or None,
            }
        )
        sb_user = self._to_sb_user(u_rec)
        if not u_rec["confirmed"]:
            return _FakeResponse(user=sb_user, session=None)
        sess = self._issue_tokens(uid, sb_user)
        return _FakeResponse(user=sb_user, session=sess)

    def resend(self, _params: dict):
        return _FakeResponse()

    def sign_in_with_password(self, params: dict):
        email = params["email"].strip().lower()
        password = params["password"]
        u_rec = self.backend.users_by_email.get(email)
        if not u_rec or u_rec["password"] != password:
            raise RuntimeError("Invalid login credentials")
        if not u_rec["confirmed"]:
            raise RuntimeError("Email not confirmed")
        sb_user = self._to_sb_user(u_rec)
        sess = self._issue_tokens(u_rec["id"], sb_user)
        return _FakeResponse(user=sb_user, session=sess)

    def exchange_code_for_session(self, params: dict):
        code = params.get("auth_code", "")
        email = self.backend.codes.pop(code, None)
        if not email or email not in self.backend.users_by_email:
            raise RuntimeError("Invalid verification code")
        u_rec = self.backend.users_by_email[email]
        u_rec["confirmed"] = True
        sb_user = self._to_sb_user(u_rec)
        sess = self._issue_tokens(u_rec["id"], sb_user)
        return _FakeResponse(user=sb_user, session=sess)

    def verify_otp(self, params: dict):
        return self.exchange_code_for_session({"auth_code": params.get("token_hash", "")})

    def get_user(self, access_token: str):
        uid = self.backend.tokens.get(access_token)
        if not uid:
            raise RuntimeError("JWT expired or invalid")
        return _FakeResponse(user=self._to_sb_user(self.backend.users_by_id[uid]))

    def refresh_session(self, refresh_token: str):
        uid = self.backend.refresh_tokens.get(refresh_token)
        if not uid:
            raise RuntimeError("Invalid refresh token")
        sb_user = self._to_sb_user(self.backend.users_by_id[uid])
        sess = self._issue_tokens(uid, sb_user)
        return _FakeResponse(user=sb_user, session=sess)

    def reset_password_for_email(self, email: str, _opts=None):
        self.backend.reset_requests.append(email.strip().lower())
        return _FakeResponse()

    def set_session(self, access_token: str, refresh_token: str):
        self.client_ref._bound_token = access_token
        self.client_ref._bound_refresh = refresh_token

    def update_user(self, attrs: dict):
        uid = self.backend.tokens.get(self.client_ref._bound_token or "")
        if not uid:
            raise RuntimeError("Unauthorized")
        if "password" in attrs:
            self.backend.users_by_id[uid]["password"] = attrs["password"]
        return _FakeResponse(user=self._to_sb_user(self.backend.users_by_id[uid]))

    def sign_out(self):
        tok = self.client_ref._bound_token
        if tok:
            self.backend.tokens.pop(tok, None)

    def _to_sb_user(self, u_rec: dict):
        return SimpleNamespace(
            id=u_rec["id"],
            email=u_rec["email"],
            user_metadata=u_rec["meta"],
            email_confirmed_at="2026-12-01T18:00:00Z" if u_rec["confirmed"] else None,
            created_at="2026-12-01T18:00:00Z",
            identities=[{"id": u_rec["id"]}],
        )

    def _issue_tokens(self, uid: str, sb_user):
        self.backend.tok_seq += 1
        acc = f"acc-{uid}-{self.backend.tok_seq}"
        ref = f"ref-{uid}-{self.backend.tok_seq}"
        self.backend.tokens[acc] = uid
        self.backend.refresh_tokens[ref] = uid
        return SimpleNamespace(access_token=acc, refresh_token=ref, user=sb_user)


class _FakeSupabaseClient:
    def __init__(self, backend: _FakeSupabaseBackend, access_token: str | None = None):
        self.backend = backend
        self._bound_token = access_token
        self._bound_refresh = None
        self.postgrest = SimpleNamespace(auth=self._set_pg_token)
        self.auth = _FakeAuth(backend, self)

    def _set_pg_token(self, token: str):
        self._bound_token = token

    def table(self, name: str):
        return _FakeTableQuery(self.backend, name, self._bound_token)


class _FakeSupabaseBackend:
    def __init__(self, require_email_confirm: bool = True):
        self.require_email_confirm = require_email_confirm
        self.user_seq = 0
        self.tok_seq = 0
        self.users_by_email: dict[str, dict] = {}
        self.users_by_id: dict[str, dict] = {}
        self.tokens: dict[str, str] = {}
        self.refresh_tokens: dict[str, str] = {}
        self.codes: dict[str, str] = {}
        self.reset_requests: list[str] = []
        self.seq = {"comparison_sessions": 0, "application_tracker": 0, "saved_colleges": 0}
        self.pk_cols = {
            "comparison_sessions": "comparison_id",
            "application_tracker": "application_id",
            "saved_colleges": "id",
        }
        self.tables: dict[str, list[dict]] = {
            "student_profiles": [],
            "saved_colleges": [],
            "saved_courses": [],
            "saved_careers": [],
            "guided_discovery_preferences": [],
            "comparison_sessions": [],
            "comparison_items": [],
            "application_tracker": [],
        }


def test_supabase_full_auth_rls_and_my_future_flow(monkeypatch, tmp_path):
    backend = _FakeSupabaseBackend(require_email_confirm=True)
    monkeypatch.setattr(
        sb_mod,
        "create_supabase_client",
        lambda access_token=None: _FakeSupabaseClient(backend, access_token=access_token),
    )

    app = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "DATABASE_PATH": tmp_path / "sb_test.db",
            "SYNC_REPORTS_DIR": tmp_path / "reports",
            "DB_BACKUPS_DIR": tmp_path / "backups",
            "SUPABASE_URL": "https://tphhxdshhcfhjzxndwje.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test_only",
            "SUPABASE_ENABLED": True,
        }
    )
    wb_path = tmp_path / "seed.xlsx"
    build_test_workbook(wb_path, sample_valid_workbook_rows())
    sync_workbook(
        workbook_path=wb_path,
        db_manager=app.extensions["db_manager"],
        reports_dir=app.config["SYNC_REPORTS_DIR"],
        backups_dir=app.config["DB_BACKUPS_DIR"],
    )

    client_a = app.test_client()
    client_b = app.test_client()

    # 1. Public access to courses/colleges/degrees/admissions + support works without login
    for path in ("/", "/colleges", "/courses", "/degrees", "/admissions", "/support", "/feedback"):
        assert client_a.get(path).status_code == 200
    assert client_a.get("/my-future").status_code == 302

    # 2. Student A registers -> waits for email verification (NOT signed in yet, NO SQLite password stored)
    reg_a = client_a.post(
        "/register",
        data={
            "full_name": "Aarav Rao",
            "email": "aarav@example.com",
            "password": "Password123",
            "confirm_password": "Password123",
            "role": "student",
        },
        follow_redirects=True,
    )
    assert reg_a.status_code == 200
    assert "Check your inbox to" in reg_a.get_data(as_text=True)
    assert client_a.get("/my-future").status_code == 302  # Still unverified -> protected!

    with app.extensions["db_manager"].session() as s:
        assert s.query(User).count() == 0  # Passwords never stored locally!

    # Login fails cleanly while unverified
    pre_login = client_a.post(
        "/login",
        data={"email": "aarav@example.com", "password": "Password123"},
        follow_redirects=True,
    )
    assert "verify your email" in pre_login.get_data(as_text=True).lower()

    # 3. Student A clicks email verification callback -> verifies & enters My Future
    backend.codes["verify-code-a"] = "aarav@example.com"
    cb_a = client_a.get("/auth/callback?code=verify-code-a", follow_redirects=True)
    assert cb_a.status_code == 200
    assert "Aarav Rao" in cb_a.get_data(as_text=True)

    # 4. Student A updates profile, saves a college, a course, runs Guided Discovery, saves comparison
    client_a.post(
        "/my-future/profile",
        data={"full_name": "Aarav Rao", "preferred_state": "Telangana", "preferred_degree": "B.Tech"},
        follow_redirects=True,
    )
    from models.college import College
    from models.course import Course
    with app.extensions["db_manager"].session() as s:
        first_course_id = s.query(Course).first().course_id
        vasavi_college_id = s.query(College).filter(College.slug == "vasavi-college-of-engineering").one().college_id

    client_a.post("/my-future/colleges/save", data={"college_id": vasavi_college_id}, follow_redirects=True)
    client_a.post("/my-future/courses/save", data={"course_id": first_course_id}, follow_redirects=True)
    client_a.post(
        "/discover",
        data={"study_area": "engineering", "state": "Telangana", "budget_max": "250000", "entrance": "taken", "priorities": ["fees"]},
        follow_redirects=True,
    )
    client_a.post(
        "/compare/colleges/save",
        data={"title": "Hyderabad B.Tech Picks", "c1": "vasavi-college-of-engineering"},
        follow_redirects=True,
    )

    # 5. Refresh persistence & My Future shows Aarav's actual Supabase data
    # Simulate access token expiry so refresh_token restoration runs automatically!
    with client_a.session_transaction() as sess:
        backend.tokens.pop(sess["sb_access_token"], None)
    mf_a = client_a.get("/my-future")
    assert mf_a.status_code == 200
    mf_html = mf_a.get_data(as_text=True)
    assert "1 Saved Course(s)" in mf_html
    assert "1 Colleges" in mf_html
    assert "Colleges in Telangana" in mf_html
    assert "Saved Guided Discovery:" in mf_html
    assert "Vasavi College of Engineering" in client_a.get("/my-future/colleges").get_data(as_text=True)
    assert "Hyderabad B.Tech Picks" in client_a.get("/my-future/comparisons").get_data(as_text=True)

    # 6. Student B registers & verifies -> Cross-user RLS isolation guarantees ZERO data leakage
    client_b.post(
        "/register",
        data={"full_name": "Bhavana Nair", "email": "bhavana@example.com", "password": "Password456", "confirm_password": "Password456"},
    )
    backend.codes["verify-code-b"] = "bhavana@example.com"
    client_b.get("/auth/callback?code=verify-code-b", follow_redirects=True)

    mf_b = client_b.get("/my-future").get_data(as_text=True)
    assert "Bhavana Nair" in mf_b
    assert "0 Saved Course(s)" in mf_b
    assert "0 Colleges" in mf_b
    assert "Vasavi College of Engineering" not in client_b.get("/my-future/colleges").get_data(as_text=True)
    assert "Hyderabad B.Tech Picks" not in client_b.get("/my-future/comparisons").get_data(as_text=True)

    # Student B CANNOT delete Student A's comparison (RLS delete returns empty -> 404)
    comp_id_a = backend.tables["comparison_sessions"][0]["comparison_id"]
    assert client_b.post(f"/my-future/comparisons/{comp_id_a}/delete").status_code == 404
    assert len(backend.tables["comparison_sessions"]) == 1

    # 7. Password reset flow updates password cleanly
    client_a.post("/logout", follow_redirects=True)
    assert client_a.get("/my-future").status_code == 302

    client_a.post("/forgot-password", data={"email": "aarav@example.com"}, follow_redirects=True)
    assert "aarav@example.com" in backend.reset_requests
    backend.codes["reset-code-a"] = "aarav@example.com"
    client_a.get("/auth/callback?code=reset-code-a&type=recovery", follow_redirects=False)
    upd = client_a.post(
        "/reset-password",
        data={"password": "NewPassword789", "confirm_password": "NewPassword789"},
        follow_redirects=True,
    )
    assert upd.status_code == 200
    assert "password has been updated" in upd.get_data(as_text=True).lower()

    # Old password fails, new password logs in and restores Aarav's saved college!
    assert "Invalid email or password" in client_a.post(
        "/login", data={"email": "aarav@example.com", "password": "Password123"}, follow_redirects=True
    ).get_data(as_text=True)
    ok_relogin = client_a.post(
        "/login", data={"email": "aarav@example.com", "password": "NewPassword789"}, follow_redirects=True
    )
    assert ok_relogin.status_code == 200
    assert "Aarav Rao" in ok_relogin.get_data(as_text=True)

    # 8. Publishable key only: no service_role text anywhere in rendered HTML
    assert "service_role" not in mf_html


def test_extract_user_fields_never_trusts_user_metadata_role():
    from types import SimpleNamespace
    from services.supabase_client import _extract_user_fields

    sb_user_admin_meta = SimpleNamespace(
        id="uid-1",
        email="meta-admin@example.com",
        user_metadata={
            "role": "admin",
            "full_name": "Meta Name",
            "phone_number": "9876543210",
        },
        email_confirmed_at="2026-12-01T00:00:00Z",
        created_at="2026-12-01T00:00:00Z",
    )

    # Missing profile -> must default to student (never admin or parent from user_metadata)
    u_missing = _extract_user_fields(sb_user_admin_meta, profile_row=None)
    assert u_missing.role == "student"
    assert u_missing.full_name == "Meta Name"
    assert u_missing.phone_number == "9876543210"

    # user_metadata.role = "parent" with missing profile -> must STILL default to student
    sb_user_parent_meta = SimpleNamespace(
        id="uid-2",
        email="meta-parent@example.com",
        user_metadata={"role": "parent", "full_name": "Parent Meta"},
        email_confirmed_at="2026-12-01T00:00:00Z",
        created_at="2026-12-01T00:00:00Z",
    )
    assert _extract_user_fields(sb_user_parent_meta, profile_row=None).role == "student"

    # Profile exists but role is missing or invalid -> defaults to student
    assert _extract_user_fields(sb_user_admin_meta, profile_row={"full_name": "DB Name"}).role == "student"
    assert _extract_user_fields(sb_user_admin_meta, profile_row={"role": "superadmin"}).role == "student"
    assert _extract_user_fields(sb_user_admin_meta, profile_row={"role": ""}).role == "student"

    # Trusted database roles ("student", "parent", "admin") override user_metadata cleanly
    assert _extract_user_fields(sb_user_admin_meta, profile_row={"role": "student"}).role == "student"
    assert _extract_user_fields(sb_user_admin_meta, profile_row={"role": "parent"}).role == "parent"
    assert _extract_user_fields(sb_user_admin_meta, profile_row={"role": "admin"}).role == "admin"


def test_supabase_admin_authorization_blocks_metadata_escalation_and_profile_failure(tmp_path, monkeypatch):
    from services import supabase_client as sb_mod

    backend = _FakeSupabaseBackend(require_email_confirm=False)
    monkeypatch.setattr(sb_mod, "create_supabase_client", lambda access_token=None: _FakeSupabaseClient(backend, access_token))

    db_path = tmp_path / "sb_admin_auth.db"
    app = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SUPABASE_ENABLED": True,
            "SUPABASE_URL": "https://demo-project.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_demo_only",
            "DATABASE_PATH": db_path,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path.as_posix()}",
            "SYNC_REPORTS_DIR": tmp_path / "reports",
            "DB_BACKUPS_DIR": tmp_path / "backups",
        }
    )

    # Seed verified user with malicious user_metadata.role = "admin", while DB profile is "student"
    attacker_rec = {
        "id": "uid-attacker",
        "email": "attacker@example.com",
        "password": "Password123",
        "meta": {"role": "admin", "full_name": "Attacker"},
        "confirmed": True,
    }
    backend.users_by_email["attacker@example.com"] = attacker_rec
    backend.users_by_id["uid-attacker"] = attacker_rec
    backend.tables["student_profiles"].append(
        {"user_id": "uid-attacker", "full_name": "Attacker", "email": "attacker@example.com", "role": "student"}
    )

    attacker_client = app.test_client()
    assert attacker_client.post("/login", data={"email": "attacker@example.com", "password": "Password123"}).status_code == 302
    assert attacker_client.get("/admin/support").status_code == 403

    # Even if profile lookup fails (returns None) during restore, user_metadata.role="admin" must STILL get 403
    orig_fetch = sb_mod._fetch_or_seed_profile
    monkeypatch.setattr(sb_mod, "_fetch_or_seed_profile", lambda client, sb_user: None)
    assert attacker_client.get("/admin/support").status_code == 403

    # Restore profile lookup and test legitimate DB admin role resolution
    monkeypatch.setattr(sb_mod, "_fetch_or_seed_profile", orig_fetch)
    real_admin_rec = {
        "id": "uid-real-admin",
        "email": "real-admin@example.com",
        "password": "Password123",
        "meta": {"role": "student", "full_name": "Real Admin"},
        "confirmed": True,
    }
    backend.users_by_email["real-admin@example.com"] = real_admin_rec
    backend.users_by_id["uid-real-admin"] = real_admin_rec
    backend.tables["student_profiles"].append(
        {"user_id": "uid-real-admin", "full_name": "Real Admin", "email": "real-admin@example.com", "role": "admin"}
    )

    admin_client = app.test_client()
    assert admin_client.post("/login", data={"email": "real-admin@example.com", "password": "Password123"}).status_code == 302
    assert admin_client.get("/admin/support").status_code == 200


def test_email_verification_callback_uses_configured_site_base_url_from_localhost(tmp_path, monkeypatch):
    from routes import auth as auth_routes

    db_path = tmp_path / "sb_redirect.db"
    app = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SUPABASE_ENABLED": True,
            "SUPABASE_URL": "https://demo-project.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_demo_only",
            "SITE_BASE_URL": "https://collegentra.vercel.app",
            "DATABASE_PATH": db_path,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path.as_posix()}",
            "SYNC_REPORTS_DIR": tmp_path / "reports",
            "DB_BACKUPS_DIR": tmp_path / "backups",
        }
    )

    captured: dict[str, object] = {}

    def fake_register(**kwargs):
        captured["register_redirect"] = kwargs.get("email_redirect_to")
        captured["register_role"] = kwargs.get("role")
        return {
            "user": SimpleNamespace(user_id="uid-1", email=kwargs["email"], role="student"),
            "session_active": False,
            "email_confirmation_required": True,
            "error": None,
        }

    def fake_resend(email, email_redirect_to=None):
        captured["resend_redirect"] = email_redirect_to
        return True, "Verification email sent."

    monkeypatch.setattr(auth_routes, "sb_register_user", fake_register)
    monkeypatch.setattr(auth_routes, "sb_resend_verification", fake_resend)

    client = app.test_client()

    # Originating from localhost (127.0.0.1:5000) or spoofed Host must still use SITE_BASE_URL
    reg = client.post(
        "/register",
        base_url="http://127.0.0.1:5000",
        headers={"Host": "127.0.0.1:5000"},
        data={
            "full_name": "Student One",
            "email": "student1@example.com",
            "password": "Password123",
            "confirm_password": "Password123",
            "role": "admin",
        },
    )
    assert reg.status_code == 200
    assert captured["register_redirect"] == "https://collegentra.vercel.app/auth/callback"
    assert captured["register_role"] == "student"

    resend = client.post(
        "/auth/resend-verification",
        base_url="http://127.0.0.1:5000",
        headers={"Host": "evil.example"},
        data={"email": "student1@example.com"},
    )
    assert resend.status_code == 200
    assert captured["resend_redirect"] == "https://collegentra.vercel.app/auth/callback"
