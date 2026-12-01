"""Admissions, entrance examinations, states/UTs, and scholarships tests."""
from __future__ import annotations


def test_admissions_and_scholarships_pages(client):
    res = client.get("/admissions")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "EAPCET" in html
    assert "JEE Main" in html
    assert "Telangana" in html
    assert "never guaranteed" in html.lower()

    res_sch = client.get("/scholarships")
    assert res_sch.status_code == 200
    assert "National Scholarship Portal" in res_sch.get_data(as_text=True)
