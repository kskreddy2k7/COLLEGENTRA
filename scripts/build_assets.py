"""Generate optimized WebP responsive images, critical inline CSS, and minified CSS/JS bundles."""
from __future__ import annotations

import re
from pathlib import Path
from PIL import Image

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"


def minify_css(raw: str) -> str:
    # Strip block comments cleanly without breaking selector hyphens or calc() arithmetic
    text = re.sub(r"/\*[\s\S]*?\*/", "", raw)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s*([{}:;,])\s*", r"\1", text)
    text = re.sub(r";}", "}", text)
    return text.strip()


def minify_js_bundle(files: list[Path]) -> str:
    """Safely join and strip leading full-line comments / blank lines without mangling regex or strings."""
    chunks: list[str] = []
    for p in files:
        lines = []
        in_block_comment = False
        for line in p.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("/*"):
                if "*/" not in stripped:
                    in_block_comment = True
                continue
            if in_block_comment:
                if "*/" in stripped:
                    in_block_comment = False
                continue
            if not stripped or stripped.startswith("//"):
                continue
            lines.append(line.rstrip())
        chunks.append("\n".join(lines))
    return "\n;\n".join(chunks)


def build_webp_images() -> dict[str, tuple[int, int]]:
    report: dict[str, tuple[int, int]] = {}
    illus_dir = STATIC_DIR / "illustrations"
    imgs_dir = STATIC_DIR / "images"

    for jpg in sorted(illus_dir.glob("*.jpg")):
        orig_bytes = jpg.stat().st_size
        with Image.open(jpg) as im:
            rgb = im.convert("RGB")
            # Desktop WebP (cap width to 960px for crisp Retina card display)
            desk = rgb.copy()
            if desk.width > 960:
                desk.thumbnail((960, 960), Image.Resampling.LANCZOS)
            desk_out = jpg.with_suffix(".webp")
            desk.save(desk_out, format="WEBP", quality=80, method=6)

            # Mobile WebP (520px width matches mobile cards + 2x DPR nicely)
            mob = rgb.copy()
            mob.thumbnail((520, 520), Image.Resampling.LANCZOS)
            mob_out = jpg.with_name(f"{jpg.stem}-mobile.webp")
            mob.save(mob_out, format="WEBP", quality=78, method=6)

        report[desk_out.name] = (orig_bytes, desk_out.stat().st_size)
        report[mob_out.name] = (orig_bytes, mob_out.stat().st_size)

    # Emblem WebP conversions sized to exact UI display dimensions
    emblem_specs = [
        ("collegentra-emblem-hero.png", 96, 86),
        ("collegentra-emblem-transparent.png", 96, 86),
        ("collegentra-emblem-mobile.png", 72, 84),
    ]
    for fname, size, q in emblem_specs:
        src = imgs_dir / fname
        if not src.exists():
            continue
        orig_bytes = src.stat().st_size
        with Image.open(src) as im:
            rgba = im.convert("RGBA")
            rgba.thumbnail((size, size), Image.Resampling.LANCZOS)
            out = src.with_suffix(".webp")
            rgba.save(out, format="WEBP", quality=q, method=6)
        report[out.name] = (orig_bytes, out.stat().st_size)

    return report


