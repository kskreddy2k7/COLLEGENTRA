"""Comprehensive tests for Excel validation, synchronization, idempotency, FK errors, rollback, and student preservation."""
from __future__ import annotations

from sqlalchemy import select

from models.college import College, PlacementReport
from models.course import CollegeCourse
from models.user import SavedCollege, User
from services.excel_sync import sync_workbook
from services.excel_validator import ExcelValidator
from tests.conftest import build_test_workbook, sample_valid_workbook_rows


def test_excel_dry_run_does_not_modify_database(test_app, tmp_path):
    wb_path = tmp_path / "dry_run.xlsx"
    build_test_workbook(wb_path, sample_valid_workbook_rows())
    dbm = test_app.extensions["db_manager"]

    summary = sync_workbook(
        workbook_path=wb_path,
        db_manager=dbm,
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
        dry_run=True,
    )
    assert summary.status == "dry_run"
    assert summary.report_txt_path.exists()
    assert summary.errors_xlsx_path.exists()
    assert summary.history_csv_path.exists()

    with dbm.session() as s:
        assert s.execute(select(College)).scalars().all() == []


def test_excel_reimport_is_idempotent_no_duplicates(test_app, tmp_path):
    wb_path = tmp_path / "idempotent.xlsx"
    build_test_workbook(wb_path, sample_valid_workbook_rows())
    dbm = test_app.extensions["db_manager"]

    first = sync_workbook(
        workbook_path=wb_path,
        db_manager=dbm,
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
    )
    assert first.status == "success"
    assert first.inserted > 0

    second = sync_workbook(
        workbook_path=wb_path,
        db_manager=dbm,
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
    )
    assert second.status == "success"
    assert second.inserted == 0
    assert (second.updated + second.unchanged) == first.inserted

    with dbm.session() as s:
        assert len(s.execute(select(College)).scalars().all()) == 3
        assert len(s.execute(select(CollegeCourse)).scalars().all()) == 3


def test_excel_duplicate_and_fk_and_placement_validation(test_app, tmp_path):
    rows = sample_valid_workbook_rows()
    # Add duplicate college (same name + state + city, different ID)
    rows["Colleges"].append(
        [
            "COL-DUP-1", "Vasavi College of Engineering", "vasavi-dup",
            "Autonomous", "Private", "Telangana", "Hyderabad", "Hyderabad",
            "Ibrahimbagh", "500031", "https://vce.ac.in", "", "",
            "UNI-JNTUH", "JNTUH", 1981, "AICTE Approved", "",
            "", None, "", "No", "", "", "SRC-TEST-1", "Verified", "2026-01-15",
        ]
    )
    # Add invalid URL college
    rows["Colleges"].append(
        [
            "COL-BAD-URL", "Bad URL College", "bad-url-college",
            "Private", "Private", "Maharashtra", "Pune", "Pune",
            "", "", "not-a-valid-url", "", "",
            "", "", 2000, "", "", "", None, "", "", "", "", "SRC-TEST-1", "Not verified", "",
        ]
    )
    # Add FK error college_course referencing nonexistent college
    rows["College_Courses"].append(
        [
            "CC-BAD-FK", "COL-MISSING-999", "CRS-CSE", "BR-CRS-CSE", "B.Tech",
            "Computer Science and Engineering", "CSE", "4 years",
            "10+2", "JEE", "Counselling", 60, 100000, "2025-26", "SRC-TEST-2", "Verified",
        ]
    )
    # Add placement missing reporting_year
    rows["Placements"].append(
        [
            "PL-BAD-YR", "COL-TS-001", "CRS-ECE", "BR-CRS-ECE", "2023-24", "",
            600000, None, None, 80.0, 100, 80, "", "", "SRC-TEST-1", "Verified",
        ]
    )

    wb_path = tmp_path / "invalid_rows.xlsx"
    build_test_workbook(wb_path, rows)
    dbm = test_app.extensions["db_manager"]

    summary = sync_workbook(
        workbook_path=wb_path,
        db_manager=dbm,
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
    )
    assert summary.status == "success"
    assert summary.error_count >= 4
    assert summary.skipped_invalid >= 4

    with dbm.session() as s:
        assert s.get(College, "COL-DUP-1") is None
        assert s.get(College, "COL-BAD-URL") is None
        assert s.get(CollegeCourse, "CC-BAD-FK") is None
        assert s.get(PlacementReport, "PL-BAD-YR") is None
        # Valid rows still imported
        assert s.get(College, "COL-TS-001") is not None


