"""Comprehensive tests covering Parts 2-11 of Guided Discovery & Google Sheets Sync."""
from __future__ import annotations

import io
import pandas as pd

from models.college import College, FeeRecord
from models.user import SavedCollege
from services.excel_sync import sync_workbook
from services.google_sheets_sync import sync_google_sheets
from tests.conftest import build_test_workbook, sample_valid_workbook_rows


def _seed_sample_db(test_app, tmp_path):
    wb_path = tmp_path / "guided_seed.xlsx"
    build_test_workbook(wb_path, sample_valid_workbook_rows())
    sync_workbook(
        workbook_path=wb_path,
        db_manager=test_app.extensions["db_manager"],
        reports_dir=test_app.config["SYNC_REPORTS_DIR"],
        backups_dir=test_app.config["DB_BACKUPS_DIR"],
    )


def test_wizard_prg_refresh_edit_and_reset_preserves_account(test_app, client, tmp_path):
    _seed_sample_db(test_app, tmp_path)

    # 1. Opening wizard starts clean (NOT_STARTED)
    init_res = client.get("/discover")
    assert init_res.status_code == 200
    assert "Step 1 — What would you like to study?" in init_res.get_data(as_text=True)

    # Register and save a college so we prove reset NEVER deletes user/saved data
    client.post(
        "/register",
        data={"full_name": "Priya Nair", "email": "priya@example.com", "password": "password1234", "role": "student"},
        follow_redirects=True,
    )
    client.post("/my-future/colleges/save", data={"college_id": "COL-TS-001", "next": "/colleges"})

    # 2-4. Submit all 5 answers -> must PRG redirect cleanly to /discover/results without PII in URL
    post_res = client.post(
        "/discover",
        data={
            "study_area": "engineering",
            "state": "Telangana",
            "city": "Hyderabad",
            "anywhere": "",
            "budget_max": "250000",
            "entrance": "eapcet",
            "priority": "fees",
        },
        follow_redirects=False,
    )
    assert post_res.status_code in {302, 303}
    assert post_res.headers["Location"].endswith("/discover/results")
    assert "priya" not in post_res.headers["Location"].lower()

    # 5. Results page shows confirmation, summary cards, and matching college
    r1 = client.get("/discover/results")
    assert r1.status_code == 200
    html1 = r1.get_data(as_text=True)
    assert "Your Discovery Results Are" in html1
    assert "Your Discovery Summary" in html1
    assert "Hyderabad, Telangana" in html1
    assert "Vasavi College of Engineering" in html1
    assert "Exploratory Match Score" in html1 or "Exploratory Score" in html1
    assert "Official Fee" in html1

    # 6. Refreshing /discover/results preserves submitted summary & matches (no reset to Step 1)
    r2 = client.get("/discover/results")
    assert r2.status_code == 200
    html2 = r2.get_data(as_text=True)
    assert "Vasavi College of Engineering" in html2
    assert "Hyderabad, Telangana" in html2

    # 7. Edit My Answers restores previous choices in the wizard
    edit_res = client.get("/discover?edit=1")
    ehtml = edit_res.get_data(as_text=True)
    assert 'value="Hyderabad"' in ehtml
    assert 'value="engineering" checked' in ehtml
    assert 'value="taken" checked' in ehtml

    # 8. Start New Discovery clears discovery session ONLY, preserving user & saved colleges
    reset_res = client.post("/discover/reset", follow_redirects=True)
    assert reset_res.status_code == 200
    assert "Step 1 — What would you like to study?" in reset_res.get_data(as_text=True)
    with test_app.extensions["db_manager"].session() as s:
        assert s.query(SavedCollege).count() == 1
    assert client.get("/discover/results", follow_redirects=False).status_code == 302


