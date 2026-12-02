"""Performance, WebP delivery, critical CSS, and caching regression checks."""
from __future__ import annotations


def test_homepage_eliminates_render_blocking_and_unpkg(client):
    res = client.get("/")
    assert res.status_code == 200
    html = res.get_data(as_text=True)

    # No external unpkg.com Lucide JS dependency anywhere in rendered HTML
    assert "unpkg.com/lucide" not in html
    # Critical CSS inlined in <head> & app CSS/Google Fonts loaded non-blocking
    assert "<style>" in html
    assert "app.min.css" in html
    assert "app.min.js" in html
    # LCP hero image preloaded and delivered with responsive WebP srcset + fetchpriority="high"
    assert "hero-campus-mobile.webp" in html
    assert "hero-campus.webp" in html
    assert "collegentra-emblem-hero.webp" in html
    assert 'fetchpriority="high"' in html
    assert 'width="960"' in html
    assert 'height="843"' in html


def test_static_cache_and_private_no_store_headers(client):
    img_res = client.get("/static/illustrations/hero-campus-mobile.webp")
    assert img_res.status_code == 200
    assert "max-age=2592000" in img_res.headers.get("Cache-Control", "")

    css_res = client.get("/static/css/app.min.css")
    assert css_res.status_code == 200
    assert "max-age=2592000" in css_res.headers.get("Cache-Control", "")

    login_res = client.get("/login")
    assert "no-store" in login_res.headers.get("Cache-Control", "")
