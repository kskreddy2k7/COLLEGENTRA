"""End-to-end UX, accessibility, mobile drawer, multi-select Step 5, and connected next-step tests."""
from __future__ import annotations

from services.excel_sync import sync_workbook
from tests.conftest import build_test_workbook, sample_valid_workbook_rows


def test_homepage_has_four_starting_points_and_accessible_mobile_drawer(client):
    res = client.get("/")
    assert res.status_code == 200
    html = res.get_data(as_text=True)

    # 4 clear starting points for first-time visitors
    for phrase in (
        "I don't know what to study.",
        "I know what I want to study.",
        "I want to find colleges.",
        "I want to understand admissions.",
    ):
        assert phrase in html

    # Mobile navigation drawer items & controls
    for nav_item in (
        "mobileNavBackdrop",
        "menuClose",
        "menuToggle",
        "Find colleges based on your preferences.",
        "Understand different degree options.",
        "Explore what you can study.",
        "Discover possible career paths.",
        "Browse colleges across India.",
        "Understand the differences between colleges.",
        "Understand entrance exams and admission processes.",
        "Ask questions and get educational guidance.",
        "Access your saved information and personal dashboard.",
    ):
        assert nav_item in html

    # Verify responsive.css prevents backdrop-filter containing-block trap on mobile header
    resp_css = client.get("/static/css/responsive.css").get_data(as_text=True)
    assert "backdrop-filter: none;" in resp_css
    assert ".site-header.drawer-open" in resp_css


def test_guided_discovery_step4_and_multiselect_step5(test_app, client, tmp_path):
    wb_path = tmp_path / "ux_colleges.xlsx"
    build_test_workbook(wb_path, sample_valid_workbook_rows())
    sync_workbook(
        workbook_path=wb_path,
        db_manager=test_app.extensions["db_manager"],
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
    )

    page = client.get("/discover")
    phtml = page.get_data(as_text=True)
    assert "Let&#39;s find the right" in phtml or "Let's find the right" in phtml
    assert "Already taken" in phtml
    assert "Planning to take" in phtml
    assert "Not sure yet" in phtml

    res = client.post(
        "/discover",
        data={
            "study_area": "engineering",
            "state": "Telangana",
            "anywhere": "",
            "budget_max": "250000",
            "entrance": "taken",
            "exam_name": "EAPCET",
            "priorities": ["fees", "academics"],
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    rhtml = res.get_data(as_text=True)
    assert "Affordable fees, Academic quality" in rhtml
    assert "Already taken an entrance exam (EAPCET)" in rhtml
    assert "Vasavi College of Engineering" in rhtml


def test_connected_next_steps_ai_prompts_and_clean_empty_states(test_app, client, tmp_path):
    wb_path = tmp_path / "next_steps.xlsx"
    build_test_workbook(wb_path, sample_valid_workbook_rows())
    sync_workbook(
        workbook_path=wb_path,
        db_manager=test_app.extensions["db_manager"],
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
    )

    # AI Guide intro & 6 beginner prompts
    ai_html = client.get("/ai-guide").get_data(as_text=True)
    assert "Not sure what something means?" in ai_html
    assert "What is counselling?" in ai_html
    assert "What should I check before choosing a college?" in ai_html

    # Connected Next-Step links across key pages
    assert "Find Colleges Offering This Course" in client.get("/courses/computer-science-and-engineering").get_data(as_text=True)
    assert "Explore Careers Related to This Degree" in client.get("/degrees/btech").get_data(as_text=True)
    assert "Compare This College With Another" in client.get("/colleges/vasavi-college-of-engineering").get_data(as_text=True)
    assert "Understand the Admission Process" in client.get("/compare/colleges").get_data(as_text=True)
    assert "Review the Colleges You're Interested In" in client.get("/admissions").get_data(as_text=True)

    col_html = client.get("/colleges").get_data(as_text=True)
    assert "Use filters to narrow this list by" in col_html
    assert "Open Search &amp; Filter Options" in col_html
