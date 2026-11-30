"""Brand identity, color tokens, and procedural/custom brand & overlay icon assets for CuClip."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Dict

from PIL import Image, ImageDraw

# Exact approved palette tokens from CuClip Build Guide
LOGO_COPPER = "#C5672B"
UI_ACCENT = "#D96B24"
UI_ACCENT_HOVER = "#E57A35"
DARK_BASE = "#17191C"
DARK_PANEL = "#25282C"
DARK_ELEVATED = "#2F3339"
DARK_BORDER = "#383D45"
DARK_TEXT = "#F5F3EF"  # Warm white
DARK_MUTED = "#A7ADB7"

LIGHT_BASE = "#FAFAF8"
LIGHT_PANEL = "#F0EFEA"
LIGHT_ELEVATED = "#FFFFFF"
LIGHT_BORDER = "#DCD9D0"
LIGHT_TEXT = "#25282C"  # Graphite
LIGHT_MUTED = "#646973"

WAVEFORM_TEAL = "#59A99B"
SUCCESS_GREEN = "#3BA57C"
WARNING_AMBER = "#E09F3E"
DANGER_RED = "#D64949"


def _hex_to_rgba(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def render_citrus_icon_png(
    output_path: Path,
    size: int = 256,
    color_hex: str = LOGO_COPPER,
) -> Path:
    """Render the approved five-segment circular halved-orange CuClip icon on a transparent background.

    Rendered at 4x supersampling for crisp anti-aliased edges.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    cx = cy = s / 2.0
    color = _hex_to_rgba(color_hex)

    # Outer circular rind ring
    outer_r = s * 0.455
    ring_w = s * 0.068
    inner_rind_r = outer_r - ring_w

    # Draw outer rind circle then punch interior transparent
    draw.ellipse(
        [cx - outer_r, cy - outer_r, cx + outer_r, cy + outer_r],
        fill=color,
    )
    draw.ellipse(
        [cx - inner_rind_r, cy - inner_rind_r, cx + inner_rind_r, cy + inner_rind_r],
        fill=(0, 0, 0, 0),
    )

    # Draw 5 smooth rounded citrus segments using supersampled alpha mask + Gaussian rounding
    # (produces sleek, bump-free rounded corners on every segment!)
    from PIL import ImageFilter

    seg_mask = Image.new("L", (s, s), 0)
    mdraw = ImageDraw.Draw(seg_mask)
    seg_outer_r = inner_rind_r - s * 0.032
    seg_inner_r = s * 0.052
    num_segments = 5
    gap_px = s * 0.056  # uniform spoke gap width between adjacent segments
    start_offset = -90.0 - (360.0 / num_segments) / 2.0

    for i in range(num_segments):
        a0_deg = start_offset + i * (360.0 / num_segments)
        a1_deg = a0_deg + (360.0 / num_segments)
        a0 = math.radians(a0_deg)
        a1 = math.radians(a1_deg)

        # Compute angular inset at each radius so spoke gaps stay parallel and clean
        outer_ang_pad = (gap_px * 0.5) / max(1.0, seg_outer_r)
        inner_ang_pad = (gap_px * 0.5) / max(1.0, seg_inner_r)
        oa0, oa1 = a0 + outer_ang_pad, a1 - outer_ang_pad
        ia0, ia1 = a0 + inner_ang_pad, a1 - inner_ang_pad

        pts = []
        steps = 32
        for k in range(steps + 1):
            ang = oa0 + (oa1 - oa0) * (k / steps)
            pts.append((cx + seg_outer_r * math.cos(ang), cy + seg_outer_r * math.sin(ang)))
        if ia1 > ia0:
            for k in range(steps, -1, -1):
                ang = ia0 + (ia1 - ia0) * (k / steps)
                pts.append((cx + seg_inner_r * math.cos(ang), cy + seg_inner_r * math.sin(ang)))
        else:
            mid_ang = (a0 + a1) / 2.0
            hub_r = (gap_px * 0.5) / max(0.15, math.sin((a1 - a0) / 2.0))
            pts.append((cx + hub_r * math.cos(mid_ang), cy + hub_r * math.sin(mid_ang)))
        mdraw.polygon(pts, fill=255)

    # Smooth blur + crisp threshold creates perfectly rounded, bump-free segment corners
    blur_r = max(2.0, s * 0.018)
    seg_mask = seg_mask.filter(ImageFilter.GaussianBlur(radius=blur_r))
    seg_mask = seg_mask.point(lambda v: 255 if v >= 132 else 0)

    seg_layer = Image.new("RGBA", (s, s), color)
    img.paste(seg_layer, (0, 0), seg_mask)

    final = img.resize((size, size), Image.Resampling.LANCZOS)
    final.save(output_path, format="PNG")
    return output_path


