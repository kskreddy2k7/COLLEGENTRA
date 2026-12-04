"""Authentication, registration, email verification, password recovery, smart prompts, and privacy routes."""
from __future__ import annotations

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
    is_valid_email,
    normalize_email,
    register_student_account,
    safe_next_or_default,
    send_password_reset_email,
    validate_password_strength,
    validate_phone_number,
    verify_reset_token,
)
from services.supabase_client import (
    is_supabase_enabled,
    sb_exchange_auth_callback,
    sb_login_user,
    sb_logout_user,
    sb_register_user,
    sb_request_password_reset,
    sb_resend_verification,
    sb_save_discovery_preferences,
    sb_update_password_with_session,
)

auth_bp = Blueprint("auth", __name__)


def _client_identifier() -> str:
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    return forwarded or (request.remote_addr or "local")


def _build_email_verification_callback_url() -> str:
    """Build the trusted Supabase email verification callback URL from SITE_BASE_URL."""
    base_url = (current_app.config.get("SITE_BASE_URL") or "https://collegentra.vercel.app").strip().rstrip("/")
    if not base_url.startswith(("https://", "http://")):
        base_url = "https://collegentra.vercel.app"
    callback_path = url_for("auth.auth_callback", _external=False)
    return f"{base_url}{callback_path}"


def _sync_session_discovery_to_supabase(user) -> None:
    if not is_supabase_enabled():
        return
    gd = session.get("guided_discovery") or {}
    answers = gd.get("answers")
    if answers:
        try:
            sb_save_discovery_preferences(str(user.user_id), answers)
        except Exception:
            pass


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

        if is_supabase_enabled():
            user, err = sb_login_user(email, password)
            if not user:
                flash(err or "Invalid email or password. Please check your details and try again.", "error")
                unverified = email.strip() if (err and "verify" in err.lower()) else ""
                return render_template(
                    "auth/login.html",
                    next_url=safe_next,
                    intent=intent,
                    prompt_meta=prompt_meta,
                    prefill_email=email.strip(),
                    unverified_email=unverified,
                )
        else:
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
        session.setdefault("_ga_pending_events", []).append({"event": "login", "params": {"method": "email"}})
        _sync_session_discovery_to_supabase(user)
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
        role = role if role in {"student", "parent"} else "student"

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

        if is_supabase_enabled():
            clean_name = full_name.strip()
            clean_email = normalize_email(email)
            ok_pw, pw_msg = validate_password_strength(password)
            ok_phone, clean_phone_or_err = validate_phone_number(phone_number)
            err_msg = None
            if not clean_name or len(clean_name) < 2:
                err_msg = "Please enter your full name."
            elif not is_valid_email(clean_email):
                err_msg = "Please enter a valid email address."
            elif not ok_pw:
                err_msg = pw_msg
            elif not ok_phone:
                err_msg = clean_phone_or_err
            elif not accepted_terms:
                err_msg = "Please accept the Privacy Policy and Terms of Use to create an account."

            if err_msg:
                flash(err_msg, "error")
                return render_template(
                    "auth/register.html",
                    next_url=safe_next,
                    intent=intent,
                    prompt_meta=prompt_meta,
                    form_data=request.form,
                )

            res = sb_register_user(
                full_name=clean_name,
                email=clean_email,
                password=password,
                role=role,
                phone_number=clean_phone_or_err,
                education_stage=education_stage,
                email_redirect_to=_build_email_verification_callback_url(),
            )
            if res.get("error"):
                flash(res["error"], "error")
                return render_template(
                    "auth/register.html",
                    next_url=safe_next,
                    intent=intent,
                    prompt_meta=prompt_meta,
                    form_data=request.form,
                )

            if res.get("email_confirmation_required") and not res.get("session_active"):
                return render_template("auth/verify_pending.html", email=clean_email)

            user = res["user"]
        else:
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
        session.setdefault("_ga_pending_events", []).append({"event": "sign_up", "params": {"method": "email"}})
        _sync_session_discovery_to_supabase(user)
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


@auth_bp.route("/auth/resend-verification", methods=["POST"])
@csrf_required
def resend_verification():
    if not is_supabase_enabled():
        return redirect(url_for("auth.login"))
    email = request.form.get("email", "").strip()
    if not is_valid_email(normalize_email(email)):
        flash("Please enter a valid email address.", "error")
        return redirect(url_for("auth.login"))
    _ok, msg = sb_resend_verification(email, email_redirect_to=_build_email_verification_callback_url())
    flash(msg, "info")
    return render_template("auth/verify_pending.html", email=normalize_email(email))


