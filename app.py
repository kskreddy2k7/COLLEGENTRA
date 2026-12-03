"""COLLEGENTRA Flask application factory and runtime initialization."""
from __future__ import annotations

import json
import logging
import shutil
import time
from pathlib import Path
from typing import Any

from flask import Flask, g, jsonify, make_response, redirect, render_template, request, session, url_for
from flask_login import LoginManager, current_user
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config
from database.db import DatabaseManager
from database.seed_education import seed_educational_content
from models.user import User
from routes import get_csrf_token, optional_csrf_token
from routes.admin import admin_bp
from routes.admissions import admissions_bp
from routes.ai_guide import ai_guide_bp
from routes.auth import auth_bp
from routes.careers import careers_bp
from routes.colleges import colleges_bp
from routes.comparison import comparison_bp
from routes.courses import courses_bp
from routes.education import education_bp
from routes.home import home_bp
from routes.public_data import public_data_bp
from routes.student import student_bp
from routes.support import support_bp
from services.public_sheets_gateway import maybe_auto_refresh_from_sheets
from services.auth_service import is_safe_next_url
from services.excel_template import create_master_template
from services.support_service import (
    OFFICIAL_INSTAGRAM_HANDLE,
    OFFICIAL_INSTAGRAM_URL,
    OFFICIAL_SUPPORT_EMAIL,
    SUGGESTION_CATEGORIES,
    SUPPORT_CATEGORIES,
    VISITOR_ROLES,
    build_support_mailto,
    resolve_contextual_help,
)
from scripts.process_brand_logo import ensure_brand_assets


