"""Global student & parent support, feedback, moderated reviews, suggestions, and What's New routes."""
from __future__ import annotations

from datetime import datetime, timezone

from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user
from sqlalchemy import select

from models.support import FeatureSuggestion
from routes import csrf_required, get_db, get_sqlite_user_id
from services.supabase_client import is_supabase_enabled, sb_create_feedback_submission
from services.support_service import (
    ANNOUNCEMENT_CATEGORIES,
    OFFICIAL_INSTAGRAM_HANDLE,
    OFFICIAL_INSTAGRAM_URL,
    OFFICIAL_SUPPORT_EMAIL,
    SUGGESTION_CATEGORIES,
    SUGGESTION_STATUSES,
    SUPPORT_CATEGORIES,
    VISITOR_ROLES,
    build_support_mailto,
    create_feedback_submission,
    create_feature_suggestion,
    create_support_request,
    list_approved_reviews,
    list_published_announcements,
    submit_public_review,
    validate_feedback_payload,
)

support_bp = Blueprint("support", __name__)


def _check_spam_guard(payload: dict) -> str | None:
    """Reject bot honeypot fills and excessive burst submissions."""
    if str(payload.get("website_url_hp") or "").strip():
        return "Submission rejected by spam protection."
    if current_app.config.get("TESTING"):
        return None
    now_ts = int(datetime.now(timezone.utc).timestamp())
    recent = [ts for ts in session.get("_support_submit_ts", []) if now_ts - ts < 60]
    if len(recent) >= 12:
        return "Too many submissions in a short time. Please wait a minute and try again."
    recent.append(now_ts)
    session["_support_submit_ts"] = recent
    return None


@support_bp.route("/support")
@support_bp.route("/contact")
def contact_support():
    page_ctx = request.args.get("page", "").strip() or "/"
    category = request.args.get("category", "").strip()
    if category not in SUPPORT_CATEGORIES:
        category = "General Question"
    prefill_q = request.args.get("q", "").strip()
    submitted = request.args.get("submitted") == "1"
    mailto_link = build_support_mailto(question=prefill_q, page_name=page_ctx)
    return render_template(
        "support/contact.html",
        page_ctx=page_ctx,
        selected_category=category,
        prefill_q=prefill_q,
        submitted=submitted,
        mailto_link=mailto_link,
        support_categories=SUPPORT_CATEGORIES,
        visitor_roles=VISITOR_ROLES,
    )


@support_bp.route("/support/request", methods=["POST"])
@csrf_required
def submit_support_request():
    wants_json = request.is_json or "application/json" in request.headers.get("Accept", "")
    data = request.get_json(silent=True) if request.is_json else request.form

    spam_err = _check_spam_guard(data or {})
    if spam_err:
        if wants_json:
            return jsonify({"ok": False, "error": spam_err}), 400
        flash(spam_err, "error")
        return redirect(url_for("support.contact_support"))

    db = get_db()
    uid = get_sqlite_user_id(current_user)
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip()
    visitor_role = (data.get("visitor_role") or "Student").strip()
    category = (data.get("category") or "General Question").strip()
    message = (data.get("message") or "").strip()
    page_url = (data.get("page_url") or request.referrer or "/").strip()
    page_title = (data.get("page_title") or page_url).strip()

    record, err = create_support_request(
        db,
        category=category,
        message=message,
        visitor_role=visitor_role,
        name=name,
        email=email,
        page_url=page_url,
        page_title=page_title,
        user_id=uid,
    )
    if err or not record:
        if wants_json:
            return jsonify({"ok": False, "error": err or "Could not save request."}), 400
        flash(err or "Could not save request.", "error")
        return redirect(url_for("support.contact_support", page=page_url, category=category, q=message))

    mailto_copy = build_support_mailto(question=message, visitor_role=visitor_role, page_name=page_title)
    confirm_msg = (
        "Thank you — your message has been saved securely for the COLLEGENTRA team to review when available. "
        "No automatic email was sent by the server; if you'd like, you can also send a direct email copy or message us on Instagram."
    )
    if wants_json:
        return jsonify({
            "ok": True,
            "request_id": record.request_id,
            "message": confirm_msg,
            "mailto_url": mailto_copy,
            "instagram_url": OFFICIAL_INSTAGRAM_URL,
        }), 201

    flash(confirm_msg, "success")
    return redirect(url_for("support.contact_support", submitted="1", page=page_url, q=message))


