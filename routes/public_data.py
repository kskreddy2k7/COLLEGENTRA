"""Cacheable JSON public data endpoints backed cleanly by Google Sheets allowlisted CSV exports."""
from __future__ import annotations

import hmac
from pathlib import Path

from flask import Blueprint, abort, current_app, jsonify, make_response, request

from services.public_sheets_gateway import (
    DOMAIN_TO_TABS,
    get_freshness_status,
    get_public_data_slice,
    maybe_auto_refresh_from_sheets,
)

public_data_bp = Blueprint("public_data", __name__)


@public_data_bp.route("/api/public-data/status")
def public_data_status():
    """Public read-only freshness status endpoint for smooth UI polling (never leaks secrets or traces)."""
    db_manager = current_app.extensions["db_manager"]
    reports_dir = Path(current_app.config["SYNC_REPORTS_DIR"])
    spreadsheet_id = current_app.config.get("GOOGLE_SHEETS_ID", "1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw")
    status = get_freshness_status(db_manager, reports_dir, spreadsheet_id=spreadsheet_id)
    payload = {
        "connection_status": status["connection_status"],
        "version": status["version"],
        "last_success_utc": status["last_success_utc"],
        "display_updated": status["display_updated"],
        "next_refresh_utc": status["next_refresh_utc"],
        "counts": status["counts"],
        "stale_fallback": status["stale_fallback"],
    }
    resp = make_response(jsonify(payload), 200)
    resp.headers["Cache-Control"] = "public, max-age=0, s-maxage=30, stale-while-revalidate=60"
    return resp


@public_data_bp.route("/api/cron/refresh", methods=["GET", "POST"])
def cron_refresh():
    """Protected scheduled refresh hook triggered cleanly with CRON_SECRET."""
    configured_secret = (current_app.config.get("CRON_SECRET") or "").strip()
    if not configured_secret:
        return jsonify({"error": "Scheduled cron secret is not configured."}), 403

    auth_header = (request.headers.get("Authorization") or "").strip()
    bearer_token = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
    header_token = (request.headers.get("X-Cron-Secret") or "").strip()
    candidate = bearer_token or header_token
    if not candidate or not hmac.compare_digest(candidate, configured_secret):
        return jsonify({"error": "Unauthorized cron request."}), 401

    res = maybe_auto_refresh_from_sheets(
        db_manager=current_app.extensions["db_manager"],
        reports_dir=Path(current_app.config["SYNC_REPORTS_DIR"]),
        backups_dir=Path(current_app.config["DB_BACKUPS_DIR"]),
        spreadsheet_id=current_app.config.get("GOOGLE_SHEETS_ID", "1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw"),
        timeout=min(int(current_app.config.get("SYNC_TIMEOUT_SECONDS", 12)), 15),
        ttl_seconds=int(current_app.config.get("AUTO_REFRESH_SECONDS", 300)),
        force=True,
    )
    current_app.extensions.pop("public_home_cache", None)
    resp = make_response(
        jsonify(
            {
                "status": "ok",
                "version": res.get("version"),
                "refreshed": bool(res.get("refreshed")),
                "changes_applied": bool(res.get("changes_applied")),
                "stale_fallback": bool(res.get("stale_fallback")),
                "last_success_utc": res.get("last_success_utc"),
            }
        ),
        200,
    )
    resp.headers["Cache-Control"] = "private, no-store"
    return resp


@public_data_bp.route("/api/public-data/<domain>")
def public_data_endpoint(domain: str):
    key = (domain or "").strip().lower()
    if key not in DOMAIN_TO_TABS:
        abort(404)

    # Note: Never accept arbitrary URLs or GIDs from visitors; always use configured allowlisted ID
    db_manager = current_app.extensions["db_manager"]
    reports_dir = current_app.config["SYNC_REPORTS_DIR"]
    spreadsheet_id = current_app.config.get("GOOGLE_SHEETS_ID", "1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw")
    timeout = int(current_app.config.get("SYNC_TIMEOUT_SECONDS", 12))
    ttl = int(current_app.config.get("AUTO_REFRESH_SECONDS", 300))

    payload = get_public_data_slice(
        key,
        db_manager=db_manager,
        reports_dir=reports_dir,
        spreadsheet_id=spreadsheet_id,
        timeout=min(timeout, 15),
        ttl_seconds=ttl,
    )

    resp = make_response(jsonify(payload), 200)
    resp.headers["Cache-Control"] = "public, max-age=60, s-maxage=300, stale-while-revalidate=600"
    resp.headers["CDN-Cache-Control"] = "public, s-maxage=300, stale-while-revalidate=600"
    resp.headers["Vercel-CDN-Cache-Control"] = "public, s-maxage=300, stale-while-revalidate=600"
    return resp