def create_app(config_overrides: dict[str, Any] | None = None) -> Flask:
    app = Flask(__name__)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
    app.config.from_object(Config)
    if config_overrides:
        app.config.update(config_overrides)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    db_path = Path(app.config["DATABASE_PATH"])
    seed_db_path = Path(app.config.get("PUBLIC_SEED_DB_PATH", ""))
    copied_seed = False
    if not app.config.get("TESTING") and not db_path.exists() and seed_db_path and seed_db_path.exists():
        db_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(seed_db_path, db_path)
        copied_seed = True

    db_manager = DatabaseManager(db_path)
    db_manager.init_schema()
    seed_educational_content(db_manager)

    if copied_seed and app.config.get("IS_VERCEL"):
        reports_dir = Path(app.config["SYNC_REPORTS_DIR"])
        reports_dir.mkdir(parents=True, exist_ok=True)
        meta_path = reports_dir / "auto_refresh_meta.json"
        if not meta_path.exists():
            meta_path.write_text(
                json.dumps(
                    {
                        "connection_status": "Connected (Seed initialized; auto-revalidating every 5 min)",
                        "last_checked_epoch": time.time(),
                        "version": "seed-initial",
                        "validation_errors": 0,
                        "latest_result": "Ready for 5-minute automatic Google Sheets refresh",
                        "stale_fallback": False,
                    }
                ),
                encoding="utf-8",
            )

    # Ensure empty import template exists if writable (skip safely on read-only serverless bundles)
    template_path = Path(app.config["EXCEL_TEMPLATE_PATH"])
    if not template_path.exists():
        try:
            create_master_template(template_path)
        except OSError:
            pass

    app.extensions["db_manager"] = db_manager

    # Flask-Login setup with session_version enforcement & smart login prompts
    login_manager = LoginManager()
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Sign in to save courses, colleges, and comparisons to My Future Space."
    login_manager.login_message_category = "info"
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_token: str) -> Any:
        from services.supabase_client import is_supabase_enabled, restore_authenticated_user

        if is_supabase_enabled():
            expected_uid = str(user_token).split(":", 1)[0]
            return restore_authenticated_user(expected_user_id=expected_uid)

        raw_id, _, raw_ver = str(user_token).partition(":")
        with db_manager.session() as s:
            try:
                user = s.get(User, int(raw_id))
            except (TypeError, ValueError):
                return None
            if not user or user.account_status != "active":
                return None
            if raw_ver and str(user.session_version or 1) != raw_ver:
                return None
            return user

    @login_manager.unauthorized_handler
    def handle_unauthorized():
        endpoint = request.endpoint or ""
        save_intent_map = {
            "student.save_course": ("save_course", "course_id"),
            "student.save_college": ("save_college", "college_id"),
            "student.save_career": ("save_career", "career_id"),
        }
        if endpoint in save_intent_map and request.method == "POST":
            intent, field_name = save_intent_map[endpoint]
            target_id = request.form.get(field_name, "").strip()
            raw_next = request.form.get("next") or request.referrer
            safe_next = raw_next.strip() if is_safe_next_url(raw_next) else "/"
            session["_pending_action"] = {
                "intent": intent,
                "target_id": target_id,
                "next": safe_next,
            }
            return redirect(
                url_for("auth.smart_prompt", intent=intent, target_id=target_id, next=safe_next)
            )
        if endpoint == "comparison.save_comparison":
            raw_next = request.referrer or url_for("comparison.compare_colleges")
            safe_next = raw_next.strip() if is_safe_next_url(raw_next) else "/compare/colleges"
            return redirect(url_for("auth.smart_prompt", intent="save_comparison", next=safe_next))
        safe_next = request.full_path.rstrip("?") if is_safe_next_url(request.full_path) else url_for("student.my_future")
        return redirect(url_for("auth.login", intent="my_future", next=safe_next))

    @app.teardown_appcontext
    def close_db_session(_exc=None):
        db_session = g.pop("db_session", None)
        if db_session is not None:
            db_session.close()

    # Evaluate brand assets and load critical CSS once per worker boot (zero per-request disk overhead)
    import hashlib
    static_dir = Path(app.static_folder)
    cached_brand_assets = ensure_brand_assets(static_dir)
    critical_css_path = static_dir / "css" / "critical.min.css"
    cached_critical_css = critical_css_path.read_text(encoding="utf-8") if critical_css_path.exists() else ""
    hasher = hashlib.sha256()
    for rel_asset in ("css/app.min.css", "js/app.min.js"):
        ap = static_dir / rel_asset
        if ap.exists():
            hasher.update(ap.read_bytes())
    asset_version = f"20261202-{hasher.hexdigest()[:8]}"

    def _read_freshness_label() -> str:
        meta_file = Path(app.config["SYNC_REPORTS_DIR"]) / "auto_refresh_meta.json"
        if meta_file.exists():
            try:
                m = json.loads(meta_file.read_text(encoding="utf-8"))
                ts = m.get("last_success_utc")
                if ts:
                    return f"Updated {str(ts)[:10]}"
            except Exception:
                pass
        return "Explore colleges across India."

    def _safe_ga4_id() -> str:
        import re
        raw = str(app.config.get("GA4_MEASUREMENT_ID") or "").strip()
        return raw if re.fullmatch(r"G-[A-Za-z0-9]+", raw) else ""

    # Template helpers & filters
    @app.context_processor
    def inject_globals():
        ctx_help = resolve_contextual_help(request.endpoint, request.path)
        pending_ga = session.pop("_ga_pending_events", None) if "_ga_pending_events" in session else None
        return {
            "csrf_token": optional_csrf_token,
            "excluded_college_types": app.config.get("EXCLUDED_COLLEGE_TYPES", ["IIT", "NIT", "IIIT"]),
            "brand_assets": cached_brand_assets,
            "critical_css": cached_critical_css,
            "asset_version": asset_version,
            "ga4_measurement_id": _safe_ga4_id(),
            "pending_ga_events": pending_ga,
            "contextual_help": ctx_help,
            "freshness_updated_label": _read_freshness_label(),
            "support_contact": {
                "instagram_handle": OFFICIAL_INSTAGRAM_HANDLE,
                "instagram_url": OFFICIAL_INSTAGRAM_URL,
                "email": OFFICIAL_SUPPORT_EMAIL,
                "mailto_default": build_support_mailto(page_name=ctx_help["page_label"]),
            },
            "support_categories": SUPPORT_CATEGORIES,
            "suggestion_categories": SUGGESTION_CATEGORIES,
            "visitor_roles": VISITOR_ROLES,
        }

    @app.before_request
    def auto_refresh_public_sheets_data():
        if app.config.get("TESTING") or not app.config.get("ENABLE_AUTO_SHEETS_REFRESH", True):
            return
        if request.method != "GET":
            return
        path = request.path or ""
        if path.startswith(("/colleges", "/compare/colleges", "/admissions", "/scholarships")):
            res = maybe_auto_refresh_from_sheets(
                db_manager=db_manager,
                reports_dir=Path(app.config["SYNC_REPORTS_DIR"]),
                backups_dir=Path(app.config["DB_BACKUPS_DIR"]),
                spreadsheet_id=app.config.get("GOOGLE_SHEETS_ID", "1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw"),
                timeout=min(int(app.config.get("SYNC_TIMEOUT_SECONDS", 12)), 12),
                ttl_seconds=int(app.config.get("AUTO_REFRESH_SECONDS", 300)),
            )
            if res.get("changes_applied"):
                app.extensions.pop("public_home_cache", None)

    @app.after_request
    def apply_performance_headers(response):
        path = request.path or ""
        if path.startswith("/static/"):
            response.headers["Cache-Control"] = "public, max-age=2592000, stale-while-revalidate=86400"
        elif path == "/api/public-data/status":
            response.headers["Cache-Control"] = "public, max-age=0, s-maxage=30, stale-while-revalidate=60"
        elif path == "/api/cron/refresh":
            response.headers["Cache-Control"] = "private, no-store"
        elif path.startswith("/api/public-data/"):
            response.headers["Cache-Control"] = "public, max-age=60, s-maxage=300, stale-while-revalidate=600"
            response.headers["CDN-Cache-Control"] = "public, s-maxage=300, stale-while-revalidate=600"
            response.headers["Vercel-CDN-Cache-Control"] = "public, s-maxage=300, stale-while-revalidate=600"
        elif path.startswith(("/my-future", "/admin", "/login", "/register", "/auth/", "/reset-password", "/forgot-password", "/api/csrf-token", "/ai-guide", "/support", "/discover")):
            response.headers.setdefault("Cache-Control", "private, no-store")
        elif (
            request.method == "GET"
            and response.status_code == 200
            and not current_user.is_authenticated
            and not response.headers.getlist("Set-Cookie")
            and (
                path == "/"
                or path.startswith(("/degrees", "/courses", "/careers", "/colleges", "/compare", "/admissions", "/scholarships", "/explore"))
            )
        ):
            response.headers["Cache-Control"] = "public, max-age=60, s-maxage=300, stale-while-revalidate=600"
            response.headers["CDN-Cache-Control"] = "public, s-maxage=300, stale-while-revalidate=600"
            response.headers["Vercel-CDN-Cache-Control"] = "public, s-maxage=300, stale-while-revalidate=600"
        else:
            response.headers.setdefault("Cache-Control", "private, no-store")
        return response

    @app.template_filter("display_val")
    def display_val_filter(value: Any, fallback: str = "Not published") -> str:
        if value is None:
            return fallback
        text = str(value).strip()
        return text if text else fallback

    @app.template_filter("inr")
    def format_inr_filter(value: Any, fallback: str = "Not published", is_salary: bool = False) -> str:
        if value is None or value == "":
            return fallback
        try:
            num = float(value)
            if is_salary and num >= 100000:
                lakhs = num / 100000.0
                return f"₹{int(num):,} (₹{lakhs:.2f} LPA)"
            return f"₹{int(num):,}"
        except (TypeError, ValueError):
            return str(value)

    @app.template_filter("split_csv")
    def split_csv_filter(value: Any) -> list[str]:
        if not value:
            return []
        return [item.strip() for item in str(value).split(",") if item.strip()]

    # Blueprints
    app.register_blueprint(home_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(education_bp)
    app.register_blueprint(courses_bp)
    app.register_blueprint(careers_bp)
    app.register_blueprint(colleges_bp)
    app.register_blueprint(admissions_bp)
    app.register_blueprint(comparison_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(ai_guide_bp)
    app.register_blueprint(support_bp)
    app.register_blueprint(public_data_bp)

    @app.route("/robots.txt")
    def robots_txt():
        body = "User-agent: *\nAllow: /\nDisallow: /admin/\nDisallow: /my-future/\n"
        resp = make_response(body, 200)
        resp.headers["Content-Type"] = "text/plain; charset=utf-8"
        resp.headers["Cache-Control"] = "public, max-age=86400, s-maxage=86400"
        return resp

    @app.route("/api/csrf-token")
    def issue_csrf_token():
        resp = make_response(jsonify({"csrf_token": get_csrf_token()}), 200)
        resp.headers["Cache-Control"] = "private, no-store"
        return resp

    @app.errorhandler(403)
    def forbidden(_err):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def server_error(_err):
        return render_template("errors/500.html"), 500

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=False)
