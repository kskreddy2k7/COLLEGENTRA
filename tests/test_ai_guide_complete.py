"""End-to-end tests for COLLEGENTRA Guide conversational UX, intent matching, follow-up context, and XSS-safe Markdown."""
from __future__ import annotations

import io
import pandas as pd

from services.google_sheets_sync import sync_google_sheets
from services.guide_response_service import render_safe_markdown


def _seed_sample_colleges(test_app, tmp_path):
    """Load sample VIT & SRM & BITS records into test_app's temporary DB via the 17-sheet adapter."""
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        pd.DataFrame([{"section": "Overview"}]).to_excel(writer, sheet_name="START_HERE", index=False)
        pd.DataFrame(
            [
                {
                    "institution_id": "COL-0002",
                    "institution_name": "Vellore Institute of Technology (VIT) – Vellore",
                    "short_or_alias": "VIT Vellore",
                    "city_or_campus": "Vellore",
                    "state_ut": "Tamil Nadu",
                    "institution_type": "Deemed University",
                    "collegentra_tier": "Tier 1",
                    "nirf_2025_rank_and_category": "Engineering #16",
                    "official_website": "https://vit.ac.in/",
                    "main_nonmedical_ug_areas_to_explore": "Engineering (B.Tech), CSE, ECE",
                    "entrance_exam_or_admission_route": "VITEEE",
                },
                {
                    "institution_id": "COL-0003",
                    "institution_name": "S.R.M. Institute of Science and Technology (SRMIST) – Kattankulathur",
                    "short_or_alias": "SRMIST Kattankulathur",
                    "city_or_campus": "Chennai",
                    "state_ut": "Tamil Nadu",
                    "institution_type": "Deemed University",
                    "collegentra_tier": "Tier 1",
                    "nirf_2025_rank_and_category": "Engineering #14",
                    "official_website": "https://www.srmist.edu.in/",
                    "main_nonmedical_ug_areas_to_explore": "Engineering (B.Tech), CSE, ECE",
                    "entrance_exam_or_admission_route": "SRMJEEE",
                },
            ]
        ).to_excel(writer, sheet_name="COLLEGE_MASTER", index=False)
        pd.DataFrame(
            [
                {
                    "institution": "Vellore Institute of Technology (VIT)",
                    "campus": "Vellore",
                    "academic_year": "2026-27",
                    "programme_or_fee_group": "B.Tech Group B (CSE & Computing)",
                    "branch_or_category": "Category 0 STARS",
                    "fee_type": "Tuition",
                    "amount_inr": 0,
                    "fee_period": "Per annum",
                    "one_time_or_recurring": "Recurring",
                    "additional_conditions": "Zero tuition waiver for STARS rankers.",
                    "official_source_url": "https://vit.ac.in/fees",
                    "verification_status": "Verified",
                    "last_verified": "2026-12-02",
                },
                {
                    "institution": "Vellore Institute of Technology (VIT)",
                    "campus": "Vellore",
                    "academic_year": "2026-27",
                    "programme_or_fee_group": "B.Tech Group B (CSE & Computing)",
                    "branch_or_category": "Category 1",
                    "fee_type": "Tuition",
                    "amount_inr": 195000,
                    "fee_period": "Per annum",
                    "one_time_or_recurring": "Recurring",
                    "additional_conditions": "Standard Group B CSE tuition.",
                    "official_source_url": "https://vit.ac.in/fees",
                    "verification_status": "Verified",
                    "last_verified": "2026-12-02",
                },
                {
                    "institution": "SRMIST",
                    "campus": "Kattankulathur",
                    "academic_year": "2026-27",
                    "programme_or_fee_group": "B.Tech CSE",
                    "branch_or_category": "Regular",
                    "fee_type": "Tuition",
                    "amount_inr": 475000,
                    "fee_period": "Per annum",
                    "one_time_or_recurring": "Recurring",
                    "additional_conditions": "Kattankulathur main campus CSE.",
                    "official_source_url": "https://www.srmist.edu.in/fees",
                    "verification_status": "Verified",
                    "last_verified": "2026-12-02",
                },
            ]
        ).to_excel(writer, sheet_name="FEE_RECORDS_2026_27", index=False)

    payload = buf.getvalue()
    sync_google_sheets(
        "1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw",
        db_manager=test_app.extensions["db_manager"],
        reports_dir=tmp_path / "r",
        backups_dir=tmp_path / "b",
        fetcher=lambda _u, _t: (payload, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    )


def _ask(client, question: str, session_id: str | None = None):
    body = {"question": question, "context_page": "/ai-guide"}
    if session_id:
        body["session_id"] = session_id
    resp = client.post("/api/ai-guide/ask", json=body)
    assert resp.status_code == 200
    data = resp.get_json()
    # Critical check: NEVER leak raw ** formatting markers into rendered HTML
    assert "**" not in data["answer_html"]
    return data


def test_ai_guide_all_15_scenarios_and_safe_markdown(test_app, client, tmp_path):
    _seed_sample_colleges(test_app, tmp_path)

    # Check page layout & modern chat UI controls
    page = client.get("/ai-guide").get_data(as_text=True)
    assert "COLLEGENTRA GUIDE" in page
    assert "Ready to help" in page
    assert "New Chat" in page
    assert "<textarea" in page
    assert "What courses can I choose after Class 12?" in page

    # 1 & 2. Hi / Hello — warm concise greeting, NO course dumps
    for greet in ("Hi", "Hello"):
        d = _ask(client, greet)
        assert "welcome to collegentra" in d["answer"].lower()
        assert "B.Tech" not in d["answer"]
        assert "B.Sc" not in d["answer"]

    # 3. Thank you
    thanks = _ask(client, "Thank you")
    assert "welcome" in thanks["answer"].lower()

    # 4. What is B.Tech? — clean focused explanation without unrelated course dump
    btech = _ask(client, "What is B.Tech?")
    assert "4-year" in btech["answer"].lower() or "4 years" in btech["answer"].lower()
    assert "<strong>" in btech["answer_html"]
    assert len(btech["citations"]) == 1

    # 5. Difference between B.Tech and B.Sc. — side-by-side table
    cmp_deg = _ask(client, "Difference between B.Tech and B.Sc.")
    assert "<table" in cmp_deg["answer_html"]
    assert "B.Sc" in cmp_deg["answer"]

    # 6. Courses after Class 12
    after12 = _ask(client, "What courses can I choose after Class 12?")
    assert "Engineering" in after12["answer"]
    assert "Commerce" in after12["answer"] or "Management" in after12["answer"]

    # 7. Difference between CSE and AI & ML
    cse_ai = _ask(client, "What is the difference between B.Tech CSE and AI & ML?")
    assert "<table" in cse_ai["answer_html"]
    assert "Software Engineer" in cse_ai["answer"] or "ML Engineer" in cse_ai["answer"]

    # 8. Entrance examinations
    exams = _ask(client, "What entrance exams should I write?")
    assert "JEE Main" in exams["answer"]
    assert "BITSAT" in exams["answer"]

    # 9. What is counselling?
    couns = _ask(client, "What is counselling?")
    assert "allotment" in couns["answer"].lower()
    assert "portal" in couns["answer"].lower()

    # 10. What are scholarships?
    schol = _ask(client, "What are scholarships?")
    assert "waiver" in schol["answer"].lower() or "NSP" in schol["answer"]

    # 11. Compare VIT and SRM for CSE
    vit_srm = _ask(client, "Compare VIT and SRM for CSE.")
    assert "<table" in vit_srm["answer_html"]
    assert "Vellore Institute of Technology" in vit_srm["answer"]
    assert "S.R.M." in vit_srm["answer"]

    # 12. What is the fee for VIT CSE? (includes genuine ₹0 waiver + 1,95,000 + official link)
    vit_fee = _ask(client, "What is the fee for VIT CSE?")
    assert "₹0" in vit_fee["answer"]
    assert "195,000" in vit_fee["answer"]
    assert "https://vit.ac.in" in vit_fee["answer"]

    # 13. What are placement packages?
    pkg = _ask(client, "What are placement packages?")
    assert "Median" in pkg["answer"]
    assert "highest" in pkg["answer"].lower()

    # Which course advisory prompt
    choose = _ask(client, "Which course should I choose?")
    assert "?" in choose["answer"]

    # 14. Multi-turn follow-up context: B.Tech CSE -> What subjects are there? -> What about jobs?
    s1 = _ask(client, "Explain B.Tech CSE.")
    sid = s1["session_id"]
    assert "Computer Science" in s1["answer"]
    s2 = _ask(client, "What subjects are there?", session_id=sid)
    assert "Subjects in Computer Science" in s2["answer"]
    assert "Data Structures" in s2["answer"] or "Algorithms" in s2["answer"]
    s3 = _ask(client, "What about jobs?", session_id=sid)
    assert "Career options after Computer Science" in s3["answer"]

    # 15. Unrelated or unsupported question never dumps random FAQ
    unk = _ask(client, "Who will win the Mars Olympics swimming medal in 2099?")
    assert unk["human_handoff"]["show"] is True
    assert "I don't have enough verified information" in unk["answer"]


def test_markdown_renderer_blocks_xss_and_unsafe_urls():
    dirty = (
        "**Hello** <script>alert(1)</script> "
        "[bad](javascript:alert(2)) "
        "[good](/colleges) "
        "[ext](https://vit.ac.in/)"
    )
    rendered = render_safe_markdown(dirty)
    assert "<script>" not in rendered
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered
    assert "javascript:" not in rendered
    assert '<a href="/colleges">good</a>' in rendered
    assert '<a href="https://vit.ac.in/" target="_blank" rel="noopener noreferrer">ext</a>' in rendered
    assert "<strong>Hello</strong>" in rendered
    assert "**" not in rendered
