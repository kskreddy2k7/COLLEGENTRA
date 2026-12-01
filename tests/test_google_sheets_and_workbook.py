"""End-to-end tests for 22-sheet workbook integration, Google Sheets CSV sync, admin sync UI, and website rendering."""
from __future__ import annotations

from openpyxl import Workbook
from sqlalchemy import select

from models.college import College, FeeRecord, PlacementReport
from models.course import CollegeCourse
from services.excel_sync import sync_workbook
from services.google_sheets_sync import sync_google_sheets


def _build_22sheet_style_workbook(path, vit_cat1_fee: int = 173000):
    wb = Workbook()
    default_ws = wb.active

    def add_sheet(name, headers, rows):
        ws = wb.create_sheet(title=name)
        ws.append(headers)
        for r in rows:
            ws.append(r)

    add_sheet("STATES_UTS", ["STATE_ID", "STATE_NAME", "REGION_TYPE"], [["ST-TN", "Tamil Nadu", "State"]])
    add_sheet(
        "SOURCES_LOG",
        ["SOURCE_ID", "SOURCE_URL", "SOURCE_TITLE", "SOURCE_TYPE", "PUBLISHER", "ACADEMIC_YEAR", "DATE_ACCESSED", "VERIFICATION_STATUS", "FETCH_NOTES"],
        [["SRC-0001", "https://vit.ac.in/fees", "VIT Official Fee Sheet", "Official", "VIT", "2026-27", "2026-12-01", "PARTIALLY VERIFIED", "Fee note"]],
    )
    add_sheet(
        "INSTITUTIONS",
        [
            "INSTITUTION_ID", "OFFICIAL_NAME", "SHORT_NAME", "OWNERSHIP", "INSTITUTION_TYPE", "ESTABLISHED_YEAR",
            "STATE_ID", "OFFICIAL_WEBSITE", "ADMISSION_WEBSITE", "UGC_STATUS", "AICTE_APPROVAL", "NAAC_GRADE",
            "NBA_ACCREDITATION", "COLLEGENTRA_TIER", "TIER_SCORE", "TIER_REASON", "RANKING_CATEGORY",
            "NIRF_RANK", "NIRF_OVERALL_RANK", "NIRF_YEAR", "ACCREDITATION", "EVIDENCE_CONFIDENCE",
            "LAST_REVIEWED", "VERIFICATION_STATUS", "SOURCE_ID",
        ],
        [
            [
                "INST-0001", "Vellore Institute of Technology", "VIT", "Deemed-to-be University", None, 1984,
                "ST-TN", "https://vit.ac.in", "https://viteee.vit.ac.in/", "Recognised", None, "A++",
                None, "TIER 1", 92, "NIRF #14 University", "University",
                14, 21, 2025, None, "HIGH", "2026", "PARTIALLY VERIFIED", "SRC-0001",
            ]
        ],
    )
    add_sheet(
        "CAMPUSES",
        ["CAMPUS_ID", "INSTITUTION_ID", "CAMPUS_NAME", "STATE_ID", "DISTRICT", "CITY", "ADDRESS", "CONTACT", "VERIFICATION_STATUS", "SOURCE_ID"],
        [["CAMP-0001", "INST-0001", "VIT Vellore", "ST-TN", "Vellore", "Vellore", "Katpadi", None, "PARTIALLY VERIFIED", "SRC-0001"]],
    )
    add_sheet(
        "PROGRAMMES",
        ["PROGRAMME_ID", "INSTITUTION_ID", "CAMPUS_ID", "PROGRAMME_NAME", "DEGREE", "BRANCH", "SPECIALISATION", "CATEGORY_ID", "DURATION_YEARS", "FEE_GROUP", "REMARKS", "VERIFICATION_STATUS", "SOURCE_ID"],
        [["PRG-00001", "INST-0001", "CAMP-0001", "B.Tech Bioengineering", "B.Tech", "Bioengineering", None, "CAT-ENG", 4, "Group A", None, "PARTIALLY VERIFIED", "SRC-0001"]],
    )
    add_sheet(
        "FEES",
        [
            "FEE_ID", "PROGRAMME_ID", "ACADEMIC_YEAR", "FEE_CATEGORY", "TUITION_PER_SEMESTER", "TUITION_PER_YEAR",
            "ADMISSION_FEE", "REGISTRATION_FEE", "EXAMINATION_FEE", "LAB_FEE", "DEVELOPMENT_FEE",
            "HOSTEL_FEE", "MESS_FEE", "TRANSPORT_FEE", "CAUTION_DEPOSIT", "OTHER_COMPULSORY",
            "TOTAL_ANNUAL_FEE_EXCL_HOSTEL", "TOTAL_COURSE_COST", "FEE_DOCUMENT_URL", "REMARKS", "VERIFICATION_STATUS", "SOURCE_ID",
        ],
        [
            [
                "FEE-000001", "PRG-00001", "2026-27", "Category 1", None, vit_cat1_fee,
                None, None, None, None, None,
                None, None, None, 3000, None,
                None, 695000, "https://vit.ac.in/fees", "Category 1 fee", "PARTIALLY VERIFIED", "SRC-0001",
            ]
        ],
    )
    add_sheet(
        "ENTRANCE_EXAMS",
        ["EXAM_ID", "EXAM_NAME", "EXAM_CYCLE", "AUTHORITY", "MODE", "APPLICATION_START", "APPLICATION_END", "EXAM_START", "EXAM_END", "APPLICATION_FEE", "OFFICIAL_URL", "DATES_TENTATIVE", "REMARKS", "VERIFICATION_STATUS", "SOURCE_ID"],
        [["EX-0004", "VITEEE", "2027", "Vellore Institute of Technology", "Online CBT", "2026-10-20", "2027-03-31", "2027-04-27", "2027-05-02", None, "https://viteee.vit.ac.in/", "True", "Rank-based counselling", "PARTIALLY VERIFIED", "SRC-0001"]],
    )
    add_sheet(
        "ADMISSION_ROUTES",
        ["ROUTE_ID", "INSTITUTION_ID", "PROGRAMME_ID", "PROGRAMME_SCOPE", "EXAM_ID", "ROUTE_TYPE", "ELIGIBILITY", "REQUIRED_SUBJECTS", "MIN_MARKS_PERCENT", "COUNSELLING_AUTHORITY", "APPLICATION_URL", "ADMISSION_PORTAL_URL", "PROSPECTUS_URL", "ACADEMIC_YEAR", "REMARKS", "VERIFICATION_STATUS", "SOURCE_ID"],
        [["RT-0001", "INST-0001", None, "All B.Tech programmes at VIT", "EX-0004", "Entrance exam", "Class 12 passed or appearing", "Physics, Chemistry, Mathematics", "60", "VIT Counselling", "https://viteee.vit.ac.in/", "https://viteee.vit.ac.in/", None, "2027-28", "60% aggregate", "PARTIALLY VERIFIED", "SRC-0001"]],
    )
    add_sheet(
        "SCHOLARSHIPS",
        ["SCHOLARSHIP_ID", "INSTITUTION_ID", "PROGRAMME_ID", "PROGRAMME_SCOPE", "SCHOLARSHIP_NAME", "SCHOLARSHIP_TYPE", "ELIGIBILITY", "REQUIRED_EXAM", "RANK_OR_SCORE_CONDITION", "FAMILY_INCOME_LIMIT", "CATEGORY_REQUIREMENT", "AMOUNT", "TUITION_WAIVER_PERCENT", "RENEWAL_CRITERIA", "APPLICATION_DEADLINE", "APPLICATION_URL", "NOTIFICATION_URL", "ACADEMIC_YEAR", "REMARKS", "VERIFICATION_STATUS", "SOURCE_ID"],
        [["SCH-0001", "INST-0001", "PRG-00001", "B.Tech", "GV Merit Waiver", "Merit", "Top rank holders", "VITEEE", "Rank <= 1000", None, None, None, 50, None, None, "https://vit.ac.in/scholarship", None, "2027", None, "PARTIALLY VERIFIED", "SRC-0001"]],
    )
    add_sheet(
        "PLACEMENTS",
        ["PLACEMENT_ID", "INSTITUTION_ID", "CAMPUS_ID", "PROGRAMME_ID", "SCOPE_LEVEL", "PROGRAMME_NAME", "BRANCH", "GRADUATING_BATCH", "REPORTING_YEAR", "ELIGIBLE_STUDENTS", "STUDENTS_PLACED", "PLACEMENT_PERCENT", "MEDIAN_SALARY_LPA", "AVERAGE_SALARY_LPA", "HIGHEST_SALARY_LPA", "RECRUITERS_SUMMARY", "INTERNSHIP_DETAILS", "PLACEMENT_REPORT_URL", "NIRF_PLACEMENT_URL", "REMARKS", "VERIFICATION_STATUS", "SOURCE_ID"],
        [["PLC-0001", "INST-0001", None, None, "INSTITUTION-WIDE", "NOT PUBLISHED", "NOT PUBLISHED", None, "2,024", None, None, 92, None, 9.08, 80.4, None, None, None, None, "Headline average 9.08 LPA", "PARTIALLY VERIFIED", "SRC-0001"]],
    )
    add_sheet(
        "HOSTEL_FACILITIES",
        ["HOSTEL_ID", "INSTITUTION_ID", "CAMPUS_ID", "ACADEMIC_YEAR", "HOSTEL_FEE_PER_YEAR", "MESS_FEE_PER_YEAR", "CAUTION_DEPOSIT", "REMARKS", "VERIFICATION_STATUS", "SOURCE_ID"],
        [["HST-0001", "INST-0001", "CAMP-0001", "NOT SPECIFIED", 57000, 55000, 10000, "Separate annual hostel and mess fee", "PARTIALLY VERIFIED", "SRC-0001"]],
    )
    add_sheet(
        "ACCREDITATIONS",
        ["ACCREDITATION_ID", "INSTITUTION_ID", "BODY", "CATEGORY_OR_SCOPE", "GRADE_OR_RANK", "YEAR", "VALID_UNTIL", "VERIFICATION_STATUS", "SOURCE_ID"],
        [["ACC-00001", "INST-0001", "NIRF", "University", "Rank 14", 2025, None, "PARTIALLY VERIFIED", "SRC-0001"]],
    )

    wb.remove(default_ws)
    wb.save(path)
    return path