@support_bp.route("/feedback", methods=["GET", "POST"])
@csrf_required
def feedback_page():
    if request.method == "POST":
        spam_err = _check_spam_guard(request.form)
        if spam_err:
            flash(spam_err, "error")
            return redirect(url_for("support.feedback_page"))
        raw_rating = (request.form.get("rating") or "").strip()
        rating_val = int(raw_rating) if raw_rating.isdigit() else None
        is_anon = request.form.get("is_anonymous") in {"1", "on", "true", "yes"}
        page_ctx = request.form.get("page_context", request.referrer or "/")

        if is_supabase_enabled():
            cleaned, err = validate_feedback_payload(
                visitor_role=request.form.get("visitor_role", "Student"),
                is_anonymous=is_anon,
                display_name=request.form.get("display_name", ""),
                rating=rating_val,
                liked_text=request.form.get("liked_text", ""),
                confused_text=request.form.get("confused_text", ""),
                improved_text=request.form.get("improved_text", ""),
                feature_request_text=request.form.get("feature_request_text", ""),
                mobile_easy=request.form.get("mobile_easy", ""),
                page_context=page_ctx,
            )
            if err or not cleaned:
                flash(err or "Could not save feedback.", "error")
                return redirect(url_for("support.feedback_page"))
            sb_uid = str(current_user.user_id) if current_user.is_authenticated else None
            rec, sb_err = sb_create_feedback_submission(
                visitor_role=cleaned["visitor_role"],
                is_anonymous=cleaned["is_anonymous"],
                display_name=cleaned["display_name"],
                rating=cleaned["rating"],
                liked_text=cleaned["liked_text"],
                confused_text=cleaned["confused_text"],
                improved_text=cleaned["improved_text"],
                feature_request_text=cleaned["feature_request_text"],
                mobile_easy=cleaned["mobile_easy"],
                page_context=cleaned["page_context"],
                user_id=sb_uid,
            )
            if sb_err or not rec:
                flash(sb_err or "Could not save your feedback durably right now. Please try again.", "error")
                return redirect(url_for("support.feedback_page"))
            flash("Thank you! Your private feedback has been recorded for the COLLEGENTRA team.", "success")
            return redirect(url_for("support.feedback_page", submitted="1"))

        db = get_db()
        uid = get_sqlite_user_id(current_user)
        rec, err = create_feedback_submission(
            db,
            visitor_role=request.form.get("visitor_role", "Student"),
            is_anonymous=is_anon,
            display_name=request.form.get("display_name", ""),
            rating=rating_val,
            liked_text=request.form.get("liked_text", ""),
            confused_text=request.form.get("confused_text", ""),
            improved_text=request.form.get("improved_text", ""),
            feature_request_text=request.form.get("feature_request_text", ""),
            mobile_easy=request.form.get("mobile_easy", ""),
            page_context=page_ctx,
            user_id=uid,
        )
        if err or not rec:
            flash(err or "Could not save feedback.", "error")
            return redirect(url_for("support.feedback_page"))
        flash("Thank you! Your private feedback has been recorded for the COLLEGENTRA team.", "success")
        return redirect(url_for("support.feedback_page", submitted="1"))

    raw_prefill_rating = (request.args.get("rating") or "").strip()
    prefill_rating = raw_prefill_rating if raw_prefill_rating in {"1", "2", "3", "4", "5"} else ""
    prefill_comment = (request.args.get("quick_comment") or "").strip()[:400]
    raw_from = (request.args.get("from") or "").strip()
    prefill_page_ctx = raw_from if raw_from.startswith("/") and not raw_from.startswith("//") else (request.referrer or "/feedback")

    return render_template(
        "support/feedback.html",
        submitted=request.args.get("submitted") == "1",
        visitor_roles=VISITOR_ROLES,
        prefill_rating=prefill_rating,
        prefill_comment=prefill_comment,
        prefill_page_ctx=prefill_page_ctx,
    )


