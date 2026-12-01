"""Guided discovery, eligibility labels, Student My Future Space, and AI Guide tests."""
from __future__ import annotations

from services.excel_sync import sync_workbook
from tests.conftest import build_test_workbook, sample_valid_workbook_rows


def test_guided_discovery_and_eligibility_labels(test_app, client, tmp_path):
    wb_path = tmp_path / "discover_colleges.xlsx"
    build_test_workbook(wb_path, sample_valid_workbook_rows())
    sync_workbook(
        workbook_path=wb_path,
        db_manager=test_app.extensions["db_manager"],
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
    )

    res = client.post(
        "/discover",
        data={
            "study_area": "engineering",
            "state": "Telangana",
            "budget_max": "250000",
            "entrance": "eapcet",
            "priority": "academics",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "Your Discovery Results Are" in html
    assert "Vasavi College of Engineering" in html
    assert "Conditional" in html
    assert "never guarantees admission" in html.lower() or "do not guarantee admission" in html.lower()

    # No-exam check flags exam-required listings honestly
    res_no_exam = client.post(
        "/discover",
        data={
            "study_area": "engineering",
            "state": "Telangana",
            "budget_max": "any",
            "entrance": "no-exam",
            "priority": "balance",
        },
        follow_redirects=True,
    )
    assert res_no_exam.status_code == 200
    assert "Not eligible" in res_no_exam.get_data(as_text=True)


def test_student_registration_my_future_and_ai_guide(test_app, client, tmp_path):
    wb_path = tmp_path / "ai_colleges.xlsx"
    build_test_workbook(wb_path, sample_valid_workbook_rows())
    sync_workbook(
        workbook_path=wb_path,
        db_manager=test_app.extensions["db_manager"],
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
    )

    # Register student
    reg = client.post(
        "/register",
        data={
            "full_name": "Aarav Sharma",
            "email": "aarav@example.com",
            "password": "securepassword123",
            "role": "student",
        },
        follow_redirects=True,
    )
    assert reg.status_code == 200
    assert "Hello, Aarav Sharma" in reg.get_data(as_text=True)

    # Save a course and an application entry
    client.post("/my-future/courses/save", data={"course_id": "CRS-CSE"}, follow_redirects=True)
    client.post(
        "/my-future/applications",
        data={
            "college_id": "COL-TS-001",
            "course_name": "B.E. CSE",
            "admission_route": "TG EAPCET",
            "status": "Shortlisted",
        },
        follow_redirects=True,
    )

    mf = client.get("/my-future")
    assert "1 Saved Course" in mf.get_data(as_text=True)

    # AI guide grounded response
    ai_res = client.post(
        "/api/ai-guide/ask",
        json={"question": "Tell me about Vasavi College of Engineering", "context_page": "/colleges"},
    )
    assert ai_res.status_code == 200
    payload = ai_res.get_json()
    assert "Vasavi College of Engineering" in payload["answer"]
    assert "750,000" in payload["answer"]
    assert len(payload["citations"]) >= 1