def test_matching_filters_no_matches_and_empty_db_states(test_app, client, tmp_path):
    # Empty DB state -> DATA_NOT_AVAILABLE with zero technical jargon
    empty_post = client.post(
        "/discover",
        data={
            "study_area": "engineering",
            "anywhere": "1",
            "budget_max": "any",
            "entrance": "exploring",
            "priority": "balance",
        },
        follow_redirects=True,
    )
    assert empty_post.status_code == 200
    empty_html = empty_post.get_data(as_text=True)
    assert "College information is being prepared." in empty_html
    assert "sqlite" not in empty_html.lower()
    assert "sync_excel.py" not in empty_html.lower()
    assert "collegentra_master.xlsx" not in empty_html.lower()

    # Now seed DB and verify Study Area + City + No Matches + Broaden
    _seed_sample_db(test_app, tmp_path)

    # Business study area should NOT match engineering-only test colleges -> NO_MATCHES
    no_match = client.post(
        "/discover",
        data={
            "study_area": "business",
            "state": "Telangana",
            "budget_max": "250000",
            "entrance": "eapcet",
            "priority": "placements",
        },
        follow_redirects=True,
    )
    assert no_match.status_code == 200
    nhtml = no_match.get_data(as_text=True)
    assert "No colleges matched all your selected preferences." in nhtml
    assert "Broaden Location" in nhtml
    assert "Increase Tuition Budget" in nhtml

    # Tight location mismatch fixed by Broaden Location
    client.post(
        "/discover",
        data={
            "study_area": "engineering",
            "state": "Kerala",
            "budget_max": "any",
            "entrance": "exploring",
            "priority": "location",
        },
        follow_redirects=True,
    )
    broadened = client.post("/discover/adjust", data={"action": "broaden_location"}, follow_redirects=True)
    bhtml = broadened.get_data(as_text=True)
    assert broadened.status_code == 200
    assert "Vasavi College of Engineering" in bhtml
    assert "RV College of Engineering" in bhtml


def test_invalid_duplicate_failed_sync_and_unauthorized_admin(test_app, client, tmp_path):
    _seed_sample_db(test_app, tmp_path)
    db_manager = test_app.extensions["db_manager"]

    # 1. Invalid columns sheet must fail cleanly and preserve existing DB records
    bad_wb = tmp_path / "bad_cols.xlsx"
    pd.DataFrame([{"WRONG_COL": "value"}]).to_excel(bad_wb, sheet_name="Colleges", index=False)
    bad_summary = sync_google_sheets(
        "INVALID_SHEET",
        db_manager=db_manager,
        reports_dir=tmp_path / "r_bad",
        backups_dir=tmp_path / "b_bad",
        tab_gids={"Colleges": "0"},
        fetcher=lambda _u, _t: (b"WRONG_COL\nfoo\n", "text/csv"),
    )
    assert bad_summary.status == "failed" or bad_summary.error_count > 0

    with db_manager.session() as s:
        assert s.query(College).count() >= 2

    # 2. Failed network sync preserves DB untouched
    fail_summary = sync_google_sheets(
        "DOWN_SHEET",
        db_manager=db_manager,
        reports_dir=tmp_path / "r_fail",
        backups_dir=tmp_path / "b_fail",
        fetcher=lambda _u, _t: (_ for _ in ()).throw(RuntimeError("Connection refused")),
    )
    assert fail_summary.status == "failed"
    with db_manager.session() as s:
        assert s.query(College).count() >= 2

    # 3. Duplicate spreadsheet rows flagged as errors without breaking existing DB
    dup_summary = sync_google_sheets(
        "DUP_SHEET",
        db_manager=db_manager,
        reports_dir=tmp_path / "r_dup",
        backups_dir=tmp_path / "b_dup",
        tab_gids={"Colleges": "0"},
        fetcher=lambda _u, _t: (
            b"college_id,college_name,state\nCOL-D1,Dup One,Telangana\nCOL-D1,Dup One,Telangana\n",
            "text/csv",
        ),
    )
    assert dup_summary.duplicate_count == 1

    # 4. Ordinary logged-in student cannot access /admin/sync or trigger sync
    client.post(
        "/register",
        data={"full_name": "Student User", "email": "stu_unauth@example.com", "password": "password1234", "role": "student"},
        follow_redirects=True,
    )
    assert client.get("/admin/sync").status_code == 403
    assert client.post("/admin/sync/run", data={"source": "google", "mode": "live"}).status_code == 403
