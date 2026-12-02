"""End-to-end tests for Part A (Public Sheets Gateway & CDN), Part B (Perf/A11y), and Part C/D (Guided Tour & Plain English)."""
from __future__ import annotations

import pytest

from models.college import College
from models.user import SavedCollege, User
from services.public_sheets_gateway import (
    ALLOWLISTED_WORKSHEETS,
    fetch_allowlisted_csv_tab,
    get_public_data_slice,
    maybe_auto_refresh_from_sheets,
)


def _csv_bytes(headers: list[str], rows: list[list[str]]) -> bytes:
    lines = [",".join(headers)]
    for r in rows:
        lines.append(",".join(f'"{c}"' for c in r))
    return ("\n".join(lines) + "\n").encode("utf-8")


def test_public_sheets_gateway_allowlist_validation_and_resilient_fallback(test_app, tmp_path):
    dbm = test_app.extensions["db_manager"]
    reports_dir = test_app.config["SYNC_REPORTS_DIR"]

    # 1. Strict allowlist rejects unapproved sheet names
    with pytest.raises(ValueError, match="allowlist"):
        fetch_allowlisted_csv_tab("PRIVATE_ADMIN_TAB", "1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw")

    # 2. Fees slice validates numeric amounts: blank / sentinel -> None, negative -> rejected, genuine 0 -> preserved
    fee_csv = _csv_bytes(
        ["institution", "campus", "academic_year", "programme_or_fee_group", "branch_or_category", "fee_type", "amount_inr", "fee_period", "official_source_url", "verification_status"],
        [
            ["VIT", "Vellore", "2026-27", "B.Tech Group A", "STARS Cat 0", "Tuition", "0", "Per annum", "https://vit.ac.in/fees", "Verified"],
            ["VIT", "Vellore", "2026-27", "B.Tech Group A", "Cat 1", "Tuition", "173000", "Per annum", "https://vit.ac.in/fees", "Verified"],
            ["Unknown", "Campus", "2026-27", "B.Tech", "Unpublished", "Tuition", "NOT PUBLISHED IN SOURCE", "Per annum", "bad-url", "Pending"],
            ["Bad", "Campus", "2026-27", "B.Tech", "Negative", "Tuition", "-5000", "Per annum", "https://example.com", "Pending"],
        ],
    )

    def fee_fetcher(url: str, timeout: int):
        if ALLOWLISTED_WORKSHEETS["FEE_RECORDS_2026_27"] in url:
            return fee_csv, "text/csv; charset=utf-8"
        if ALLOWLISTED_WORKSHEETS["FEE_UPDATES_2027_28"] in url:
            return b"institution,academic_year,fee_type,amount_inr\n", "text/csv; charset=utf-8"
        raise AssertionError(f"Unexpected URL: {url}")

    slice_ok = get_public_data_slice(
        "fees",
        db_manager=dbm,
        reports_dir=reports_dir,
        spreadsheet_id="1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw",
        fetcher=fee_fetcher,
    )
    assert slice_ok["stale_fallback"] is False
    assert slice_ok["count"] == 3  # negative row (-5000) rejected cleanly
    by_prog = {r["category"]: r for r in slice_ok["records"]}
    assert by_prog["STARS Cat 0"]["amount_inr"] == 0.0
    assert by_prog["Cat 1"]["amount_inr"] == 173000.0
    assert by_prog["Unpublished"]["amount_inr"] is None
    assert by_prog["Unpublished"]["official_source_url"] is None

    # 3. Simulated upstream outage serves last good snapshot seamlessly
    def broken_fetcher(_url: str, _t: int):
        return b"<!DOCTYPE html><html>Sign in</html>", "text/html"

    slice_fallback = get_public_data_slice(
        "fees",
        db_manager=dbm,
        reports_dir=reports_dir,
        spreadsheet_id="1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw",
        force=True,
        fetcher=broken_fetcher,
    )
    assert slice_fallback["stale_fallback"] is True
    assert slice_fallback["count"] == 3


def test_public_data_api_endpoints_and_cdn_headers(client):
    for domain in ("colleges", "courses", "fees", "admissions", "cutoffs", "scholarships", "placements"):
        resp = client.get(f"/api/public-data/{domain}")
        assert resp.status_code == 200
        assert "s-maxage=300" in resp.headers.get("Cache-Control", "")
        assert "stale-while-revalidate=600" in resp.headers.get("Cache-Control", "")
        data = resp.get_json()
        assert data["domain"] == domain
        assert isinstance(data["records"], list)

    assert client.get("/api/public-data/not-a-valid-domain").status_code == 404


