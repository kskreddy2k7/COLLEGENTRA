"""Homepage, navigation, guidance API, and error page tests."""
from __future__ import annotations


def test_homepage_renders_brand_and_navigation(client):
    res = client.get("/")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "COLLEGENTRA" in html
    assert "Discover your" in html
    assert "you imagine." in html
    assert "menuToggle" in html
    assert "/degrees" in html
    assert "/courses" in html
    assert "/careers" in html
    assert "/colleges" in html


def test_modular_visual_assets_serve_200(client):
    for asset in [
        "/static/css/theme.css",
        "/static/css/hero.css",
        "/static/css/components.css",
        "/static/css/responsive.css",
        "/static/js/navigation.js",
        "/static/js/interactions.js",
        "/static/illustrations/hero-campus.jpg",
        "/static/illustrations/page-discover.jpg",
        "/static/illustrations/page-admissions.jpg",
    ]:
        res = client.get(asset)
        assert res.status_code == 200, f"Asset failed: {asset}"


def test_guidance_api_returns_links(client):
    res = client.post(
        "/api/guidance",
        json={"stage": "completed", "interest": "electronics", "route": "homepage-discovery"},
    )
    assert res.status_code == 200
    data = res.get_json()
    assert "suggestions" in data
    assert len(data["suggestions"]) >= 1
    assert any("Electronics" in s for s in data["suggestions"])


def test_404_renders_clean_error_page(client):
    res = client.get("/nonexistent-route-xyz")
    assert res.status_code == 404
    assert "We couldn't find that page" in res.get_data(as_text=True)


def test_official_brand_palette_and_logo_processor(client, tmp_path):
    css_res = client.get("/static/css/main.css")
    assert css_res.status_code == 200
    css = css_res.get_data(as_text=True)
    assert "#FFF9F0" in css
    assert "#E9B64F" in css
    assert "#F5A623" in css
    assert "#C96719" in css
    assert "#71391F" in css
    assert "#747B25" in css
    assert "#F1E5D2" in css
    assert "#38281F" in css
    assert "#21152E" not in css
    assert "#D8F36A" not in css

    # Verify logo processing preserves square emblem and generates transparent/mobile/favicon variants
    from PIL import Image
    from scripts.process_brand_logo import process_logo

    src = tmp_path / "collegentra-logo.png"
    img = Image.new("RGB", (200, 200), (255, 249, 240))
    for x in range(60, 140):
        for y in range(60, 140):
            img.putpixel((x, y), (113, 57, 31))
    img.save(src)

    static_tmp = tmp_path / "static"
    outputs = process_logo(src, static_tmp)
    assert outputs["transparent"].exists()
    assert outputs["hero"].exists()
    assert outputs["mobile"].exists()
    assert outputs["favicon_png"].exists()
    assert outputs["favicon_ico"].exists()
    with Image.open(outputs["transparent"]) as t_img:
        assert t_img.mode == "RGBA"
        assert t_img.getpixel((0, 0))[3] == 0
        assert t_img.getpixel((128, 128))[3] == 255
