"""UTF-8 SRT exporter and Sinhala-safe ASS subtitle generator with active-word highlighting."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from cuclip.project.models import Cue, Project, StylePreset
from cuclip.transcription.alignment import tokenize_words, wrap_cue_lines


def format_srt_time(ms: int) -> str:
    ms = max(0, int(ms))
    hours = ms // 3_600_000
    rem = ms % 3_600_000
    minutes = rem // 60_000
    rem %= 60_000
    seconds = rem // 1000
    millis = rem % 1000
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def format_ass_time(ms: int) -> str:
    ms = max(0, int(ms))
    cs_total = int(round(ms / 10.0))
    hours = cs_total // 360_000
    rem = cs_total % 360_000
    minutes = rem // 6_000
    rem %= 6_000
    seconds = rem // 100
    cs = rem % 100
    return f"{hours:d}:{minutes:02d}:{seconds:02d}.{cs:02d}"


def html_hex_to_ass_color(hex_color: str, default_alpha: int = 0) -> str:
    """Convert #RRGGBB or #AARRGGBB (CSS alpha: FF=opaque) to ASS &HAABBGGRR (ASS alpha: 00=opaque)."""
    h = hex_color.strip().lstrip("#")
    if len(h) == 6:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        ass_alpha = max(0, min(255, default_alpha))
    elif len(h) == 8:
        css_alpha = int(h[0:2], 16)
        r, g, b = int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16)
        ass_alpha = 255 - css_alpha
    else:
        r, g, b, ass_alpha = 255, 255, 255, 0
    return f"&H{ass_alpha:02X}{b:02X}{g:02X}{r:02X}"


def html_hex_to_ass_rgb(hex_color: str) -> str:
    """Convert #RRGGBB to ASS inline color override &HBBGGRR&."""
    h = hex_color.strip().lstrip("#")
    if len(h) == 8:
        h = h[2:]
    if len(h) != 6:
        return "&H246BD9&"
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"&H{b:02X}{g:02X}{r:02X}&"


def _escape_ass(text: str) -> str:
    return text.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")


def _placement_to_ass_align(placement: str) -> int:
    return {"top": 8, "middle": 5, "bottom": 2}.get(placement.lower(), 2)


def _format_wrapped_words(words: Sequence[str], max_chars: int, max_lines: int) -> List[List[Tuple[int, str]]]:
    """Wrap word tokens into lines while preserving each word's original index."""
    full_text = " ".join(words)
    wrapped_lines = wrap_cue_lines(full_text, max_chars_per_line=max_chars, max_lines=max_lines)
    result: List[List[Tuple[int, str]]] = []
    idx = 0
    for line in wrapped_lines:
        line_tokens = tokenize_words(line)
        line_pairs: List[Tuple[int, str]] = []
        for tok in line_tokens:
            line_pairs.append((idx, tok))
            idx += 1
        if line_pairs:
            result.append(line_pairs)
    return result


def build_srt_content(project: Project) -> str:
    """Generate clean UTF-8 SRT text from project cues."""
    blocks: List[str] = []
    sorted_cues = sorted(project.cues, key=lambda c: (c.startMs, c.endMs))
    idx = 1
    for cue in sorted_cues:
        clean = cue.text.strip()
        if not clean:
            continue
        style = project.get_style(cue.styleId)
        lines = wrap_cue_lines(clean, max_chars_per_line=38, max_lines=style.maxLines)
        start_s = format_srt_time(cue.startMs)
        end_s = format_srt_time(max(cue.startMs + 50, cue.endMs))
        blocks.append(f"{idx}\n{start_s} --> {end_s}\n" + "\n".join(lines))
        idx += 1
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def export_srt(project: Project, output_path: Path) -> Path:
    """Write portable UTF-8 SRT file atomically."""
    out = Path(output_path).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    content = build_srt_content(project)
    out.write_text(content, encoding="utf-8", newline="\n")
    return out