def test_auto_refresh_gateway_updates_college_and_preserves_student(test_app, tmp_path):
    dbm = test_app.extensions["db_manager"]
    reports_dir = test_app.config["SYNC_REPORTS_DIR"]
    backups_dir = test_app.config["DB_BACKUPS_DIR"]

    college_csv_v1 = _csv_bytes(
        ["institution_id", "institution_name", "city_or_campus", "state_ut", "collegentra_tier", "official_website"],
        [["COL-0099", "Demo Public Tech University", "Pune", "Maharashtra", "Tier 2", "https://example.edu.in"]],
    )

    def make_fetcher(csv_payload: bytes):
        def _fetch(url: str, _t: int):
            if ALLOWLISTED_WORKSHEETS["COLLEGE_MASTER"] in url:
                return csv_payload, "text/csv"
            # Minimal valid header for all other allowlisted tabs
            for tab, gid in ALLOWLISTED_WORKSHEETS.items():
                if gid in url:
                    if tab == "FEATURED_FIRST_PAGE":
                        return b"institution_id,institution_name\n", "text/csv"
                    if tab == "COURSE_CATEGORIES":
                        return b"category_name\n", "text/csv"
                    if tab == "NON_ENGINEERING_GUIDE":
                        return b"degree\n", "text/csv"
                    if "FEE_" in tab:
                        return b"institution,academic_year,fee_type,amount_inr\n", "text/csv"
                    if tab == "PLACEMENT_HISTORY":
                        return b"institution,graduating_batch\n", "text/csv"
                    if tab == "NIRF_2025_RANKS":
                        return b"institution,nirf_category,rank\n", "text/csv"
                    if tab == "SCHOLARSHIPS":
                        return b"institution,scholarship_name\n", "text/csv"
                    if tab == "ENTRANCE_EXAMS":
                        return b"exam_or_admission_route\n", "text/csv"
                    if tab == "STATE_UT_COVERAGE":
                        return b"state_ut\n", "text/csv"
                    if tab == "COMPARISON_READINESS":
                        return b"institution_id\n", "text/csv"
                    if tab == "RESEARCH_UPDATES":
                        return b"institution_or_authority,researched_finding\n", "text/csv"
                    if tab == "SOURCE_REGISTER":
                        return b"source_id,official_url\n", "text/csv"
                    if tab == "TIER_GUIDE":
                        return b"tier\n", "text/csv"
            return b"", "text/csv"

        return _fetch

    r1 = maybe_auto_refresh_from_sheets(
        db_manager=dbm,
        reports_dir=reports_dir,
        backups_dir=backups_dir,
        spreadsheet_id="1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw",
        force=True,
        fetcher=make_fetcher(college_csv_v1),
    )
    assert r1["stale_fallback"] is False

    # Add student + saved college
    stu_client = test_app.test_client()
    stu_client.post("/register", data={"full_name": "Parent User", "email": "parent@example.com", "password": "Password123"})
    with dbm.session() as s:
        u = s.query(User).filter(User.email == "parent@example.com").one()
        s.add(SavedCollege(user_id=u.user_id, college_id="COL-0099", saved_at="2026-12-02T00:00:00Z"))
        s.commit()

    # Sheet update: Tier 2 -> Tier 1
    college_csv_v2 = _csv_bytes(
        ["institution_id", "institution_name", "city_or_campus", "state_ut", "collegentra_tier", "official_website"],
        [["COL-0099", "Demo Public Tech University", "Pune", "Maharashtra", "Tier 1", "https://example.edu.in"]],
    )
    r2 = maybe_auto_refresh_from_sheets(
        db_manager=dbm,
        reports_dir=reports_dir,
        backups_dir=backups_dir,
        spreadsheet_id="1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw",
        force=True,
        fetcher=make_fetcher(college_csv_v2),
    )
    assert r2["changes_applied"] is True
    assert r2["version"] != r1["version"]

    with dbm.session() as s:
        c = s.get(College, "COL-0099")
        assert c.collegentra_tier == "TIER 1"
        assert s.query(SavedCollege).count() == 1


def test_accessibility_decision_flow_and_guided_tour_assets(client):
    home = client.get("/")
    assert home.status_code == 200
    html = home.get_data(as_text=True)

    # Accessible tablist children & footer headings (h3 instead of skipped h4)
    assert 'class="project-tab active" role="tab" aria-selected="true"' in html
    assert "<h3>Explore &amp; Learn</h3>" in html
    assert "Take a tour again" in html
    # Visible 8-step parent decision flow
    assert "1. Understand options" in html
    assert "5. Compare college fees &amp; results" in html
    assert "8. Decide with confidence" in html

    # Guided tour logic bundled inside app.min.js
    js = client.get("/static/js/app.min.js").get_data(as_text=True)
    assert "Let us show you around COLLEGENTRA" in js
    assert "Start the tour" in js

    # Admissions contextual glossary explainers & plain English
    adm_html = client.get("/admissions").get_data(as_text=True)
    assert "Who can apply for this course?" in adm_html
    assert "eligible students choose courses and colleges based on their exam rank" in adm_html

    # Deferred CSRF token endpoint stays private, no-store
    csrf_resp = client.get("/api/csrf-token")
    assert csrf_resp.status_code == 200
    assert "no-store" in csrf_resp.headers.get("Cache-Control", "")
    assert len(csrf_resp.get_json()["csrf_token"]) > 10
