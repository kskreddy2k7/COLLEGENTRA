"""Pytest fixtures and Excel workbook builders for COLLEGENTRA tests."""
from __future__ import annotations

from pathlib import Path
from openpyxl import Workbook
import pytest

from app import create_app
from services.excel_template import SHEET_DEFINITIONS


@pytest.fixture()
def test_app(tmp_path: Path):
    db_path = tmp_path / "test_collegentra.db"
    master_xlsx = tmp_path / "collegentra_master.xlsx"
    template_xlsx = tmp_path / "collegentra_master_template.xlsx"
    reports_dir = tmp_path / "sync_reports"
    backups_dir = tmp_path / "backups"

    app = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SUPABASE_ENABLED": False,
            "DATABASE_PATH": db_path,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path.as_posix()}",
            "EXCEL_MASTER_PATH": master_xlsx,
            "EXCEL_TEMPLATE_PATH": template_xlsx,
            "SYNC_REPORTS_DIR": reports_dir,
            "DB_BACKUPS_DIR": backups_dir,
            "EXCLUDED_COLLEGE_TYPES": ["IIT", "NIT", "IIIT"],
        }
    )
    return app


@pytest.fixture()
def client(test_app):
    return test_app.test_client()


def build_test_workbook(path: Path, sheet_rows: dict[str, list[list]], custom_headers: dict[str, list[str]] | None = None) -> Path:
    """Create a controlled test Excel workbook in tmp_path."""
    wb = Workbook()
    default_ws = wb.active
    for sheet_name, rows in sheet_rows.items():
        ws = wb.create_sheet(title=sheet_name)
        headers = (custom_headers or {}).get(sheet_name) or SHEET_DEFINITIONS[sheet_name]
        ws.append(headers)
        for row in rows:
            ws.append(row)
    wb.remove(default_ws)
    wb.save(path)
    return path


def sample_valid_workbook_rows() -> dict[str, list[list]]:
    return {
        "Sources": [
            ["SRC-TEST-1", "NIRF 2025 Engineering Data", "https://www.nirfindia.org/", "NIRF", "2025", "2026-01-10", "Official Report", ""],
            ["SRC-TEST-2", "State Counselling Fee Order", "https://example.edu.in/fees", "State Council", "2025-26", "2026-01-12", "Government Order", ""],
        ],
        "Universities": [
            ["UNI-JNTUH", "Jawaharlal Nehru Technological University Hyderabad", "State", "Telangana", "Hyderabad", "https://jntuh.ac.in", "SRC-TEST-2"],
            ["UNI-VTU", "Visvesvaraya Technological University", "State", "Karnataka", "Belagavi", "https://vtu.ac.in", "SRC-TEST-2"],
        ],
        "Colleges": [
            [
                "COL-TS-001", "Vasavi College of Engineering", "vasavi-college-of-engineering",
                "Autonomous", "Private", "Telangana", "Hyderabad", "Hyderabad",
                "Ibrahimbagh", "500031", "https://vce.ac.in", "info@vce.ac.in", "040-23146000",
                "UNI-JNTUH", "JNTUH", 1981, "AICTE Approved", "NAAC A++",
                "Engineering", 180, "2025", "No", "Industry internships available", "Qualified faculty",
                "SRC-TEST-1", "Verified", "2026-01-15",
            ],
            [
                "COL-KA-001", "RV College of Engineering", "rv-college-of-engineering",
                "Autonomous", "Private", "Karnataka", "Bengaluru Urban", "Bengaluru",
                "Mysore Road", "560059", "", "", "",
                "UNI-VTU", "VTU", 1963, "AICTE Approved", "NAAC A+",
                "Engineering", 99, "2025", "Yes", "", "",
                "SRC-TEST-1", "Partially verified", "2026-01-15",
            ],
            [
                "COL-EXCL-IIT", "IIT Hyderabad", "iit-hyderabad",
                "IIT", "Government", "Telangana", "Sangareddy", "Kandi",
                "Kandi", "502285", "https://iith.ac.in", "", "",
                "", "Autonomous Institute", 2008, "Institute of National Importance", "",
                "Engineering", 8, "2025", "Yes", "", "",
                "SRC-TEST-1", "Verified", "2026-01-15",
            ],
        ],
        "College_Courses": [
            [
                "CC-001", "COL-TS-001", "CRS-CSE", "BR-CRS-CSE", "B.E.",
                "Computer Science and Engineering", "CSE", "4 years",
                "10+2 MPC", "TG EAPCET", "State Government Counselling", 180, 140000, "2025-26",
                "SRC-TEST-2", "Verified",
            ],
            [
                "CC-002", "COL-TS-001", "CRS-ECE", "BR-CRS-ECE", "B.E.",
                "Electronics and Communication Engineering", "ECE", "4 years",
                "10+2 MPC", "TG EAPCET", "State Government Counselling", 180, 140000, "2025-26",
                "SRC-TEST-2", "Verified",
            ],
            [
                "CC-003", "COL-KA-001", "CRS-MECH", "BR-CRS-MECH", "B.E.",
                "Mechanical Engineering", "Mechanical", "4 years",
                "10+2 PCM", "KCET", "State Government Counselling", 120, None, "2025-26",
                "SRC-TEST-2", "Awaiting verification",
            ],
        ],
        "Placements": [
            [
                "PL-001", "COL-TS-001", "CRS-CSE", "BR-CRS-CSE", "2023-24", "2025",
                750000, 820000, 2400000, 84.5, 650, 549, "TCS, ServiceNow, Oracle",
                "https://www.nirfindia.org/", "SRC-TEST-1", "Verified",
            ],
        ],
        "Fees": [
            [
                "FEE-001", "COL-TS-001", "CC-001", "Computer Science and Engineering",
                140000, 5000, 145000, "2025-26", "Statutory convener fee", "SRC-TEST-2", "Verified",
            ],
        ],
    }