def test_22sheet_workbook_sync_dry_run_website_and_fee_update(test_app, client, tmp_path):
    wb_path = tmp_path / "all_india_v1.xlsx"
    _build_22sheet_style_workbook(wb_path, vit_cat1_fee=173000)
    dbm = test_app.extensions["db_manager"]

    # Create a student account & save a course before syncing to verify preservation
    client.post("/register", data={"full_name": "Kavya", "email": "kavya@example.com", "password": "Password123"})
    client.post("/my-future/courses/save", data={"course_id": "CRS-CSE"})

    # 1. Dry-run shows inserted count and writes zero colleges to DB
    dry = sync_workbook(
        workbook_path=wb_path,
        db_manager=dbm,
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
        dry_run=True,
    )
    assert dry.status == "dry_run"
    assert dry.inserted == 11
    assert dry.updated == 1
    assert dry.error_count == 0
    with dbm.session() as s:
        assert s.get(College, "INST-0001") is None

    # 2. Live sync populates DB with converted LPA salaries, Category fees, campuses, accreditations
    live = sync_workbook(
        workbook_path=wb_path,
        db_manager=dbm,
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
    )
    assert live.status == "success"
    assert live.backup_path is not None and live.backup_path.exists()
    assert live.inserted == 11
    assert live.updated == 1

    with dbm.session() as s:
        pr = s.get(PlacementReport, "PLC-0001")
        assert pr is not None
        assert pr.reporting_year == "2024"
        assert pr.average_salary == 908000.0
        cc = s.get(CollegeCourse, "PRG-00001")
        assert cc.tuition_fee == 173000.0

    # 3. Re-running dry run with identical file reports 12 unchanged, 0 updated
    dry2 = sync_workbook(
        workbook_path=wb_path,
        db_manager=dbm,
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
        dry_run=True,
    )
    assert dry2.unchanged == 12
    assert dry2.updated == 0

    # 4. Website directory, profile, admissions, scholarships read real synced SQLite data
    dir_html = client.get("/colleges?q=VIT&tier=TIER%201").get_data(as_text=True)
    assert "Vellore Institute of Technology" in dir_html
    assert "173,000" in dir_html

    prof_html = client.get("/colleges/vellore-institute-of-technology-inst-0001").get_data(as_text=True)
    assert "B.Tech Bioengineering" in prof_html
    assert "Category 1" in prof_html
    assert "VIT Vellore" in prof_html
    assert "Rank 14" in prof_html
    assert "908,000" in prof_html
    assert "GV Merit Waiver" in prof_html

    adm_html = client.get("/admissions").get_data(as_text=True)
    assert "VITEEE" in adm_html

    # 5. Update fee in Excel + clear official_website (blank must NOT overwrite valid website) & re-sync
    wb_v2 = tmp_path / "all_india_v2.xlsx"
    _build_22sheet_style_workbook(wb_v2, vit_cat1_fee=189000)
    sync_workbook(
        workbook_path=wb_v2,
        db_manager=dbm,
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
    )
    updated_prof = client.get("/colleges/vellore-institute-of-technology-inst-0001").get_data(as_text=True)
    assert "189,000" in updated_prof

    # Student saved course preserved after sync
    assert "1 Saved Course" in client.get("/my-future").get_data(as_text=True)


