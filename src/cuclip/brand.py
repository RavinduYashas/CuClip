"""Brand identity, color tokens, and procedural/custom brand & overlay icon assets for CuClip."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, Optional

from PIL import Image, ImageDraw, ImageFont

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


# 32 studio-grade 3D Fluent glass sticker icons:
# icon_id: (Display Label, Category, Emoji, Bg Tint Hex, Accent Border Hex)
OVERLAY_ICON_SPECS: Dict[str, tuple[str, str, str, str, str]] = {
    # Events & Lifestyle
    "invitation": ("Invite", "Events", "💌", "#2C1B28", "#F472B6"),
    "wedding": ("Wedding", "Events", "💍", "#1F2636", "#93C5FD"),
    "party": ("Celebrate", "Events", "🎉", "#2B2118", "#FBBF24"),
    "calendar": ("Date", "Events", "📅", "#1B2536", "#60A5FA"),
    "map": ("Map", "Events", "🗺️", "#172924", "#34D399"),
    "luxury": ("Luxury", "Events", "💎", "#172736", "#38BDF8"),
    "gift": ("Gift", "Events", "🎁", "#2E1920", "#FB7185"),
    "camera": ("Photo", "Events", "📷", "#20242E", "#A5B4FC"),
    # Digital & Social
    "message": ("Message", "Social", "💬", "#182838", "#38BDF8"),
    "phone": ("Phone", "Social", "📱", "#1D2432", "#818CF8"),
    "bell": ("Follow", "Social", "🔔", "#2C2314", "#FBBF24"),
    "subscribe": ("Video", "Social", "🎬", "#2D171A", "#F87171"),
    "thumbsup": ("Like", "Social", "👍", "#16263A", "#38BDF8"),
    "share": ("Share", "Social", "📢", "#2B1E17", "#FB923C"),
    "check": ("Done", "Social", "✅", "#152B22", "#4ADE80"),
    "idea": ("Tip", "Social", "💡", "#2B2614", "#FDE047"),
    # Reactions
    "fire": ("Fire", "Reactions", "🔥", "#2E1914", "#FB923C"),
    "heart": ("Love", "Reactions", "❤️", "#2F1620", "#FB7185"),
    "laugh": ("Laugh", "Reactions", "😂", "#2C2414", "#FACC15"),
    "clap": ("Clap", "Reactions", "👏", "#2A2116", "#F59E0B"),
    "sparkle": ("Sparkle", "Reactions", "✨", "#231B36", "#C084FC"),
    "star": ("Star", "Reactions", "🌟", "#262214", "#FDE047"),
    "alert": ("Alert", "Reactions", "⚠️", "#331A1A", "#F87171"),
    # Gaming, Action & Business
    "trophy": ("Trophy", "Action", "🏆", "#292314", "#FACC15"),
    "crown": ("Crown", "Action", "👑", "#2A2212", "#FBBF24"),
    "bolt": ("Power", "Action", "⚡", "#1B2436", "#FDE047"),
    "target": ("Target", "Action", "🎯", "#2E181D", "#FB7185"),
    "rocket": ("Rocket", "Action", "🚀", "#172136", "#60A5FA"),
    "car": ("Car", "Action", "🚗", "#1E2530", "#FB923C"),
    "bike": ("Bike", "Action", "🏍️", "#172727", WAVEFORM_TEAL),
    "parachute": ("Parachute", "Action", "🪂", "#1D2938", LOGO_COPPER),
    "money": ("Money", "Action", "💰", "#142B21", "#34D399"),
}

OVERLAY_ICON_META: Dict[str, tuple[str, str]] = {
    k: (label, cat) for k, (label, cat, _em, _bg, _ring) in OVERLAY_ICON_SPECS.items()
}

_ICON_PACK_VERSION = "v2_fluent_glass"


def _find_emoji_font(px: int) -> Optional[ImageFont.FreeTypeFont]:
    """Locate Windows Segoe UI Emoji (full-color COLR/CPAL) font for crisp 3D sticker icons."""
    candidates = [
        Path("C:/Windows/Fonts/seguiemj.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"),
    ]
    for p in candidates:
        if p.exists():
            try:
                return ImageFont.truetype(str(p), px)
            except Exception:
                continue
    return None


def _draw_glass_sticker(size: int, emoji: str, bg_hex: str, ring_hex: str) -> Image.Image:
    """Render a frosted dark-glass squircle sticker with a crisp 3D color emoji centered inside."""
    # Render glass container at 2x for buttery anti-aliased rounded corners, then composite emoji
    scale = 2
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(s * 0.08)
    radius = int(s * 0.24)
    # Soft drop shadow
    draw.rounded_rectangle(
        [pad, pad + int(s * 0.03), s - pad, s - pad + int(s * 0.03)],
        radius=radius,
        fill=(0, 0, 0, 110),
    )
    # Frosted dark-tinted glass base
    draw.rounded_rectangle(
        [pad, pad, s - pad, s - pad],
        radius=radius,
        fill=_hex_to_rgba(bg_hex, 224),
        outline=_hex_to_rgba(ring_hex, 235),
        width=max(2, int(s * 0.024)),
    )
    # Subtle top glass specular highlight bar
    draw.rounded_rectangle(
        [pad + int(s * 0.05), pad + int(s * 0.03), s - pad - int(s * 0.05), int(s * 0.44)],
        radius=int(radius * 0.7),
        fill=(255, 255, 255, 22),
    )

    out = img.resize((size, size), Image.Resampling.LANCZOS)
    emoji_font = _find_emoji_font(int(size * 0.56))
    if emoji_font is not None:
        od = ImageDraw.Draw(out)
        try:
            od.text((size // 2, int(size * 0.52)), emoji, font=emoji_font, anchor="mm", embedded_color=True)
        except Exception:
            od.text((size // 2, int(size * 0.52)), emoji, font=emoji_font, anchor="mm", fill=(255, 255, 255, 255))
    else:
        # Clean geometric fallback if running on a system without color emoji fonts
        od = ImageDraw.Draw(out)
        r = int(size * 0.22)
        cx = cy = size // 2
        od.ellipse([cx - r, cy - r, cx + r, cy + r], fill=_hex_to_rgba(ring_hex, 240))
    return out


def ensure_overlay_icons(icons_dir: Path) -> Dict[str, Path]:
    """Create 32 crisp 3D Fluent glass sticker PNGs for effects & semantic keyword matching."""
    icons_dir.mkdir(parents=True, exist_ok=True)
    marker = icons_dir / ".pack_version"
    needs_rebuild = (not marker.exists()) or (marker.read_text(encoding="utf-8").strip() != _ICON_PACK_VERSION)

    specs = {name: icons_dir / f"{name}.png" for name in OVERLAY_ICON_SPECS}
    size = 192

    for name, (_label, _cat, emoji, bg_hex, ring_hex) in OVERLAY_ICON_SPECS.items():
        path = specs[name]
        if needs_rebuild or not path.exists():
            sticker = _draw_glass_sticker(size, emoji, bg_hex, ring_hex)
            sticker.save(path)

    if needs_rebuild:
        marker.write_text(_ICON_PACK_VERSION, encoding="utf-8")

    return specs
