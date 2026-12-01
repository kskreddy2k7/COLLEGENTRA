"""Authentication, registration, password recovery, smart prompts, and privacy routes."""
from __future__ import annotations

from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user

from routes import csrf_required, get_db
from services.auth_service import (
    SMART_PROMPTS,
    authenticate_user,
    check_rate_limit,
    consume_reset_token_and_set_password,
    create_password_reset_token,
    execute_pending_action,
    is_safe_next_url,
    register_student_account,
    safe_next_or_default,
    send_password_reset_email,
    verify_reset_token,
)

auth_bp = Blueprint("auth", __name__)


def _client_identifier() -> str:
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    return forwarded or (request.remote_addr or "local")


@auth_bp.route("/auth/prompt")
def smart_prompt():
    intent = request.args.get("intent", "my_future").strip()
    if intent not in SMART_PROMPTS:
        intent = "my_future"
    target_id = request.args.get("target_id", "").strip()
    next_url = safe_next_or_default(request.args.get("next"), url_for("home.home"))

    if intent.startswith("save_") and target_id:
        session["_pending_action"] = {
            "intent": intent,
            "target_id": target_id,
            "next": next_url,
        }

    prompt_meta = SMART_PROMPTS[intent]
    return render_template(
        "auth/prompt.html",
        intent=intent,
        target_id=target_id,
        next_url=next_url,
        prompt_meta=prompt_meta,
    )


@auth_bp.route("/login", methods=["GET", "POST"])
@csrf_required
def login():
    if current_user.is_authenticated:
        return redirect(url_for("student.my_future"))

    intent = (request.form.get("intent") or request.args.get("intent") or "").strip()
    prompt_meta = SMART_PROMPTS.get(intent)
    raw_next = request.form.get("next") or request.args.get("next")
    safe_next = raw_next.strip() if is_safe_next_url(raw_next) else ""
    db = get_db()

    if request.method == "POST":
        max_attempts = int(current_app.config.get("AUTH_RATE_LIMIT_LOGIN", 10))
        allowed, retry_after = check_rate_limit("login", _client_identifier(), max_attempts)
        if not allowed:
            flash(
                f"Too many sign-in attempts. Please wait {retry_after} seconds and try again.",
                "error",
            )
            return (
                render_template(
                    "auth/login.html",
                    next_url=safe_next,
                    intent=intent,
                    prompt_meta=prompt_meta,
                ),
                429,
            )

        email = request.form.get("email", "")
        password = request.form.get("password", "")
        remember = request.form.get("remember") in {"on", "1", "true", "yes"}

        user = authenticate_user(db, email, password)
        if not user:
            flash("Invalid email or password. Please check your details and try again.", "error")
            return render_template(
                "auth/login.html",
                next_url=safe_next,
                intent=intent,
                prompt_meta=prompt_meta,
                prefill_email=email.strip(),
            )

        login_user(user, remember=remember)
        pending = session.pop("_pending_action", None)
        if not pending and intent.startswith("save_") and request.form.get("target_id"):
            pending = {
                "intent": intent,
                "target_id": request.form.get("target_id", "").strip(),
                "next": safe_next or url_for("student.my_future"),
            }
        action_redirect, action_msg = execute_pending_action(db, user, pending)
        if action_msg:
            flash(action_msg, "success")
        if action_redirect:
            return redirect(action_redirect)
        if safe_next:
            return redirect(safe_next)
        return redirect(url_for("student.my_future"))

    return render_template(
        "auth/login.html",
        next_url=safe_next,
        intent=intent,
        prompt_meta=prompt_meta,
        prefill_email="",
    )


