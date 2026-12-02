"""Single shared layout, crop, zoom/pop, icon overlay, and ducking calculation for BOTH preview and export."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from cuclip.project.models import AudioMixSettings, CanvasSettings, EffectItem, VoiceClip


def _even(val: int) -> int:
    v = max(2, int(round(val)))
    return v if v % 2 == 0 else v - 1


@dataclass(frozen=True)
class CanvasGeometry:
    src_w: int
    src_h: int
    crop_x: int
    crop_y: int
    crop_w: int
    crop_h: int
    out_w: int
    out_h: int
    aspect_mode: str


def compute_canvas_geometry(
    src_w: int,
    src_h: int,
    canvas: CanvasSettings,
) -> CanvasGeometry:
    """Compute exact source crop rectangle and output dimensions shared by Preview and FFmpeg Export."""
    sw = max(2, int(src_w))
    sh = max(2, int(src_h))

    if canvas.aspectMode != "9:16":
        ow = _even(sw)
        oh = _even(sh)
        return CanvasGeometry(
            src_w=sw,
            src_h=sh,
            crop_x=0,
            crop_y=0,
            crop_w=ow,
            crop_h=oh,
            out_w=ow,
            out_h=oh,
            aspect_mode="source",
        )

    target_ratio = 9.0 / 16.0
    src_ratio = sw / float(sh)

    if src_ratio > target_ratio:
        # Landscape or wider source: crop width, keep full height
        crop_h = _even(sh)
        crop_w = _even(min(sw, int(round(crop_h * target_ratio))))
        max_x = max(0, sw - crop_w)
        crop_x = int(round(max_x * max(0.0, min(1.0, canvas.cropXNorm))))
        crop_y = 0
    else:
        # Taller than 9:16: crop height, keep full width
        crop_w = _even(sw)
        crop_h = _even(min(sh, int(round(crop_w / target_ratio))))
        max_y = max(0, sh - crop_h)
        crop_x = 0
        crop_y = int(round(max_y * max(0.0, min(1.0, canvas.cropYNorm))))

    # Standard crisp vertical reel output (1080x1920 if source >= 720p, else 720x1280)
    out_w, out_h = (1080, 1920) if sh >= 720 else (720, 1280)
    return CanvasGeometry(
        src_w=sw,
        src_h=sh,
        crop_x=crop_x,
        crop_y=crop_y,
        crop_w=crop_w,
        crop_h=crop_h,
        out_w=out_w,
        out_h=out_h,
        aspect_mode="9:16",
    )


@dataclass(frozen=True)
class ZoomRenderState:
    scale: float  # >= 1.0
    focus_x_norm: float  # 0.0..1.0
    focus_y_norm: float  # 0.0..1.0


@dataclass(frozen=True)
class EffectVisualState:
    flash_alpha: float = 0.0  # 0.0..0.85
    vignette_alpha: float = 0.0  # 0.0..0.80


def compute_zoom_pop_at(effects: Sequence[EffectItem], t_ms: int) -> ZoomRenderState:
    """Compute active video zoom/pop/drift/shake scale factor and focal point at timestamp t_ms."""
    best_scale = 1.0
    focus_x = 0.5
    focus_y = 0.5

    for fx in effects:
        if fx.kind not in ("zoom", "pop", "drift", "shake"):
            continue
        if not (fx.startMs <= t_ms <= fx.endMs) or fx.endMs <= fx.startMs:
            continue

        dur = float(fx.endMs - fx.startMs)
        u = max(0.0, min(1.0, (t_ms - fx.startMs) / dur))
        t_sec = t_ms / 1000.0
        default_str = {"zoom": 1.22, "pop": 1.16, "drift": 1.14, "shake": 1.10}.get(fx.kind, 1.20)
        strength = max(1.02, min(2.0, float(fx.settings.get("strength", default_str))))
        fx_x = max(0.1, min(0.9, float(fx.settings.get("xNorm", 0.5))))
        fx_y = max(0.1, min(0.9, float(fx.settings.get("yNorm", 0.5))))

        if fx.kind == "zoom":
            # Smooth ease-in (20%), hold (60%), ease-out (20%)
            if u < 0.2:
                env = 0.5 - 0.5 * math.cos(math.pi * (u / 0.2))
            elif u > 0.8:
                env = 0.5 - 0.5 * math.cos(math.pi * ((1.0 - u) / 0.2))
            else:
                env = 1.0
            scale = 1.0 + (strength - 1.0) * env
        elif fx.kind == "drift":
            # Gentle continuous cinematic Ken Burns push-in
            env = 0.5 - 0.5 * math.cos(math.pi * u)
            scale = 1.0 + (strength - 1.0) * env
        elif fx.kind == "shake":
            # Impact camera shake with damped overscan
            decay = (1.0 - u) ** 1.2
            scale = max(1.06, 1.0 + (strength - 1.0) * (0.65 + 0.35 * decay))
            amp = min(0.42, 0.22 + (strength - 1.05) * 0.65) * decay
            fx_x = max(0.05, min(0.95, 0.5 + amp * math.sin(2.0 * math.pi * 16.0 * t_sec)))
            fx_y = max(0.05, min(0.95, 0.5 + amp * math.cos(2.0 * math.pi * 19.0 * t_sec)))
        else:
            # Snappy pop curve: fast punch up then settle back
            env = math.sin(math.pi * u) ** 0.7
            scale = 1.0 + (strength - 1.0) * env

        if scale > best_scale:
            best_scale = scale
            focus_x = fx_x
            focus_y = fx_y

    return ZoomRenderState(scale=best_scale, focus_x_norm=focus_x, focus_y_norm=focus_y)


def compute_visual_fx_at(effects: Sequence[EffectItem], t_ms: int) -> EffectVisualState:
    """Compute active flash burst and focus vignette overlay intensities at timestamp t_ms."""
    flash_a = 0.0
    vig_a = 0.0

    for fx in effects:
        if fx.kind not in ("flash", "vignette"):
            continue
        if not (fx.startMs <= t_ms <= fx.endMs) or fx.endMs <= fx.startMs:
            continue
        dur = float(fx.endMs - fx.startMs)
        u = max(0.0, min(1.0, (t_ms - fx.startMs) / dur))
        # Map strength [1.05..1.85] -> intensity [0.35..0.85]
        raw_str = float(fx.settings.get("strength", 1.35))
        intensity = max(0.25, min(0.85, (raw_str - 0.85) * 0.9))

        if fx.kind == "flash":
            # Crisp peak right near start then exponential decay
            env = (1.0 - u) ** 2.2
            flash_a = max(flash_a, intensity * env)
        elif fx.kind == "vignette":
            # Smooth fade-in and fade-out spotlight
            env = math.sin(math.pi * u) ** 0.45
            vig_a = max(vig_a, intensity * env)

    return EffectVisualState(flash_alpha=flash_a, vignette_alpha=vig_a)


@dataclass(frozen=True)
class IconRenderState:
    effect_id: str
    asset_ref: str
    x: int
    y: int
    width: int
    height: int
    opacity: float


def compute_icon_state_at(
    fx: EffectItem,
    out_w: int,
    out_h: int,
    t_ms: int,
) -> Optional[IconRenderState]:
    """Compute exact icon overlay bounding box and pop-in animation at t_ms."""
    if fx.kind != "icon":
        return None
    if not (fx.startMs <= t_ms <= fx.endMs) or fx.endMs <= fx.startMs:
        return None

    dur = float(fx.endMs - fx.startMs)
    u = max(0.0, min(1.0, (t_ms - fx.startMs) / dur))
    # Quick pop-in over first 180ms and fade-out over last 150ms
    in_frac = min(0.35, 180.0 / max(1.0, dur))
    out_frac = min(0.35, 150.0 / max(1.0, dur))
    if u < in_frac:
        t_in = u / max(1e-4, in_frac)
        anim_scale = 0.65 + 0.35 * math.sin(t_in * math.pi / 2.0)
        opacity = min(1.0, t_in)
    elif u > 1.0 - out_frac:
        t_out = (1.0 - u) / max(1e-4, out_frac)
        anim_scale = 0.85 + 0.15 * t_out
        opacity = min(1.0, t_out)
    else:
        anim_scale = 1.0
        opacity = 1.0

    base_dim = min(out_w, out_h)
    scale_setting = max(0.08, min(0.45, float(fx.settings.get("scale", 0.18))))
    size = max(24, int(round(base_dim * scale_setting * anim_scale)))

    x_norm = max(0.05, min(0.95, float(fx.settings.get("xNorm", 0.82))))
    y_norm = max(0.05, min(0.95, float(fx.settings.get("yNorm", 0.22))))
    x = int(round(out_w * x_norm - size / 2.0))
    y = int(round(out_h * y_norm - size / 2.0))
    x = max(0, min(out_w - size, x))
    y = max(0, min(out_h - size, y))

    return IconRenderState(
        effect_id=fx.id,
        asset_ref=fx.assetRef,
        x=x,
        y=y,
        width=size,
        height=size,
        opacity=opacity,
    )


def merge_narration_intervals(
    voice_clips: Sequence[VoiceClip],
    pad_ms: int = 0,
) -> List[Tuple[int, int]]:
    """Combine overlapping or adjacent narration intervals for clean ducking without pumping."""
    raw = []
    for v in voice_clips:
        if v.durationMs <= 0:
            continue
        s = max(0, int(v.startMs) - pad_ms)
        e = max(s + 1, int(v.endMs) + pad_ms)
        raw.append((s, e))
    if not raw:
        return []
    raw.sort()
    merged: List[Tuple[int, int]] = [raw[0]]
    for s, e in raw[1:]:
        ps, pe = merged[-1]
        if s <= pe:
            merged[-1] = (ps, max(pe, e))
        else:
            merged.append((s, e))
    return merged


def compute_game_gain_at(
    t_ms: int,
    voice_clips: Sequence[VoiceClip],
    audio_mix: AudioMixSettings,
) -> float:
    """Compute exact source game-audio gain at t_ms with smooth ducking ramps."""
    base_gain = max(0.0, float(audio_mix.gameAudioGain))
    if not audio_mix.duckingEnabled or not voice_clips:
        return base_gain

    duck_target = base_gain * max(0.05, min(1.0, float(audio_mix.duckingGain)))
    ramp = max(20, int(audio_mix.duckingRampMs))
    intervals = merge_narration_intervals(voice_clips)

    gain = base_gain
    for s, e in intervals:
        if s <= t_ms <= e:
            return duck_target
        if (s - ramp) <= t_ms < s:
            # Ramp down smoothly
            frac = (t_ms - (s - ramp)) / float(ramp)
            g = base_gain + (duck_target - base_gain) * frac
            gain = min(gain, g)
        elif e < t_ms <= (e + ramp):
            # Ramp back up smoothly
            frac = (t_ms - e) / float(ramp)
            g = duck_target + (base_gain - duck_target) * frac
            gain = min(gain, g)
    return gain


def build_ducking_volume_expr(
    voice_clips: Sequence[VoiceClip],
    audio_mix: AudioMixSettings,
) -> str:
    """Build an FFmpeg volume filter expression matching compute_game_gain_at() with smooth ramps."""
    base = max(0.0, float(audio_mix.gameAudioGain))
    if not audio_mix.duckingEnabled or not voice_clips:
        return f"{base:.4f}"

    duck = base * max(0.05, min(1.0, float(audio_mix.duckingGain)))
    ramp_s = max(0.02, float(audio_mix.duckingRampMs) / 1000.0)
    intervals = merge_narration_intervals(voice_clips)
    if not intervals:
        return f"{base:.4f}"

    # Build nested if(cond, val, fallback) expression evaluated per frame (eval=frame)
    # Using min() across intervals ensures overlapping ramp edges never jump above duck level
    terms: List[str] = []
    for s_ms, e_ms in intervals:
        s = s_ms / 1000.0
        e = e_ms / 1000.0
        s_ramp = max(0.0, s - ramp_s)
        e_ramp = e + ramp_s
        diff = base - duck
        # Inside [s, e] -> duck; in [s_ramp, s) -> linear down; in (e, e_ramp] -> linear up; else base
        term = (
            f"if(between(t,{s:.3f},{e:.3f}),{duck:.4f},"
            f"if(between(t,{s_ramp:.3f},{s:.3f}),{base:.4f}-{diff:.4f}*(t-{s_ramp:.3f})/{ramp_s:.3f},"
            f"if(between(t,{e:.3f},{e_ramp:.3f}),{duck:.4f}+{diff:.4f}*(t-{e:.3f})/{ramp_s:.3f},{base:.4f})))"
        )
        terms.append(term)

    expr = terms[0]
    for nxt in terms[1:]:
        expr = f"min({expr},{nxt})"
    return expr
