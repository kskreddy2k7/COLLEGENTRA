"""Weighted local retrieval + SQLite FTS5 search across colleges, courses, degrees, careers, and curated FAQs."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from models.career import Career
from models.college import (
    Accreditation,
    AdmissionRoute,
    Campus,
    College,
    FeeRecord,
    PlacementReport,
    Scholarship,
    Source,
)
from models.course import CollegeCourse, Course, Degree
from models.user import SavedCollege, SavedCourse, StudentProfile
from services.guide_content_service import ensure_kb_fts_indexed, load_kb_entries
from services.guide_intent_service import extract_significant_tokens, normalize_question

GENERIC_INSTITUTION_WORDS = {
    "college", "colleges", "university", "universities", "institute", "institutes",
    "technology", "engineering", "science", "arts", "commerce", "management",
    "school", "academy", "group", "campus", "campuses", "india", "indian",
    "deemed", "private", "autonomous", "state", "fees", "fee", "tuition",
    "hostel", "placement", "placements", "package", "packages", "salary",
    "cutoff", "rank", "nirf", "scholarship", "scholarships", "admission",
    "admissions", "counselling", "counseling", "exam", "exams", "course",
    "courses", "degree", "degrees", "branch", "branches", "compare", "comparison",
    "best", "good", "top", "select", "choose", "difference", "between",
    "cse", "ece", "eee", "aiml", "aids", "btech", "bsc", "bba", "bcom", "bca",
    "data", "official", "website", "list", "check", "what", "which", "how",
}

COLLEGE_BRAND_ALIASES: dict[str, tuple[str, ...]] = {
    "vit": ("vellore institute of technology", "vit"),
    "srm": ("s.r.m.", "srmist", "srm university"),
    "srmist": ("s.r.m.", "srmist"),
    "bits": ("bits pilani", "birla institute of technology and science"),
    "pes": ("pes university", "pesu"),
    "pesu": ("pes university",),
    "rvce": ("r.v. college of engineering", "rv college of engineering"),
    "bmsce": ("b.m.s. college of engineering", "bms college of engineering"),
    "msrit": ("m.s. ramaiah institute of technology", "ramaiah"),
    "cbit": ("chaitanya bharathi institute of technology", "cbit"),
    "vasavi": ("vasavi college of engineering",),
    "manipal": ("manipal institute of technology", "manipal academy"),
    "mit": ("manipal institute of technology",),
    "amrita": ("amrita vishwa vidyapeetham", "amrita"),
    "thapar": ("thapar institute of engineering",),
    "daiict": ("dhirubhai ambani institute", "da-iict"),
    "iiit": ("international institute of information technology",),
    "sastra": ("sastra",),
    "psg": ("psg college",),
    "ssn": ("ssn college of engineering",),
    "coep": ("coep technological", "college of engineering pune"),
    "vjti": ("veermata jijabai technological", "vjti"),
    "pict": ("pune institute of computer technology", "pict"),
    "dtu": ("delhi technological university", "dtu"),
    "nsut": ("netaji subhas university", "nsut"),
    "jadavpur": ("jadavpur university",),
    "upes": ("upes",),
    "lpu": ("lovely professional university", "lpu"),
    "kl": ("kl university", "koneru lakshmaiah"),
    "gitam": ("gitam",),
    "bennett": ("bennett university",),
    "ashoka": ("ashoka university",),
    "shiv": ("shiv nadar university",),
    "Christ": ("christ university",),
    "christ": ("christ university",),
    "symbiosis": ("symbiosis",),
    "nmims": ("nmims",),
    "jain": ("jain university", "jain (deemed"),
}

DEGREE_ALIAS_MAP: dict[str, str] = {
    "btech": "btech",
    "be": "be",
    "bsc": "bsc",
    "bca": "bca",
    "bba": "bba",
    "bcom": "bcom",
    "barch": "barch",
    "bplan": "bplan",
    "bdes": "bdes",
    "diploma": "diploma",
    "ba": "ba",
    "llb": "integrated-llb",
    "bms": "bms",
    "bjmc": "bjmc",
    "bhm": "bhm",
    "bed": "integrated-bed",
}

COURSE_ALIAS_MAP: dict[str, str] = {
    "cse": "CRS-CSE",
    "computer science": "CRS-CSE",
    "it": "CRS-IT",
    "information technology": "CRS-IT",
    "aiml": "CRS-AIML",
    "artificial intelligence": "CRS-AIML",
    "machine learning": "CRS-AIML",
    "aids": "CRS-AIDS",
    "data science": "CRS-DS",
    "cyber security": "CRS-CYBER",
    "cybersecurity": "CRS-CYBER",
    "iot": "CRS-IOT",
    "software engineering": "CRS-SE",
    "ece": "CRS-ECE",
    "electronics communication": "CRS-ECE",
    "eee": "CRS-EEE",
    "electrical electronics": "CRS-EEE",
    "electrical engineering": "CRS-EE",
    "vlsi": "CRS-VLSI",
    "embedded": "CRS-EMB",
    "mechanical": "CRS-MECH",
    "mechatronics": "CRS-MECHATRONICS",
    "automobile": "CRS-AUTO",
    "robotics": "CRS-ROBOTICS",
    "civil": "CRS-CIVIL",
    "chemical": "CRS-CHEM",
    "aerospace": "CRS-AERO",
    "aeronautical": "CRS-AERONAUTICAL",
    "biotechnology": "CRS-BIOTECH",
}


def _whole_word_hit(word: str, haystack_norm: str) -> bool:
    if not word:
        return False
    return bool(re.search(rf"\b{re.escape(word)}\b", haystack_norm))


def _college_bundle(session: Session, col: College) -> dict[str, Any]:
    campuses = list(session.execute(select(Campus).where(Campus.college_id == col.college_id)).scalars().all())
    ccs = list(session.execute(select(CollegeCourse).where(CollegeCourse.college_id == col.college_id)).scalars().all())
    prs = list(session.execute(select(PlacementReport).where(PlacementReport.college_id == col.college_id)).scalars().all())
    fees = list(session.execute(select(FeeRecord).where(FeeRecord.college_id == col.college_id)).scalars().all())
    scholarships = list(session.execute(select(Scholarship).where(Scholarship.college_id == col.college_id)).scalars().all())
    routes = list(session.execute(select(AdmissionRoute).where(AdmissionRoute.college_id == col.college_id)).scalars().all())
    accreds = list(session.execute(select(Accreditation).where(Accreditation.college_id == col.college_id)).scalars().all())
    src = session.get(Source, col.source_id) if col.source_id else None
    return {
        "college": col,
        "campuses": campuses,
        "courses": ccs,
        "placements": prs,
        "fees": fees,
        "scholarships": scholarships,
        "routes": routes,
        "accreditations": accreds,
        "source": src,
    }


def _score_college(col: College, norm_text: str, candidate_tokens: list[str], context_page: str = "") -> float:
    """Strictly score a college using whole-word name/alias/city matching (no accidental substring hits)."""
    name_norm = normalize_question(col.college_name or "")
    short_norm = normalize_question(col.short_name or "")
    slug_norm = (col.slug or "").lower().replace("-", " ")
    city_norm = normalize_question(col.city or "")
    score = 0.0

    if context_page and col.slug and col.slug in context_page.lower():
        score += 12.0

    # Alias lookup for compact university brands ("vit", "srm", "bits", "pes", "vasavi")
    for tok in candidate_tokens:
        aliases = COLLEGE_BRAND_ALIASES.get(tok)
        if aliases:
            for al in aliases:
                if al in (col.college_name or "").lower() or _whole_word_hit(normalize_question(al), name_norm) or _whole_word_hit(normalize_question(al), short_norm):
                    score += 14.0
                    break
        if _whole_word_hit(tok, name_norm):
            score += 9.0 if len(tok) >= 4 else 6.0
        elif tok == "srm" and "srmist" in name_norm:
            score += 7.0
        elif short_norm and _whole_word_hit(tok, short_norm):
            score += 10.0
        elif _whole_word_hit(tok, slug_norm):
            score += 6.0

    # Campus / city tie-breaker when brand already matched (e.g. VIT Chennai vs Vellore, BITS Goa vs Pilani)
    if score >= 8.0 and city_norm:
        for ct in candidate_tokens:
            if len(ct) >= 3 and _whole_word_hit(ct, city_norm):
                score += 6.0
        # Slight priority boost for Vellore / Pilani / Kattankulathur flagship campuses when unspecified
        if any(flag in name_norm for flag in ("vellore campus", "vit vellore", "pilani campus", "kattankulathur")):
            score += 2.5
    return score


def find_matching_colleges(
    session: Session,
    norm_text: str,
    tokens: list[str],
    *,
    excluded_types: list[str] | None = None,
    context_page: str = "",
    limit: int = 3,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Return strictly matched college bundles and any same-brand sibling campus names."""
    candidate_tokens = [t for t in tokens if t not in GENERIC_INSTITUTION_WORDS and (len(t) >= 3 or t in COLLEGE_BRAND_ALIASES)]
    if not candidate_tokens and not (context_page and "/colleges/" in context_page.lower()):
        return [], []

    excl_upper = {e.upper() for e in (excluded_types or [])}
    colleges = list(session.execute(select(College)).scalars().all())
    scored: list[tuple[float, College]] = []
    for col in colleges:
        if (col.institution_type or "").upper() in excl_upper:
            continue
        sc = _score_college(col, norm_text, candidate_tokens, context_page=context_page)
        if sc >= 8.0:
            scored.append((sc, col))

    scored.sort(key=lambda pair: (-pair[0], pair[1].college_name or ""))
    if not scored:
        return [], []

    top_cols = [c for _, c in scored[:limit]]
    bundles = [_college_bundle(session, c) for c in top_cols]
    sibling_campuses: list[str] = []
    if len(scored) > 1 and len(candidate_tokens) == 1:
        top_score = scored[0][0]
        sibling_campuses = [
            c.college_name
            for sc, c in scored[1:4]
            if sc >= top_score - 2.0 and c.college_name != top_cols[0].college_name
        ]
    return bundles, sibling_campuses