@auth_bp.route("/auth/callback")
def auth_callback():
    if not is_supabase_enabled():
        return redirect(url_for("auth.login"))

    err_desc = request.args.get("error_description", "").strip()
    if err_desc:
        flash(err_desc, "error")
        return redirect(url_for("auth.login"))

    code = request.args.get("code", "").strip()
    token_hash = request.args.get("token_hash", "").strip()
    otp_type = request.args.get("type", "").strip()
    if code or (token_hash and otp_type):
        user, err = sb_exchange_auth_callback(
            auth_code=code, token_hash=token_hash, otp_type=otp_type
        )
        if err or not user:
            flash(err or "Verification link is invalid or expired.", "error")
            return redirect(url_for("auth.login"))
        login_user(user)
        session.setdefault("_ga_pending_events", []).append({"event": "sign_up", "params": {"method": "email"}})
        _sync_session_discovery_to_supabase(user)
        if otp_type == "recovery":
            return redirect(url_for("auth.reset_password"))
        db = get_db()
        pending = session.pop("_pending_action", None)
        action_redirect, action_msg = execute_pending_action(db, user, pending)
        flash(action_msg or "Your email is verified and your account is ready!", "success")
        return redirect(action_redirect or url_for("student.my_future"))

    # Render client-side fragment bridge for implicit #access_token callbacks
    return render_template("auth/callback.html")


@auth_bp.route("/auth/session-exchange", methods=["POST"])
@csrf_required
def session_exchange():
    if not is_supabase_enabled():
        return jsonify({"ok": False, "error": "Supabase authentication is not enabled."}), 400
    data = request.get_json(silent=True) or {}
    access_token = (data.get("access_token") or "").strip()
    refresh_token = (data.get("refresh_token") or "").strip()
    flow_type = (data.get("type") or "").strip().lower()
    if not access_token:
        return jsonify({"ok": False, "error": "Missing access token."}), 400

    user, err = sb_exchange_auth_callback(
        access_token=access_token, refresh_token=refresh_token
    )
    if err or not user:
        return jsonify({"ok": False, "error": err or "Invalid session token."}), 401

    login_user(user)
    _sync_session_discovery_to_supabase(user)
    if flow_type == "recovery":
        return jsonify({"ok": True, "redirect": url_for("auth.reset_password")})

    db = get_db()
    pending = session.pop("_pending_action", None)
    action_redirect, _ = execute_pending_action(db, user, pending)
    return jsonify({"ok": True, "redirect": action_redirect or url_for("student.my_future")})


@auth_bp.route("/logout", methods=["POST"])
@login_required
@csrf_required
def logout():
    if is_supabase_enabled():
        sb_logout_user()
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
        if is_supabase_enabled():
            if is_valid_email(normalize_email(email)):
                sb_request_password_reset(email, redirect_to=url_for("auth.reset_password", _external=True))
            submitted = True
            flash(
                "If an active account matches that email, a password reset link has been sent to your inbox.",
                "info",
            )
        else:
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


@auth_bp.route("/reset-password", methods=["GET", "POST"])
@auth_bp.route("/reset-password/<token>", methods=["GET", "POST"])
@csrf_required
def reset_password(token: str = ""):
    if is_supabase_enabled():
        code = request.args.get("code", "").strip()
        token_hash = request.args.get("token_hash", "").strip()
        otp_type = request.args.get("type", "").strip() or "recovery"
        if request.method == "GET" and (code or token_hash):
            user, err = sb_exchange_auth_callback(
                auth_code=code, token_hash=token_hash, otp_type=otp_type
            )
            if user:
                login_user(user)
            else:
                flash(err or "This recovery link is invalid or expired.", "error")
                return render_template("auth/reset_password.html", token_valid=False, token="", supabase_mode=True)

        has_recovery_session = bool(session.get("sb_access_token") and session.get("sb_refresh_token"))
        if request.method == "POST":
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password")
            if confirm_password is not None and password != confirm_password:
                flash("Passwords do not match. Please enter the same password twice.", "error")
                return render_template("auth/reset_password.html", token_valid=has_recovery_session, token="", supabase_mode=True)
            ok_pw, pw_msg = validate_password_strength(password)
            if not ok_pw:
                flash(pw_msg, "error")
                return render_template("auth/reset_password.html", token_valid=has_recovery_session, token="", supabase_mode=True)

            ok, msg = sb_update_password_with_session(password)
            if not ok:
                flash(msg, "error")
                return render_template("auth/reset_password.html", token_valid=has_recovery_session, token="", supabase_mode=True)

            sb_logout_user()
            logout_user()
            session.clear()
            flash("Your password has been updated. Please sign in with your new password.", "success")
            return redirect(url_for("auth.login"))

        return render_template(
            "auth/reset_password.html",
            token_valid=has_recovery_session,
            token="",
            supabase_mode=True,
        )

    # Legacy SQLite fallback (offline unit tests)
    if not token:
        return render_template("auth/reset_password.html", token_valid=False, token="", supabase_mode=False)
    db = get_db()
    valid_rec = verify_reset_token(db, token)
    if not valid_rec:
        return render_template("auth/reset_password.html", token_valid=False, token=token, supabase_mode=False)

    if request.method == "POST":
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password")
        if confirm_password is not None and password != confirm_password:
            flash("Passwords do not match. Please enter the same password twice.", "error")
            return render_template("auth/reset_password.html", token_valid=True, token=token, supabase_mode=False)

        ok, msg = consume_reset_token_and_set_password(db, token, password)
        if not ok:
            flash(msg, "error")
            return render_template("auth/reset_password.html", token_valid=True, token=token, supabase_mode=False)

        flash(msg, "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/reset_password.html", token_valid=True, token=token, supabase_mode=False)


@auth_bp.route("/privacy")
def privacy():
    return render_template("legal/privacy.html")


@auth_bp.route("/terms")
def terms():
    return render_template("legal/terms.html")
