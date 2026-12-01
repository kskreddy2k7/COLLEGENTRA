"""COLLEGENTRA AI Guide: 3-layer RAG knowledge retrieval + grounded response synthesis."""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from models.career import Career
from models.college import College, FeeRecord, PlacementReport, Source
from models.course import CollegeCourse, Course, Degree
from models.user import ConversationSession, Message, SavedCollege, SavedCourse, StudentProfile


def _retrieve_context(
    session: Session,
    question: str,
    context_page: str = "",
    user_id: int | None = None,
    excluded_types: list[str] | None = None,
) -> dict[str, Any]:
    """Retrieve grounded records across Layer 1 (Education), Layer 2 (Colleges), Layer 3 (Student Context)."""
    q = (question or "").strip()
    tokens = [t.lower() for t in q.replace("?", " ").replace(",", " ").split() if len(t) >= 2]

    # Layer 1: Degrees, Courses, Careers
    all_degrees = list(session.execute(select(Degree)).scalars().all())
    all_courses = list(session.execute(select(Course)).scalars().all())
    all_careers = list(session.execute(select(Career)).scalars().all())

    matched_degrees = [
        d for d in all_degrees
        if any(t in (d.name + " " + d.short_name + " " + d.slug).lower() for t in tokens)
        or (context_page and d.slug in context_page.lower())
    ][:3]

    matched_courses = [
        c for c in all_courses
        if any(
            t in f"{c.course_name} {c.short_name or ''} {c.category or ''} {c.simple_explanation or ''}".lower()
            for t in tokens
        )
        or (context_page and c.slug in context_page.lower())
    ][:4]

    matched_careers = [
        car for car in all_careers
        if any(t in f"{car.title} {car.category or ''} {car.what_they_do or ''}".lower() for t in tokens)
        or (context_page and car.slug in context_page.lower())
    ][:3]

    # Layer 2: Structured SQLite College Records (never invented)
    matched_colleges: list[dict[str, Any]] = []
    if tokens:
        college_rows = list(session.execute(select(College)).scalars().all())
        excl_upper = {e.upper() for e in (excluded_types or [])}
        for col in college_rows:
            if (col.institution_type or "").upper() in excl_upper:
                continue
            haystack = f"{col.college_name} {col.state or ''} {col.city or ''} {col.slug}".lower()
            if any(t in haystack for t in tokens) or (context_page and col.slug in context_page.lower()):
                ccs = list(
                    session.execute(select(CollegeCourse).where(CollegeCourse.college_id == col.college_id)).scalars().all()
                )
                prs = list(
                    session.execute(select(PlacementReport).where(PlacementReport.college_id == col.college_id)).scalars().all()
                )
                fees = list(
                    session.execute(select(FeeRecord).where(FeeRecord.college_id == col.college_id)).scalars().all()
                )
                src = session.get(Source, col.source_id) if col.source_id else None
                matched_colleges.append(
                    {
                        "college": col,
                        "courses": ccs[:6],
                        "placements": prs[:2],
                        "fees": fees[:3],
                        "source": src,
                    }
                )
                if len(matched_colleges) >= 3:
                    break

    # Layer 3: Student context (anonymized: no email/name sent externally)
    student_ctx: dict[str, Any] = {}
    if user_id is not None:
        prof = session.execute(select(StudentProfile).where(StudentProfile.user_id == user_id)).scalar_one_or_none()
        if prof:
            student_ctx = {
                "education_stage": prof.education_stage,
                "preferred_study_area": prof.preferred_study_area,
                "preferred_state": prof.preferred_state,
                "budget_max_annual": prof.budget_max_annual,
                "entrance_situation": prof.entrance_situation,
                "priority_focus": prof.priority_focus,
            }
        saved_c = session.execute(
            select(Course.course_name)
            .join(SavedCourse, SavedCourse.course_id == Course.course_id)
            .where(SavedCourse.user_id == user_id)
        ).scalars().all()
        saved_col = session.execute(
            select(College.college_name)
            .join(SavedCollege, SavedCollege.college_id == College.college_id)
            .where(SavedCollege.user_id == user_id)
        ).scalars().all()
        if saved_c:
            student_ctx["saved_courses"] = list(saved_c)
        if saved_col:
            student_ctx["saved_colleges"] = list(saved_col)

    return {
        "degrees": matched_degrees,
        "courses": matched_courses,
        "careers": matched_careers,
        "colleges": matched_colleges,
        "student_context": student_ctx,
        "total_colleges_in_db": session.execute(select(College.college_id)).scalars().all().__len__(),
    }


