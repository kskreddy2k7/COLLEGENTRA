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

    # Guided tour logic & live polling bundled inside app.min.js
    js = client.get("/static/js/app.min.js").get_data(as_text=True)
    assert "Welcome to COLLEGENTRA!" in js
    assert "What language would you prefer to explore COLLEGENTRA in?" in js
    assert "Start Guided Tour" in js
    assert "Explore on My Own" in js
    assert "collegentraTranslateInit" in js
    assert "/colleges/bits-pilani-pilani-campus" in js
    assert "/api/public-data/status" in js

    # Header globe language dropdown & public /settings page
    assert 'id="langMenuToggle"' in html
    assert "తెలుగు – Telugu" in html
    assert "हिन्दी – Hindi" in html
    assert "A. UNDERSTAND THIS PAGE" in html
    settings_resp = client.get("/settings")
    assert settings_resp.status_code == 200
    settings_html = settings_resp.get_data(as_text=True)
    assert "Preferred Website Language" in settings_html
    assert "Restore English" in settings_html
    assert "Reduce animations" in settings_html

    # Admissions contextual glossary explainers & plain English
    adm_html = client.get("/admissions").get_data(as_text=True)
    assert "Who can apply for this course?" in adm_html
    assert "eligible students choose courses and colleges based on their exam rank" in adm_html

    # Footer visitor-friendly copy (no internal "Synced Catalog" jargon)
    assert "Explore colleges across India." in html
    assert "Synced Catalog" not in html

    # Clean /robots.txt & dynamic /sitemap.xml for SEO 100
    rob = client.get("/robots.txt")
    assert rob.status_code == 200
    rob_text = rob.get_data(as_text=True)
    assert "User-agent: *" in rob_text
    assert "Allow: /" in rob_text
    assert "Disallow: /admin/" in rob_text
    assert "Disallow: /my-future/" in rob_text
    assert "Sitemap: https://collegentra.vercel.app/sitemap.xml" in rob_text

    sm = client.get("/sitemap.xml")
    assert sm.status_code == 200
    assert "application/xml" in sm.headers.get("Content-Type", "")
    import xml.etree.ElementTree as ET
    root = ET.fromstring(sm.get_data(as_text=True))
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = [el.text for el in root.findall("s:url/s:loc", ns)]
    assert len(locs) == len(set(locs))
    assert "https://collegentra.vercel.app/" in locs
    assert "https://collegentra.vercel.app/colleges" in locs
    assert "https://collegentra.vercel.app/courses" in locs
    for loc in locs:
        assert loc.startswith("https://collegentra.vercel.app/")
        assert "?" not in loc
        assert not any(priv in loc for priv in ("/admin", "/my-future", "/login", "/register", "/api/", "/auth/", "/discover/results"))

    # Deferred CSRF token endpoint stays private, no-store
    csrf_resp = client.get("/api/csrf-token")
    assert csrf_resp.status_code == 200
    assert "no-store" in csrf_resp.headers.get("Cache-Control", "")
    assert len(csrf_resp.get_json()["csrf_token"]) > 10


def test_public_data_status_and_protected_cron_refresh(test_app, monkeypatch):
    client = test_app.test_client()

    # Status endpoint works publicly without leaking internal keys or cookies
    st = client.get("/api/public-data/status")
    assert st.status_code == 200
    assert "Set-Cookie" not in st.headers
    data = st.get_json()
    assert "version" in data
    assert "counts" in data
    assert "display_updated" in data

    # Cron endpoint fails closed when CRON_SECRET is unset
    test_app.config["CRON_SECRET"] = ""
    r_unset = client.post("/api/cron/refresh")
    assert r_unset.status_code == 403

    # Rejects unauthorized calls when CRON_SECRET is configured
    test_app.config["CRON_SECRET"] = "test-cron-secret-9988"
    r_unauth = client.post("/api/cron/refresh", headers={"Authorization": "Bearer wrong-token"})
    assert r_unauth.status_code == 401

    # Accepts authorized cron trigger and refreshes cleanly with mocked fetch
    from services import public_sheets_gateway as gw

    sample_tabs = {
        "COLLEGE_MASTER": _csv_bytes(
            ["institution_id", "institution_name", "city_or_campus", "state_ut", "collegentra_tier", "is_featured", "featured_order", "official_website"],
            [["COL-0050", "Cron Sync National University", "Jaipur", "Rajasthan", "Tier 1", "true", "1", "https://cron.example.edu.in"]],
        ),
    }

    def fake_fetch(url: str, timeout: int = 10):
        for tab_name, gid in gw.ALLOWLISTED_WORKSHEETS.items():
            if f"gid={gid}" in url and tab_name in sample_tabs:
                return sample_tabs[tab_name], "https://docs.google.com/"
        return _csv_bytes(["col_a"], []), "https://docs.google.com/"

    monkeypatch.setattr(gw, "default_http_fetch", fake_fetch)
    r_ok = client.post("/api/cron/refresh", headers={"Authorization": "Bearer test-cron-secret-9988"})
    assert r_ok.status_code == 200
    assert r_ok.get_json()["status"] == "ok"


