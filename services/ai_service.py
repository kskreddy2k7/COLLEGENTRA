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
from services.support_service import OFFICIAL_INSTAGRAM_URL, build_support_mailto

HUMAN_HANDOFF_LOW_CONFIDENCE_TEXT = (
    "I don't have enough verified information to answer that confidently. "
    "But you don't have to stop here. You can contact the COLLEGENTRA team for further clarification."
)

HUMAN_HANDOFF_TRIGGERS = (
    "don't understand",
    "do not understand",
    "more clarification",
    "need clarification",
    "someone help",
    "human help",
    "talk to a human",
    "contact team",
    "contact the team",
    "not useful",
    "not helpful",
    "incorrect information",
    "wrong information",
)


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
    if user_id is not None and isinstance(user_id, int):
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


def _synthesize_grounded_local_answer(
    question: str, ctx: dict[str, Any], context_page: str
) -> tuple[str, list[dict[str, str]], bool]:
    """Generate a clear, helpful, strictly factual reply without inventing missing numbers."""
    parts: list[str] = []
    citations: list[dict[str, str]] = []
    q_lower = question.lower()
    confident = True

    if ctx["degrees"]:
        for d in ctx["degrees"][:2]:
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
        if "compare" in q_lower and "college" in q_lower:
            parts.append(
                "**How to compare colleges fairly on COLLEGENTRA:**\n"
                "1. Compare up to 4 colleges side by side in the **Compare Colleges** tool.\n"
                "2. Check official tuition fees separately from indicative fee estimates.\n"
                "3. Verify accreditation (NAAC/NBA), university affiliation, entrance exams, hostel support, and published sources rather than relying on one number."
            )
            citations.append({"label": "Compare Colleges", "url": "/compare/colleges"})
        elif "before choosing" in q_lower or "check" in q_lower:
            parts.append(
                "**What to check before choosing a college:**\n"
                "1. Recognition & accreditation (UGC, AICTE, NAAC, NBA).\n"
                "2. Total annual tuition + hostel fee and scholarship eligibility.\n"
                "3. Exact courses/specialisations offered and official admission route.\n"
                "4. Always confirm current-year fees and counselling rules on the college's official portal."
            )
            citations.append({"label": "Browse College Directory", "url": "/colleges"})
        elif ctx["total_colleges_in_db"] == 0:
            confident = False
            parts.append(HUMAN_HANDOFF_LOW_CONFIDENCE_TEXT)
            citations.append({"label": "Browse College Directory", "url": "/colleges"})
        else:
            confident = False
            parts.append(HUMAN_HANDOFF_LOW_CONFIDENCE_TEXT)
            citations.append({"label": "Browse College Directory", "url": "/colleges"})

    if not parts:
        # Built-in foundational beginner concept guides before marking unknown
        if any(w in q_lower for w in ("counselling", "counseling", "allotment", "choice filling")):
            parts.append(
                "**What is Counselling?** Counselling is the official online seat-allotment process run by a state higher-education body or university after an entrance exam. "
                "You register on the official portal, verify your documents, fill in your preferred colleges/branches in order, and receive a seat allotment based on rank, category, and availability."
            )
            citations.append({"label": "Admissions & Counselling", "url": "/admissions"})
        elif any(w in q_lower for w in ("entrance exam", "eapcet", "jee", "cuet", "kcet", "bitsat")):
            parts.append(
                "**What is an Entrance Examination?** An entrance test (such as EAPCET, JEE Main, CUET, KCET, or university exams like BITSAT/VITEEE) is an admission test used to qualify for specific degrees or state counselling. "
                "If you did not take an entrance exam, many colleges also admit through Class 12 merit or university portals."
            )
            citations.append({"label": "Admissions & Entrance Exams", "url": "/admissions"})
        elif any(w in q_lower for w in ("after class 12", "after 12th", "which courses")):
            parts.append(
                "**Courses available after Class 12 (non-medical):** You can explore Engineering & Computing (B.Tech/B.E., BCA, B.Sc CS), Pure Sciences (B.Sc), Business & Commerce (BBA, B.Com), Design & Architecture (B.Des, B.Arch), Law (BA LLB / BBA LLB), Media, Hospitality, Agriculture, and Diplomas."
            )
            citations.extend([
                {"label": "Understand Degrees", "url": "/degrees"},
                {"label": "Explore Courses", "url": "/courses"},
            ])
        else:
            confident = False
            parts.append(HUMAN_HANDOFF_LOW_CONFIDENCE_TEXT)
            citations.extend([
                {"label": "Understand Degrees", "url": "/degrees"},
                {"label": "Explore Courses", "url": "/courses"},
                {"label": "Guided Discovery", "url": "/discover"},
            ])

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

    return "\n\n".join(parts), citations, confident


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

    from urllib.parse import quote

    q_lower = question.lower()
    user_requested_human = any(phrase in q_lower for phrase in HUMAN_HANDOFF_TRIGGERS)

    # Carry forward the previous user question if current prompt is a short frustration phrase
    carried_question = question
    if user_requested_human:
        prev_msgs = list(
            session.execute(
                select(Message)
                .where(Message.session_id == sid, Message.sender == "user")
                .order_by(Message.message_id.desc())
                .limit(1)
            )
            .scalars()
            .all()
        )
        if prev_msgs and prev_msgs[0].content:
            carried_question = f"{prev_msgs[0].content} (Follow-up: {question})"

    now = datetime.now(timezone.utc).isoformat()
    session.add(Message(session_id=sid, sender="user", content=question, created_at=now))

    ctx = _retrieve_context(
        session=session,
        question=question,
        context_page=context_page,
        user_id=user_id,
        excluded_types=excluded_types,
    )

    answer_text = None if user_requested_human else _try_external_ai(question, ctx, ai_provider, ai_api_key, ai_model)
    mode = "external_llm_rag" if answer_text else "grounded_local_rag"
    local_text, citations, confident = _synthesize_grounded_local_answer(question, ctx, context_page)

    if user_requested_human:
        if "incorrect" in q_lower or "wrong" in q_lower:
            answer_text = (
                "Thank you for flagging that. We want every detail on COLLEGENTRA to be accurate and verified. "
                "You can send this directly to our team below without rewriting your question."
            )
        else:
            answer_text = (
                "No problem at all — education terms and options can feel confusing at first. "
                "You can contact the COLLEGENTRA team directly using the options below, and we've carried your question forward for you."
            )
    elif not answer_text:
        answer_text = local_text

    show_handoff = bool(user_requested_human or (mode == "grounded_local_rag" and not confident))
    page_label = context_page or "AI Guide"
    category_hint = "Incorrect Information" if ("incorrect" in q_lower or "wrong" in q_lower) else "General Question"
    support_url = f"/support?page={quote(page_label)}&category={quote(category_hint)}&q={quote(carried_question[:500])}"
    mailto_url = build_support_mailto(question=carried_question[:500], page_name=page_label)

    human_handoff = {
        "show": show_handoff,
        "reason": "user_requested" if user_requested_human else ("low_confidence" if not confident else ""),
        "message": HUMAN_HANDOFF_LOW_CONFIDENCE_TEXT if not confident else "",
        "support_url": support_url,
        "mailto_url": mailto_url,
        "instagram_url": OFFICIAL_INSTAGRAM_URL,
        "prefilled_question": carried_question[:500],
    }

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
        "human_handoff": human_handoff,
    }
