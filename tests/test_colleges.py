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
    assert "College information is being prepared." in html
    assert "sqlite" not in html.lower()
    assert "sync_excel.py" not in html.lower()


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


def test_factual_college_comparison_2_to_4_colleges_no_weights(test_app, client, tmp_path):
    _seed_colleges_via_excel(test_app, tmp_path)

    # Compare 2 colleges and confirm zero priority sliders / weight controls remain
    res2 = client.get(
        "/compare/colleges?c1=vasavi-college-of-engineering&c2=rv-college-of-engineering"
    )
    assert res2.status_code == 200
    html2 = res2.get_data(as_text=True)
    assert "Vasavi College of Engineering" in html2
    assert "RV College of Engineering" in html2
    for forbidden in (
        "Personalize Your Priority Weights",
        "w_placements",
        "w_fees",
        "w_academics",
        "w_location",
        "w_facilities",
        "type=\"range\"",
        "Update Comparison",
        "Plain-Language Trade-Offs",
        "weighted score",
    ):
        assert forbidden.lower() not in html2.lower()

    # Factual 19-point fields, missing labels, programme differences, profile links & responsive wrapper
    for expected in (
        "Official Annual Tuition Fees",
        "Indicative Fee Estimates",
        "Entrance Examinations Accepted",
        "Admission Routes",
        "COLLEGENTRA Tier",
        "Official Information Sources",
        "Officially Published",
        "Not Published",
        "compare-table-sticky",
        "/colleges/vasavi-college-of-engineering",
        "/colleges/rv-college-of-engineering",
    ):
        assert expected in html2

    # Save comparison still works without priority weights
    client.post(
        "/register",
        data={"full_name": "Kiran Rao", "email": "kiran@example.com", "password": "password1234", "role": "student"},
        follow_redirects=True,
    )
    save_res = client.post(
        "/compare/colleges/save",
        data={"c1": "vasavi-college-of-engineering", "c2": "rv-college-of-engineering", "title": "TS vs KA"},
        follow_redirects=True,
    )
    assert save_res.status_code == 200
    assert "TS vs KA" in save_res.get_data(as_text=True)


def test_factual_comparison_3_and_4_colleges(test_app, client, tmp_path):
    from services.excel_sync import sync_workbook
    from tests.conftest import build_test_workbook, sample_valid_workbook_rows

    rows = sample_valid_workbook_rows()
    rows["Colleges"].extend(
        [
            ["COL-TN-003", "SSN College of Engineering", "ssn-college", "Autonomous", "Private", "Tamil Nadu", "Chengalpattu", "Kalavakkam", "", "", "https://ssn.edu.in", "", "", "", "Anna University", "1996", "AICTE", "NAAC A+", "", "", "", "Yes", "", "", "SRC-TEST-1", "Verified", "2026-01-10"],
            ["COL-AP-004", "SRM University-AP", "srm-ap", "Private University", "Private", "Andhra Pradesh", "Guntur", "Neerukonda", "", "", "https://srmap.edu.in", "", "", "", "", "2017", "UGC", "", "", "", "", "Not published", "", "", "SRC-TEST-1", "Partially verified", "2026-01-12"],
        ]
    )
    wb_path = tmp_path / "four_colleges.xlsx"
    build_test_workbook(wb_path, rows)
    sync_workbook(wb_path, test_app.extensions["db_manager"], test_app.config["SYNC_REPORTS_DIR"], test_app.config["DB_BACKUPS_DIR"])

    res3 = client.get("/compare/colleges?c1=vasavi-college-of-engineering&c2=rv-college-of-engineering&c3=ssn-college")
    assert res3.status_code == 200
    h3_table = res3.get_data(as_text=True).split("comparison-matrix-scroll")[1]
    assert "SSN College of Engineering" in h3_table
    assert "/colleges/srm-ap" not in h3_table

    res4 = client.get("/compare/colleges?c1=vasavi-college-of-engineering&c2=rv-college-of-engineering&c3=ssn-college&c4=srm-ap")
    assert res4.status_code == 200
    h4 = res4.get_data(as_text=True)
    h4_table = h4.split("comparison-matrix-scroll")[1]
    assert "/colleges/ssn-college" in h4_table
    assert "/colleges/srm-ap" in h4_table
    assert "type=\"range\"" not in h4
