"""Tests for 1LDjlNomwfchXL7FGzVzamX8jwk21IyjL Google Sheets directory sync, A-I detail pages, filters, and Course-First discovery."""
from __future__ import annotations

import io
from urllib.error import HTTPError

import pandas as pd
import pytest

from models.college import College, Department, FeeRecord
from models.course import CollegeCourse
from services.google_sheets_sync import sync_google_sheets


def _build_mock_xlsx_bytes(extra_master_rows: list[dict] | None = None) -> bytes:
    """Create a realistic in-memory XLSX matching 1LDj worksheet tabs."""
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        pd.DataFrame([{"Item": "Scope", "Details": "2026-27 India Private Directory"}]).to_excel(
            writer, sheet_name="START_HERE1", index=False
        )
        pd.DataFrame(
            [
                {"Source": "SRM-AP official B.Tech programmes & fees", "URL": "https://srmap.edu.in/seas-fee-structure/", "Use in verification": "Official tuition reference"},
                {"Source": "BITS admissions", "URL": "https://admissions.bits-pilani.ac.in/", "Use in verification": "BITSAT admissions"},
            ]
        ).to_excel(writer, sheet_name="OFFICIAL_SOURCES", index=False)
        pd.DataFrame(
            [
                {"Exam / admission route": "BITSAT", "Used for (examples)": "B.E., M.Sc at BITS Pilani", "Student should know": "Computer-based test"},
                {"Exam / admission route": "SRMJEEE", "Used for (examples)": "SRM B.Tech admissions", "Student should know": "Check campus rules"},
            ]
        ).to_excel(writer, sheet_name="ENTRANCE_EXAMS", index=False)
        pd.DataFrame(
            [
                {
                    "Tier": "Tier 1",
                    "College / university": "BITS Pilani",
                    "City / campus": "Pilani",
                    "District + state": "Jhunjhunu, Rajasthan",
                    "Departments / course examples": "B.E. programmes: Computer Science, Electrical & Electronics, Mechanical",
                    "Entrance route": "BITSAT",
                    "Indicative tuition": "Approx. ₹5.8–6.5 lakh/year; verify semester fee",
                },
                {
                    "Tier": "Tier 2",
                    "College / university": "SRM University-AP",
                    "City / campus": "Neerukonda",
                    "District + state": "Guntur, Andhra Pradesh",
                    "Departments / course examples": "B.Tech CSE, ECE, Mechanical; BBA",
                    "Entrance route": "SRMJEEE / JEE Main",
                    "Indicative tuition": "Published B.Tech base tuition ₹2.5 lakh/year for listed core branches",
                },
            ]
        ).to_excel(writer, sheet_name="COLLEGE_DIRECTORY", index=False)
        pd.DataFrame(
            [
                {
                    "Institution": "SRM University-AP",
                    "Department / programme group": "B.Tech CSE, ECE, EEE, Mechanical, Civil",
                    "Published tuition information": "₹2,50,000/year tuition; ₹10,000 one-time registration fee",
                    "Notes": "Published 2026-27",
                }
            ]
        ).to_excel(writer, sheet_name="VERIFIED_FEE_EXAMPLES", index=False)
        pd.DataFrame(extra_master_rows or []).to_excel(writer, sheet_name="MASTER_DATA_ENTRY", index=False)
    return buf.getvalue()