def find_single_college_by_fragment(
    session: Session,
    fragment: str,
    *,
    excluded_types: list[str] | None = None,
) -> dict[str, Any] | None:
    """Resolve one side of a comparison phrase (e.g. 'vit' or 'srm') to its top institution bundle."""
    frag_norm = normalize_question(fragment)
    frag_tokens = [t for t in extract_significant_tokens(frag_norm) if t not in GENERIC_INSTITUTION_WORDS]
    bundles, _ = find_matching_colleges(
        session, frag_norm, frag_tokens, excluded_types=excluded_types, limit=1
    )
    return bundles[0] if bundles else None


def find_best_degree(session: Session, norm_text: str, tokens: list[str]) -> Degree | None:
    """Return a Degree only when explicitly named via short acronym or degree title."""
    all_degrees = list(session.execute(select(Degree)).scalars().all())
    best: tuple[float, Degree] | None = None
    for d in all_degrees:
        short_norm = normalize_question(d.short_name or "")
        slug_norm = (d.slug or "").lower()
        name_norm = normalize_question(d.name or "")
        sc = 0.0
        if short_norm and _whole_word_hit(short_norm, norm_text):
            sc += 14.0
        for alias, target_slug in DEGREE_ALIAS_MAP.items():
            if slug_norm == target_slug and _whole_word_hit(alias, norm_text):
                sc += 14.0
        for tok in tokens:
            if tok in GENERIC_INSTITUTION_WORDS or len(tok) < 3:
                continue
            if _whole_word_hit(tok, name_norm) and tok not in {"bachelor", "technology", "science", "engineering"}:
                sc += 7.0
        if sc >= 10.0 and (best is None or sc > best[0]):
            best = (sc, d)
    return best[1] if best else None


