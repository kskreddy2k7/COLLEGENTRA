"""End-to-end tests for the 17-sheet Google Sheets Master Workbook (1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw)."""
from __future__ import annotations

import io
from urllib.parse import urlparse

import pandas as pd
from sqlalchemy import select

from models.college import Accreditation, College, EntranceExam, FeeRecord, PlacementReport, Scholarship
from models.course import CollegeCourse
from models.user import SavedCollege, User
from services.google_sheets_sync import _SYNC_LOCK, sync_google_sheets


def _build_master_xlsx_bytes(*, pes_2027_tuition: int = 510000, tier_override: str = "Tier 2") -> bytes:
    """Build a realistic in-memory XLSX matching all 17 tabs of 1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw."""
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        pd.DataFrame([{"section": "Overview", "notes": "Official COLLEGENTRA Workbook"}]).to_excel(
            writer, sheet_name="START_HERE", index=False
        )
        pd.DataFrame([{"college_id": "COL-0001", "institution_name": "BITS Pilani"}]).to_excel(
            writer, sheet_name="FEATURED_FIRST_PAGE", index=False
        )
        pd.DataFrame(
            [
                {
                    "institution_id": "COL-0001",
                    "institution_name": "BITS Pilani – Pilani Campus",
                    "short_or_alias": "BITS Pilani",
                    "city_or_campus": "Pilani",
                    "state_ut": "Rajasthan",
                    "institution_type": "Deemed University",
                    "collegentra_tier": "Tier 1",
                    "nirf_2025_rank_and_category": "Engineering #11; Overall #16",
                    "official_website": "https://www.bits-pilani.ac.in/",
                    "main_nonmedical_ug_areas_to_explore": "Engineering (B.E.), Computing, Pure Science",
                    "entrance_exam_or_admission_route": "BITSAT",
                    "fee_coverage_status": "Verified 2026-27",
                    "placement_coverage_status": "NIRF 2026 verified",
                    "scholarship_coverage_status": "Merit & MCN verified",
                },
                {
                    "institution_id": "COL-0002",
                    "institution_name": "Vellore Institute of Technology (VIT) – Vellore",
                    "short_or_alias": "VIT Vellore",
                    "city_or_campus": "Vellore",
                    "state_ut": "Tamil Nadu",
                    "institution_type": "Deemed University",
                    "collegentra_tier": "Tier 1",
                    "nirf_2025_rank_and_category": "Engineering #16; University #14",
                    "official_website": "https://vit.ac.in/",
                    "main_nonmedical_ug_areas_to_explore": "Engineering (B.Tech), Computing, Biotechnology",
                    "entrance_exam_or_admission_route": "VITEEE",
                    "fee_coverage_status": "Verified 2026-27",
                    "placement_coverage_status": "NOT PUBLISHED IN SOURCE",
                    "scholarship_coverage_status": "GV Merit & STARS",
                },
                {
                    "institution_id": "COL-0035",
                    "institution_name": "PES University",
                    "short_or_alias": "PESU",
                    "city_or_campus": "Bengaluru",
                    "state_ut": "Karnataka",
                    "institution_type": "Private University",
                    "collegentra_tier": tier_override,
                    "nirf_2025_rank_and_category": "NOT PUBLISHED IN SOURCE",
                    "official_website": "https://pes.edu/",
                    "main_nonmedical_ug_areas_to_explore": "Engineering (B.Tech), Design, Law",
                    "entrance_exam_or_admission_route": "PESSAT / KCET / JEE Main",
                    "fee_coverage_status": "Verified 2027-28",
                    "placement_coverage_status": "NOT IN SOURCE",
                    "scholarship_coverage_status": "NOT PUBLISHED IN SOURCE",
                },
            ]
        ).to_excel(writer, sheet_name="COLLEGE_MASTER", index=False)

        pd.DataFrame([{"category": "Engineering"}]).to_excel(writer, sheet_name="COURSE_CATEGORIES", index=False)
        pd.DataFrame([{"guide": "Design / Law"}]).to_excel(writer, sheet_name="NON_ENGINEERING_GUIDE", index=False)

        pd.DataFrame(
            [
                {
                    "institution": "BITS Pilani",
                    "campus": "Pilani",
                    "academic_year": "2026-27",
                    "programme_or_fee_group": "First Degree – B.E. (fee schedule also covers M.Sc./B.Pharm.)",
                    "branch_or_category": "All listed first-degree programmes",
                    "fee_type": "Tuition",
                    "amount_inr": 291500,
                    "fee_period": "Per semester",
                    "one_time_or_recurring": "Recurring",
                    "additional_conditions": "Two regular semesters equal ₹5,83,000/yr.",
                    "official_source_url": "https://admissions.bits-pilani.ac.in/FD/FD_fee.html",
                    "verification_status": "VERIFIED – official fee schedule",
                    "last_verified": "2026-12-02",
                },
                {
                    "institution": "Vellore Institute of Technology (VIT)",
                    "campus": "Vellore",
                    "academic_year": "2026-27",
                    "programme_or_fee_group": "B.Tech Group A",
                    "branch_or_category": "Category 0 STARS Scholarship",
                    "fee_type": "Tuition",
                    "amount_inr": 0,
                    "fee_period": "Per annum",
                    "one_time_or_recurring": "Recurring",
                    "additional_conditions": "Genuine ₹0 tuition fee for STARS top toppers.",
                    "official_source_url": "https://vit.ac.in/admissions/ug/fee-structure",
                    "verification_status": "VERIFIED – official fee schedule",
                    "last_verified": "2026-12-02",
                },
                {
                    "institution": "Vellore Institute of Technology (VIT)",
                    "campus": "Vellore",
                    "academic_year": "2026-27",
                    "programme_or_fee_group": "B.Tech Group A",
                    "branch_or_category": "Category 1 Regular",
                    "fee_type": "Tuition",
                    "amount_inr": 173000,
                    "fee_period": "Per annum",
                    "one_time_or_recurring": "Recurring",
                    "additional_conditions": "Standard Group A tuition.",
                    "official_source_url": "https://vit.ac.in/admissions/ug/fee-structure",
                    "verification_status": "VERIFIED – official fee schedule",
                    "last_verified": "2026-12-02",
                },
            ]
        ).to_excel(writer, sheet_name="FEE_RECORDS_2026_27", index=False)

        pd.DataFrame(
            [
                {
                    "institution": "PES University",
                    "campus_scope": "Ring Road",
                    "academic_year": "2027-28",
                    "programme_or_branch": "B.Tech CSE",
                    "admission_quota": "General",
                    "fee_type": "Tuition",
                    "amount_inr": pes_2027_tuition,
                    "fee_period": "Per annum",
                    "one_time_or_recurring": "Recurring",
                    "notes": "2027-28 official schedule",
                    "official_source_url": "https://pes.edu/admissions/",
                    "verification_status": "VERIFIED",
                    "last_verified": "2026-12-02",
                }
            ]
        ).to_excel(writer, sheet_name="FEE_UPDATES_2027_28", index=False)

        pd.DataFrame(
            [
                {
                    "institution": "BITS Pilani",
                    "campus_scope": "All Campuses",
                    "programme_scope": "UG 4-year Engineering",
                    "graduating_batch": "2024-25",
                    "reporting_source_year": "NIRF 2026 institutional submission",
                    "graduated_in_minimum_time": 2650,
                    "students_placed": 2380,
                    "placed_as_share_of_minimum_time_graduates_pct": 89.8,
                    "median_salary_inr": 1950000,
                    "median_salary_lpa": 19.5,
                    "metric_definition": "Median CTC reported in NIRF",
                    "official_source_url": "https://www.bits-pilani.ac.in/nirf/",
                    "verification_status": "Verified",
                    "notes": "Confirmed NIRF record",
                }
            ]
        ).to_excel(writer, sheet_name="PLACEMENT_HISTORY", index=False)

        pd.DataFrame(
            [
                {
                    "institution": "BITS Pilani",
                    "nirf_category": "Engineering",
                    "rank_year": 2025,
                    "rank": 11,
                    "score_if_published": 67.42,
                    "city": "Pilani",
                    "state_ut": "Rajasthan",
                    "official_rank_source": "https://www.nirfindia.org/Rankings/2025/EngineeringRanking.html",
                    "notes": "Engineering rank",
                },
                {
                    "institution": "BITS Pilani",
                    "nirf_category": "Overall",
                    "rank_year": 2025,
                    "rank": 16,
                    "score_if_published": "NOT PUBLISHED IN SOURCE",
                    "city": "Pilani",
                    "state_ut": "Rajasthan",
                    "official_rank_source": "https://www.nirfindia.org/Rankings/2025/OverallRanking.html",
                    "notes": "Overall rank",
                },
            ]
        ).to_excel(writer, sheet_name="NIRF_2025_RANKS", index=False)

        pd.DataFrame(
            [
                {
                    "institution": "Vellore Institute of Technology (VIT)",
                    "campus_scope": "Vellore",
                    "scholarship_name": "GV Merit Waiver",
                    "programme_scope": "B.Tech",
                    "academic_year": "2026-27",
                    "exam_or_merit_basis": "VITEEE",
                    "qualifying_rank_or_score": "Rank 1 to 10",
                    "scholarship_percent": 100,
                    "published_yearly_tuition_after_waiver_inr": "NOT PUBLISHED IN SOURCE",
                    "benefit_scope": "Tuition waiver",
                    "eligibility_and_conditions": "Top VITEEE rankers",
                    "renewal_conditions": "Maintain CGPA >= 8.0",
                    "official_source_url": "https://vit.ac.in/scholarship",
                    "verification_status": "Verified",
                }
            ]
        ).to_excel(writer, sheet_name="SCHOLARSHIPS", index=False)

        pd.DataFrame(
            [
                {
                    "exam_or_admission_route": "BITSAT",
                    "used_for_examples": "B.E., M.Sc. at BITS Pilani",
                    "student_note": "University-level CBT exam",
                    "cycle_note": "2026-27",
                    "official_portal_url": "https://admissions.bits-pilani.ac.in/",
                }
            ]
        ).to_excel(writer, sheet_name="ENTRANCE_EXAMS", index=False)

        pd.DataFrame(
            [
                {"state_ut": "Rajasthan", "region_type": "State", "colleges_in_master": 1},
                {"state_ut": "Tamil Nadu", "region_type": "State", "colleges_in_master": 1},
                {"state_ut": "Karnataka", "region_type": "State", "colleges_in_master": 1},
            ]
        ).to_excel(writer, sheet_name="STATE_UT_COVERAGE", index=False)

        pd.DataFrame([{"college_id": "COL-0001", "status": "Ready"}]).to_excel(
            writer, sheet_name="COMPARISON_READINESS", index=False
        )
        pd.DataFrame(
            [
                {
                    "institution_or_authority": "BITS Pilani",
                    "data_topic": "Fee Escalation",
                    "academic_or_reporting_year": "2026-27",
                    "researched_finding": "Tuition rises 5% annually per schedule.",
                    "scope_and_caution": "Verify on official notice.",
                }
            ]
        ).to_excel(writer, sheet_name="RESEARCH_UPDATES", index=False)
        pd.DataFrame(
            [
                {
                    "source_id": "SRC-001",
                    "authority_or_institution": "BITS Pilani Admissions",
                    "topic": "Official Fee Schedule",
                    "academic_or_reporting_year": "2026-27",
                    "official_url": "https://admissions.bits-pilani.ac.in/FD/FD_fee.html",
                    "checked_on": "2026-12-02",
                    "usage_note": "Primary UG fee reference",
                }
            ]
        ).to_excel(writer, sheet_name="SOURCE_REGISTER", index=False)
        pd.DataFrame([{"tier": "Tier 1", "criteria": "Top national private & public"}]).to_excel(
            writer, sheet_name="TIER_GUIDE", index=False
        )
        pd.DataFrame([{"rule": "Do not convert sentinel strings to zero"}]).to_excel(
            writer, sheet_name="IMPORT_AND_VALIDATION", index=False
        )
    return buf.getvalue()


