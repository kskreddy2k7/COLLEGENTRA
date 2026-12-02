"""COLLEGENTRA AI Guide orchestrator backed by local SQLite FTS5 & modular educational guide services."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

from sqlalchemy.orm import Session

from services.guide_content_service import get_context_suggestions, get_kb_by_id
from services.guide_context_service import (
    get_last_user_question,
    get_or_create_session,
    load_session_state,
    record_turn,
    save_session_state,
)
from services.guide_intent_service import detect_intent
from services.guide_response_service import (
    HUMAN_HANDOFF_LOW_CONFIDENCE_TEXT,
    format_career_answer,
    format_college_answer,
    format_college_comparison_answer,
    format_course_answer,
    format_course_comparison_answer,
    format_degree_answer,
    format_follow_up_answer,
    format_low_confidence_answer,
    render_safe_markdown,
)
from services.guide_retrieval_service import (
    find_best_career,
    find_best_courses,
    find_best_degree,
    find_matching_colleges,
    find_single_college_by_fragment,
    get_anonymized_student_context,
    search_local_kb,
)
from services.support_service import OFFICIAL_INSTAGRAM_URL, build_support_mailto

UNLISTED_INSTITUTION_PATTERN = re.compile(
    r"\b(?:[A-Z][a-zA-Z0-9&.-]*\s+){0,3}(?:University|Institute|College|Academy|School)\b"
)


def _kb_payload(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "answer": entry["answer_markdown"],
        "citations": list(entry.get("citations", [])),
        "topic_label": entry.get("title", "Educational Guide"),
        "state": {
            "entity_type": "topic",
            "entity_id": entry.get("id"),
            "entity_name": entry.get("title"),
            "entity_slug": None,
            "last_intent": "kb_answer",
            "last_category": entry.get("category"),
        },
        "follow_ups": list(entry.get("follow_up_topics", [])),
        "confident": True,
    }


def _looks_like_specific_institution_query(raw_question: str, tokens: list[str]) -> bool:
    """Detect whether the user asked about a specific named institution not in our curated directory."""
    if UNLISTED_INSTITUTION_PATTERN.search(raw_question or ""):
        return True
    # Also detect specific year fee lookups for unrecognized tokens (e.g. '2029 fee for xyz college')
    has_year = any(re.fullmatch(r"20\d{2}", t) for t in tokens)
    has_inst_word = any(w in (raw_question or "").lower() for w in ("university", "college", "institute"))
    return bool(has_year and has_inst_word)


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
    reset_session: bool = False,
) -> dict[str, Any]:
    """Resolve student question locally without requiring any external/paid AI API key."""
    conv = get_or_create_session(
        session,
        session_id=session_id,
        user_id=user_id,
        context_page=context_page,
        reset=reset_session,
    )
    prev_state = {} if reset_session else load_session_state(conv)
    intent_res = detect_intent(question, context_state=prev_state)

    carried_question = question
    if intent_res.intent == "human_handoff":
        prev_q = get_last_user_question(session, conv.session_id)
        if prev_q:
            carried_question = f"{prev_q} (Follow-up: {question})"

    payload: dict[str, Any] | None = None
    user_requested_human = False

    # 1. Greetings
    if intent_res.intent == "greeting":
        greet = get_kb_by_id("KB-GREET-HELLO")
        payload = {
            "answer": greet["answer_markdown"] if greet else "Hi! 👋 Welcome to COLLEGENTRA. What would you like to explore today?",
            "citations": greet.get("citations", []) if greet else [],
            "topic_label": "Welcome",
            "state": prev_state,
            "follow_ups": greet.get("follow_up_topics", []) if greet else [],
            "confident": True,
        }

    # 2. Polite thanks
    elif intent_res.intent == "thanks":
        thanks = get_kb_by_id("KB-GREET-THANKS")
        payload = {
            "answer": thanks["answer_markdown"] if thanks else "You're welcome! 😊 Feel free to ask anytime.",
            "citations": thanks.get("citations", []) if thanks else [],
            "topic_label": "Happy to Help",
            "state": prev_state,
            "follow_ups": thanks.get("follow_up_topics", []) if thanks else [],
            "confident": True,
        }

    # 3. Explicit human handoff / issue report
    elif intent_res.intent == "human_handoff":
        user_requested_human = True
        q_low = question.lower()
        msg = (
            "Thank you for flagging that. We want every detail on COLLEGENTRA to be accurate and verified. "
            "You can send this directly to our team below without rewriting your question."
            if ("incorrect" in q_low or "wrong" in q_low)
            else "No problem at all — education terms and options can feel confusing at first. "
            "You can contact the COLLEGENTRA team directly using the options below, and we've carried your question forward for you."
        )
        payload = {
            "answer": msg,
            "citations": [],
            "topic_label": "Team Support",
            "state": prev_state,
            "follow_ups": [],
            "confident": True,
        }

    # 4. Contextual follow-up ("What subjects are there?", "What about jobs?", "What about fees?")
    elif intent_res.intent == "follow_up" and intent_res.follow_up_aspect:
        payload = format_follow_up_answer(session, intent_res.follow_up_aspect, prev_state)

    # 5. Comparisons ("Compare VIT and SRM", "Difference between B.Tech and B.Sc.", "CSE vs AI & ML")
    elif intent_res.intent == "compare" and intent_res.compare_pair:
        left_frag, right_frag = intent_res.compare_pair
        c_left = find_single_college_by_fragment(session, left_frag, excluded_types=excluded_types)
        c_right = find_single_college_by_fragment(session, right_frag, excluded_types=excluded_types)
        if c_left and c_right and c_left["college"].college_id != c_right["college"].college_id:
            topic_hint = "CSE" if "cse" in intent_res.tokens else ""
            payload = format_college_comparison_answer(c_left, c_right, topic_hint=topic_hint)
        else:
            kb_hit, _ = search_local_kb(session, intent_res.normalized_text, intent_res.tokens)
            if kb_hit and kb_hit.get("category") in {"degree_explanations", "branch_specialisations", "college_comparisons"}:
                payload = _kb_payload(kb_hit)
            else:
                course_pair = find_best_courses(session, intent_res.normalized_text, intent_res.tokens, limit=2)
                if len(course_pair) == 2:
                    payload = format_course_comparison_answer(course_pair[0], course_pair[1])

    # 6. Decision guidance ("Which course should I choose?")
    elif intent_res.intent == "which_course":
        entry = get_kb_by_id("KB-WHICH-COURSE-CHOOSE")
        if entry:
            payload = _kb_payload(entry)

    # 7. Focused Retrieval Pipeline (specific Colleges -> single Degree / Course / Career -> Curated KB -> Honest Fallback)
    if payload is None:
        matched_colleges, siblings = find_matching_colleges(
            session,
            intent_res.normalized_text,
            intent_res.tokens,
            excluded_types=excluded_types,
            context_page=context_page,
            limit=2,
        )
        if matched_colleges:
            payload = format_college_answer(
                matched_colleges[0],
                sub_aspect=intent_res.sub_aspect,
                tokens=intent_res.tokens,
                sibling_campuses=siblings,
            )
        elif _looks_like_specific_institution_query(question, intent_res.tokens):
            payload = format_low_confidence_answer()
        else:
            # Check strong phrase match in curated KB before individual Degree/Course lookup
            kb_hit, kb_related = search_local_kb(session, intent_res.normalized_text, intent_res.tokens)
            phrase_exact = bool(
                kb_hit and any(ph in intent_res.normalized_text for ph in [re.sub(r"[^a-z0-9\s]+", " ", p.lower()).strip() for p in kb_hit.get("phrases", [])])
            )
            if phrase_exact and kb_hit:
                payload = _kb_payload(kb_hit)
            else:
                courses = find_best_courses(session, intent_res.normalized_text, intent_res.tokens, limit=1)
                degree = find_best_degree(session, intent_res.normalized_text, intent_res.tokens)

                # "What is B.Tech CSE?" picks Course; "What is B.Tech?" picks Degree cleanly without dumping all courses
                if courses and any(w in intent_res.tokens for w in ("cse", "aiml", "aids", "ece", "eee", "mechanical", "civil", "vlsi", "robotics", "biotech", "aerospace")) or (courses and not degree):
                    payload = format_course_answer(courses[0])
                elif degree:
                    payload = format_degree_answer(degree)
                else:
                    career = find_best_career(session, intent_res.normalized_text, intent_res.tokens)
                    if kb_hit and career:
                        payload = _kb_payload(kb_hit) if "package" in intent_res.normalized_text or "choose" in intent_res.normalized_text else format_career_answer(career)
                    elif kb_hit:
                        payload = _kb_payload(kb_hit)
                    elif career:
                        payload = format_career_answer(career)
                    else:
                        payload = format_low_confidence_answer()

    # Optional non-PII personalization footer ONLY for exploratory non-greeting educational answers
    answer_text = payload["answer"]
    if user_id and intent_res.intent not in {"greeting", "thanks", "human_handoff"} and payload.get("confident", True):
        sc = get_anonymized_student_context(session, user_id)
        notes = []
        if sc.get("preferred_state"):
            notes.append(f"preferred state: {sc['preferred_state']}")
        if sc.get("budget_max_annual"):
            notes.append(f"budget target: ₹{int(sc['budget_max_annual']):,}/yr")
        if notes:
            answer_text = f"{answer_text}\n\n*Tailored for your My Future preferences ({'; '.join(notes)}).*"

    citations = payload.get("citations", [])
    confident = bool(payload.get("confident", True))
    if isinstance(payload.get("state"), dict):
        save_session_state(conv, payload["state"])

    record_turn(
        session,
        conv=conv,
        user_text=question,
        assistant_text=answer_text,
        citations=citations,
    )

    show_handoff = bool(user_requested_human or not confident)
    page_label = context_page or "AI Guide"
    category_hint = "Incorrect Information" if ("incorrect" in question.lower() or "wrong" in question.lower()) else "General Question"
    support_url = f"/support?page={quote(page_label)}&category={quote(category_hint)}&q={quote(carried_question[:500])}"
    mailto_url = build_support_mailto(question=carried_question[:500], page_name=page_label)

    return {
        "session_id": conv.session_id,
        "mode": "local_knowledge_guide",
        "answer": answer_text,
        "answer_html": render_safe_markdown(answer_text),
        "topic_label": payload.get("topic_label", "Educational Guide"),
        "citations": citations,
        "suggested_questions": get_context_suggestions(
            context_page=context_page,
            follow_ups=payload.get("follow_ups"),
        ),
        "human_handoff": {
            "show": show_handoff,
            "reason": "user_requested" if user_requested_human else ("low_confidence" if not confident else ""),
            "message": HUMAN_HANDOFF_LOW_CONFIDENCE_TEXT if not confident else "",
            "support_url": support_url,
            "mailto_url": mailto_url,
            "instagram_url": OFFICIAL_INSTAGRAM_URL,
            "prefilled_question": carried_question[:500],
        },
    }
