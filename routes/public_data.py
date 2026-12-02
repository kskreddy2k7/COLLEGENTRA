"""Cacheable JSON public data endpoints backed cleanly by Google Sheets allowlisted CSV exports."""
from __future__ import annotations

from flask import Blueprint, abort, current_app, jsonify, make_response, request

from services.public_sheets_gateway import DOMAIN_TO_TABS, get_public_data_slice

public_data_bp = Blueprint("public_data", __name__)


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
