"""College directory search, filters, IIT/NIT/IIIT exclusion, missing-field labels, and Decision Studio tests."""
from __future__ import annotations

from pathlib import Path

from services.excel_sync import sync_workbook
from tests.conftest import build_test_workbook, sample_valid_workbook_rows


def _seed_colleges_via_excel(test_app, tmp_path: Path):
    wb_path = tmp_path / "valid_colleges.xlsx"
    build_test_workbook(wb_path, sample_valid_workbook_rows())
    summary = sync_workbook(
        workbook_path=wb_path,
        db_manager=test_app.extensions["db_manager"],
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
    )
    assert summary.status == "success"


def test_empty_college_directory_shows_honest_empty_state(client):
    res = client.get("/colleges")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "No college records found in SQLite" in html


def test_college_search_excludes_iits_and_filters_from_sqlite(test_app, client, tmp_path):
    _seed_colleges_via_excel(test_app, tmp_path)

    res = client.get("/colleges")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "Vasavi College of Engineering" in html
    assert "RV College of Engineering" in html
    # IIT Hyderabad must be excluded from main directory
    assert "IIT Hyderabad" not in html

    # Filter by state
    res_state = client.get("/colleges?state=Telangana")
    html_state = res_state.get_data(as_text=True)
    assert "Vasavi College of Engineering" in html_state
    assert "RV College of Engineering" not in html_state

    # Filter by course
    res_course = client.get("/colleges?course=Mechanical")
    html_course = res_course.get_data(as_text=True)
    assert "RV College of Engineering" in html_course
    assert "Vasavi College of Engineering" not in html_course


def test_college_profile_shows_verified_and_missing_labels(test_app, client, tmp_path):
    _seed_colleges_via_excel(test_app, tmp_path)

    res = client.get("/colleges/rv-college-of-engineering")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "RV College of Engineering" in html
    # Missing website / placement / fee should display clear honest labels, not fake numbers
    assert "Not published" in html

    res_vce = client.get("/colleges/vasavi-college-of-engineering")
    assert res_vce.status_code == 200
    html_vce = res_vce.get_data(as_text=True)
    assert "2023-24" in html_vce
    assert "750,000" in html_vce


def test_decision_studio_compares_colleges_with_tradeoffs(test_app, client, tmp_path):
    _seed_colleges_via_excel(test_app, tmp_path)

    res = client.get(
        "/compare/colleges?c1=vasavi-college-of-engineering&c2=rv-college-of-engineering&w_fees=50&w_placements=20"
    )
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "Vasavi College of Engineering" in html
    assert "RV College of Engineering" in html
    assert "Plain-Language Trade-Offs" in html
