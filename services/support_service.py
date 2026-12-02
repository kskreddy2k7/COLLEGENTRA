"""Global student & parent support, contextual help, feedback, moderated reviews, suggestions, and announcements service."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.support import (
    FeatureSuggestion,
    FeedbackSubmission,
    PlatformAnnouncement,
    PublicReview,
    SupportRequest,
)

OFFICIAL_INSTAGRAM_HANDLE = "@i2flow.ai"
OFFICIAL_INSTAGRAM_URL = "https://www.instagram.com/i2flow.ai/"
OFFICIAL_SUPPORT_EMAIL = "official.i2flow.ai@gmail.com"
SUPPORT_EMAIL_SUBJECT = "COLLEGENTRA Help Request"

VISITOR_ROLES = ("Student", "Parent", "Other")

SUPPORT_CATEGORIES = (
    "Courses and Degrees",
    "College Information",
    "College Fees",
    "Admissions",
    "Entrance Examinations",
    "Scholarships",
    "Career Guidance",
    "Guided Discovery",
    "Website Technical Problem",
    "Incorrect Information",
    "General Question",
    "Other",
)

SUGGESTION_CATEGORIES = (
    "New colleges",
    "New courses",
    "New features",
    "Better explanations",
    "Mobile improvements",
    "Accessibility improvements",
    "Corrections",
    "Other ideas",
)

SUGGESTION_STATUSES = (
    "Received",
    "Under Review",
    "Planned",
    "In Progress",
    "Completed",
    "Not Planned",
)

ANNOUNCEMENT_CATEGORIES = (
    "New Features",
    "Website Improvements",
    "College Directory Updates",
    "Course Updates",
    "Admission Information Updates",
    "Important Announcements",
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_support_mailto(
    question: str = "",
    visitor_role: str = "",
    page_name: str = "",
) -> str:
    """Return a valid prefilled mailto: link following the official COLLEGENTRA email template."""
    q_text = question.strip() or "[Write your question here]"
    role_text = visitor_role.strip() or "[Student / Parent / Other]"
    page_text = page_name.strip() or "[Page name]"
    body = (
        "Hello COLLEGENTRA Team,\n\n"
        "I am visiting COLLEGENTRA and need help with the following:\n"
        f"{q_text}\n\n"
        "I am a:\n"
        f"{role_text}\n\n"
        "Page where I need help:\n"
        f"{page_text}\n\n"
        "Thank you."
    )
    return (
        f"mailto:{OFFICIAL_SUPPORT_EMAIL}"
        f"?subject={quote(SUPPORT_EMAIL_SUBJECT)}"
        f"&body={quote(body)}"
    )


def resolve_contextual_help(endpoint: str | None, path: str | None) -> dict[str, str]:
    """Return tailored non-intrusive help copy and page label for the current route."""
    ep = (endpoint or "").strip()
    p = (path or "/").strip().lower()

    if ep == "home.home" or p == "/":
        return {
            "page_label": "Homepage",
            "message": "Not sure where to begin? Ask us and we'll help you find the right place to start.",
            "page_summary": "This is your starting point. You can take a 5-step Guided Discovery, explore degrees and courses, or jump straight to Colleges Worth Exploring.",
            "default_category": "General Question",
        }
    if ep.startswith("home.discover") or p.startswith("/discover"):
        return {
            "page_label": "Guided Discovery",
            "message": "Confused about any question? You can ask us before selecting an answer.",
            "page_summary": "Answer 5 short questions about your interests, state and budget. COLLEGENTRA will suggest matching study options and colleges.",
            "default_category": "Guided Discovery",
        }
    if ep.startswith("courses.") or p.startswith("/courses") or p.startswith("/explore"):
        return {
            "page_label": "Courses",
            "message": "Don't understand a course or subject? Ask us to explain it in simple words.",
            "page_summary": "Confused about which course to choose? Click any course to see what students learn, core subjects, practical work and future career roles.",
            "default_category": "Courses and Degrees",
        }
    if ep.startswith("education.") or p.startswith("/degrees"):
        return {
            "page_label": "Degrees",
            "message": "Not sure which degree is right for you? Ask us about the differences.",
            "page_summary": "Compare degree types like B.Tech, B.Sc, BBA, BCA and B.Des so you understand their duration, subjects and who can apply.",
            "default_category": "Courses and Degrees",
        }
    if ep.startswith("careers.") or p.startswith("/careers"):
        return {
            "page_label": "Careers",
            "message": "Want to understand a career or its study path? We're happy to explain.",
            "page_summary": "Explore real-world jobs and see which degrees, courses and skills help students reach those careers.",
            "default_category": "Career Guidance",
        }
    if ep == "colleges.college_detail" or (p.startswith("/colleges/") and p != "/colleges/"):
        return {
            "page_label": "College Profile",
            "message": "Need clarification about this college's fees, courses or admission information? Ask us.",
            "page_summary": "Inside this profile, you can inspect verified Annual Tuition Fees, accepted entrance exams, NIRF rankings, placements and official application links.",
            "default_category": "College Information",
        }
    if ep.startswith("colleges.") or p.startswith("/colleges"):
        return {
            "page_label": "College Directory",
            "message": "Can't find the college you're looking for? Let us know.",
            "page_summary": "Need help finding a college? Use filters for state, course, entrance exam or yearly budget, and click Compare to view colleges side by side.",
            "default_category": "College Information",
        }
    if ep.startswith("comparison.") or p.startswith("/compare"):
        return {
            "page_label": "Compare Colleges",
            "message": "Not sure how to interpret these differences? Ask us to explain the comparison.",
            "page_summary": "Pick 2 to 4 colleges to compare their annual tuition fees, locations, courses, accreditations and median placement salaries side by side.",
            "default_category": "College Information",
        }
    if ep.startswith("admissions.scholarships_index") or p.startswith("/scholarships"):
        return {
            "page_label": "Scholarships",
            "message": "Need help understanding scholarship eligibility or benefits? Ask us.",
            "page_summary": "Browse central, state and institutional scholarships to see eligibility rules, financial benefits and official portals.",
            "default_category": "Scholarships",
        }
    if ep.startswith("admissions.") or p.startswith("/admissions"):
        return {
            "page_label": "Admissions",
            "message": "Confused about entrance exams, counselling or applications? Ask us for guidance.",
            "page_summary": "Not sure which entrance exam you need? Understand national and state exams, counselling rounds and official application websites.",
            "default_category": "Admissions",
        }
    if ep.startswith("ai_guide.") or p.startswith("/ai-guide"):
        return {
            "page_label": "AI Guide",
            "message": "Still need human help? Contact the COLLEGENTRA team.",
            "page_summary": "Ask questions in plain words about courses, fees, budgets, exams or college choices—or contact our team directly below.",
            "default_category": "General Question",
        }
    if ep.startswith("student.") or p.startswith("/my-future") or p.startswith("/student"):
        return {
            "page_label": "My Future",
            "message": "Having trouble saving or managing your information? Contact support.",
            "default_category": "Website Technical Problem",
        }
    if ep.startswith("support."):
        return {
            "page_label": "Support & Community",
            "message": "Need help? Have a question? Want something explained? You can always ask us.",
            "default_category": "General Question",
        }
    return {
        "page_label": path or "COLLEGENTRA",
        "message": "Need help? Have a question? Want something explained? You can always ask us.",
        "default_category": "General Question",
    }


def _clean_text(value: str | None, max_len: int = 2000) -> str:
    return (value or "").strip()[:max_len]


def _validate_role(raw_role: str | None) -> str:
    role = (raw_role or "Student").strip()
    return role if role in VISITOR_ROLES else "Student"


def create_support_request(
    session: Session,
    *,
    category: str,
    message: str,
    visitor_role: str = "Student",
    name: str = "",
    email: str = "",
    page_url: str = "",
    page_title: str = "",
    user_id: int | None = None,
) -> tuple[SupportRequest | None, str | None]:
    """Validate and privately persist a student or parent support / issue submission."""
    clean_msg = _clean_text(message, 3000)
    if len(clean_msg) < 5:
        return None, "Please describe your question or issue in at least a few words so we can help."

    clean_cat = category.strip() if category and category.strip() in SUPPORT_CATEGORIES else "General Question"
    clean_email = _clean_text(email, 254)
    if clean_email and ("@" not in clean_email or "." not in clean_email.split("@")[-1]):
        return None, "Please enter a valid email address or leave it blank."

    now = _now_iso()
    record = SupportRequest(
        user_id=user_id,
        name=_clean_text(name, 120) or None,
        email=clean_email or None,
        visitor_role=_validate_role(visitor_role),
        category=clean_cat,
        message=clean_msg,
        page_url=_clean_text(page_url, 300) or "/",
        page_title=_clean_text(page_title, 120) or "COLLEGENTRA",
        status="New",
        created_at=now,
        updated_at=now,
    )
    session.add(record)
    session.commit()
    return record, None


def create_feedback_submission(
    session: Session,
    *,
    visitor_role: str = "Student",
    is_anonymous: bool = True,
    display_name: str = "",
    rating: int | None = None,
    liked_text: str = "",
    confused_text: str = "",
    improved_text: str = "",
    feature_request_text: str = "",
    mobile_easy: str = "",
    page_context: str = "",
    user_id: int | None = None,
) -> tuple[FeedbackSubmission | None, str | None]:
    """Persist private product feedback (never exposed publicly)."""
    l_txt = _clean_text(liked_text, 1500)
    c_txt = _clean_text(confused_text, 1500)
    i_txt = _clean_text(improved_text, 1500)
    f_txt = _clean_text(feature_request_text, 1500)
    if not any([l_txt, c_txt, i_txt, f_txt, rating]):
        return None, "Please fill in at least one feedback question or choose an optional rating."

    safe_rating = rating if rating in {1, 2, 3, 4, 5} else None
    anon = 1 if is_anonymous or not _clean_text(display_name, 100) else 0
    rec = FeedbackSubmission(
        user_id=user_id,
        visitor_role=_validate_role(visitor_role),
        is_anonymous=anon,
        display_name=None if anon else _clean_text(display_name, 100),
        rating=safe_rating,
        liked_text=l_txt or None,
        confused_text=c_txt or None,
        improved_text=i_txt or None,
        feature_request_text=f_txt or None,
        mobile_easy=_clean_text(mobile_easy, 60) or None,
        page_context=_clean_text(page_context, 200) or None,
        created_at=_now_iso(),
    )
    session.add(rec)
    session.commit()
    return rec, None


def submit_public_review(
    session: Session,
    *,
    experience_text: str,
    rating: int,
    visitor_role: str = "Student",
    is_anonymous: bool = False,
    display_name: str = "",
    email_private: str = "",
    what_was_useful: str = "",
    what_could_improve: str = "",
    user_id: int | None = None,
) -> tuple[PublicReview | None, str | None]:
    """Store a genuine review in pending moderation state (never auto-published)."""
    exp = _clean_text(experience_text, 2000)
    if len(exp) < 10:
        return None, "Please share at least a short sentence about your experience."
    if rating not in {1, 2, 3, 4, 5}:
        return None, "Please select a rating from 1 to 5 stars."

    role = "Parent" if (visitor_role or "").strip() == "Parent" else "Student"
    clean_name = _clean_text(display_name, 80)
    anon = 1 if (is_anonymous or not clean_name) else 0
    shown_name = f"Anonymous {role}" if anon else clean_name

    clean_email = _clean_text(email_private, 254)
    if clean_email and ("@" not in clean_email or "." not in clean_email.split("@")[-1]):
        return None, "Please enter a valid email address or leave it blank."

    rev = PublicReview(
        user_id=user_id,
        display_name=shown_name,
        is_anonymous=anon,
        visitor_role=role,
        email_private=clean_email or None,
        rating=rating,
        experience_text=exp,
        what_was_useful=_clean_text(what_was_useful, 1000) or None,
        what_could_improve=_clean_text(what_could_improve, 1000) or None,
        moderation_status="pending",
        created_at=_now_iso(),
    )
    session.add(rev)
    session.commit()
    return rev, None


def list_approved_reviews(session: Session) -> list[PublicReview]:
    """Return ONLY administrator-approved public reviews, newest first."""
    return list(
        session.execute(
            select(PublicReview)
            .where(PublicReview.moderation_status == "approved")
            .order_by(PublicReview.review_id.desc())
        )
        .scalars()
        .all()
    )


def create_feature_suggestion(
    session: Session,
    *,
    category: str,
    title: str,
    details: str,
    visitor_role: str = "Student",
    submitter_name: str = "",
    submitter_email: str = "",
    page_context: str = "",
    user_id: int | None = None,
) -> tuple[FeatureSuggestion | None, str | None]:
    """Persist a private suggestion/feature request with initial status 'Received'."""
    clean_title = _clean_text(title, 180)
    clean_details = _clean_text(details, 3000)
    if len(clean_title) < 3:
        return None, "Please give your idea a short title."
    if len(clean_details) < 8:
        return None, "Please add a brief explanation of your idea or correction."

    clean_cat = category.strip() if category and category.strip() in SUGGESTION_CATEGORIES else "Other ideas"
    clean_email = _clean_text(submitter_email, 254)
    if clean_email and ("@" not in clean_email or "." not in clean_email.split("@")[-1]):
        return None, "Please enter a valid email address or leave it blank."

    now = _now_iso()
    item = FeatureSuggestion(
        user_id=user_id,
        submitter_name=_clean_text(submitter_name, 100) or None,
        submitter_email=clean_email or None,
        visitor_role=_validate_role(visitor_role),
        category=clean_cat,
        title=clean_title,
        details=clean_details,
        page_context=_clean_text(page_context, 200) or None,
        status="Received",
        created_at=now,
        updated_at=now,
    )
    session.add(item)
    session.commit()
    return item, None


def list_published_announcements(
    session: Session, category: str = ""
) -> list[PlatformAnnouncement]:
    """Return official published announcements, newest first."""
    stmt = select(PlatformAnnouncement).where(PlatformAnnouncement.publication_status == "published")
    if category and category in ANNOUNCEMENT_CATEGORIES:
        stmt = stmt.where(PlatformAnnouncement.category == category)
    stmt = stmt.order_by(
        PlatformAnnouncement.published_date.desc(),
        PlatformAnnouncement.announcement_id.desc(),
    )
    return list(session.execute(stmt).scalars().all())


def moderate_review(
    session: Session, review_id: int, action: str, admin_user_id: int
) -> bool:
    """Approve, reject, or remove a submitted review."""
    rev = session.get(PublicReview, review_id)
    if not rev:
        return False
    status_map = {"approve": "approved", "reject": "rejected", "remove": "removed"}
    new_status = status_map.get(action)
    if not new_status:
        return False
    rev.moderation_status = new_status
    rev.reviewed_by_user_id = admin_user_id
    rev.reviewed_at = _now_iso()
    session.commit()
    return True


def update_suggestion_status(
    session: Session, suggestion_id: int, status: str, admin_notes: str = ""
) -> bool:
    item = session.get(FeatureSuggestion, suggestion_id)
    if not item or status not in SUGGESTION_STATUSES:
        return False
    item.status = status
    if admin_notes is not None:
        item.admin_notes = _clean_text(admin_notes, 1000) or None
    item.updated_at = _now_iso()
    session.commit()
    return True


def create_announcement(
    session: Session,
    *,
    title: str,
    description: str,
    category: str,
    optional_link: str = "",
    published_date: str = "",
    publication_status: str = "published",
    admin_user_id: int | None = None,
) -> tuple[PlatformAnnouncement | None, str | None]:
    clean_title = _clean_text(title, 200)
    clean_desc = _clean_text(description, 3000)
    if len(clean_title) < 3 or len(clean_desc) < 8:
        return None, "Announcement title and description are required."
    clean_cat = category if category in ANNOUNCEMENT_CATEGORIES else "Important Announcements"
    status = publication_status if publication_status in {"draft", "published", "archived"} else "draft"
    pub_date = _clean_text(published_date, 20) or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    link = _clean_text(optional_link, 400)
    if link and not (link.startswith("/") or link.startswith("https://") or link.startswith("http://")):
        return None, "Optional link must start with /, http://, or https://."

    now = _now_iso()
    ann = PlatformAnnouncement(
        title=clean_title,
        description=clean_desc,
        category=clean_cat,
        optional_link=link or None,
        publication_status=status,
        published_date=pub_date,
        created_by_user_id=admin_user_id,
        created_at=now,
        updated_at=now,
    )
    session.add(ann)
    session.commit()
    return ann, None