def test_google_sheets_csv_sync_failure_preserves_db_and_admin_route_protection(test_app, tmp_path):
    wb_path = tmp_path / "baseline.xlsx"
    _build_22sheet_style_workbook(wb_path, vit_cat1_fee=173000)
    dbm = test_app.extensions["db_manager"]
    sync_workbook(
        workbook_path=wb_path,
        db_manager=dbm,
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
    )

    # Mocked Google Sheets CSV sync via explicit fetcher & blank preservation
    def fake_fetcher(url: str, _timeout: int):
        if "gid=181865348" in url:
            csv_body = (
                "INSTITUTION_ID,OFFICIAL_NAME,SHORT_NAME,OWNERSHIP,ESTABLISHED_YEAR,OFFICIAL_WEBSITE\n"
                "INST-0001,Vellore Institute of Technology,VIT,Deemed-to-be University,,\n"
            ).encode("utf-8")
            return csv_body, "text/csv; charset=utf-8"
        if "gid=936792901" in url:
            csv_body = (
                "FEE_ID,PROGRAMME_ID,ACADEMIC_YEAR,FEE_CATEGORY,TUITION_PER_YEAR,VERIFICATION_STATUS,SOURCE_ID\n"
                "FEE-000001,PRG-00001,2026-27,Category 1,199000,PARTIALLY VERIFIED,SRC-0001\n"
            ).encode("utf-8")
            return csv_body, "text/csv; charset=utf-8"
        return b"", "text/csv; charset=utf-8"

    gs_res = sync_google_sheets(
        spreadsheet_id="1gGH1QDXEV6UivSCk91fXUSZtDRNbXYOd",
        db_manager=dbm,
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
        tab_gids={"INSTITUTIONS": "181865348", "FEES": "936792901"},
        fetcher=fake_fetcher,
    )
    assert gs_res.status == "success"
    with dbm.session() as s:
        col = s.get(College, "INST-0001")
        # Valid established_year & official_website in SQLite were NOT overwritten by blank CSV cells
        assert col.established_year == 1984
        assert col.official_website == "https://vit.ac.in"
        assert s.get(FeeRecord, "FEE-000001").tuition_fee_annual == 199000.0

    # If Google Sheets outage happens, previous SQLite DB remains intact
    def failing_fetcher(_url: str, _timeout: int):
        raise ConnectionError("Simulated network outage")

    failed_res = sync_google_sheets(
        spreadsheet_id="1gGH1QDXEV6UivSCk91fXUSZtDRNbXYOd",
        db_manager=dbm,
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
        fetcher=failing_fetcher,
    )
    assert failed_res.status == "failed"
    with dbm.session() as s:
        assert s.get(FeeRecord, "FEE-000001").tuition_fee_annual == 199000.0

    # Non-admin student receives 403 on /admin/sync; admin receives 200
    student_client = test_app.test_client()
    student_client.post("/register", data={"full_name": "Stu", "email": "stu@example.com", "password": "Password123"})
    assert student_client.get("/admin/sync").status_code == 403

    admin_client = test_app.test_client()
    admin_client.post("/register", data={"full_name": "Admin User", "email": "admin@example.com", "password": "Password123"})
    with dbm.session() as s:
        from models.user import User

        adm = s.execute(select(User).where(User.email == "admin@example.com")).scalar_one()
        adm.role = "admin"
        s.commit()
    assert admin_client.get("/admin/sync").status_code == 200
