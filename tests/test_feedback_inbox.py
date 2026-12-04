"""Tests for the Admin Feedback Inbox, persistence, authorization, filtering, and Supabase safety."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from app import create_app
from models.support import FeedbackSubmission
from models.user import User
from services.auth_service import hash_password
from services.supabase_client import _extract_user_fields


def _make_app(tmp_db: Path):
    return create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SUPABASE_ENABLED": False,
            "DATABASE_PATH": tmp_db,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_db.as_posix()}",
            "SYNC_REPORTS_DIR": tmp_db.parent / "reports",
            "DB_BACKUPS_DIR": tmp_db.parent / "backups",
        }
    )


def _create_user(app, email: str, role: str = "student") -> None:
    db_mgr = app.extensions["db_manager"]
    with db_mgr.session() as s:
        u = User(
            full_name=f"{role.title()} User",
            email=email,
            password_hash=hash_password("Pass1234"),
            role=role,
            account_status="active",
            session_version=1,
            created_at="2026-12-01T00:00:00+00:00",
            updated_at="2026-12-01T00:00:00+00:00",
        )
        s.add(u)
        s.commit()


def _login(client, email: str) -> None:
    resp = client.post(
        "/login",
        data={"email": email, "password": "Pass1234"},
        follow_redirects=False,
    )
    assert resp.status_code in {302, 303}


def test_feedback_anonymous_identified_and_fresh_app_persistence(tmp_path):
    db_file = tmp_path / "feedback_persist.db"
    app1 = _make_app(db_file)
    _create_user(app1, "admin@example.com", role="admin")
    c1 = app1.test_client()

    # 1. Anonymous submission (display_name must be discarded when is_anonymous=1)
    r_anon = c1.post(
        "/feedback",
        data={
            "visitor_role": "Student",
            "rating": "5",
            "mobile_easy": "Yes",
            "liked_text": "Clear college fees breakdown",
            "display_name": "Should Stay Hidden",
            "is_anonymous": "1",
            "page_context": "/colleges",
        },
        follow_redirects=True,
    )
    assert r_anon.status_code == 200
    assert "private feedback has been recorded" in r_anon.get_data(as_text=True).lower()

    # 2. Identified submission
    r_named = c1.post(
        "/feedback",
        data={
            "visitor_role": "Parent",
            "rating": "4",
            "mobile_easy": "Mostly",
            "confused_text": "<script>alert(1)</script> cutoff table",
            "improved_text": "Add Telugu glossary",
            "feature_request_text": "Hostel fee filter",
            "display_name": "Ramesh Kumar",
            "page_context": "/admissions",
        },
        follow_redirects=True,
    )
    assert r_named.status_code == 200

    # Private feedback must never leak onto /reviews
    rev_html = c1.get("/reviews").get_data(as_text=True)
    assert "Clear college fees breakdown" not in rev_html
    assert "Should Stay Hidden" not in rev_html

    # 3. Fresh application instance reading the same DB preserves submissions
    app2 = _make_app(db_file)
    c2 = app2.test_client()
    _login(c2, "admin@example.com")

    inbox = c2.get("/admin/support")
    assert inbox.status_code == 200
    html = inbox.get_data(as_text=True)
    assert "Clear college fees breakdown" in html
    assert "Should Stay Hidden" not in html
    assert "Ramesh Kumar" in html
    assert "Hostel fee filter" in html
    # Escaped XSS payload
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_feedback_inbox_authorization_and_non_admin_rejection(tmp_path):
    db_file = tmp_path / "feedback_auth.db"
    app = _make_app(db_file)
    _create_user(app, "student@example.com", role="student")
    _create_user(app, "parent@example.com", role="parent")
    _create_user(app, "admin@example.com", role="admin")

    with app.extensions["db_manager"].session() as s:
        s.add(
            FeedbackSubmission(
                visitor_role="Student",
                is_anonymous=1,
                rating=4,
                liked_text="Helpful guidance",
                status="New",
                created_at="2026-12-03T10:00:00+00:00",
                updated_at="2026-12-03T10:00:00+00:00",
            )
        )
        s.commit()

    # Unauthenticated -> redirected to /login
    anon_client = app.test_client()
    assert anon_client.get("/admin/support").status_code == 302
    assert anon_client.get("/admin/feedback").status_code == 302
    assert anon_client.post("/admin/feedback/1/update", data={"status": "Reviewed"}).status_code == 302

    # Authenticated student -> 403
    stu_client = app.test_client()
    _login(stu_client, "student@example.com")
    assert stu_client.get("/admin/support").status_code == 403
    assert stu_client.get("/admin/feedback").status_code == 403
    assert stu_client.post("/admin/feedback/1/update", data={"status": "Reviewed"}).status_code == 403

    # Authenticated parent -> 403
    par_client = app.test_client()
    _login(par_client, "parent@example.com")
    assert par_client.get("/admin/support").status_code == 403
    assert par_client.post("/admin/feedback/1/update", data={"status": "Reviewed"}).status_code == 403

    # Authenticated admin -> 200
    adm_client = app.test_client()
    _login(adm_client, "admin@example.com")
    assert adm_client.get("/admin/support").status_code == 200

    # User-editable Supabase user_metadata must NEVER grant admin role
    fake_sb_user = SimpleNamespace(
        id="00000000-0000-0000-0000-000000000001",
        email="attacker@example.com",
        user_metadata={"role": "admin", "full_name": "Attacker"},
        email_confirmed_at="2026-12-01T00:00:00Z",
        created_at="2026-12-01T00:00:00Z",
    )
    resolved = _extract_user_fields(fake_sb_user, profile_row=None)
    assert resolved.role == "student"


def test_feedback_inbox_search_filter_sort_pagination_and_updates(tmp_path):
    db_file = tmp_path / "feedback_inbox_ops.db"
    app = _make_app(db_file)
    _create_user(app, "admin@example.com", role="admin")

    with app.extensions["db_manager"].session() as s:
        for idx in range(1, 13):
            s.add(
                FeedbackSubmission(
                    visitor_role="Parent" if idx % 3 == 0 else "Student",
                    is_anonymous=0 if idx == 12 else 1,
                    display_name="Priya Nair" if idx == 12 else None,
                    rating=5 if idx == 12 else (2 if idx == 1 else 4),
                    liked_text=f"Liked item {idx}" + (" scholarship finder" if idx == 11 else ""),
                    confused_text=f"Confused {idx}",
                    mobile_easy="Yes",
                    page_context="/scholarships" if idx == 11 else "/colleges",
                    status="Reviewed" if idx == 1 else "New",
                    created_at=f"2026-12-{idx:02d}T12:00:00+00:00",
                    updated_at=f"2026-12-{idx:02d}T12:00:00+00:00",
                )
            )
        s.commit()

    client = app.test_client()
    _login(client, "admin@example.com")

    # Page 1 (newest first -> #12 down to #3)
    p1 = client.get("/admin/support").get_data(as_text=True)
    assert "Priya Nair" in p1
    assert "Page 1 of 2" in p1
    assert ">#1<" not in p1

    # Page 2 -> #2 and #1
    p2 = client.get("/admin/support?fb_page=2").get_data(as_text=True)
    assert "Page 2 of 2" in p2
    assert ">#1<" in p2

    # Search
    search_html = client.get("/admin/support?fb_q=scholarship+finder").get_data(as_text=True)
    assert "Liked item 11" in search_html
    assert "Priya Nair" not in search_html

    # Filter by identified + role + rating
    ident_html = client.get("/admin/support?fb_anon=identified&fb_role=Parent&fb_rating=5").get_data(as_text=True)
    assert "Priya Nair" in ident_html
    assert "Liked item 11" not in ident_html

    # Status update & internal note (preserving original feedback text and created_at)
    upd = client.post(
        "/admin/feedback/11/update",
        data={
            "status": "Planned",
            "admin_notes": "Scheduled for next release.",
            "fb_q": "scholarship finder",
        },
        follow_redirects=True,
    )
    assert upd.status_code == 200
    upd_html = upd.get_data(as_text=True)
    assert "Scheduled for next release." in upd_html
    assert "Planned" in upd_html

    with app.extensions["db_manager"].session() as s:
        rec = s.get(FeedbackSubmission, 11)
        assert rec is not None
        assert rec.status == "Planned"
        assert rec.admin_notes == "Scheduled for next release."
        assert rec.liked_text == "Liked item 11 scholarship finder"
        assert rec.created_at == "2026-12-11T12:00:00+00:00"


def test_supabase_feedback_does_not_silently_succeed_on_failure(tmp_path, monkeypatch):
    db_file = tmp_path / "feedback_sb_fail.db"
    app = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SUPABASE_ENABLED": True,
            "SUPABASE_URL": "https://example.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test_key",
            "DATABASE_PATH": db_file,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_file.as_posix()}",
            "SYNC_REPORTS_DIR": tmp_path / "reports",
            "DB_BACKUPS_DIR": tmp_path / "backups",
        }
    )

    monkeypatch.setattr(
        "routes.support.sb_create_feedback_submission",
        lambda **kwargs: (None, "Could not save your feedback right now. Please try again."),
    )
    client = app.test_client()
    res = client.post(
        "/feedback",
        data={"visitor_role": "Student", "liked_text": "Test durable save"},
        follow_redirects=True,
    )
    assert res.status_code == 200
    body = res.get_data(as_text=True).lower()
    assert "could not save your feedback" in body
    assert "private feedback has been recorded" not in body


def test_post_use_feedback_reminder_markup_prefill_and_inbox_flow(tmp_path):
    db_file = tmp_path / "feedback_reminder.db"
    app = _make_app(db_file)
    _create_user(app, "admin@example.com", role="admin")
    client = app.test_client()

    # 1. Public page includes hidden feedback reminder card with accessible markup
    home_html = client.get("/").get_data(as_text=True)
    assert 'id="feedbackReminderCard"' in home_html
    assert "Help us make COLLEGENTRA better." in home_html
    assert 'id="feedbackReminderSubmit"' in home_html
    assert 'id="feedbackReminderNotNow"' in home_html
    assert 'id="feedbackReminderClose"' in home_html
    assert 'data-rating="1"' in home_html and 'data-rating="5"' in home_html

    # 2. URL only accepts rating and validated internal 'from'; quick_comment is NEVER placed/read from URL
    prefill_high = client.get("/feedback?rating=5&quick_comment=ShouldNotAppearInURL&from=/colleges").get_data(as_text=True)
    assert 'id="feedbackPageForm"' in prefill_high
    assert '<option value="5" selected>' in prefill_high
    assert "ShouldNotAppearInURL" not in prefill_high
    assert 'value="/colleges"' in prefill_high
    assert 'name="is_anonymous" value="1" checked' in prefill_high

    prefill_bad_from = client.get("/feedback?rating=2&from=//evil.example").get_data(as_text=True)
    assert '<option value="2" selected>' in prefill_bad_from
    assert "evil.example" not in prefill_bad_from

    # Verify JS bundle uses sessionStorage key and removes it immediately without putting quick_comment in URL
    js_bundle = Path("static/js/app.min.js").read_text(encoding="utf-8")
    assert '"quick_comment"' not in js_bundle
    assert "'quick_comment'" not in js_bundle
    assert "collegentra_fb_quick_comment_v1" in js_bundle
    assert "removeItem(QUICK_COMMENT_KEY)" in js_bundle

    # 3. Submitting prefilled feedback triggers submitted banner (90-day cooldown) & saves to Admin Inbox
    post_res = client.post(
        "/feedback",
        data={
            "visitor_role": "Parent",
            "rating": "5",
            "liked_text": "Clear college cards",
            "is_anonymous": "1",
            "page_context": "/colleges",
        },
        follow_redirects=True,
    )
    assert post_res.status_code == 200
    assert 'id="feedbackSubmittedBanner"' in post_res.get_data(as_text=True)

    _login(client, "admin@example.com")
    inbox_html = client.get("/admin/support").get_data(as_text=True)
    assert "Clear college cards" in inbox_html
    assert "Page: /colleges" in inbox_html
