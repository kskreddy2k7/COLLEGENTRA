"""Comprehensive tests for COLLEGENTRA Global Student & Parent Support System."""
from __future__ import annotations

import html as html_lib

from models.support import (
    FeatureSuggestion,
    FeedbackSubmission,
    PlatformAnnouncement,
    PublicReview,
    SupportRequest,
)
from models.user import User
from services.excel_sync import sync_workbook
from tests.conftest import build_test_workbook, sample_valid_workbook_rows


def _seed_sample_db(test_app, tmp_path):
    wb_path = tmp_path / "support_seed.xlsx"
    build_test_workbook(wb_path, sample_valid_workbook_rows())
    sync_workbook(
        workbook_path=wb_path,
        db_manager=test_app.extensions["db_manager"],
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
    )


def _register_and_promote_admin(test_app, client, email="admin_support@example.com"):
    client.post(
        "/register",
        data={
            "full_name": "Support Admin",
            "email": email,
            "password": "adminpassword123",
            "role": "student",
        },
        follow_redirects=True,
    )
    with test_app.extensions["db_manager"].session() as s:
        u = s.query(User).filter(User.email == email).one()
        u.role = "admin"
        s.commit()


def test_global_floating_help_panel_footer_and_all_12_contextual_pages(test_app, client, tmp_path):
    _seed_sample_db(test_app, tmp_path)

    # Global elements present across primary public pages
    expected_pages = [
        ("/", "Not sure where to begin? Ask us and we'll help you find the right place to start."),
        ("/discover", "Confused about any question? You can ask us before selecting an answer."),
        ("/courses", "Don't understand a course or subject? Ask us to explain it in simple words."),
        ("/degrees", "Not sure which degree is right for you? Ask us about the differences."),
        ("/careers", "Want to understand a career or its study path? We're happy to explain."),
        ("/colleges", "Can't find the college you're looking for? Let us know."),
        ("/colleges/vasavi-college-of-engineering", "Need clarification about this college's fees, courses or admission information? Ask us."),
        ("/compare/colleges", "Not sure how to interpret these differences? Ask us to explain the comparison."),
        ("/admissions", "Confused about entrance exams, counselling or applications? Ask us for guidance."),
        ("/scholarships", "Need help understanding scholarship eligibility or benefits? Ask us."),
        ("/ai-guide", "Still need human help? Contact the COLLEGENTRA team."),
    ]
    for path, ctx_msg in expected_pages:
        resp = client.get(path)
        assert resp.status_code == 200
        raw = resp.get_data(as_text=True)
        unescaped = html_lib.unescape(raw)
        # Global floating trigger & Help Panel
        assert "globalHelpTrigger" in raw
        assert "Need Help?" in raw
        assert "How can we help you?" in raw
        assert "Students and parents are welcome to contact us." in raw
        # Official channels & footer support links
        assert "https://www.instagram.com/i2flow.ai/" in raw
        assert "official.i2flow.ai@gmail.com" in raw
        assert "NEED HELP?" in raw
        assert "What's New" in raw
        # Exact contextual message for this page
        assert ctx_msg in unescaped, f"Missing contextual help on {path}"

    # Logged-in My Future contextual help
    client.post(
        "/register",
        data={
            "full_name": "Test Student",
            "email": "myfuture_help@example.com",
            "password": "password1234",
            "role": "student",
        },
        follow_redirects=True,
    )
    mf_html = html_lib.unescape(client.get("/my-future").get_data(as_text=True))
    assert "Having trouble saving or managing your information? Contact support." in mf_html


def test_direct_contact_and_support_request_form_and_spam_protection(test_app, client):
    # Support page opens without sign-in and displays official mailto + Instagram
    res = client.get("/support?page=/colleges&category=College+Fees&q=Hostel+fee+query")
    assert res.status_code == 200
    body = res.get_data(as_text=True)
    assert "official.i2flow.ai@gmail.com" in body
    assert "https://www.instagram.com/i2flow.ai/" in body
    assert "COLLEGENTRA%20Help%20Request" in body
    assert "College Fees" in body

    # Honeypot traps bots cleanly
    spam_res = client.post(
        "/support/request",
        data={
            "visitor_role": "Student",
            "category": "General Question",
            "message": "Buy spam links",
            "website_url_hp": "http://bot.spam",
        },
        follow_redirects=True,
    )
    assert "Submission rejected" in spam_res.get_data(as_text=True)

    # Valid JSON submission from global panel saves privately & returns honest message + mailto copy
    json_res = client.post(
        "/support/request",
        json={
            "visitor_role": "Parent",
            "category": "Admissions",
            "name": "Lakshmi",
            "email": "lakshmi@example.com",
            "message": "Please explain AP vs Telangana EAPCET counselling dates.",
            "page_url": "/admissions",
            "page_title": "Admissions",
        },
    )
    assert json_res.status_code == 201
    payload = json_res.get_json()
    assert payload["ok"] is True
    assert "No automatic email was sent" in payload["message"]
    assert "mailto:official.i2flow.ai@gmail.com" in payload["mailto_url"]

    with test_app.extensions["db_manager"].session() as s:
        saved = s.query(SupportRequest).one()
        assert saved.visitor_role == "Parent"
        assert saved.category == "Admissions"
        assert saved.page_url == "/admissions"
        assert saved.email == "lakshmi@example.com"