def build_bundles() -> tuple[int, int, int]:
    css_dir = STATIC_DIR / "css"
    js_dir = STATIC_DIR / "js"

    theme_css = (css_dir / "theme.css").read_text(encoding="utf-8")
    hero_css = (css_dir / "hero.css").read_text(encoding="utf-8")
    comp_css = (css_dir / "components.css").read_text(encoding="utf-8")
    resp_css = (css_dir / "responsive.css").read_text(encoding="utf-8")

    # Critical CSS: theme tokens + above-the-fold header, hero, starting-points & floating trigger
    critical_header_rules = """
    .site-header{height:78px;padding:0 6%;display:flex;align-items:center;justify-content:space-between;background:rgba(255,249,240,.94);position:sticky;top:0;z-index:60;border-bottom:1px solid var(--line)}
    .brand{display:inline-flex;align-items:center;gap:11px;font-weight:800;font-size:18px;letter-spacing:.02em;color:var(--cocoa)}
    .brand-logo-img img,.brand-logo-mobile img{width:100%;height:100%;object-fit:contain;display:block}
    .brand-logo-img{width:40px;height:40px;object-fit:contain;display:block;flex-shrink:0}
    .brand-logo-mobile{display:none;width:32px;height:32px;object-fit:contain;flex-shrink:0}
    .main-nav{display:flex;gap:22px;align-items:center}
    .main-nav a{font-size:13px;color:var(--muted);font-weight:600}
    .nav-item-desc,.mobile-drawer-head,.mobile-drawer-footer,.mobile-nav-backdrop,.menu-toggle,.global-help-panel[hidden],.global-help-backdrop[hidden]{display:none}
    .header-actions{display:flex;align-items:center;gap:14px}
    .nav-link-quiet{font-size:13px;font-weight:700;color:var(--cocoa)}
    .nav-cta{display:inline-flex;align-items:center;gap:7px;background:linear-gradient(135deg,var(--amber),var(--champagne));color:#2F1A0D;padding:10px 18px;border-radius:999px;font-size:13px;font-weight:700}
    .menu-toggle{width:44px;height:44px;border-radius:12px;border:1px solid var(--line);background:var(--white);color:var(--cocoa);font-size:19px;align-items:center;justify-content:center}
    .kicker{display:block;font-size:11px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:var(--saffron);margin-bottom:4px}
    .starting-points-band{background:var(--white);padding:28px 6% 14px}
    .starting-points-inner{max-width:1220px;margin:auto}
    .starting-points-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:16px}
    .starting-point-card{background:var(--ivory);border:1.5px solid var(--gold-border);border-radius:20px;padding:20px;display:flex;flex-direction:column;gap:8px}
    .sp-letter{width:30px;height:30px;border-radius:10px;background:var(--amber);color:var(--text);font-weight:800;font-size:13px;display:grid;place-items:center}
    .starting-point-card h3{margin:4px 0 0;font-size:17px;line-height:1.3;color:var(--cocoa)}
    .starting-point-card p{margin:0;font-size:13.5px;line-height:1.55;color:var(--muted);flex:1 1 auto}
    .sp-cta{font-size:13px;font-weight:700;color:var(--saffron);margin-top:4px}
    .global-help-trigger{position:fixed;right:22px;bottom:calc(20px + env(safe-area-inset-bottom, 0px));z-index:95;display:inline-flex;align-items:center;gap:8px;min-height:46px;padding:10px 18px;border-radius:999px;background:var(--cocoa);color:var(--ivory);border:2px solid var(--champagne);font-weight:700;font-size:13.5px}
    @media(max-width:1080px){.hero-inner,.page-hero-grid{grid-template-columns:1fr;gap:28px}}
    @media(max-width:860px){.site-header{height:66px;padding:0 4.5%;gap:8px;background:var(--ivory)}.brand{font-size:16px;gap:8px}.brand-logo-img{display:none}.brand-logo-mobile{display:block}.header-actions .nav-link-quiet{display:none}.nav-cta{font-size:12px;padding:9px 13px;min-height:40px}.menu-toggle{display:inline-flex}.main-nav{display:none}}
    @media(max-width:720px){.sunlit-hero,.page-hero-illustrated{padding:34px 4.5% 74px}.hero-emblem-badge{position:static;margin:12px}.starting-points-grid{grid-template-columns:1fr}.global-help-trigger{right:14px;bottom:calc(14px + env(safe-area-inset-bottom, 0px));padding:9px 14px;font-size:13px}}
    @media(max-width:420px){.hero-actions{flex-direction:column;align-items:stretch}.hero-actions .hero-btn-primary,.hero-actions .hero-btn-secondary{width:100%;justify-content:center}}
    """
    critical_raw = theme_css + "\n" + hero_css + "\n" + critical_header_rules
    critical_min = minify_css(critical_raw)
    (css_dir / "critical.min.css").write_text(critical_min, encoding="utf-8")

    app_css_min = minify_css("\n".join([theme_css, hero_css, comp_css, resp_css]))
    (css_dir / "app.min.css").write_text(app_css_min, encoding="utf-8")

    js_files = [
        js_dir / "navigation.js",
        js_dir / "interactions.js",
        js_dir / "support.js",
        js_dir / "main.js",
    ]
    app_js_min = minify_js_bundle([p for p in js_files if p.exists()])
    (js_dir / "app.min.js").write_text(app_js_min, encoding="utf-8")

    return len(critical_min), len(app_css_min), len(app_js_min)


def main() -> int:
    img_report = build_webp_images()
    crit_b, css_b, js_b = build_bundles()
    print("=== WebP Image Optimization Summary ===")
    for name, (before, after) in img_report.items():
        saved_pct = round((1 - after / max(before, 1)) * 100)
        print(f"  {name:42s}: {before//1024:4d} KiB -> {after//1024:4d} KiB ({saved_pct}% saved)")
    print(f"=== Asset Bundles ===")
    print(f"  critical.min.css: {crit_b/1024:.1f} KiB")
    print(f"  app.min.css:      {css_b/1024:.1f} KiB")
    print(f"  app.min.js:       {js_b/1024:.1f} KiB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