@auth_bp.route("/register", methods=["GET", "POST"])
@csrf_required
def register():
    if current_user.is_authenticated:
        return redirect(url_for("student.my_future"))

    intent = (request.form.get("intent") or request.args.get("intent") or "").strip()
    prompt_meta = SMART_PROMPTS.get(intent)
    raw_next = request.form.get("next") or request.args.get("next")
    safe_next = raw_next.strip() if is_safe_next_url(raw_next) else ""
    db = get_db()

    if request.method == "POST":
        max_attempts = int(current_app.config.get("AUTH_RATE_LIMIT_REGISTER", 6))
        allowed, retry_after = check_rate_limit("register", _client_identifier(), max_attempts)
        if not allowed:
            flash(
                f"Too many registration attempts. Please wait {retry_after} seconds and try again.",
                "error",
            )
            return (
                render_template(
                    "auth/register.html",
                    next_url=safe_next,
                    intent=intent,
                    prompt_meta=prompt_meta,
                ),
                429,
            )

        full_name = request.form.get("full_name", "")
        email = request.form.get("email", "")
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password")
        phone_number = request.form.get("phone_number", "")
        education_stage = request.form.get("education_stage", "")
        role = request.form.get("role", "student")

        # Require confirm_password when supplied by browser form
        if confirm_password is not None and password != confirm_password:
            flash("Passwords do not match. Please enter the same password twice.", "error")
            return render_template(
                "auth/register.html",
                next_url=safe_next,
                intent=intent,
                prompt_meta=prompt_meta,
                form_data=request.form,
            )

        require_terms = request.form.get("require_terms") == "1"
        accepted_terms = (
            request.form.get("accept_terms") in {"on", "1", "true", "yes"}
            if require_terms
            else True
        )

        user, err = register_student_account(
            db,
            full_name=full_name,
            email=email,
            password=password,
            role=role,
            phone_number=phone_number,
            education_stage=education_stage,
            accepted_terms=accepted_terms,
        )
        if err or not user:
            flash(err or "Could not create your account.", "error")
            return render_template(
                "auth/register.html",
                next_url=safe_next,
                intent=intent,
                prompt_meta=prompt_meta,
                form_data=request.form,
            )

        login_user(user)
        pending = session.pop("_pending_action", None)
        action_redirect, action_msg = execute_pending_action(db, user, pending)
        if action_msg:
            flash(f"Welcome to COLLEGENTRA! {action_msg}", "success")
        else:
            flash("Welcome to COLLEGENTRA! Your My Future Space is ready.", "success")
        if action_redirect:
            return redirect(action_redirect)
        if safe_next:
            return redirect(safe_next)
        return redirect(url_for("student.my_future"))

    return render_template(
        "auth/register.html",
        next_url=safe_next,
        intent=intent,
        prompt_meta=prompt_meta,
        form_data={},
    )


@auth_bp.route("/logout", methods=["POST"])
@login_required
@csrf_required
def logout():
    logout_user()
    session.clear()
    flash("You have been signed out safely.", "success")
    return redirect(url_for("home.home"))


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
@csrf_required
def forgot_password():
    if current_user.is_authenticated:
        return redirect(url_for("student.my_future"))

    dev_reset_url = None
    submitted = False
    if request.method == "POST":
        max_attempts = int(current_app.config.get("AUTH_RATE_LIMIT_RESET", 5))
        allowed, retry_after = check_rate_limit("reset", _client_identifier(), max_attempts)
        if not allowed:
            flash(
                f"Too many recovery requests. Please wait {retry_after} seconds and try again.",
                "error",
            )
            return render_template("auth/forgot_password.html", submitted=False), 429

        email = request.form.get("email", "").strip()
        db = get_db()
        raw_token, user = create_password_reset_token(db, email)
        if raw_token and user:
            reset_url = url_for("auth.reset_password", token=raw_token, _external=True)
            delivery = send_password_reset_email(user.email, reset_url)
            if delivery.get("local_dev"):
                dev_reset_url = delivery.get("dev_reset_url")

        submitted = True
        flash(
            "If an active account matches that email, a single-use password reset link has been sent.",
            "info",
        )

    return render_template(
        "auth/forgot_password.html",
        submitted=submitted,
        dev_reset_url=dev_reset_url,
    )


@auth_bp.route("/reset-password/<token>", methods=["GET", "POST"])
@csrf_required
def reset_password(token: str):
    db = get_db()
    valid_rec = verify_reset_token(db, token)
    if not valid_rec:
        return render_template("auth/reset_password.html", token_valid=False, token=token)

    if request.method == "POST":
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password")
        if confirm_password is not None and password != confirm_password:
            flash("Passwords do not match. Please enter the same password twice.", "error")
            return render_template("auth/reset_password.html", token_valid=True, token=token)

        ok, msg = consume_reset_token_and_set_password(db, token, password)
        if not ok:
            flash(msg, "error")
            return render_template("auth/reset_password.html", token_valid=True, token=token)

        flash(msg, "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/reset_password.html", token_valid=True, token=token)


@auth_bp.route("/privacy")
def privacy():
    return render_template("legal/privacy.html")


@auth_bp.route("/terms")
def terms():
    return render_template("legal/terms.html")
