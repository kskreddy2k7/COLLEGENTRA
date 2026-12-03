"""Application configuration for COLLEGENTRA."""
from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

from datetime import timedelta

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
IS_VERCEL = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))
TMP_BASE = Path("/tmp") / "collegentra"


def _resolve_path(raw: str | None, default_rel: str) -> Path:
    candidate = Path(raw) if raw else Path(default_rel)
    if not candidate.is_absolute():
        candidate = BASE_DIR / candidate
    return candidate


class Config:
    """Base configuration loaded from environment variables."""

    BASE_DIR = BASE_DIR
    IS_VERCEL = IS_VERCEL
    SECRET_KEY = os.environ.get("SECRET_KEY", "collegentra-dev-secret-change-in-production")
    TEMPLATES_AUTO_RELOAD = bool(os.environ.get("FLASK_DEBUG") == "1")
    SEND_FILE_MAX_AGE_DEFAULT = 2592000
    ASSET_VERSION = os.environ.get("ASSET_VERSION", "20261202-1")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE
    REMEMBER_COOKIE_DURATION = timedelta(days=14)
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)

    # Password recovery & rate limiting
    RESET_TOKEN_EXPIRY_MINUTES = int(os.environ.get("RESET_TOKEN_EXPIRY_MINUTES", "30"))
    AUTH_RATE_LIMIT_LOGIN = int(os.environ.get("AUTH_RATE_LIMIT_LOGIN", "10"))
    AUTH_RATE_LIMIT_REGISTER = int(os.environ.get("AUTH_RATE_LIMIT_REGISTER", "6"))
    AUTH_RATE_LIMIT_RESET = int(os.environ.get("AUTH_RATE_LIMIT_RESET", "5"))
    AUTH_RATE_LIMIT_WINDOW_SECONDS = int(os.environ.get("AUTH_RATE_LIMIT_WINDOW_SECONDS", "300"))

    # Optional SMTP settings for production password reset delivery
    SMTP_HOST = os.environ.get("SMTP_HOST", "").strip()
    SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
    SMTP_USER = os.environ.get("SMTP_USER", "").strip()
    SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "").strip()
    SMTP_FROM = os.environ.get("SMTP_FROM", "").strip() or os.environ.get("SMTP_USER", "").strip()
    SMTP_USE_TLS = os.environ.get("SMTP_USE_TLS", "1") == "1"

    DATABASE_PATH = (
        Path(os.environ["DATABASE_PATH"])
        if os.environ.get("DATABASE_PATH")
        else (TMP_BASE / "collegentra.db" if IS_VERCEL else BASE_DIR / "database" / "collegentra.db")
    )
    SQLALCHEMY_DATABASE_URI = f"sqlite:///{DATABASE_PATH.as_posix()}"

    PUBLIC_SEED_DB_PATH = BASE_DIR / "data" / "public_seed.db"
    EXCEL_MASTER_PATH = _resolve_path(
        os.environ.get("EXCEL_MASTER_PATH"), "data/COLLEGENTRA_ALL_INDIA_COMPLETE_DATABASE.xlsx"
    )
    EXCEL_FALLBACK_PATH = BASE_DIR / "data" / "collegentra_master.xlsx"
    EXCEL_TEMPLATE_PATH = (
        TMP_BASE / "collegentra_master_template.xlsx"
        if IS_VERCEL
        else BASE_DIR / "data" / "templates" / "collegentra_master_template.xlsx"
    )

    # Read-only Google Sheets Export Synchronisation (no Google Cloud / OAuth required)
    GOOGLE_SHEETS_ID = (
        os.environ.get("GOOGLE_SHEETS_ID")
        or os.environ.get("GOOGLE_SHEETS_SPREADSHEET_ID")
        or "1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw"
    ).strip()
    GOOGLE_SHEETS_SPREADSHEET_ID = GOOGLE_SHEETS_ID
    GOOGLE_SHEETS_EXPORT_URL = (
        os.environ.get("GOOGLE_SHEETS_EXPORT_URL")
        or f"https://docs.google.com/spreadsheets/d/{GOOGLE_SHEETS_ID}/export?format=xlsx"
    ).strip()
    GOOGLE_SHEETS_URL = os.environ.get(
        "GOOGLE_SHEETS_URL",
        f"https://docs.google.com/spreadsheets/d/{GOOGLE_SHEETS_ID}/edit",
    ).strip()
    SYNC_TIMEOUT_SECONDS = int(
        os.environ.get("SYNC_TIMEOUT_SECONDS")
        or os.environ.get("GOOGLE_SHEETS_TIMEOUT_SECONDS")
        or "60"
    )
    GOOGLE_SHEETS_TIMEOUT_SECONDS = SYNC_TIMEOUT_SECONDS
    AUTO_REFRESH_SECONDS = int(os.environ.get("AUTO_REFRESH_SECONDS", "300"))
    ENABLE_AUTO_SHEETS_REFRESH = os.environ.get("ENABLE_AUTO_SHEETS_REFRESH", "1") == "1"
    CRON_SECRET = os.environ.get("CRON_SECRET", "").strip()
    SYNC_REPORTS_DIR = TMP_BASE / "sync_reports" if IS_VERCEL else BASE_DIR / "data" / "sync_reports"
    DB_BACKUPS_DIR = TMP_BASE / "backups" if IS_VERCEL else BASE_DIR / "database" / "backups"
    EDUCATIONAL_CONTENT_DIR = BASE_DIR / "data" / "educational_content"

    # Configurable exclusion list for main directory (default: IIT, NIT, IIIT)
    EXCLUDED_COLLEGE_TYPES = [
        item.strip().upper()
        for item in os.environ.get("EXCLUDED_COLLEGE_TYPES", "IIT,NIT,IIIT").split(",")
        if item.strip()
    ]

    # Optional external AI configuration; platform works fully without it
    AI_PROVIDER = os.environ.get("AI_PROVIDER", "").strip().lower()
    AI_API_KEY = os.environ.get("AI_API_KEY", "").strip()
    AI_MODEL = os.environ.get("AI_MODEL", "").strip()

    # Supabase Auth & RLS Database Integration (publishable key only — never store service_role keys)
    SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    SUPABASE_PUBLISHABLE_KEY = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "").strip()
    SUPABASE_ENABLED = bool(SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY)

    # Free Google Analytics 4 (loaded strictly when GA4_MEASUREMENT_ID is configured)
    GA4_MEASUREMENT_ID = os.environ.get("GA4_MEASUREMENT_ID", "").strip()
    SITE_BASE_URL = os.environ.get("SITE_BASE_URL", "https://collegentra.vercel.app").strip().rstrip("/")

    COLLEGES_PER_PAGE = 12
    MAX_COMPARISON_COLLEGES = 4


class TestConfig(Config):
    """Test configuration using isolated temporary paths when overridden."""

    TESTING = True
    WTF_CSRF_ENABLED = False
    SUPABASE_ENABLED = False
