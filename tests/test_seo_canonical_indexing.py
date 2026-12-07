"""Tests for Google Search Console canonicalization, noindex directives, robots.txt, and course indexing."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from app import create_app


def _make_app(tmp_path: Path):
    db_file = tmp_path / "seo_test.db"
    return create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SUPABASE_ENABLED": False,
            "SITE_BASE_URL": "https://collegentra.vercel.app",
            "DATABASE_PATH": db_file,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_file.as_posix()}",
            "SYNC_REPORTS_DIR": tmp_path / "reports",
            "DB_BACKUPS_DIR": tmp_path / "backups",
        }
    )


def test_canonical_urls_contact_support_and_college_filters(tmp_path):
    app = _make_app(tmp_path)
    client = app.test_client()

    # 1. /contact and /contact?query variations canonicalize to /contact (ignoring untrusted Host)
    for url in ("/contact", "/contact?page=/colleges&q=fees"):
        res = client.get(url, headers={"Host": "evil.example"})
        assert res.status_code == 200
        html = res.get_data(as_text=True)
        assert '<link rel="canonical" href="https://collegentra.vercel.app/contact">' in html
        assert "evil.example" not in html

    # 2. /support canonicalizes to /contact
    for url in ("/support", "/support?page=/degrees"):
        res = client.get(url)
        assert res.status_code == 200
        assert '<link rel="canonical" href="https://collegentra.vercel.app/contact">' in res.get_data(as_text=True)

    # 3. /colleges filter URLs canonicalize to /colleges while preserving filter functionality
    filtered = client.get("/colleges?course=B.Sc+Information+Technology")
    assert filtered.status_code == 200
    f_html = filtered.get_data(as_text=True)
    assert '<link rel="canonical" href="https://collegentra.vercel.app/colleges">' in f_html
    assert "B.Sc Information Technology" in f_html


def test_auth_pages_noindex_and_robots_txt_crawlable(tmp_path):
    app = _make_app(tmp_path)
    client = app.test_client()

    # 4. Login, registration, and password-reset pages return noindex, follow
    for path in ("/login", "/register", "/forgot-password", "/reset-password"):
        res = client.get(path)
        assert res.status_code == 200
        assert res.headers.get("X-Robots-Tag") == "noindex, follow"
        html = res.get_data(as_text=True)
        assert '<meta name="robots" content="noindex, follow">' in html
        assert 'rel="canonical"' not in html

    # 5. robots.txt allows Google to crawl auth pages for noindex while protecting private paths
    rob = client.get("/robots.txt")
    assert rob.status_code == 200
    rob_text = rob.get_data(as_text=True)
    for unblocked in ("/login", "/register", "/forgot-password", "/reset-password"):
        assert f"Disallow: {unblocked}" not in rob_text
    for protected in ("Disallow: /admin/", "Disallow: /my-future/", "Disallow: /api/", "Disallow: /auth/", "Disallow: /discover/results"):
        assert protected in rob_text


def test_computer_engineering_seo_and_sitemap_integrity(tmp_path):
    app = _make_app(tmp_path)
    client = app.test_client()

    # 6. Computer Engineering page is indexable, self-canonical, with unique meta description
    ce = client.get("/courses/computer-engineering")
    assert ce.status_code == 200
    assert "noindex" not in (ce.headers.get("X-Robots-Tag") or "")
    ce_html = ce.get_data(as_text=True)
    assert '<link rel="canonical" href="https://collegentra.vercel.app/courses/computer-engineering">' in ce_html
    assert "<title>Computer Engineering — COLLEGENTRA Learning World</title>" in ce_html
    assert "<h1>Computer Engineering</h1>" in ce_html
    assert '<meta name="description" content="Computer Engineering (B.Tech / B.E.) —' in ce_html
    assert "COLLEGENTRA — Understand degrees, explore courses, discover careers, and choose a college with confidence." not in ce_html

    # 7. Sitemap includes clean course URLs & /contact, excludes /support, auth, and query URLs
    sm = client.get("/sitemap.xml")
    assert sm.status_code == 200
    root = ET.fromstring(sm.get_data(as_text=True))
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = [el.text for el in root.findall("s:url/s:loc", ns)]
    assert "https://collegentra.vercel.app/contact" in locs
    assert "https://collegentra.vercel.app/support" not in locs
    assert "https://collegentra.vercel.app/courses/computer-engineering" in locs
    for loc in locs:
        assert loc.startswith("https://collegentra.vercel.app/")
        assert "?" not in loc