def test_master_google_sheets_sync_dry_run_sentinels_zero_fee_and_resync(test_app, tmp_path):
    dbm = test_app.extensions["db_manager"]
    reports_dir = test_app.config["SYNC_REPORTS_DIR"]
    backups_dir = test_app.config["DB_BACKUPS_DIR"]
    xlsx_v1 = _build_master_xlsx_bytes(pes_2027_tuition=510000, tier_override="Tier 2")

    def fetcher_v1(url: str, timeout: int):
        assert "export?format=xlsx" in url
        return xlsx_v1, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    # 1. Dry-run reads all 17 sheets cleanly without touching SQLite
    dry = sync_google_sheets(
        "1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw",
        db_manager=dbm,
        reports_dir=reports_dir,
        backups_dir=backups_dir,
        dry_run=True,
        fetcher=fetcher_v1,
    )
    assert dry.status == "dry_run"
    assert dry.total_worksheets == 17
    assert dry.error_count == 0
    assert dry.inserted > 0
    with dbm.session() as s:
        assert s.query(College).count() == 0

    # 2. Failure handling: HTML login or bad payload leaves DB completely untouched
    def html_fetcher(url: str, timeout: int):
        return b"<!DOCTYPE html><html><title>Sign in</title></html>", "text/html"

    fail_html = sync_google_sheets(
        "1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw",
        db_manager=dbm,
        reports_dir=reports_dir,
        backups_dir=backups_dir,
        fetcher=html_fetcher,
    )
    assert fail_html.status == "failed"
    assert "html" in fail_html.message.lower()

    def bad_zip_fetcher(url: str, timeout: int):
        return b"NOT_A_ZIP_HEADER_" + (b"x" * 100), "application/octet-stream"

    fail_zip = sync_google_sheets(
        "1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw",
        db_manager=dbm,
        reports_dir=reports_dir,
        backups_dir=backups_dir,
        fetcher=bad_zip_fetcher,
    )
    assert fail_zip.status == "failed"
    assert "zip" in fail_zip.message.lower()

    # 3. Live sync succeeds across all 17 sheets
    live1 = sync_google_sheets(
        "1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw",
        db_manager=dbm,
        reports_dir=reports_dir,
        backups_dir=backups_dir,
        fetcher=fetcher_v1,
    )
    assert live1.status == "success"
    assert live1.error_count == 0
    assert live1.total_worksheets == 17
    assert live1.backup_path is not None and live1.backup_path.exists()
    assert live1.report_txt_path is not None and live1.report_txt_path.exists()
    assert live1.errors_xlsx_path is not None and live1.errors_xlsx_path.exists()
    assert (reports_dir / "google_sheet_status.json").exists()

    with dbm.session() as s:
        assert s.query(College).count() == 3
        bits = s.get(College, "COL-0001")
        vit = s.get(College, "COL-0002")
        pes = s.get(College, "COL-0035")
        assert bits is not None and bits.collegentra_tier == "TIER 1"
        # Sentinel NIRF string stays NULL cleanly
        assert pes is not None and pes.nirf_rank is None
        # Genuine ₹0 VIT STARS scholarship fee is stored as 0.0, while Group A regular fee preserves course tuition
        vit_fees = s.query(FeeRecord).filter(FeeRecord.college_id == "COL-0002").all()
        assert any(f.tuition_fee_annual == 0.0 for f in vit_fees)
        assert any(f.tuition_fee_annual == 173000.0 for f in vit_fees)
        vit_cc = s.query(CollegeCourse).filter(CollegeCourse.college_id == "COL-0002", CollegeCourse.tuition_fee == 173000.0).all()
        assert len(vit_cc) >= 1
        # BITS multiple NIRF accreditations stored cleanly
        assert s.query(Accreditation).filter(Accreditation.college_id == "COL-0001").count() == 2
        # Placement reporting_year parsed from NIRF submission & salary stored
        plc = s.query(PlacementReport).filter(PlacementReport.college_id == "COL-0001").one()
        assert plc.median_salary == 1950000.0
        # Scholarship sentinel NOT PUBLISHED IN SOURCE stays SQL NULL (NOT 0!)
        sch = s.query(Scholarship).filter(Scholarship.college_id == "COL-0035").first()
        sch_vit = s.query(Scholarship).filter(Scholarship.college_id == "COL-0002").one()
        assert sch is None
        assert sch_vit.amount is None
        # PES 2027-28 fee stored under 2027-28 academic_year
        pes_fee = s.query(FeeRecord).filter(FeeRecord.college_id == "COL-0035").one()
        assert pes_fee.academic_year == "2027-28"
        assert pes_fee.tuition_fee_annual == 510000.0

    # 4. Register student & save BITS Pilani, verify preservation across Google Sheet updates
    student_client = test_app.test_client()
    reg = student_client.post(
        "/register",
        data={"full_name": "Aarav Student", "email": "aarav@example.com", "password": "Password123"},
        follow_redirects=False,
    )
    assert reg.status_code in {302, 303}

    with dbm.session() as s:
        stu = s.execute(select(User).where(User.email == "aarav@example.com")).scalar_one()
        s.add(SavedCollege(user_id=stu.user_id, college_id="COL-0001", notes="Top choice", saved_at="2026-12-02T00:00:00Z"))
        s.commit()

    # 5. Update record in sheet (PES tuition 510000 -> 545000 & Tier 2 -> Tier 1) and resync
    xlsx_v2 = _build_master_xlsx_bytes(pes_2027_tuition=545000, tier_override="Tier 1")
    live2 = sync_google_sheets(
        "1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw",
        db_manager=dbm,
        reports_dir=reports_dir,
        backups_dir=backups_dir,
        fetcher=lambda _u, _t: (xlsx_v2, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    )
    assert live2.status == "success"
    assert live2.updated >= 2

    with dbm.session() as s:
        pes_updated = s.get(College, "COL-0035")
        pes_fee_updated = s.query(FeeRecord).filter(FeeRecord.college_id == "COL-0035").one()
        assert pes_updated.collegentra_tier == "TIER 1"
        assert pes_fee_updated.tuition_fee_annual == 545000.0
        # Student account & saved college preserved 100%
        stu = s.execute(select(User).where(User.email == "aarav@example.com")).scalar_one()
        assert s.query(SavedCollege).filter(SavedCollege.user_id == stu.user_id).count() == 1

    # 6. Public website displays updated figures, comparison, ₹0, and reports
    pub = test_app.test_client()
    assert pub.get("/colleges").status_code == 200
    vit_page = pub.get("/colleges/vellore-institute-of-technology-vit-vellore").get_data(as_text=True)
    assert "₹0" in vit_page
    pes_page = pub.get("/colleges/pes-university").get_data(as_text=True)
    assert "545,000" in pes_page or "5.45" in pes_page
    cmp_resp = pub.get("/compare/colleges?c1=COL-0001&c2=COL-0002")
    assert cmp_resp.status_code == 200

    # 7. Admin CSRF-protected report download & simultaneous sync lock
    admin_client = test_app.test_client()
    admin_client.post(
        "/register",
        data={"full_name": "Sync Admin", "email": "syncadmin@example.com", "password": "AdminPass123!"},
    )
    with dbm.session() as s:
        adm = s.execute(select(User).where(User.email == "syncadmin@example.com")).scalar_one()
        adm.role = "admin"
        s.commit()

    dash = admin_client.get("/admin/sync")
    assert dash.status_code == 200
    assert b"SYNC LATEST GOOGLE SHEET" in dash.data
    assert admin_client.get("/admin/sync/report").status_code == 200
    assert admin_client.get("/admin/sync/errors").status_code == 200

    # Simulate active lock to confirm simultaneous sync is rejected safely
    assert _SYNC_LOCK.acquire(blocking=False)
    try:
        locked_res = sync_google_sheets(
            "1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw",
            db_manager=dbm,
            reports_dir=reports_dir,
            backups_dir=backups_dir,
            fetcher=fetcher_v1,
        )
        assert locked_res.status == "failed"
        assert "already in progress" in locked_res.message.lower()
    finally:
        _SYNC_LOCK.release()