def generate_ass(
    project: Project,
    play_res_x: int,
    play_res_y: int,
) -> str:
    """Generate ASS subtitle script matching project style presets with Sinhala-safe active-word highlighting."""
    # Scale font sizes gracefully relative to a 1080p height reference
    scale_factor = play_res_y / 1080.0
    max_chars_line = 22 if play_res_x < play_res_y else 36

    header = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {int(play_res_x)}",
        f"PlayResY: {int(play_res_y)}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
    ]

    used_styles: dict[str, StylePreset] = {p.id: p for p in project.stylePresets}
    for cue in project.cues:
        if cue.styleId not in used_styles:
            used_styles[cue.styleId] = project.get_style(cue.styleId)

    margin_lr = max(36, int(round(play_res_x * 0.06)))

    for sid, st in used_styles.items():
        font_sz = max(22, int(round(st.fontSize * scale_factor)))
        primary = html_hex_to_ass_color(st.fillColor, default_alpha=0)
        secondary = html_hex_to_ass_color(st.activeWordColor, default_alpha=0)
        if st.backgroundBox:
            border_style = 3
            outline_col = html_hex_to_ass_color(st.backgroundColor, default_alpha=70)
            back_col = html_hex_to_ass_color(st.backgroundColor, default_alpha=70)
            outline_w = max(8.0, round(10.0 * scale_factor, 1))
            shadow_w = 0.0
        else:
            border_style = 1
            outline_col = html_hex_to_ass_color(st.outlineColor, default_alpha=0)
            back_col = "&H80000000"
            outline_w = max(1.0, round(st.outlineWidth * scale_factor, 1))
            shadow_w = round(1.5 * scale_factor, 1)

        bold_flag = -1 if st.bold else 0
        italic_flag = -1 if st.italic else 0
        underline_flag = -1 if st.underline else 0
        align = _placement_to_ass_align(st.placement)
        margin_v = max(24, int(round(st.marginV * scale_factor)))
        style_line = (
            f"Style: {sid},{st.fontFamily},{font_sz},{primary},{secondary},{outline_col},{back_col},"
            f"{bold_flag},{italic_flag},{underline_flag},0,100,100,0,0,{border_style},{outline_w:.1f},{shadow_w:.1f},"
            f"{align},{margin_lr},{margin_lr},{margin_v},1"
        )
        header.append(style_line)

    events = [
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    sorted_cues = sorted(project.cues, key=lambda c: (c.startMs, c.endMs))
    for cue in sorted_cues:
        clean = cue.text.strip()
        if not clean or cue.endMs <= cue.startMs:
            continue
        style = project.get_style(cue.styleId)
        style_name = style.id

        can_highlight = (
            style.wordHighlight
            and cue.alignmentValid
            and len(cue.words) > 0
            and len(cue.words) == len(tokenize_words(clean))
        )

        # Custom on-canvas dragged position override (per-cue takes precedence over style, matching VideoCanvas 1:1)
        pos_tag = ""
        px_norm = cue.posXNorm if (cue.posXNorm is not None and cue.posYNorm is not None) else style.posXNorm
        py_norm = cue.posYNorm if (cue.posXNorm is not None and cue.posYNorm is not None) else style.posYNorm
        if px_norm is not None and py_norm is not None:
            px = int(round(play_res_x * max(0.05, min(0.95, px_norm))))
            py = int(round(play_res_y * max(0.05, min(0.95, py_norm))))
            pos_tag = rf"{{\an5\pos({px},{py})}}"

        layer = max(0, int(cue.track))

        if not can_highlight:
            lines = wrap_cue_lines(clean, max_chars_per_line=max_chars_line, max_lines=style.maxLines)
            ass_text = pos_tag + r"\N".join(_escape_ass(ln) for ln in lines)
            events.append(
                f"Dialogue: {layer},{format_ass_time(cue.startMs)},{format_ass_time(cue.endMs)},{style_name},,0,0,0,,{ass_text}"
            )
            continue

        # Emit clean non-overlapping per-word active-highlight intervals.
        # Keeps every Sinhala word intact so HarfBuzz inside libass never breaks grapheme clusters.
        word_texts = [w.text for w in cue.words]
        wrapped_idx_lines = _format_wrapped_words(word_texts, max_chars=max_chars_line, max_lines=style.maxLines)
        active_rgb = html_hex_to_ass_rgb(style.activeWordColor)

        # Build contiguous time slices covering [cue.startMs, cue.endMs]
        slices: List[Tuple[int, int, Optional[int]]] = []
        cursor = cue.startMs
        for w_idx, w in enumerate(cue.words):
            ws = max(cursor, min(cue.endMs, w.startMs))
            we = max(ws, min(cue.endMs, w.endMs))
            if ws > cursor:
                slices.append((cursor, ws, None))
            if we > ws:
                slices.append((ws, we, w_idx))
            cursor = max(cursor, we)
        if cursor < cue.endMs:
            slices.append((cursor, cue.endMs, None))

        for s_ms, e_ms, active_idx in slices:
            if e_ms - s_ms < 15:
                continue
            rendered_lines: List[str] = []
            for line_pairs in wrapped_idx_lines:
                parts: List[str] = []
                for idx_val, tok in line_pairs:
                    esc = _escape_ass(tok)
                    if active_idx is not None and idx_val == active_idx:
                        parts.append(r"{\c" + active_rgb + r"\b1}" + esc + r"{\r}")
                    else:
                        parts.append(esc)
                rendered_lines.append(" ".join(parts))
            ass_text = pos_tag + r"\N".join(rendered_lines)
            events.append(
                f"Dialogue: {layer},{format_ass_time(s_ms)},{format_ass_time(e_ms)},{style_name},,0,0,0,,{ass_text}"
            )

    return "\n".join(header + events) + "\n"


def write_ass(project: Project, output_path: Path, play_res_x: int, play_res_y: int) -> Path:
    out = Path(output_path).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    content = generate_ass(project, play_res_x, play_res_y)
    out.write_text(content, encoding="utf-8", newline="\n")
    return out
