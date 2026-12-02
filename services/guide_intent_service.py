"""Lightweight question normalization, whole-word entity extraction, and intent detection."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "could", "do", "does",
    "explain", "for", "from", "get", "guide", "have", "how", "i", "if", "in", "into", "is",
    "it", "its", "know", "me", "more", "my", "need", "of", "on", "or", "please", "tell",
    "that", "the", "their", "there", "these", "this", "to", "understand", "us", "want",
    "was", "were", "what", "when", "where", "which", "who", "why", "will", "with", "would",
    "you", "your", "about", "after", "give", "show", "info", "information", "details",
}

GREETING_WORDS = {
    "hi", "hello", "hey", "hii", "hiii", "namaste", "hola", "greetings",
}

GREETING_PHRASES = {
    "hi", "hello", "hey", "hey there", "hi there", "hello there",
    "good morning", "good afternoon", "good evening", "namaste",
    "hi collegentra", "hello collegentra", "hi guide", "hello guide",
}

THANKS_PHRASES = {
    "thank you", "thanks", "thanks a lot", "thankyou", "ty", "thank u",
    "okay thanks", "ok thanks", "got it thanks", "very helpful", "that helps",
}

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


@dataclass
class IntentResult:
    intent: str
    normalized_text: str
    tokens: list[str] = field(default_factory=list)
    sub_aspect: str = "overview"  # overview / fees / placements / scholarships / admissions / hostel / subjects / jobs
    compare_pair: tuple[str, str] | None = None
    is_follow_up: bool = False
    follow_up_aspect: str | None = None


def normalize_question(raw: str) -> str:
    """Normalize punctuation and common Indian academic shorthand without mangling terms."""
    text = (raw or "").strip().lower()
    text = re.sub(r"\bb\.?\s*tech\b", "btech", text)
    text = re.sub(r"\bb\.?\s*e\b", "be", text)
    text = re.sub(r"\bb\.?\s*sc\b", "bsc", text)
    text = re.sub(r"\bb\.?\s*com\b", "bcom", text)
    text = re.sub(r"\bb\.?\s*arch\b", "barch", text)
    text = re.sub(r"\bb\.?\s*des\b", "bdes", text)
    text = re.sub(r"\bb\.?\s*a\b", "ba", text)
    text = re.sub(r"\bai\s*(?:&|and)?\s*ml\b", "aiml", text)
    text = re.sub(r"\bai\s*(?:&|and)?\s*ds\b", "aids", text)
    text = re.sub(r"[^a-z0-9\s]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def extract_significant_tokens(norm_text: str) -> list[str]:
    """Return meaningful lowercase whole-word tokens excluding generic filler stopwords."""
    raw_words = norm_text.split()
    out: list[str] = []
    for w in raw_words:
        if w in STOPWORDS:
            continue
        if len(w) <= 1 and w not in {"c"}:
            continue
        out.append(w)
    return out


def detect_intent(raw_question: str, context_state: dict[str, Any] | None = None) -> IntentResult:
    """Classify the user's question intent cleanly before database/KB lookup."""
    raw_lower = (raw_question or "").strip().lower()
    norm = normalize_question(raw_question)
    tokens = extract_significant_tokens(norm)
    words = norm.split()
    ctx = context_state or {}

    # 1. Human escalation / complaint trigger
    if any(phrase in raw_lower for phrase in HUMAN_HANDOFF_TRIGGERS):
        return IntentResult("human_handoff", norm, tokens)

    # 2. Pure greetings (never dump course catalogs!)
    if norm in GREETING_PHRASES or (len(words) <= 3 and words and all(w in GREETING_WORDS or w in {"there", "guide", "collegentra"} for w in words)):
        return IntentResult("greeting", norm, tokens)

    # 3. Thanks / closing
    if norm in THANKS_PHRASES or (len(words) <= 4 and any(w in {"thanks", "thank", "thankyou", "ty"} for w in words)):
        return IntentResult("thanks", norm, tokens)

    # 4. Follow-up resolution using active conversation topic
    has_ctx = bool(ctx.get("entity_name") or ctx.get("last_category"))
    if has_ctx and len(words) <= 9:
        if any(p in norm for p in ("subject", "subjects", "syllabus", "learn in", "study in", "what does it teach", "topics")):
            return IntentResult("follow_up", norm, tokens, sub_aspect="subjects", is_follow_up=True, follow_up_aspect="subjects")
        if any(p in norm for p in ("job", "jobs", "career", "careers", "scope", "work", "salary", "role", "roles")):
            if not any(t in norm for t in ("package", "packages", "placement", "median")):
                return IntentResult("follow_up", norm, tokens, sub_aspect="jobs", is_follow_up=True, follow_up_aspect="jobs")
        if any(p in norm for p in ("eligibility", "eligible", "qualify", "marks required", "class 12")):
            if ctx.get("entity_type") in {"degree", "course", "college"} and len(tokens) <= 3:
                return IntentResult("follow_up", norm, tokens, sub_aspect="eligibility", is_follow_up=True, follow_up_aspect="eligibility")
        if norm in {"fee", "fees", "what about fees", "how much is the fee", "hostel fee", "placements", "what about placements"} or (
            ctx.get("entity_type") == "college" and len(tokens) <= 2 and any(w in norm for w in ("fee", "fees", "placement", "placements", "scholarship", "scholarships", "hostel", "admission"))
        ):
            aspect = "placements" if "placement" in norm else ("scholarships" if "scholarship" in norm else ("hostel" if "hostel" in norm else ("admissions" if "admission" in norm else "fees")))
            return IntentResult("follow_up", norm, tokens, sub_aspect=aspect, is_follow_up=True, follow_up_aspect=aspect)

    # 5. Sub-aspect detection for institution queries
    sub_aspect = "overview"
    if any(w in tokens or w in norm for w in ("fee", "fees", "tuition", "cost", "hostel")):
        sub_aspect = "hostel" if ("hostel" in norm and "fee" not in norm and "tuition" not in norm) else "fees"
    elif any(w in tokens or w in norm for w in ("placement", "placements", "package", "packages", "salary", "median", "ctc")):
        sub_aspect = "placements"
    elif any(w in tokens or w in norm for w in ("scholarship", "scholarships", "waiver")):
        sub_aspect = "scholarships"
    elif any(w in tokens or w in norm for w in ("admission", "admissions", "entrance", "exam", "cutoff")):
        sub_aspect = "admissions"

    # 6. Explicit comparison patterns ("A vs B", "difference between A and B", "compare A and B")
    cmp_match = re.search(
        r"(?:difference between|compare|comparison between)\s+(.+?)\s+(?:and|vs|versus|with)\s+(.+)",
        norm,
    ) or re.search(r"^(.+?)\s+(?:vs|versus)\s+(.+)$", norm)
    if cmp_match:
        left = cmp_match.group(1).strip()
        right = re.sub(r"\s+(?:for|in|at|college|colleges|course|courses)\b.*$", "", cmp_match.group(2)).strip()
        if left and right:
            return IntentResult("compare", norm, tokens, sub_aspect=sub_aspect, compare_pair=(left, right))

    # 7. Advisory "Which course / branch should I choose?" (distinct from "Courses after Class 12")
    if (
        not any(p in norm for p in ("after class 12", "after 12th", "after 12"))
        and any(p in norm for p in ("which course", "should i choose", "help me choose", "what should i study", "confused about branch", "confused about course"))
    ):
        return IntentResult("which_course", norm, tokens)

    # 8. General query routed for retrieval scoring across KB + SQLite
    return IntentResult("query", norm, tokens, sub_aspect=sub_aspect)