def render_citrus_svg(output_path: Path, color_hex: str = LOGO_COPPER) -> Path:
    """Write a clean SVG version of the five-segment circular citrus icon."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cx = cy = 128.0
    outer_r = 112.0
    ring_w = 16.0
    seg_outer_r = 88.0
    seg_inner_r = 18.0
    gap_deg = 13.0
    seg_span = 72.0 - gap_deg
    start_offset = -90.0 - seg_span / 2.0

    paths = []
    for i in range(5):
        a0 = math.radians(start_offset + i * 72.0)
        a1 = math.radians(start_offset + i * 72.0 + seg_span)
        ia0 = a0 + math.radians(8.0)
        ia1 = a1 - math.radians(8.0)
        x1, y1 = cx + seg_outer_r * math.cos(a0), cy + seg_outer_r * math.sin(a0)
        x2, y2 = cx + seg_outer_r * math.cos(a1), cy + seg_outer_r * math.sin(a1)
        x3, y3 = cx + seg_inner_r * math.cos(ia1), cy + seg_inner_r * math.sin(ia1)
        x4, y4 = cx + seg_inner_r * math.cos(ia0), cy + seg_inner_r * math.sin(ia0)
        d = (
            f"M {x1:.2f} {y1:.2f} "
            f"A {seg_outer_r:.2f} {seg_outer_r:.2f} 0 0 1 {x2:.2f} {y2:.2f} "
            f"L {x3:.2f} {y3:.2f} "
            f"A {seg_inner_r:.2f} {seg_inner_r:.2f} 0 0 0 {x4:.2f} {y4:.2f} Z"
        )
        paths.append(f'  <path d="{d}" fill="{color_hex}" stroke="{color_hex}" stroke-width="5" stroke-linejoin="round"/>')

    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">\n'
        f'  <circle cx="{cx:.0f}" cy="{cy:.0f}" r="{outer_r - ring_w / 2:.1f}" '
        f'fill="none" stroke="{color_hex}" stroke-width="{ring_w:.1f}"/>\n'
        + "\n".join(paths)
        + "\n</svg>\n"
    )
    output_path.write_text(svg, encoding="utf-8")
    return output_path


def ensure_brand_assets(brand_dir: Path, project_root: Path | None = None) -> Dict[str, Path]:
    """Ensure five-segment copper citrus icon (.png, .svg, .ico) exists, preferring user PNG if dropped in."""
    brand_dir.mkdir(parents=True, exist_ok=True)
    icon_png = brand_dir / "cuclip_icon.png"
    icon_svg = brand_dir / "cuclip_icon.svg"
    icon_ico = brand_dir / "cuclip_icon.ico"

    if not icon_png.exists():
        render_citrus_icon_png(icon_png, size=256, color_hex=LOGO_COPPER)
    if not icon_svg.exists():
        render_citrus_svg(icon_svg, color_hex=LOGO_COPPER)
    if not icon_ico.exists():
        im = Image.open(icon_png)
        im.save(icon_ico, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

    # Check if user placed the exact approved lockup PNG in root or brand_dir
    custom_lockup: Path | None = None
    candidates = [
        brand_dir / "Minimal copper citrus CuClip lockup.png",
    ]
    if project_root is not None:
        candidates.append(project_root / "Minimal copper citrus CuClip lockup.png")
    for cand in candidates:
        if cand.exists():
            custom_lockup = cand
            break

    result: Dict[str, Path] = {
        "icon_png": icon_png,
        "icon_svg": icon_svg,
        "icon_ico": icon_ico,
    }
    lockup_dark = brand_dir / "cuclip_lockup_dark.png"
    lockup_light = brand_dir / "cuclip_lockup_light.png"
    if lockup_dark.exists():
        result["lockup_dark"] = lockup_dark
    if lockup_light.exists():
        result["lockup_light"] = lockup_light
    if custom_lockup is not None:
        result["custom_lockup"] = custom_lockup
    return result


def _draw_badge_base(size: int, bg_hex: str, ring_hex: str = "#FFFFFF") -> tuple[Image.Image, ImageDraw.ImageDraw]:
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = int(s * 0.06)
    draw.ellipse([pad, pad, s - pad, s - pad], fill=_hex_to_rgba(bg_hex, 235), outline=_hex_to_rgba(ring_hex, 255), width=int(s * 0.04))
    return img, draw


def ensure_overlay_icons(icons_dir: Path) -> Dict[str, Path]:
    """Create crisp transparent PNG overlay icons for keyword-to-icon suggestions."""
    icons_dir.mkdir(parents=True, exist_ok=True)
    specs = {
        "parachute": icons_dir / "parachute.png",
        "fire": icons_dir / "fire.png",
        "trophy": icons_dir / "trophy.png",
        "alert": icons_dir / "alert.png",
        "star": icons_dir / "star.png",
        "bike": icons_dir / "bike.png",
    }

    size = 192
    s = size * 4

    # Parachute icon
    if not specs["parachute"].exists():
        img, draw = _draw_badge_base(size, "#1E2A38", LOGO_COPPER)
        # Canopy arc
        draw.pieslice([s * 0.18, s * 0.18, s * 0.82, s * 0.72], 180, 360, fill=_hex_to_rgba(UI_ACCENT))
        draw.pieslice([s * 0.30, s * 0.18, s * 0.70, s * 0.72], 180, 360, fill=_hex_to_rgba("#FAFAF8"))
        # Shroud lines
        line_w = int(s * 0.022)
        for x_top in (0.24, 0.39, 0.61, 0.76):
            draw.line([s * x_top, s * 0.45, s * 0.50, s * 0.72], fill=_hex_to_rgba("#FAFAF8"), width=line_w)
        # Harness/pack
        draw.rounded_rectangle([s * 0.43, s * 0.70, s * 0.57, s * 0.83], radius=int(s * 0.03), fill=_hex_to_rgba(WAVEFORM_TEAL))
        img.resize((size, size), Image.Resampling.LANCZOS).save(specs["parachute"])

    # Fire icon
    if not specs["fire"].exists():
        img, draw = _draw_badge_base(size, "#2B1915", "#FF8C42")
        outer = [
            (s * 0.50, s * 0.16),
            (s * 0.68, s * 0.38),
            (s * 0.72, s * 0.62),
            (s * 0.58, s * 0.82),
            (s * 0.42, s * 0.82),
            (s * 0.28, s * 0.62),
            (s * 0.34, s * 0.40),
        ]
        inner = [
            (s * 0.50, s * 0.38),
            (s * 0.60, s * 0.56),
            (s * 0.55, s * 0.76),
            (s * 0.45, s * 0.76),
            (s * 0.40, s * 0.56),
        ]
        draw.polygon(outer, fill=_hex_to_rgba("#F25C19"))
        draw.polygon(inner, fill=_hex_to_rgba("#FFD166"))
        img.resize((size, size), Image.Resampling.LANCZOS).save(specs["fire"])

    # Trophy icon
    if not specs["trophy"].exists():
        img, draw = _draw_badge_base(size, "#24221A", "#F4C430")
        gold = _hex_to_rgba("#F4C430")
        draw.rounded_rectangle([s * 0.30, s * 0.24, s * 0.70, s * 0.56], radius=int(s * 0.08), fill=gold)
        draw.rectangle([s * 0.45, s * 0.54, s * 0.55, s * 0.70], fill=gold)
        draw.rounded_rectangle([s * 0.34, s * 0.69, s * 0.66, s * 0.79], radius=int(s * 0.03), fill=gold)
        img.resize((size, size), Image.Resampling.LANCZOS).save(specs["trophy"])

    # Alert icon
    if not specs["alert"].exists():
        img, draw = _draw_badge_base(size, "#331A1A", "#FF595E")
        tri = [(s * 0.50, s * 0.20), (s * 0.78, s * 0.74), (s * 0.22, s * 0.74)]
        draw.polygon(tri, fill=_hex_to_rgba("#FFCA3A"))
        draw.rounded_rectangle([s * 0.465, s * 0.38, s * 0.535, s * 0.58], radius=int(s * 0.02), fill=_hex_to_rgba("#17191C"))
        draw.ellipse([s * 0.46, s * 0.62, s * 0.54, s * 0.70], fill=_hex_to_rgba("#17191C"))
        img.resize((size, size), Image.Resampling.LANCZOS).save(specs["alert"])

    # Star icon
    if not specs["star"].exists():
        img, draw = _draw_badge_base(size, "#1E222E", "#FFD166")
        cx = cy = s * 0.5
        pts = []
        for i in range(10):
            ang = math.radians(-90 + i * 36)
            r = s * (0.31 if i % 2 == 0 else 0.14)
            pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
        draw.polygon(pts, fill=_hex_to_rgba("#FFD166"))
        img.resize((size, size), Image.Resampling.LANCZOS).save(specs["star"])

    # Bike / stunt icon
    if not specs["bike"].exists():
        img, draw = _draw_badge_base(size, "#192626", WAVEFORM_TEAL)
        lw = int(s * 0.035)
        draw.ellipse([s * 0.20, s * 0.52, s * 0.42, s * 0.74], outline=_hex_to_rgba("#FAFAF8"), width=lw)
        draw.ellipse([s * 0.58, s * 0.52, s * 0.80, s * 0.74], outline=_hex_to_rgba("#FAFAF8"), width=lw)
        draw.line([s * 0.31, s * 0.63, s * 0.47, s * 0.42, s * 0.65, s * 0.42, s * 0.69, s * 0.63], fill=_hex_to_rgba(UI_ACCENT), width=lw)
        draw.line([s * 0.47, s * 0.42, s * 0.54, s * 0.63, s * 0.31, s * 0.63], fill=_hex_to_rgba(UI_ACCENT), width=int(lw * 0.8))
        img.resize((size, size), Image.Resampling.LANCZOS).save(specs["bike"])

    return specs