def test_google_sheets_xlsx_sync_and_idempotent_resync(test_app, tmp_path):
    xlsx_payload = _build_mock_xlsx_bytes()

    def mock_fetcher(url: str, timeout: int):
        if "htmlview" in url:
            raise HTTPError(url, 500, "Server Error", None, None)
        if "export?format=xlsx" in url:
            return xlsx_payload, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        raise AssertionError(f"Unexpected URL fetched: {url}")

    db_manager = test_app.extensions["db_manager"]
    reports_dir = tmp_path / "reports"
    backups_dir = tmp_path / "backups"

    summary1 = sync_google_sheets(
        "1LDjlNomwfchXL7FGzVzamX8jwk21IyjL",
        db_manager=db_manager,
        reports_dir=reports_dir,
        backups_dir=backups_dir,
        fetcher=mock_fetcher,
    )
    assert summary1.status == "success"
    assert summary1.error_count == 0
    assert summary1.duplicate_count == 0
    assert summary1.inserted > 0

    with db_manager.session() as session:
        colleges = session.query(College).all()
        assert len(colleges) == 2
        depts = session.query(Department).all()
        assert any(d.department_name == "Computing" for d in depts)
        # Blank salary/intake fields must remain None (unknown), never coerced to 0
        ccs = session.query(CollegeCourse).all()
        assert all(cc.annual_intake is None for cc in ccs)
        fees = session.query(FeeRecord).all()
        assert any((f.fee_type or "") == "Official Published Fee" and f.tuition_fee_annual == 250000.0 for f in fees)
        assert any((f.fee_type or "") == "Indicative Tuition Estimate" for f in fees)

    # Incremental second run must create 0 duplicates and report 0 errors
    summary2 = sync_google_sheets(
        "1LDjlNomwfchXL7FGzVzamX8jwk21IyjL",
        db_manager=db_manager,
        reports_dir=reports_dir,
        backups_dir=backups_dir,
        fetcher=mock_fetcher,
    )
    assert summary2.status == "success"
    assert summary2.inserted == 0
    assert summary2.duplicate_count == 0


def test_private_spreadsheet_reports_access_error(test_app, tmp_path):
    def private_fetcher(url: str, timeout: int):
        if "htmlview" in url:
            raise HTTPError(url, 401, "Unauthorized", None, None)
        return b"<!DOCTYPE html><html><title>Sign in</title></html>", "text/html"

    summary = sync_google_sheets(
        "1LDjlNomwfchXL7FGzVzamX8jwk21IyjL",
        db_manager=test_app.extensions["db_manager"],
        reports_dir=tmp_path / "r",
        backups_dir=tmp_path / "b",
        fetcher=private_fetcher,
    )
    assert summary.status == "failed"
    assert summary.error_count == 1
    assert "private" in summary.message.lower()


def test_discovery_cards_combined_filters_and_ai_detail(test_app, client, tmp_path):
    xlsx_payload = _build_mock_xlsx_bytes()

    def mock_fetcher(url: str, timeout: int):
        if "htmlview" in url:
            raise HTTPError(url, 500, "Server Error", None, None)
        return xlsx_payload, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    sync_google_sheets(
        "1LDjlNomwfchXL7FGzVzamX8jwk21IyjL",
        db_manager=test_app.extensions["db_manager"],
        reports_dir=tmp_path / "r2",
        backups_dir=tmp_path / "b2",
        fetcher=mock_fetcher,
    )

    # Search + combined filters
    res = client.get("/colleges?state=Rajasthan&department=Computing&tier=TIER+1")
    html = res.get_data(as_text=True)
    assert res.status_code == 200
    assert "Birla Institute of Technology &amp; Science" in html or "BITS Pilani" in html
    assert "SRM University-AP" not in html

    # Live autocomplete endpoint
    sugg = client.get("/api/colleges/suggest?q=BITS")
    assert sugg.status_code == 200
    data = sugg.get_json()
    assert len(data["suggestions"]) >= 1

    # Detail page opens full A-I sections and preserves back filter state
    detail = client.get("/colleges/birla-institute-of-technology-science-pilani-inst-0006?back=%2Fcolleges%3Fstate%3DRajasthan")
    if detail.status_code == 404:
        with test_app.extensions["db_manager"].session() as session:
            col = session.query(College).first()
            detail = client.get(f"/colleges/{col.slug}?back=%2Fcolleges%3Fstate%3DRajasthan")
    dhtml = detail.get_data(as_text=True)
    assert detail.status_code == 200
    for section_label in (
        "College Overview",
        "Departments &amp; Undergraduate Courses",
        "Fees &amp; Expenses",
        "Admissions &amp; Entrance Routes",
        "Placements",
        "Scholarships",
        "Recognition &amp; Accreditation",
        "Location &amp; Facilities",
        "Sources &amp; Verification",
        "Back to Filtered Results",
    ):
        assert section_label in dhtml

    # Course-first discovery lists offering colleges
    cres = client.get("/courses/computer-science-and-engineering")
    chtml = cres.get_data(as_text=True)
    assert cres.status_code == 200
    assert "COURSE-FIRST DISCOVERY" in chtml
    assert "BITS" in chtml or "SRM" in chtml