def test_featured_colleges_priority_no_duplication_and_dynamic_order(test_app):
    from pathlib import Path
    from database.db import DatabaseManager
    from models.college import College
    from services.college_service import search_colleges
    from services.public_sheets_gateway import maybe_auto_refresh_from_sheets

    dbm: DatabaseManager = test_app.extensions["db_manager"]
    reports_dir = Path(test_app.config["SYNC_REPORTS_DIR"])
    backups_dir = Path(test_app.config["DB_BACKUPS_DIR"])

    with dbm.session() as s:
        s.add_all(
            [
                College(
                    college_id="COL-T3-001",
                    college_name="Aaron Local Institute",
                    short_name="Aaron",
                    slug="aaron-local-institute",
                    city="Kakinada",
                    state="Andhra Pradesh",
                    collegentra_tier="TIER 3",
                    tier_score=3.0,
                    verification_status="Partially verified",
                ),
                College(
                    college_id="COL-F-002",
                    college_name="Zenith National Institute",
                    short_name="Zenith",
                    slug="zenith-national-institute",
                    city="Pilani",
                    state="Rajasthan",
                    collegentra_tier="TIER 1",
                    tier_score=1.0,
                    is_featured=1,
                    featured_order=1,
                    featured_reason="Nationally recognized engineering institution.",
                    course_strengths="Computing · Electronics",
                    nirf_rank=11,
                    nirf_year="2025",
                    verification_status="Verified",
                ),
                College(
                    college_id="COL-T2-003",
                    college_name="Midland Regional University",
                    short_name="Midland",
                    slug="midland-regional-university",
                    city="Pune",
                    state="Maharashtra",
                    collegentra_tier="TIER 2",
                    tier_score=2.0,
                    verification_status="Partially verified",
                ),
            ]
        )
        s.commit()

    client = test_app.test_client()

    # Homepage shows compact COLLEGENTRA SPOTLIGHT -> Colleges Worth Exploring using unified CollegeCard
    home_html = client.get("/").get_data(as_text=True)
    assert "COLLEGENTRA SPOTLIGHT" in home_html
    assert "Colleges Worth Exploring" in home_html
    assert "college-card-unified" in home_html
    assert "college-card-tier-1" in home_html
    assert "Browse All Colleges" in home_html
    assert "Zenith National Institute" in home_html
    assert "out of 5" not in home_html

    # /colleges default view puts Spotlight Showcase at top, All Colleges Across India below, and uses unified CollegeCard
    dir_html = client.get("/colleges").get_data(as_text=True)
    assert "Colleges Worth Exploring" in dir_html
    assert "All Colleges Across India" in dir_html
    assert "college-card-unified" in dir_html
    assert dir_html.count("data-college-id=\"COL-F-002\"") == 1
    assert "college-card-tier-3" in dir_html
    assert "Tier 2" in dir_html or "TIER 2" in dir_html
    assert "TIER 3" in dir_html

    # Partial AJAX pagination endpoint returns compact results fragment without full page header/spotlight
    frag = client.get("/colleges?partial=1&page=1")
    assert frag.status_code == 200
    frag_html = frag.get_data(as_text=True)
    assert "All Colleges Across India" in frag_html
    assert "COLLEGENTRA SPOTLIGHT" not in frag_html

    # NIRF University and Engineering sorting options return 200 cleanly
    assert client.get("/colleges?sort=nirf_university").status_code == 200
    assert client.get("/colleges?sort=nirf_engineering").status_code == 200

    # College profile displays Placement Percentage contextual explainer
    prof_html = client.get("/colleges/zenith-national-institute").get_data(as_text=True)
    assert "What Placement Percentage means:" in prof_html

    # Search relevance overrides general featured status
    with dbm.session() as s:
        res_search = search_colleges(s, filters={"q": "Aaron"}, sort_by="recommended")
        assert res_search["items"][0]["college"].college_id == "COL-T3-001"

    # Changing featured_order in Google Sheet updates first-page featured order automatically
    sheet_csv = _csv_bytes(
        ["institution_id", "institution_name", "city_or_campus", "state_ut", "collegentra_tier", "is_featured", "featured_order", "featured_reason", "official_website"],
        [
            ["COL-F-002", "Zenith National Institute", "Pilani", "Rajasthan", "Tier 1", "true", "2", "Top tech institution.", "https://zenith.example.edu.in"],
            ["COL-T2-003", "Midland Regional University", "Pune", "Maharashtra", "Tier 2", "true", "1", "Promoted via sheet edit.", "https://midland.example.edu.in"],
        ],
    )
    def fetcher(url: str, timeout: int = 10):
        if f"gid={1316777430}" in url:
            return sheet_csv, "https://docs.google.com/"
        return _csv_bytes(["empty"], []), "https://docs.google.com/"

    maybe_auto_refresh_from_sheets(
        db_manager=dbm,
        reports_dir=reports_dir,
        backups_dir=backups_dir,
        spreadsheet_id="1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw",
        force=True,
        fetcher=fetcher,
    )
    dir_updated = client.get("/colleges").get_data(as_text=True)
    assert dir_updated.index("Midland Regional University") < dir_updated.index("Zenith National Institute")
    # Tier 2 featured institution gets college-card-tier-2 treatment (never falsely labeled Tier 1!)
    assert "college-card-tier-2" in dir_updated