def test_flexible_column_mapping_preserves_unmapped_metadata(test_app, tmp_path):
    wb_path = tmp_path / "aliased.xlsx"
    build_test_workbook(
        wb_path,
        sheet_rows={
            "Institutions": [
                ["COL-ALIAS-1", "Aliased Tech Institute", "Tamil Nadu", "Chennai", "https://aliased.edu.in", "Campus Bus Fleet Available"]
            ]
        },
        custom_headers={
            "Institutions": ["id", "name", "state", "city", "website", "custom_transport_note"]
        },
    )
    dbm = test_app.extensions["db_manager"]
    summary = sync_workbook(
        workbook_path=wb_path,
        db_manager=dbm,
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
    )
    assert summary.status == "success"
    with dbm.session() as s:
        col = s.get(College, "COL-ALIAS-1")
        assert col is not None
        assert col.college_name == "Aliased Tech Institute"
        assert "Campus Bus Fleet Available" in (col.extra_metadata_json or "")


def test_transaction_rollback_and_student_data_preservation(test_app, client, tmp_path):
    # 1. Seed initial valid college data
    wb_path = tmp_path / "initial.xlsx"
    build_test_workbook(wb_path, sample_valid_workbook_rows())
    dbm = test_app.extensions["db_manager"]
    sync_workbook(
        workbook_path=wb_path,
        db_manager=dbm,
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
    )

    # 2. Register a student and save a college
    client.post(
        "/register",
        data={"full_name": "Meera Nair", "email": "meera@example.com", "password": "password123"},
    )
    client.post("/my-future/colleges/save", data={"college_id": "COL-TS-001"})

    # 3. Attempt a sync that fails mid-transaction (simulated rollback)
    rows_v2 = sample_valid_workbook_rows()
    rows_v2["Colleges"].append(
        [
            "COL-NEW-ROLLBACK", "Should Not Persist College", "should-not-persist",
            "Private", "Private", "Kerala", "Kochi", "Kochi",
            "", "", "", "", "", "", "", 2010, "", "", "", None, "", "", "", "",
            "SRC-TEST-1", "Verified", "2026-01-15",
        ]
    )
    wb_v2 = tmp_path / "v2.xlsx"
    build_test_workbook(wb_v2, rows_v2)

    rb_summary = sync_workbook(
        workbook_path=wb_v2,
        db_manager=dbm,
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
        force_rollback_test=True,
    )
    assert rb_summary.status == "rolled_back"
    assert rb_summary.backup_path is not None and rb_summary.backup_path.exists()

    # Verify rolled-back college does NOT exist, while student account & saved college are preserved
    with dbm.session() as s:
        assert s.get(College, "COL-NEW-ROLLBACK") is None
        user = s.execute(select(User).where(User.email == "meera@example.com")).scalar_one_or_none()
        assert user is not None
        saved = s.execute(select(SavedCollege).where(SavedCollege.user_id == user.user_id)).scalars().all()
        assert len(saved) == 1
        assert saved[0].college_id == "COL-TS-001"


def test_excel_rejects_medical_courses_and_imports_new_non_medical_course(test_app, tmp_path):
    from models.course import Course

    wb_path = tmp_path / "ext_courses.xlsx"
    build_test_workbook(
        wb_path,
        sheet_rows={
            "Courses": [
                [
                    "CRS-EXT-QUANT", "quantum-computing-minor", "Quantum Computing Foundations", "Quantum",
                    "DEG-BTECH", "B.Tech", "FAM-COMP", "Artificial Intelligence & Data", "Computers",
                    "Exploring qubits and quantum algorithms.", "Quantum computing uses superposition.",
                    "Simulating chemical molecules faster.", "Linear algebra, quantum gates, Qiskit.",
                    "Quantum Gates, Linear Algebra, Algorithms", "Qiskit Simulator Lab", "Bell state simulator",
                    "Python, Qiskit", "Simulators", "High linear algebra", "Abstract concepts",
                    "Quantum circuit design", "Quantum Research Associate", "Running circuit simulations",
                    "M.Tech/PhD", "Cutting edge", "Early hardware limits", "Math & physics fans", "", 0,
                ],
                [
                    "CRS-BAD-MED", "mbbs-medicine", "MBBS Clinical Medicine", "MBBS",
                    "DEG-BSC", "MBBS", "FAM-SCI", "Life", "Medical",
                    "Clinical medicine", "Clinical medicine", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", 0,
                ],
            ]
        },
    )
    dbm = test_app.extensions["db_manager"]
    summary = sync_workbook(
        workbook_path=wb_path,
        db_manager=dbm,
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
    )
    assert summary.status == "success"
    assert summary.error_count >= 1
    with dbm.session() as s:
        assert s.get(Course, "CRS-EXT-QUANT") is not None
        assert s.get(Course, "CRS-BAD-MED") is None