@support_bp.route("/reviews", methods=["GET", "POST"])
@csrf_required
def reviews_page():
    db = get_db()
    if request.method == "POST":
        spam_err = _check_spam_guard(request.form)
        if spam_err:
            flash(spam_err, "error")
            return redirect(url_for("support.reviews_page"))
        uid = get_sqlite_user_id(current_user)
        raw_rating = (request.form.get("rating") or "").strip()
        rating_val = int(raw_rating) if raw_rating.isdigit() else 0
        is_anon = request.form.get("is_anonymous") in {"1", "on", "true", "yes"}
        rev, err = submit_public_review(
            db,
            experience_text=request.form.get("experience_text", ""),
            rating=rating_val,
            visitor_role=request.form.get("visitor_role", "Student"),
            is_anonymous=is_anon,
            display_name=request.form.get("display_name", ""),
            email_private=request.form.get("email_private", ""),
            what_was_useful=request.form.get("what_was_useful", ""),
            what_could_improve=request.form.get("what_could_improve", ""),
            user_id=uid,
        )
        if err or not rev:
            flash(err or "Please review your submission fields.", "error")
            return redirect(url_for("support.reviews_page"))
        flash(
            "Thank you! Your review has been received for moderation review and is only published publicly after administrator approval.",
            "success",
        )
        return redirect(url_for("support.reviews_page", submitted="1"))

    approved_reviews = list_approved_reviews(db)
    return render_template(
        "support/reviews.html",
        reviews=approved_reviews,
        submitted=request.args.get("submitted") == "1",
    )


@support_bp.route("/suggestions", methods=["GET", "POST"])
@csrf_required
def suggestions_page():
    db = get_db()
    if request.method == "POST":
        wants_json = request.is_json or "application/json" in request.headers.get("Accept", "")
        data = request.get_json(silent=True) if request.is_json else request.form
        spam_err = _check_spam_guard(data or {})
        if spam_err:
            if wants_json:
                return jsonify({"ok": False, "error": spam_err}), 400
            flash(spam_err, "error")
            return redirect(url_for("support.suggestions_page"))
        uid = get_sqlite_user_id(current_user)
        item, err = create_feature_suggestion(
            db,
            category=(data.get("category") or "Other ideas").strip(),
            title=(data.get("title") or "").strip(),
            details=(data.get("details") or "").strip(),
            visitor_role=(data.get("visitor_role") or "Student").strip(),
            submitter_name=(data.get("submitter_name") or "").strip(),
            submitter_email=(data.get("submitter_email") or "").strip(),
            page_context=(data.get("page_context") or request.referrer or "/").strip(),
            user_id=uid,
        )
        if err or not item:
            if wants_json:
                return jsonify({"ok": False, "error": err or "Could not save suggestion."}), 400
            flash(err or "Could not save suggestion.", "error")
            return redirect(url_for("support.suggestions_page"))

        confirm_msg = (
            "Thank you! Your idea has been saved privately with status 'Received' for our team to review. "
            "We consider all ideas thoughtfully, though we cannot promise every suggestion will be implemented."
        )
        if wants_json:
            return jsonify({"ok": True, "suggestion_id": item.suggestion_id, "message": confirm_msg}), 201
        flash(confirm_msg, "success")
        return redirect(url_for("support.suggestions_page", submitted="1"))

    my_suggestions: list[FeatureSuggestion] = []
    sqlite_uid = get_sqlite_user_id(current_user)
    if sqlite_uid is not None:
        my_suggestions = list(
            db.execute(
                select(FeatureSuggestion)
                .where(FeatureSuggestion.user_id == sqlite_uid)
                .order_by(FeatureSuggestion.suggestion_id.desc())
            )
            .scalars()
            .all()
        )
    return render_template(
        "support/suggestions.html",
        suggestion_categories=SUGGESTION_CATEGORIES,
        suggestion_statuses=SUGGESTION_STATUSES,
        visitor_roles=VISITOR_ROLES,
        my_suggestions=my_suggestions,
        submitted=request.args.get("submitted") == "1",
    )


@support_bp.route("/whats-new")
def whats_new_page():
    db = get_db()
    selected_cat = request.args.get("category", "").strip()
    if selected_cat not in ANNOUNCEMENT_CATEGORIES:
        selected_cat = ""
    announcements = list_published_announcements(db, category=selected_cat)
    return render_template(
        "support/whats_new.html",
        announcements=announcements,
        categories=ANNOUNCEMENT_CATEGORIES,
        selected_category=selected_cat,
    )