def test_ga4_conditional_loading_privacy_utm_and_events(test_app):
    client = test_app.test_client()

    # 1. When GA4_MEASUREMENT_ID is unset, zero GA4 script is emitted
    test_app.config["GA4_MEASUREMENT_ID"] = ""
    home_off = client.get("/").get_data(as_text=True)
    assert "googletagmanager.com/gtag/js" not in home_off

    # 2. Invalid IDs are rejected safely (preventing XSS)
    test_app.config["GA4_MEASUREMENT_ID"] = 'G-BAD"><script>'
    assert "googletagmanager.com/gtag/js" not in client.get("/").get_data(as_text=True)

    # 3. Valid GA4_MEASUREMENT_ID loads exactly once immediately inside <head> with standard gtag config
    test_app.config["GA4_MEASUREMENT_ID"] = "G-TEST998877"
    home_on = client.get("/").get_data(as_text=True)
    assert home_on.count("https://www.googletagmanager.com/gtag/js?id=G-TEST998877") == 1
    assert "gtag('config', 'G-TEST998877');" in home_on
    assert "ga-disable-" in home_on
    assert home_on.index("googletagmanager.com/gtag/js") < home_on.index("<style>")

    # 4. Bundled app.min.js includes UTM attribution, PII scrubbing, pushState tracking & all 12+ GA4 events
    js = client.get("/static/js/app.min.js").get_data(as_text=True)
    for token in (
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "college_profile_view",
        "course_view",
        "college_filter_apply",
        "compare_college",
        "save_college",
        "official_admission_link_click",
        "scholarship_view",
        "tutorial_begin",
        "tutorial_complete",
        "language_selected",
        "ai_guide_question_submitted",
        "generate_lead",
        "sanitizeSearchTerm",
        "doNotTrack",
    ):
        assert token in js

    # 5. Server-verified auth events (sign_up, login) & save_college emit pending GA4 events only on success
    reg = client.post(
        "/register",
        data={"full_name": "Student One", "email": "ga4student@example.com", "password": "Password1234", "accepted_terms": "1"},
        follow_redirects=True,
    )
    assert reg.status_code == 200
    reg_html = reg.get_data(as_text=True)
    assert "COLLEGENTRA_PENDING_GA_EVENTS" in reg_html
    assert '"sign_up"' in reg_html
    assert "ga4student@example.com" not in reg_html

    # 6. Comparison studio, scholarships & settings privacy opt-out render cleanly
    cmp_html = client.get("/compare/colleges").get_data(as_text=True)
    assert "data-ga-compare-studio" in cmp_html
    sch_html = client.get("/scholarships").get_data(as_text=True)
    assert "data-ga-scholarship-page" in sch_html
    set_html = client.get("/settings").get_data(as_text=True)
    assert "Allow anonymous usage analytics" in set_html
