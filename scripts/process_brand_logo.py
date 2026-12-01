"""Process the supplied official COLLEGENTRA square emblem into web-ready variants.

Preserves original proportions, colors, and emblem geometry without reinterpreting
or altering the supplied artwork. Only removes uniform outer background around edges
when creating transparent variants for web placement.
"""
from __future__ import annotations

import argparse
from collections import deque
from pathlib import Path
from PIL import Image


SUPPORTED_SOURCE_NAMES = (
    "collegentra-logo.png",
    "collegentra-logo.jpg",
    "collegentra-logo.jpeg",
    "collegentra-logo.webp",
)


def find_supplied_logo(images_dir: Path) -> Path | None:
    for name in SUPPORTED_SOURCE_NAMES:
        candidate = images_dir / name
        if candidate.exists():
            return candidate
    return None


def _remove_outer_uniform_bg(img: Image.Image, tolerance: int = 24) -> Image.Image:
    """Make uniform outer corner background transparent via edge flood-fill (preserves interior)."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    pixels = rgba.load()

    # If image already has meaningful transparency around corners, keep alpha intact
    corners = [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]
    if all(pixels[cx, cy][3] < 20 for cx, cy in corners):
        return rgba

    # Sample top-left corner colour as background reference
    bg_r, bg_g, bg_b, _ = pixels[0, 0]

    def _is_bg(r: int, g: int, b: int, a: int) -> bool:
        if a < 20:
            return True
        return (
            abs(r - bg_r) <= tolerance
            and abs(g - bg_g) <= tolerance
            and abs(b - bg_b) <= tolerance
        )

    visited = bytearray(w * h)
    queue: deque[tuple[int, int]] = deque()
    for cx, cy in corners:
        r, g, b, a = pixels[cx, cy]
        if _is_bg(r, g, b, a):
            queue.append((cx, cy))
            visited[cy * w + cx] = 1

    while queue:
        x, y = queue.popleft()
        pixels[x, y] = (0, 0, 0, 0)
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < w and 0 <= ny < h:
                idx = ny * w + nx
                if not visited[idx]:
                    r, g, b, a = pixels[nx, ny]
                    if _is_bg(r, g, b, a):
                        visited[idx] = 1
                        queue.append((nx, ny))

    # Feather the 1px boundary between outer transparent area and the gold rim
    boundary: list[tuple[int, int]] = []
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            if pixels[x, y][3] > 0:
                transparent_neighbors = sum(
                    1
                    for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))
                    if pixels[nx, ny][3] == 0
                )
                if transparent_neighbors >= 2:
                    boundary.append((x, y))
    for bx, by in boundary:
        r, g, b, a = pixels[bx, by]
        if r > 215 and g > 205 and b > 195:
            pixels[bx, by] = (0, 0, 0, 0)
        else:
            pixels[bx, by] = (r, g, b, min(a, 180))

    return rgba


def _fit_square(img: Image.Image, size: int) -> Image.Image:
    """Scale preserving aspect ratio inside a square transparent canvas."""
    copy = img.copy()
    copy.thumbnail((size, size), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    offset = ((size - copy.width) // 2, (size - copy.height) // 2)
    canvas.paste(copy, offset, copy)
    return canvas


def process_logo(source_path: Path, static_dir: Path) -> dict[str, Path]:
    images_dir = static_dir / "images"
    icons_dir = static_dir / "icons"
    images_dir.mkdir(parents=True, exist_ok=True)
    icons_dir.mkdir(parents=True, exist_ok=True)

    with Image.open(source_path) as raw:
        transparent = _remove_outer_uniform_bg(raw)
        bbox = transparent.getbbox()
        if bbox:
            transparent = transparent.crop(bbox)

    outputs = {
        "transparent": images_dir / "collegentra-emblem-transparent.png",
        "hero": images_dir / "collegentra-emblem-hero.png",
        "mobile": images_dir / "collegentra-emblem-mobile.png",
        "favicon_png": icons_dir / "favicon.png",
        "apple_touch": icons_dir / "apple-touch-icon.png",
        "favicon_ico": icons_dir / "favicon.ico",
    }

    _fit_square(transparent, 256).save(outputs["transparent"], format="PNG")
    _fit_square(transparent, 512).save(outputs["hero"], format="PNG")
    _fit_square(transparent, 72).save(outputs["mobile"], format="PNG")
    _fit_square(transparent, 64).save(outputs["favicon_png"], format="PNG")
    _fit_square(transparent, 180).save(outputs["apple_touch"], format="PNG")
    _fit_square(transparent, 48).save(
        outputs["favicon_ico"], format="ICO", sizes=[(16, 16), (32, 32), (48, 48)]
    )
    return outputs


def ensure_brand_assets(static_dir: Path) -> dict[str, bool]:
    """Ensure derived logo assets exist whenever a supplied source logo is present."""
    images_dir = static_dir / "images"
    icons_dir = static_dir / "icons"
    source = find_supplied_logo(images_dir)
    trans = images_dir / "collegentra-emblem-transparent.png"

    if source and (not trans.exists() or source.stat().st_mtime > trans.stat().st_mtime):
        try:
            process_logo(source, static_dir)
        except OSError:
            # Ignore on read-only serverless deployments where derived assets are already bundled
            pass

    return {
        "has_logo": trans.exists() or source is not None,
        "has_transparent": trans.exists(),
        "has_hero": (images_dir / "collegentra-emblem-hero.png").exists(),
        "has_mobile": (images_dir / "collegentra-emblem-mobile.png").exists(),
        "has_favicon": (icons_dir / "favicon.png").exists(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Process supplied COLLEGENTRA logo into web assets.")
    parser.add_argument("source", nargs="?", type=Path, help="Path to supplied square logo image.")
    args = parser.parse_args()

    base = Path(__file__).resolve().parent.parent
    static_dir = base / "static"
    source = args.source or find_supplied_logo(static_dir / "images")
    if not source or not source.exists():
        print("Supplied logo not found. Place it at static/images/collegentra-logo.png and re-run.")
        return 1
    out = process_logo(source, static_dir)
    for key, p in out.items():
        print(f"Generated {key}: {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
