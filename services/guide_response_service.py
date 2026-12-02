"""Structured student-friendly response formatting and XSS-safe Markdown-to-HTML rendering."""
from __future__ import annotations

import html
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.career import Career
from models.college import Source
from models.course import Course, Degree
from services.guide_retrieval_service import _college_bundle

HUMAN_HANDOFF_LOW_CONFIDENCE_TEXT = (
    "I don't have enough verified information to answer that confidently. "
    "You can check the college's official website or explore another topic here. "
    "You can contact the COLLEGENTRA team for further clarification."
)


def _is_safe_href(url: str) -> bool:
    u = (url or "").strip()
    return u.startswith("/") or u.startswith("https://") or u.startswith("http://") or u.startswith("mailto:")


def _format_inline_markdown(escaped_line: str) -> str:
    """Convert bold, italic, inline code, and links on an already HTML-escaped line."""
    # Protect inline code spans first
    code_spans: list[str] = []

    def _save_code(match: re.Match[str]) -> str:
        code_spans.append(f"<code>{match.group(1)}</code>")
        return f"\x00CODE{len(code_spans) - 1}\x00"

    work = re.sub(r"`([^`]+)`", _save_code, escaped_line)

    # Convert Markdown links [label](url) safely
    def _link_repl(match: re.Match[str]) -> str:
        label = match.group(1)
        raw_url = html.unescape(match.group(2)).strip()
        if not _is_safe_href(raw_url):
            return label
        safe_url = html.escape(raw_url, quote=True)
        extra = ' target="_blank" rel="noopener noreferrer"' if raw_url.startswith(("http://", "https://")) else ""
        return f'<a href="{safe_url}"{extra}>{label}</a>'

    work = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", _link_repl, work)

    # Bold (**text**) before italic (*text* / _text_)
    work = re.sub(r"\*\*([^*]+?)\*\*", r"<strong>\1</strong>", work)
    work = re.sub(r"(?<!\*)\*([^*\n]+?)\*(?!\*)", r"<em>\1</em>", work)
    work = re.sub(r"(?<![A-Za-z0-9/])_([^_\n]+?)_(?![A-Za-z0-9/])", r"<em>\1</em>", work)

    # Restore inline code spans
    for idx, tag in enumerate(code_spans):
        work = work.replace(f"\x00CODE{idx}\x00", tag)
    return work


def _is_table_separator(line: str) -> bool:
    stripped = line.strip()
    if "|" not in stripped:
        return False
    cells = [c.strip() for c in stripped.strip("|").split("|")]
    return bool(cells) and all(re.fullmatch(r":?-{2,}:?", c or "") for c in cells)


