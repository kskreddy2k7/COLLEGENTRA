"""Comprehensive tests for authentication, smart login prompts, recovery, security, and IDOR isolation."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from models.user import ComparisonItem, ComparisonSession, PasswordResetToken, User
from services.auth_service import hash_reset_token
from services.excel_sync import sync_workbook
from tests.conftest import build_test_workbook, sample_valid_workbook_rows


def _register_user(client, name: str, email: str, password: str = "StudentPass123"):
    return client.post(
        "/register",
        data={
            "full_name": name,
            "email": email,
            "password": password,
            "confirm_password": password,
            "require_terms": "1",
            "accept_terms": "on",
            "role": "student",
        },
        follow_redirects=True,
    )


def test_public_pages_accessible_without_login(client):
    public_routes = [
        "/",
        "/degrees",
        "/degrees/btech",
        "/courses",
        "/courses/computer-science-and-engineering",
        "/careers",
        "/careers/software-developer",
        "/colleges",
        "/admissions",
        "/scholarships",
        "/compare/courses",
        "/discover",
        "/ai-guide",
        "/privacy",
        "/terms",
    ]
    for path in public_routes:
        res = client.get(path)
        assert res.status_code == 200, f"Public route {path} failed or required login"


def test_register_duplicate_login_logout_and_invalid_credentials(test_app, client):
    # 1. Register new student
    reg = _register_user(client, "Ananya Rao", "ananya@example.com", "LearnSafe2026")
    assert reg.status_code == 200
    html = reg.get_data(as_text=True)
    assert "Your future," in html
    assert "Ananya Rao" in html
    # Never expose password hash in HTML
    assert "pbkdf2" not in html and "scrypt" not in html

    # Log out
    out = client.post("/logout", follow_redirects=True)
    assert out.status_code == 200
    assert "signed out safely" in out.get_data(as_text=True).lower()

    # 2. Duplicate registration rejected
    dup = _register_user(client, "Ananya Duplicate", "ANANYA@example.com", "AnotherPass123")
    assert dup.status_code == 200
    assert "already exists" in dup.get_data(as_text=True).lower()

    # 3. Invalid credentials show safe error
    bad_login = client.post(
        "/login",
        data={"email": "ananya@example.com", "password": "WrongPassword99"},
        follow_redirects=True,
    )
    assert bad_login.status_code == 200
    assert "invalid email or password" in bad_login.get_data(as_text=True).lower()

    # 4. Valid login works with remember me
    good_login = client.post(
        "/login",
        data={"email": "ananya@example.com", "password": "LearnSafe2026", "remember": "on"},
        follow_redirects=True,
    )
    assert good_login.status_code == 200
    assert "Ananya Rao" in good_login.get_data(as_text=True)


def test_logged_out_visitor_cannot_access_my_future_and_sees_smart_prompt(test_app, client):
    # Protected dashboard redirects to login
    res = client.get("/my-future")
    assert res.status_code == 302
    assert "/login" in res.headers["Location"]

    # Smart login prompt on My Future
    followed = client.get("/my-future", follow_redirects=True)
    assert "Your journey, all in one place." in followed.get_data(as_text=True)

    # Public course page shows + Save Course button even when logged out
    course_page = client.get("/courses/computer-science-and-engineering")
    assert course_page.status_code == 200
    course_html = course_page.get_data(as_text=True)
    assert "+ Save Course" in course_html

    # Clicking Save Course prompt when logged out shows contextual modal/page and stores pending action
    prompt = client.get(
        "/auth/prompt?intent=save_course&target_id=CRS-CSE&next=/courses/computer-science-and-engineering"
    )
    assert prompt.status_code == 200
    p_html = prompt.get_data(as_text=True)
    assert "Keep this course in your future list." in p_html
    assert "Sign in" in p_html
    assert "Create free account" in p_html
    assert "Continue exploring" in p_html

    # Register/login and verify student returns to original course and course is saved
    _register_user(client, "Rohan Verma", "rohan@example.com", "SafePass123")
    client.post("/logout")

    # Trigger logged-out POST save on course page
    post_save = client.post(
        "/my-future/courses/save",
        data={"course_id": "CRS-CSE", "next": "/courses/computer-science-and-engineering"},
        follow_redirects=True,
    )
    assert post_save.status_code == 200
    assert "Keep this course in your future list." in post_save.get_data(as_text=True)

    # Log in -> redirects back to /courses/computer-science-and-engineering and saves CRS-CSE
    login_res = client.post(
        "/login",
        data={"email": "rohan@example.com", "password": "SafePass123"},
        follow_redirects=False,
    )
    assert login_res.status_code == 302
    assert login_res.headers["Location"].endswith("/courses/computer-science-and-engineering")

    back_on_course = client.get(login_res.headers["Location"])
    assert "Saved in My Future" in back_on_course.get_data(as_text=True)

    # Saved course appears in My Future & My Courses
    mf = client.get("/my-future")
    assert "1 Saved Course" in mf.get_data(as_text=True)
    mc = client.get("/my-future/courses")
    assert "Computer Science" in mc.get_data(as_text=True)


def test_idor_protection_isolates_student_data(test_app, tmp_path):
    wb_path = tmp_path / "idor_colleges.xlsx"
    build_test_workbook(wb_path, sample_valid_workbook_rows())
    sync_workbook(
        workbook_path=wb_path,
        db_manager=test_app.extensions["db_manager"],
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
    )

    client_a = test_app.test_client()
    client_b = test_app.test_client()

    _register_user(client_a, "Student Alpha", "alpha@example.com", "AlphaPass123")
    client_a.post("/my-future/courses/save", data={"course_id": "CRS-CSE"})
    client_a.post(
        "/my-future/applications",
        data={"college_id": "COL-TS-001", "course_name": "CSE", "status": "Applied"},
    )
    client_a.post(
        "/compare/colleges/save",
        data={"title": "Alpha Shortlist", "c1": "vasavi-college-of-engineering"},
    )

    with test_app.extensions["db_manager"].session() as s:
        comp = s.execute(select(ComparisonSession)).scalar_one()
        comp_id = comp.comparison_id

    _register_user(client_b, "Student Beta", "beta@example.com", "BetaPass123")
    mf_b = client_b.get("/my-future").get_data(as_text=True)
    assert "0 Saved Course" in mf_b
    assert "0 Colleges · 0 Applications" in mf_b

    # Student B attempts IDOR update/delete on Student A's application and comparison -> 404
    assert client_b.post("/my-future/applications/update", data={"application_id": 1, "status": "Closed"}).status_code == 404
    assert client_b.post("/my-future/applications/delete", data={"application_id": 1}).status_code == 404
    assert client_b.post(f"/my-future/comparisons/{comp_id}/delete").status_code == 404

    # Alpha still retains comparison
    assert "Alpha Shortlist" in client_a.get("/my-future/comparisons").get_data(as_text=True)


def test_password_reset_valid_expired_reused_and_session_invalidation(test_app, client, monkeypatch):
    _register_user(client, "Priya Nair", "priya@example.com", "OldPass1234")
    captured_urls: list[str] = []

    def fake_send(email: str, reset_url: str):
        captured_urls.append(reset_url)
        return {"sent": True, "local_dev": False, "dev_reset_url": None}

    monkeypatch.setattr("routes.auth.send_password_reset_email", fake_send)
    client.post("/logout")

    # Request reset for registered & unregistered emails -> identical safe response
    r1 = client.post("/forgot-password", data={"email": "priya@example.com"}, follow_redirects=True)
    r2 = client.post("/forgot-password", data={"email": "nobody@example.com"}, follow_redirects=True)
    assert r1.status_code == 200 and r2.status_code == 200
    assert "single-use password reset link has been sent" in r1.get_data(as_text=True).lower()
    assert "single-use password reset link has been sent" in r2.get_data(as_text=True).lower()
    assert len(captured_urls) == 1

    reset_path = captured_urls[0].replace("http://localhost", "")
    token = reset_path.rsplit("/", 1)[-1]

    # DB stores only hash, never plaintext token
    with test_app.extensions["db_manager"].session() as s:
        rec = s.execute(select(PasswordResetToken)).scalar_one()
        assert rec.token_hash != token
        assert rec.token_hash == hash_reset_token(token)

    # Log in using a separate browser session BEFORE resetting password -> should become invalid afterward
    stale_client = test_app.test_client()
    stale_client.post("/login", data={"email": "priya@example.com", "password": "OldPass1234"})
    assert stale_client.get("/my-future").status_code == 200

    # Valid token resets password
    get_form = client.get(reset_path)
    assert get_form.status_code == 200
    assert "Create a new password." in get_form.get_data(as_text=True)

    reset_post = client.post(
        reset_path,
        data={"password": "NewStrongPass99", "confirm_password": "NewStrongPass99"},
        follow_redirects=True,
    )
    assert reset_post.status_code == 200
    assert "updated" in reset_post.get_data(as_text=True).lower()

    # Old session is invalidated automatically because session_version incremented
    assert stale_client.get("/my-future").status_code == 302

    # Reused token rejected
    reused = client.get(reset_path)
    assert "no longer valid" in reused.get_data(as_text=True).lower()

    # Old password no longer works; new password works
    old_try = client.post("/login", data={"email": "priya@example.com", "password": "OldPass1234"})
    assert "invalid email or password" in old_try.get_data(as_text=True).lower()
    new_try = client.post(
        "/login",
        data={"email": "priya@example.com", "password": "NewStrongPass99"},
        follow_redirects=True,
    )
    assert "Priya Nair" in new_try.get_data(as_text=True)

    # Expired token rejected
    client.post("/logout")
    client.post("/forgot-password", data={"email": "priya@example.com"})
    exp_token = captured_urls[1].rsplit("/", 1)[-1]
    with test_app.extensions["db_manager"].session() as s:
        rec2 = s.execute(
            select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_reset_token(exp_token))
        ).scalar_one()
        rec2.expires_at = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        s.commit()

    exp_res = client.post(
        f"/reset-password/{exp_token}",
        data={"password": "AnotherPass123", "confirm_password": "AnotherPass123"},
    )
    assert "no longer valid" in exp_res.get_data(as_text=True).lower()


def test_open_redirect_protection_rate_limit_profile_and_account_deletion(test_app, client):
    # Open-redirect protection rejects external URLs
    _register_user(client, "Kabir Mehta", "kabir@example.com", "KabirPass123")
    client.post("/logout")

    ext_login = client.post(
        "/login",
        data={
            "email": "kabir@example.com",
            "password": "KabirPass123",
            "next": "https://evil.example.com/phish",
        },
        follow_redirects=False,
    )
    assert ext_login.status_code == 302
    assert "evil.example.com" not in ext_login.headers["Location"]
    assert ext_login.headers["Location"].endswith("/my-future")

    # Gradual optional profile update works
    prof = client.post(
        "/my-future/profile",
        data={
            "full_name": "Kabir Mehta",
            "stream": "MPC",
            "preferred_state": "Telangana",
            "preferred_course": "Electronics",
            "hostel_preference": "Flexible",
        },
        follow_redirects=True,
    )
    assert prof.status_code == 200
    assert "Telangana" in prof.get_data(as_text=True)

    # Permanent account deletion
    del_res = client.post(
        "/my-future/delete-account",
        data={"current_password": "KabirPass123"},
        follow_redirects=True,
    )
    assert del_res.status_code == 200
    assert "permanently deleted" in del_res.get_data(as_text=True).lower()
    assert client.get("/my-future").status_code == 302

    # Rate limit triggers after repeated failed logins (ext_login above counted as attempt #1)
    test_app.config["AUTH_RATE_LIMIT_LOGIN"] = 3
    for idx in range(2):
        res = client.post("/login", data={"email": "kabir@example.com", "password": f"BadPass{idx}"})
        assert res.status_code == 200
    blocked = client.post("/login", data={"email": "kabir@example.com", "password": "BadPass99"})
    assert blocked.status_code == 429


def test_mobile_and_auth_pages_render_with_official_brand(client):
    for route in ["/login", "/register", "/forgot-password", "/privacy", "/terms"]:
        res = client.get(route)
        assert res.status_code == 200
        html = res.get_data(as_text=True)
        assert "COLLEGENTRA" in html
    css = client.get("/static/css/components.css").get_data(as_text=True)
    assert "@media (max-width: 900px)" in css
    assert ".auth-split-grid" in css