def _synthesize_grounded_local_answer(question: str, ctx: dict[str, Any], context_page: str) -> tuple[str, list[dict[str, str]]]:
    """Generate a clear, helpful, strictly factual reply without inventing missing numbers."""
    parts: list[str] = []
    citations: list[dict[str, str]] = []
    q_lower = question.lower()

    if ctx["degrees"]:
        d = ctx["degrees"][0]
        parts.append(
            f"**{d.name} ({d.short_name})**: {d.simple_explanation}\n"
            f"- **Typical duration:** {d.typical_duration} ({d.duration_varies_note})\n"
            f"- **Eligibility:** {d.eligibility_summary}\n"
            f"- **What you study:** {d.what_it_teaches}"
        )
        citations.append({"label": d.name, "url": f"/degrees/{d.slug}"})

    if ctx["courses"]:
        for c in ctx["courses"][:2]:
            parts.append(
                f"**{c.course_name} ({c.short_name}) — {c.degree_label}**: {c.simple_explanation}\n"
                f"- **Real-world example:** {c.real_world_example}\n"
                f"- **Core subjects:** {c.core_subjects}\n"
                f"- **Possible roles:** {c.possible_roles}"
            )
            citations.append({"label": c.course_name, "url": f"/courses/{c.slug}"})

    if ctx["careers"]:
        car = ctx["careers"][0]
        parts.append(
            f"**Career — {car.title}**: {car.what_they_do}\n"
            f"- **Typical daily work:** {car.daily_responsibilities}\n"
            f"- **Tools used:** {car.tools_and_tech}\n"
            f"- **Note:** No single degree guarantees a job; building practical skills and projects matters."
        )
        citations.append({"label": car.title, "url": f"/careers/{car.slug}"})

    if ctx["colleges"]:
        for item in ctx["colleges"]:
            col = item["college"]
            fees_text = (
                f"₹{int(item['fees'][0].tuition_fee_annual):,}/year"
                if item["fees"] and item["fees"][0].tuition_fee_annual is not None
                else "Not published"
            )
            if item["placements"]:
                pr = item["placements"][0]
                pl_text = (
                    f"Median ₹{int(pr.median_salary):,} (Batch: {pr.graduating_batch or 'Not published'}, "
                    f"Report year: {pr.reporting_year or 'Not published'}, Status: {pr.verification_status})"
                    if pr.median_salary is not None
                    else f"Median salary: Not published (Status: {pr.verification_status})"
                )
            else:
                pl_text = "Placement figures: Not published / Not verified"
            src_label = item["source"].source_title if item["source"] else "Source not attached"
            parts.append(
                f"**College Record — {col.college_name}** ({col.city or 'City not published'}, {col.state or 'State not published'})\n"
                f"- **Type:** {col.institution_type or 'Not published'} · {col.management_type or 'Not published'}\n"
                f"- **Verification status:** {col.verification_status}\n"
                f"- **Tuition fee:** {fees_text}\n"
                f"- **Placements:** {pl_text}\n"
                f"- **Source:** {src_label}"
            )
            citations.append({"label": col.college_name, "url": f"/colleges/{col.slug}"})
    elif any(w in q_lower for w in ("college", "fee", "placement", "package", "cutoff", "rank", "seat")):
        if ctx["total_colleges_in_db"] == 0:
            parts.append(
                "**College & fee records are currently empty in the runtime database.** "
                "COLLEGENTRA never fabricates college fees, cutoffs, or placement packages. "
                "Once your verified `data/collegentra_master.xlsx` workbook is synced (`python sync_excel.py`), "
                "I will answer using only those verified records and cite their source."
            )
        else:
            parts.append(
                "I could not find a matching verified college record for that exact query in SQLite. "
                "For any unlisted college, fees, cutoffs, and placement statistics are marked **Not published / Not verified**."
            )
        citations.append({"label": "Browse College Directory", "url": "/colleges"})

    if not parts:
        # Helpful starting orientation
        parts.append(
            "I'm the **COLLEGENTRA AI Guide**. I can help you:\n"
            "1. Understand degrees like **B.Tech, B.E., B.Sc, BCA, BBA, B.Com, B.Arch, B.Des, or Diploma** in plain words.\n"
            "2. Explore engineering & non-engineering courses (from **CSE & ECE** to **Mechanical, Civil, Biotech, or Design**) without pressure.\n"
            "3. Understand **EAPCET, JEE, CUET, state counselling, and merit admission routes** without false guarantees.\n"
            "4. Look up **verified college records** once imported from your Excel workbook."
        )
        if context_page:
            parts.append(f"_Current context:_ `{context_page}`")
        citations.extend(
            [
                {"label": "Understand Degrees", "url": "/degrees"},
                {"label": "Explore Courses", "url": "/courses"},
                {"label": "Guided Discovery", "url": "/discover"},
            ]
        )

    if ctx["student_context"]:
        sc = ctx["student_context"]
        notes = []
        if sc.get("preferred_state"):
            notes.append(f"preferred state: {sc['preferred_state']}")
        if sc.get("budget_max_annual"):
            notes.append(f"budget cap: ₹{int(sc['budget_max_annual']):,}/yr")
        if sc.get("saved_courses"):
            notes.append(f"saved courses: {', '.join(sc['saved_courses'][:3])}")
        if notes:
            parts.append(f"_Personalized with your My Future context ({'; '.join(notes)})._")

    return "\n\n".join(parts), citations