def find_best_courses(
    session: Session,
    norm_text: str,
    tokens: list[str],
    limit: int = 1,
) -> list[Course]:
    """Return top matching Course record(s) without spurious short-word substring matches."""
    # Direct curated ID mapping first
    explicit_ids: list[str] = []
    for phrase, cid in COURSE_ALIAS_MAP.items():
        if _whole_word_hit(phrase, norm_text) and cid not in explicit_ids:
            explicit_ids.append(cid)

    all_courses = list(session.execute(select(Course)).scalars().all())
    by_id = {c.course_id: c for c in all_courses}
    results: list[Course] = [by_id[cid] for cid in explicit_ids if cid in by_id]
    if len(results) >= limit and explicit_ids:
        return results[:limit]

    meaningful = [
        t for t in tokens
        if t not in GENERIC_INSTITUTION_WORDS
        and t not in {"what", "explain", "difference", "between", "subject", "subjects", "jobs", "job", "career", "scope"}
        and len(t) >= 3
    ]
    if not meaningful:
        return results[:limit]

    scored: list[tuple[float, Course]] = []
    seen_ids = {c.course_id for c in results}
    for c in all_courses:
        if c.course_id in seen_ids:
            continue
        cname_norm = normalize_question(c.course_name or "")
        short_norm = normalize_question(c.short_name or "")
        sc = 0.0
        if short_norm and len(short_norm) >= 3 and _whole_word_hit(short_norm, norm_text):
            sc += 12.0
        for tok in meaningful:
            if _whole_word_hit(tok, cname_norm):
                sc += 7.0
            elif tok in (c.category or "").lower().split():
                sc += 3.0
        if sc >= 7.0:
            scored.append((sc, c))
    scored.sort(key=lambda p: (-p[0], p[1].course_name))
    for _, c in scored:
        results.append(c)
        if len(results) >= limit:
            break
    return results[:limit]