def test_ai_guide_human_handoff_low_confidence_and_escalation(client):
    # 1. Unknown/unverified query triggers low-confidence message + human contact actions
    r1 = client.post(
        "/api/ai-guide/ask",
        json={"question": "What is the 2029 fee for XYZ Unlisted University?", "context_page": "/colleges"},
    )
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert "I don't have enough verified information to answer that confidently." in d1["answer"]
    assert "You can contact the COLLEGENTRA team for further clarification." in d1["answer"]
    assert d1["human_handoff"]["show"] is True
    assert "mailto:official.i2flow.ai@gmail.com" in d1["human_handoff"]["mailto_url"]
    assert "https://www.instagram.com/i2flow.ai/" == d1["human_handoff"]["instagram_url"]

    # 2. Saying "I don't understand." carries previous question into email/support draft
    r2 = client.post(
        "/api/ai-guide/ask",
        json={"question": "I don't understand.", "session_id": d1["session_id"], "context_page": "/colleges"},
    )
    assert r2.status_code == 200
    d2 = r2.get_json()
    assert d2["human_handoff"]["show"] is True
    assert "XYZ Unlisted University" in d2["human_handoff"]["prefilled_question"]


def test_feedback_review_moderation_suggestions_and_announcements(test_app, client):
    # 1. Private feedback stores cleanly without public exposure
    fb_res = client.post(
        "/feedback",
        data={
            "visitor_role": "Student",
            "rating": "5",
            "mobile_easy": "Yes",
            "liked_text": "Guided discovery felt calm and clear.",
            "is_anonymous": "1",
        },
        follow_redirects=True,
    )
    assert fb_res.status_code == 200
    assert "private feedback has been recorded" in fb_res.get_data(as_text=True).lower()
    with test_app.extensions["db_manager"].session() as s:
        assert s.query(FeedbackSubmission).count() == 1

    # 2. Submitted public review starts pending & is hidden until admin approves; private email never leaks
    rev_res = client.post(
        "/reviews",
        data={
            "visitor_role": "Parent",
            "rating": "5",
            "display_name": "Srinivas K.",
            "email_private": "secret_parent_email@example.com",
            "experience_text": "Very clear breakdown of degree differences for our family.",
            "what_was_useful": "Degree Explorer",
        },
        follow_redirects=True,
    )
    assert rev_res.status_code == 200
    public_before = client.get("/reviews").get_data(as_text=True)
    assert "Srinivas K." not in public_before
    assert "secret_parent_email@example.com" not in public_before

    # 3. Private suggestion starts at Received and is NOT exposed on /suggestions to anonymous visitors
    sug_res = client.post(
        "/suggestions",
        data={
            "visitor_role": "Student",
            "category": "Mobile improvements",
            "title": "Add quick Hindi term glossary",
            "details": "Helpful for parents exploring alongside students.",
            "submitter_email": "private_sug@example.com",
        },
        follow_redirects=True,
    )
    assert sug_res.status_code == 200
    assert "private_sug@example.com" not in client.get("/suggestions").get_data(as_text=True)
    with test_app.extensions["db_manager"].session() as s:
        sug = s.query(FeatureSuggestion).one()
        assert sug.status == "Received"

    # 4. Non-admin cannot access /admin/support
    assert client.get("/admin/support").status_code in {302, 403}

    # 5. Admin approves review, updates suggestion status, and publishes announcement (draft stays hidden)
    _register_and_promote_admin(test_app, client)
    assert client.get("/admin/support").status_code == 200

    with test_app.extensions["db_manager"].session() as s:
        rev_id = s.query(PublicReview).one().review_id
        sug_id = s.query(FeatureSuggestion).one().suggestion_id

    client.post(f"/admin/reviews/{rev_id}/moderate", data={"action": "approve"}, follow_redirects=True)
    client.post(
        f"/admin/suggestions/{sug_id}/status",
        data={"status": "Planned", "admin_notes": "Added to Q1 roadmap"},
        follow_redirects=True,
    )
    client.post(
        "/admin/announcements/create",
        data={
            "title": "Global Support & Help System Launched",
            "category": "New Features",
            "description": "Students and parents can now reach COLLEGENTRA from every page.",
            "published_date": "2026-12-01",
            "publication_status": "published",
            "optional_link": "/support",
        },
        follow_redirects=True,
    )
    client.post(
        "/admin/announcements/create",
        data={
            "title": "Internal Unpublished Draft",
            "category": "Important Announcements",
            "description": "Should never appear publicly yet.",
            "publication_status": "draft",
        },
        follow_redirects=True,
    )

    # Approved review appears WITHOUT private email
    public_after = client.get("/reviews").get_data(as_text=True)
    assert "Srinivas K." in public_after
    assert "Very clear breakdown of degree differences for our family." in public_after
    assert "secret_parent_email@example.com" not in public_after

    # What's New shows only published official announcements
    whats_new_html = client.get("/whats-new").get_data(as_text=True)
    assert "Global Support &amp; Help System Launched" in whats_new_html or "Global Support & Help System Launched" in html_lib.unescape(whats_new_html)
    assert "Internal Unpublished Draft" not in whats_new_html

    # Verified suggestion status updated in DB
    with test_app.extensions["db_manager"].session() as s:
        assert s.query(FeatureSuggestion).one().status == "Planned"
        assert s.query(PlatformAnnouncement).count() == 2