def _split_table_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def render_safe_markdown(markdown_text: str) -> str:
    """Compile Markdown cleanly to sanitized HTML without raw ** artifacts or XSS exposure."""
    raw = (markdown_text or "").replace("\r\n", "\n").strip()
    if not raw:
        return ""
    escaped_lines = html.escape(raw, quote=False).split("\n")

    blocks: list[str] = []
    i = 0
    n = len(escaped_lines)

    while i < n:
        line = escaped_lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Headings (#, ##, ###, ####)
        heading_match = re.match(r"^(#{1,4})\s+(.+)$", stripped)
        if heading_match:
            level = min(len(heading_match.group(1)) + 1, 5)
            blocks.append(f"<h{level}>{_format_inline_markdown(heading_match.group(2).strip())}</h{level}>")
            i += 1
            continue

        # Markdown Table
        if "|" in stripped and i + 1 < n and _is_table_separator(escaped_lines[i + 1]):
            headers = _split_table_row(stripped)
            i += 2
            rows: list[list[str]] = []
            while i < n and "|" in escaped_lines[i].strip() and escaped_lines[i].strip():
                rows.append(_split_table_row(escaped_lines[i]))
                i += 1
            th_html = "".join(f"<th>{_format_inline_markdown(h)}</th>" for h in headers)
            body_rows_html = []
            for row in rows:
                padded = row + [""] * max(0, len(headers) - len(row))
                tds = "".join(f"<td>{_format_inline_markdown(cell)}</td>" for cell in padded[: len(headers)])
                body_rows_html.append(f"<tr>{tds}</tr>")
            blocks.append(
                '<div class="ai-table-wrap"><table class="ai-md-table">'
                f"<thead><tr>{th_html}</tr></thead>"
                f"<tbody>{''.join(body_rows_html)}</tbody>"
                "</table></div>"
            )
            continue

        # Unordered list
        if re.match(r"^[-*]\s+.+$", stripped):
            items: list[str] = []
            while i < n and re.match(r"^[-*]\s+.+$", escaped_lines[i].strip()):
                item_text = re.sub(r"^[-*]\s+", "", escaped_lines[i].strip())
                items.append(f"<li>{_format_inline_markdown(item_text)}</li>")
                i += 1
            blocks.append(f"<ul>{''.join(items)}</ul>")
            continue

        # Ordered list
        if re.match(r"^\d+\.\s+.+$", stripped):
            items = []
            while i < n and re.match(r"^\d+\.\s+.+$", escaped_lines[i].strip()):
                item_text = re.sub(r"^\d+\.\s+", "", escaped_lines[i].strip())
                items.append(f"<li>{_format_inline_markdown(item_text)}</li>")
                i += 1
            blocks.append(f"<ol>{''.join(items)}</ol>")
            continue

        # Paragraph
        para_lines: list[str] = []
        while i < n:
            cur = escaped_lines[i].strip()
            if (
                not cur
                or re.match(r"^(#{1,4})\s+", cur)
                or re.match(r"^[-*]\s+.+$", cur)
                or re.match(r"^\d+\.\s+.+$", cur)
                or ("|" in cur and i + 1 < n and _is_table_separator(escaped_lines[i + 1]))
            ):
                break
            para_lines.append(_format_inline_markdown(cur))
            i += 1
        if para_lines:
            blocks.append(f"<p>{'<br>'.join(para_lines)}</p>")

    return "".join(blocks)


def _format_inr(amount: float | None) -> str:
    if amount is None:
        return "Not published"
    if amount == 0:
        return "₹0"
    if amount >= 100000:
        return f"₹{int(amount):,} (₹{amount / 100000:.2f} LPA)"
    return f"₹{int(amount):,}"


def format_degree_answer(degree: Degree) -> dict[str, Any]:
    example_note = (
        f"\n\n**Real-world example:** {degree.name} has multiple branches—for example, Computer Science focuses on software, while Mechanical Engineering focuses on machines and manufacturing."
        if degree.slug in {"btech", "be"}
        else f"\n\n**What you study:** {degree.what_it_teaches}"
    )
    text = (
        f"**Direct answer:** **{degree.short_name or degree.name}** is a {degree.typical_duration.lower()} undergraduate degree. "
        f"{degree.simple_explanation}"
        f"{example_note}"
        f"\n\n**Eligibility & next step:** {degree.eligibility_summary} You can explore [{degree.name}](/degrees/{degree.slug}) for full branch options."
    )
    return {
        "answer": text,
        "citations": [{"label": degree.name, "url": f"/degrees/{degree.slug}"}],
        "topic_label": degree.name,
        "state": {
            "entity_type": "degree",
            "entity_id": degree.degree_id,
            "entity_name": degree.name,
            "entity_slug": degree.slug,
            "last_intent": "degree_info",
            "last_category": "degree_explanations",
        },
        "follow_ups": [
            f"What subjects are covered in {degree.short_name or degree.name}?",
            "What careers come after this degree?",
            "Difference between B.Tech and B.Sc.",
        ],
        "confident": True,
    }


def format_course_answer(course: Course) -> dict[str, Any]:
    text = (
        f"**Direct answer:** **{course.course_name} ({course.short_name or course.degree_label})** — {course.simple_explanation}\n\n"
        f"**Simple explanation:** You typically study {course.core_subjects}. "
        f"{('Tools and methods include ' + course.tools_and_languages + '.') if course.tools_and_languages else ''}\n\n"
        f"**Real-world example:** {course.real_world_example}\n\n"
        f"**What you can explore next:** Ask *\"What subjects are there?\"* or *\"What about jobs?\"*, or open [{course.course_name}](/courses/{course.slug})."
    )
    return {
        "answer": text,
        "citations": [
            {"label": course.course_name, "url": f"/courses/{course.slug}"},
            {"label": "Find Colleges Offering It", "url": f"/colleges?course={course.course_id}"},
        ],
        "topic_label": course.course_name,
        "state": {
            "entity_type": "course",
            "entity_id": course.course_id,
            "entity_name": course.course_name,
            "entity_slug": course.slug,
            "last_intent": "course_info",
            "last_category": "course_information",
        },
        "follow_ups": [
            "What subjects are there?",
            "What about jobs?",
            "What entrance exams should I write?",
        ],
        "confident": True,
    }


def format_career_answer(career: Career) -> dict[str, Any]:
    text = (
        f"**Direct answer:** **{career.title}** — {career.what_they_do}\n\n"
        f"**Daily work & tools:** {career.daily_responsibilities} Common tools: {career.tools_and_tech}.\n\n"
        f"**Important reality:** No single degree guarantees a role—projects, internships, and practical skills matter most."
    )
    return {
        "answer": text,
        "citations": [{"label": career.title, "url": f"/careers/{career.slug}"}],
        "topic_label": career.title,
        "state": {
            "entity_type": "career",
            "entity_id": career.career_id,
            "entity_name": career.title,
            "entity_slug": career.slug,
            "last_intent": "career_info",
            "last_category": "career_opportunities",
        },
        "follow_ups": [
            "Which courses lead to this career?",
            "What courses can I choose after Class 12?",
        ],
        "confident": True,
    }


def format_follow_up_answer(
    session: Session,
    aspect: str,
    state: dict[str, Any],
) -> dict[str, Any] | None:
    etype = state.get("entity_type")
    eid = state.get("entity_id")
    ename = state.get("entity_name") or "your selected topic"

    if etype == "course" and eid:
        course = session.get(Course, eid)
        if not course:
            return None
        if aspect == "subjects":
            text = (
                f"**Subjects in {course.course_name}:**\n\n"
                f"**Core subjects:** {course.core_subjects}\n\n"
                f"**Practical & tool focus:** {course.tools_and_languages or 'Applied lab projects and case studies'}. "
                f"{course.practical_labs or ''}\n\n"
                f"**What you can explore next:** Ask *\"What about jobs?\"* or view [{course.course_name}](/courses/{course.slug})."
            )
            return {
                "answer": text,
                "citations": [{"label": course.course_name, "url": f"/courses/{course.slug}"}],
                "topic_label": f"{course.course_name} · Subjects",
                "state": state,
                "follow_ups": ["What about jobs?", "Compare colleges offering this course"],
                "confident": True,
            }
        if aspect == "jobs":
            text = (
                f"**Career options after {course.course_name}:**\n\n"
                f"**Typical roles:** {course.possible_roles}\n\n"
                f"**What graduates work on:** {course.daily_responsibilities or course.skills_developed}\n\n"
                f"**Helpful reminder:** Employers look at problem-solving, internships, and real projects alongside your degree."
            )
            return {
                "answer": text,
                "citations": [
                    {"label": course.course_name, "url": f"/courses/{course.slug}"},
                    {"label": "Explore Careers", "url": "/careers"},
                ],
                "topic_label": f"{course.course_name} · Careers",
                "state": state,
                "follow_ups": ["How do I select a good college?", "What entrance exams should I write?"],
                "confident": True,
            }
        if aspect == "eligibility":
            deg_row = session.execute(select(Degree).where(Degree.short_name == course.degree_label)).scalar_one_or_none()
            elig = deg_row.eligibility_summary if deg_row else "Class 12 completion with required subject group; entrance test or merit depending on the university."
            return {
                "answer": f"**Eligibility for {course.course_name}:** {elig}",
                "citations": [{"label": course.course_name, "url": f"/courses/{course.slug}"}],
                "topic_label": f"{course.course_name} · Eligibility",
                "state": state,
                "follow_ups": ["What entrance exams should I write?", "What about jobs?"],
                "confident": True,
            }

    if etype == "degree" and eid:
        degree = session.get(Degree, eid)
        if not degree:
            return None
        if aspect == "subjects":
            return {
                "answer": f"**What you study in {degree.name}:** {degree.subjects_summary or degree.what_it_teaches}\n\n**What you can explore next:** Open [{degree.name}](/degrees/{degree.slug}) to browse specific branches.",
                "citations": [{"label": degree.name, "url": f"/degrees/{degree.slug}"}],
                "topic_label": f"{degree.name} · Subjects",
                "state": state,
                "follow_ups": ["Which engineering branches are available?", "What about jobs?"],
                "confident": True,
            }
        if aspect == "jobs":
            return {
                "answer": f"**Career direction after {degree.name}:** {degree.career_possibilities or degree.example_roles}\n\n**Note:** Specific roles depend on your branch (such as Computing, Electronics, Core Engineering, Business, or Science) and practical skills.",
                "citations": [{"label": degree.name, "url": f"/degrees/{degree.slug}"}],
                "topic_label": f"{degree.name} · Pathways",
                "state": state,
                "follow_ups": ["Explore careers", "Compare colleges"],
                "confident": True,
            }
        if aspect == "eligibility":
            return {
                "answer": f"**Eligibility for {degree.name}:** {degree.eligibility_summary}",
                "citations": [{"label": degree.name, "url": f"/degrees/{degree.slug}"}],
                "topic_label": f"{degree.name} · Eligibility",
                "state": state,
                "follow_ups": ["What entrance exams should I write?", "Courses after Class 12"],
                "confident": True,
            }

    if etype == "college" and eid:
        from models.college import College

        col = session.get(College, eid)
        if col:
            bundle = _college_bundle(session, col)
            return format_college_answer(bundle, sub_aspect=aspect, tokens=[aspect], sibling_campuses=[])

    if state.get("last_category") == "branch_specialisations" or ("cse" in ename.lower() and "ai" in ename.lower()):
        if aspect in {"subjects", "jobs"}:
            return {
                "answer": f"**More about {ename} ({aspect}):** CSE focuses broadly on algorithms, OS, databases, and networks for Software/Cloud/SDE roles, while AI & ML deepens probability, statistics, and neural models for ML Engineer and Data Scientist roles.",
                "citations": [{"label": "Compare Courses", "url": "/compare/courses"}],
                "topic_label": f"{ename} · Follow-up",
                "state": state,
                "follow_ups": ["Compare VIT and SRM for CSE.", "What entrance exams should I write?"],
                "confident": True,
            }
    return None


def _summarize_college_fees(fees: list[Any], wants_cse: bool = False) -> list[str]:
    if not fees:
        return []
    tuition_rows = [f for f in fees if f.tuition_fee_annual is not None]
    if wants_cse:
        cse_rows = [
            f for f in tuition_rows
            if any(k in f"{f.course_name or ''} {f.fee_category or ''}".lower() for k in ("cse", "group b", "computing", "b.tech", "first degree"))
        ]
        if cse_rows:
            tuition_rows = cse_rows

    lines: list[str] = []
    seen = set()
    for f in tuition_rows[:6]:
        yr = f.academic_year or "Year N/A"
        prog = f.course_name or "UG Programme"
        val = _format_inr(f.tuition_fee_annual)
        key = (yr, prog, val)
        if key in seen:
            continue
        seen.add(key)
        extra = " *(0 fee waiver / STARS scholarship)*" if f.tuition_fee_annual == 0 else ""
        lines.append(f"- **{yr} · {prog}:** {val}/year{extra}")
    return lines


def format_college_answer(
    bundle: dict[str, Any],
    *,
    sub_aspect: str = "overview",
    tokens: list[str] | None = None,
    sibling_campuses: list[str] | None = None,
) -> dict[str, Any]:
    col = bundle["college"]
    fees = bundle["fees"]
    placements = bundle["placements"]
    scholarships = bundle["scholarships"]
    accreds = bundle["accreditations"]
    routes = bundle["routes"]
    src: Source | None = bundle["source"]
    wants_cse = any(t in (tokens or []) for t in ("cse", "computer", "btech"))

    location = ", ".join(p for p in (col.city, col.state) if p) or "Location not published"
    tier = col.collegentra_tier or "Tier not specified"

    citations: list[dict[str, str]] = [{"label": f"{col.college_name} Profile", "url": f"/colleges/{col.slug}"}]
    if src and src.source_url:
        citations.append({"label": src.source_title or "Official Source", "url": src.source_url})
    elif col.official_website:
        citations.append({"label": "Official Website", "url": col.official_website})

    parts: list[str] = [
        f"**{col.college_name}** ({location}) · `{tier}` · Status: **{col.verification_status}**"
    ]

    if sub_aspect == "fees":
        fee_lines = _summarize_college_fees(fees, wants_cse=wants_cse)
        if fee_lines:
            parts.append("**Verified Fee Records:**\n" + "\n".join(fee_lines))
        elif col.indicative_fee_range:
            parts.append(f"**Indicative Fee Range:** {col.indicative_fee_range} *(Confirm exact current-year branch/category fees on the official portal.)*")
        else:
            parts.append("**Fees:** Detailed fee schedule is currently **Not published** in COLLEGENTRA.")

        hostel_rows = [f for f in fees if f.hostel_fee is not None]
        if hostel_rows:
            parts.append(f"**Published Hostel Charge:** {_format_inr(hostel_rows[0].hostel_fee)}/year ({hostel_rows[0].academic_year or 'Verified schedule'}).")

        if sibling_campuses:
            parts.append(
                f"**Campus note:** Multiple campuses exist in our directory ({', '.join(sibling_campuses[:3])}). Ask about a specific city/campus if you meant another campus."
            )
    elif sub_aspect == "placements":
        if placements:
            pl_lines = []
            for p in placements[:3]:
                med = _format_inr(p.median_salary) if p.median_salary is not None else "Not published"
                avg = _format_inr(p.average_salary) if p.average_salary is not None else "Not published"
                pct = f"{p.placement_percentage:g}%" if p.placement_percentage is not None else "Not published"
                pl_lines.append(
                    f"- **Batch {p.graduating_batch or 'N/A'}** (Reported: {p.reporting_year or 'Year N/A'} · {p.verification_status}): "
                    f"Median: {med} · Average: {avg} · Placed: {pct}"
                )
            parts.append("**Published Placement Records:**\n" + "\n".join(pl_lines))
        else:
            parts.append("**Placements:** Placement statistics are **Not published / Not verified** in COLLEGENTRA for this campus yet.")
    elif sub_aspect == "scholarships":
        if scholarships:
            sch_lines = [
                f"- **{s.scholarship_name}** ({s.academic_year or 'Current cycle'}): {s.benefit_summary or 'Check official notice'}"
                for s in scholarships[:4]
            ]
            parts.append("**Available Scholarships in Database:**\n" + "\n".join(sch_lines))
        else:
            parts.append("**Scholarships:** Institution-specific scholarship tables are **Not published** yet; central NSP / state merit schemes may still apply.")
    else:
        fee_lines = _summarize_college_fees(fees, wants_cse=wants_cse)
        fee_summary = fee_lines[0].lstrip("- ") if fee_lines else (col.indicative_fee_range or "Not published")
        parts.append(f"- **Type:** {col.institution_type or 'Not published'} · **Exams:** {col.entrance_routes_summary or 'Check admissions portal'}")
        parts.append(f"- **Tuition / Fee Data:** {fee_summary}")
        if placements:
            pr = placements[0]
            med = _format_inr(pr.median_salary) if pr.median_salary is not None else "Not published"
            parts.append(
                f"- **Placements ({pr.graduating_batch or 'Latest'} · Report year: {pr.reporting_year or 'N/A'}):** "
                f"Median {med} ({pr.verification_status})"
            )
        else:
            parts.append("- **Placements:** Not published / Not verified")
        if accreds:
            parts.append("- **NIRF / Recognition:** " + "; ".join(f"{a.body_name}: {a.grade_or_status}" for a in accreds[:2]))

    if src and src.source_url:
        parts.append(f"**Source:** [{src.source_title or 'Official Reference'}]({src.source_url})")
    elif col.official_website:
        parts.append(f"**Official Website:** [{col.college_name}]({col.official_website})")

    return {
        "answer": "\n\n".join(parts),
        "citations": citations,
        "topic_label": col.college_name,
        "state": {
            "entity_type": "college",
            "entity_id": col.college_id,
            "entity_name": col.college_name,
            "entity_slug": col.slug,
            "last_intent": f"college_{sub_aspect}",
            "last_category": "college_comparisons",
        },
        "follow_ups": [
            f"What are placements at {col.short_name or col.college_name}?",
            f"What are fees at {col.short_name or col.college_name}?",
            "How do I select a good college?",
        ],
        "confident": True,
    }


def format_college_comparison_answer(
    left: dict[str, Any],
    right: dict[str, Any],
    *,
    topic_hint: str = "",
) -> dict[str, Any]:
    c1, c2 = left["college"], right["college"]

    def _fee_cell(b: dict[str, Any]) -> str:
        pos_fees = [f for f in b["fees"] if f.tuition_fee_annual is not None and f.tuition_fee_annual > 0]
        if pos_fees:
            vals = sorted({f.tuition_fee_annual for f in pos_fees})
            yr = pos_fees[0].academic_year or ""
            if len(vals) > 1:
                return f"₹{int(vals[0]):,} – ₹{int(vals[-1]):,}/yr ({yr})"
            return f"₹{int(vals[0]):,}/yr ({yr})"
        return b["college"].indicative_fee_range or "Not published"

    def _pl_cell(b: dict[str, Any]) -> str:
        prs = b["placements"]
        if prs and prs[0].median_salary is not None:
            return f"Median ₹{int(prs[0].median_salary):,} (Batch {prs[0].graduating_batch or 'N/A'}, {prs[0].reporting_year or 'N/A'})"
        return "Not published"

    def _sch_cell(b: dict[str, Any]) -> str:
        return f"{len(b['scholarships'])} verified scheme(s)" if b["scholarships"] else "Not published"

    focus_note = f" (Focus: {topic_hint.upper()})" if topic_hint else ""
    table = (
        f"**Direct comparison:** **{c1.college_name}** vs **{c2.college_name}**{focus_note} using verified COLLEGENTRA records:\n\n"
        f"| Criteria | {c1.short_name or c1.college_name} | {c2.short_name or c2.college_name} |\n"
        f"| --- | --- | --- |\n"
        f"| **Location** | {c1.city or '-'}, {c1.state or '-'} | {c2.city or '-'}, {c2.state or '-'} |\n"
        f"| **Tier & Status** | {c1.collegentra_tier or 'N/A'} · {c1.verification_status} | {c2.collegentra_tier or 'N/A'} · {c2.verification_status} |\n"
        f"| **Annual Tuition** | {_fee_cell(left)} | {_fee_cell(right)} |\n"
        f"| **Admission Route** | {c1.entrance_routes_summary or 'Check portal'} | {c2.entrance_routes_summary or 'Check portal'} |\n"
        f"| **Placement Median** | {_pl_cell(left)} | {_pl_cell(right)} |\n"
        f"| **Scholarships** | {_sch_cell(left)} | {_sch_cell(right)} |\n\n"
        f"**What you can explore next:** Open the full 4-college side-by-side matrix in [Compare Colleges](/compare/colleges?c1={c1.slug}&c2={c2.slug}) and confirm exact branch cutoffs on both official websites."
    )
    return {
        "answer": table,
        "citations": [
            {"label": c1.college_name, "url": f"/colleges/{c1.slug}"},
            {"label": c2.college_name, "url": f"/colleges/{c2.slug}"},
            {"label": "Side-by-Side Comparison", "url": f"/compare/colleges?c1={c1.slug}&c2={c2.slug}"},
        ],
        "topic_label": f"{c1.short_name or c1.college_name} vs {c2.short_name or c2.college_name}",
        "state": {
            "entity_type": "college",
            "entity_id": c1.college_id,
            "entity_name": f"{c1.college_name} vs {c2.college_name}",
            "entity_slug": c1.slug,
            "last_intent": "compare_colleges",
            "last_category": "college_comparisons",
        },
        "follow_ups": [
            f"What is the fee at {c1.short_name or c1.college_name}?",
            f"What is the fee at {c2.short_name or c2.college_name}?",
            "How do I select a good college?",
        ],
        "confident": True,
    }


def format_course_comparison_answer(c1: Course, c2: Course) -> dict[str, Any]:
    text = (
        f"**Direct comparison:** **{c1.course_name}** vs **{c2.course_name}**\n\n"
        f"| Feature | {c1.short_name or c1.course_name} | {c2.short_name or c2.course_name} |\n"
        f"| --- | --- | --- |\n"
        f"| **Focus** | {c1.simple_explanation} | {c2.simple_explanation} |\n"
        f"| **Core Subjects** | {c1.core_subjects} | {c2.core_subjects} |\n"
        f"| **Career Roles** | {c1.possible_roles} | {c2.possible_roles} |\n"
        f"| **Real-world Example** | {c1.real_world_example} | {c2.real_world_example} |\n\n"
        f"**What you can explore next:** Ask *\"What subjects are there?\"* or compare full syllabi on [Compare Courses](/compare/courses)."
    )
    return {
        "answer": text,
        "citations": [
            {"label": c1.course_name, "url": f"/courses/{c1.slug}"},
            {"label": c2.course_name, "url": f"/courses/{c2.slug}"},
            {"label": "Compare Courses", "url": "/compare/courses"},
        ],
        "topic_label": f"{c1.course_name} vs {c2.course_name}",
        "state": {
            "entity_type": "course",
            "entity_id": c1.course_id,
            "entity_name": f"{c1.short_name or c1.course_name} vs {c2.short_name or c2.course_name}",
            "entity_slug": c1.slug,
            "last_intent": "compare_courses",
            "last_category": "branch_specialisations",
        },
        "follow_ups": ["What entrance exams should I write?", "Compare VIT and SRM for CSE."],
        "confident": True,
    }


def format_low_confidence_answer() -> dict[str, Any]:
    return {
        "answer": HUMAN_HANDOFF_LOW_CONFIDENCE_TEXT,
        "citations": [
            {"label": "Browse 93 Colleges", "url": "/colleges"},
            {"label": "Explore Courses", "url": "/courses"},
            {"label": "Guided Discovery", "url": "/discover"},
        ],
        "topic_label": "Needs Clarification",
        "state": None,
        "follow_ups": [
            "What courses can I choose after Class 12?",
            "What entrance exams should I write?",
            "How do I select a good college?",
        ],
        "confident": False,
    }