def find_best_career(session: Session, norm_text: str, tokens: list[str]) -> Career | None:
    """Return top matching Career record using whole-word scoring (never substring accidents)."""
    meaningful = [t for t in tokens if t not in GENERIC_INSTITUTION_WORDS and len(t) >= 3]
    if not meaningful:
        return None
    all_careers = list(session.execute(select(Career)).scalars().all())
    best: tuple[float, Career] | None = None
    for car in all_careers:
        t_norm = normalize_question(car.title or "")
        cat_norm = normalize_question(car.category or "")
        sc = 0.0
        if t_norm and t_norm in norm_text:
            sc += 14.0
        for tok in meaningful:
            if _whole_word_hit(tok, t_norm):
                sc += 6.0
            elif _whole_word_hit(tok, cat_norm):
                sc += 3.0
        if sc >= 6.0 and (best is None or sc > best[0]):
            best = (sc, car)
    return best[1] if best else None


def search_local_kb(
    session: Session,
    norm_text: str,
    tokens: list[str],
    *,
    category_filter: str | None = None,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Score curated local knowledge entries via SQLite FTS5 + weighted phrase/keyword matching."""
    ensure_kb_fts_indexed(session)
    entries = load_kb_entries()
    if not entries:
        return None, []

    fts_boost: dict[str, float] = {}
    safe_fts_terms = [re.sub(r"[^a-z0-9]", "", t) for t in tokens if len(t) >= 2]
    if safe_fts_terms:
        fts_query = " OR ".join(f"{t}*" for t in safe_fts_terms[:6])
        try:
            rows = session.execute(
                text("SELECT faq_id, bm25(guide_kb_fts) AS rank FROM guide_kb_fts WHERE guide_kb_fts MATCH :q LIMIT 5"),
                {"q": fts_query},
            ).all()
            for rank_idx, (fid, _rank) in enumerate(rows):
                fts_boost[str(fid)] = max(1.0, 3.0 - rank_idx * 0.5)
        except Exception:
            pass

    scored: list[tuple[float, dict[str, Any]]] = []
    for entry in entries:
        if category_filter and entry.get("category") != category_filter:
            continue
        if entry.get("category") == "greetings_general_help":
            continue

        sc = fts_boost.get(entry.get("id", ""), 0.0)
        title_norm = normalize_question(entry.get("title", ""))
        phrases = [normalize_question(p) for p in entry.get("phrases", [])]
        keywords = [normalize_question(k) for k in entry.get("keywords", [])]

        for ph in phrases:
            if ph and ph in norm_text:
                sc += 14.0
        if title_norm and title_norm == norm_text:
            sc += 16.0

        for kw in keywords:
            if not kw:
                continue
            if " " in kw:
                if kw in norm_text:
                    sc += 8.0
            elif _whole_word_hit(kw, norm_text):
                sc += 4.5

        for tok in tokens:
            if len(tok) >= 3 and _whole_word_hit(tok, title_norm):
                sc += 3.0

        # Require an actual meaningful match before returning a KB entry
        if sc >= 5.5:
            scored.append((sc, entry))

    scored.sort(key=lambda item: -item[0])
    if not scored:
        return None, []
    return scored[0][1], [e for _, e in scored[1:4]]


def get_anonymized_student_context(session: Session, user_id: int | None) -> dict[str, Any]:
    """Load purely non-PII preferences and saved item names (never name/email/phone)."""
    student_ctx: dict[str, Any] = {}
    if user_id is None or not isinstance(user_id, int):
        return student_ctx
    prof = session.execute(select(StudentProfile).where(StudentProfile.user_id == user_id)).scalar_one_or_none()
    if prof:
        if prof.preferred_state:
            student_ctx["preferred_state"] = prof.preferred_state
        if prof.budget_max_annual:
            student_ctx["budget_max_annual"] = prof.budget_max_annual
    saved_c = list(
        session.execute(
            select(Course.course_name)
            .join(SavedCourse, SavedCourse.course_id == Course.course_id)
            .where(SavedCourse.user_id == user_id)
        ).scalars().all()
    )
    saved_col = list(
        session.execute(
            select(College.college_name)
            .join(SavedCollege, SavedCollege.college_id == College.college_id)
            .where(SavedCollege.user_id == user_id)
        ).scalars().all()
    )
    if saved_c:
        student_ctx["saved_courses"] = saved_c[:3]
    if saved_col:
        student_ctx["saved_colleges"] = saved_col[:3]
    return student_ctx