def _try_external_ai(
    question: str,
    ctx: dict[str, Any],
    provider: str,
    api_key: str,
    model_name: str,
) -> str | None:
    """Optionally call Gemini or OpenAI with strict anti-fabrication RAG grounding."""
    if not provider or not api_key:
        return None

    context_blob = {
        "degrees": [{"name": d.name, "duration": d.typical_duration, "explanation": d.simple_explanation} for d in ctx["degrees"]],
        "courses": [{"name": c.course_name, "subjects": c.core_subjects, "explanation": c.simple_explanation} for c in ctx["courses"]],
        "careers": [{"title": car.title, "what_they_do": car.what_they_do} for car in ctx["careers"]],
        "colleges": [
            {
                "name": item["college"].college_name,
                "state": item["college"].state,
                "verification_status": item["college"].verification_status,
                "fees": [f.tuition_fee_annual for f in item["fees"]],
                "placements": [
                    {
                        "median": p.median_salary,
                        "average": p.average_salary,
                        "highest": p.highest_salary,
                        "reporting_year": p.reporting_year,
                        "batch": p.graduating_batch,
                    }
                    for p in item["placements"]
                ],
            }
            for item in ctx["colleges"]
        ],
        "student_preferences_anonymized": ctx["student_context"],
    }

    system_prompt = (
        "You are COLLEGENTRA AI Guide, a kind, beginner-friendly Indian education counsellor. "
        "CRITICAL RULES: Never invent college fees, placement packages, admission rules, rankings, or eligibility. "
        "Only cite college figures present in the JSON context below; if missing, state clearly that it is Not published / Not verified. "
        "Never shame students about ranks or marks, and never push CSE over other branches.\n"
        f"GROUNDED CONTEXT:\n{json.dumps(context_blob, ensure_ascii=False)}"
    )

    try:
        if provider == "gemini":
            from google import genai  # type: ignore

            client = genai.Client(api_key=api_key)
            resp = client.models.generate_content(
                model=model_name or "gemini-2.5-flash",
                contents=f"{system_prompt}\n\nStudent Question: {question}",
            )
            return getattr(resp, "text", None)
        if provider == "openai":
            from openai import OpenAI  # type: ignore

            client = OpenAI(api_key=api_key)
            resp = client.chat.completions.create(
                model=model_name or "gpt-4o-mini",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": question},
                ],
                temperature=0.3,
            )
            return resp.choices[0].message.content
    except Exception:
        return None
    return None


def ask_ai_guide(
    session: Session,
    question: str,
    session_id: str | None = None,
    context_page: str = "",
    user_id: int | None = None,
    excluded_types: list[str] | None = None,
    ai_provider: str = "",
    ai_api_key: str = "",
    ai_model: str = "",
) -> dict[str, Any]:
    """Process a student's question, persist conversation history, and return grounded answer + citations."""
    sid = session_id or uuid.uuid4().hex
    conv = session.get(ConversationSession, sid)
    if not conv:
        conv = ConversationSession(
            session_id=sid,
            user_id=user_id,
            context_page=context_page,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        session.add(conv)
        session.flush()

    now = datetime.now(timezone.utc).isoformat()
    session.add(Message(session_id=sid, sender="user", content=question, created_at=now))

    ctx = _retrieve_context(
        session=session,
        question=question,
        context_page=context_page,
        user_id=user_id,
        excluded_types=excluded_types,
    )

    answer_text = _try_external_ai(question, ctx, ai_provider, ai_api_key, ai_model)
    mode = "external_llm_rag" if answer_text else "grounded_local_rag"
    local_text, citations = _synthesize_grounded_local_answer(question, ctx, context_page)
    if not answer_text:
        answer_text = local_text

    session.add(
        Message(
            session_id=sid,
            sender="assistant",
            content=answer_text,
            citations_json=json.dumps(citations),
            created_at=datetime.now(timezone.utc).isoformat(),
        )
    )
    session.commit()

    return {
        "session_id": sid,
        "mode": mode,
        "answer": answer_text,
        "citations": citations,
    }
