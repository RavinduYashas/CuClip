"""FFmpeg export pipeline: temp render -> FFprobe verify -> atomic rename, with progress & cancellation."""

from __future__ import annotations

import os
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

from cuclip.brand import ensure_overlay_icons
from cuclip.config import discover_environment, get_icons_dir
from cuclip.media.probe import MediaInfo, probe_media
from cuclip.project.models import CanvasSettings, EffectItem, Project
from cuclip.project.storage import ProjectStorage
from cuclip.timeline.layout import (
    build_ducking_volume_expr,
    compute_canvas_geometry,
)
from .subtitles import export_srt, write_ass


class ExportCancelled(Exception):
    pass


def _no_window_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _escape_filter_path(path: Path) -> str:
    """Escape a Windows path for FFmpeg's ass/subtitles filter option."""
    p = str(Path(path).resolve()).replace("\\", "/")
    p = p.replace(":", r"\:").replace("'", r"\'")
    return p


def _resolve_icon_asset(asset_ref: str, storage: Optional[ProjectStorage]) -> Optional[Path]:
    if not asset_ref:
        return None
    icons = ensure_overlay_icons(get_icons_dir())
    if asset_ref in icons and icons[asset_ref].exists():
        return icons[asset_ref]
    if storage is not None:
        cand = storage.resolve_path(asset_ref)
        if cand.exists():
            return cand
    p = Path(asset_ref)
    if p.exists():
        return p
    return None


def _build_zoom_pop_expr(effects: List[EffectItem]) -> tuple[str, str, str]:
    """Build FFmpeg scale factor expression Z(t) and focal center (fx, fy) matching layout.compute_zoom_pop_at()."""
    zp = [fx for fx in effects if fx.kind in ("zoom", "pop", "drift", "shake") and fx.endMs > fx.startMs]
    if not zp:
        return "", "0.5", "0.5"

    scale_terms: List[str] = []
    fx_expr = "0.5"
    fy_expr = "0.5"

    for fx in zp:
        s = fx.startMs / 1000.0
        e = fx.endMs / 1000.0
        d = max(0.05, e - s)
        default_str = {"zoom": 1.22, "pop": 1.16, "drift": 1.14, "shake": 1.10}.get(fx.kind, 1.20)
        strength = max(1.02, min(2.0, float(fx.settings.get("strength", default_str))))
        delta = strength - 1.0
        u = f"((t-{s:.3f})/{d:.3f})"
        x_norm = max(0.1, min(0.9, float(fx.settings.get("xNorm", 0.5))))
        y_norm = max(0.1, min(0.9, float(fx.settings.get("yNorm", 0.5))))

        if fx.kind == "zoom":
            # Ease-in 0..0.2, hold 0.2..0.8, ease-out 0.8..1.0
            env = (
                f"if(lt({u},0.2),(0.5-0.5*cos(PI*{u}/0.2)),"
                f"if(gt({u},0.8),(0.5-0.5*cos(PI*(1-{u})/0.2)),1))"
            )
            term = f"if(between(t,{s:.3f},{e:.3f}),1+{delta:.4f}*{env},1)"
            fx_term = f"{x_norm:.3f}"
            fy_term = f"{y_norm:.3f}"
        elif fx.kind == "drift":
            env = f"(0.5-0.5*cos(PI*{u}))"
            term = f"if(between(t,{s:.3f},{e:.3f}),1+{delta:.4f}*{env},1)"
            fx_term = f"{x_norm:.3f}"
            fy_term = f"{y_norm:.3f}"
        elif fx.kind == "shake":
            decay = f"pow(max(0,1-{u}),1.2)"
            sh_scale = max(1.06, 1.0 + delta)
            term = f"if(between(t,{s:.3f},{e:.3f}),{sh_scale:.4f},1)"
            amp = min(0.42, 0.22 + (strength - 1.05) * 0.65)
            fx_term = f"clip(0.5+{amp:.3f}*sin(2*PI*16*t)*{decay},0.05,0.95)"
            fy_term = f"clip(0.5+{amp:.3f}*cos(2*PI*19*t)*{decay},0.05,0.95)"
        else:
            env = f"pow(sin(PI*{u}),0.7)"
            term = f"if(between(t,{s:.3f},{e:.3f}),1+{delta:.4f}*{env},1)"
            fx_term = f"{x_norm:.3f}"
            fy_term = f"{y_norm:.3f}"

        scale_terms.append(term)
        fx_expr = f"if(between(t,{s:.3f},{e:.3f}),{fx_term},{fx_expr})"
        fy_expr = f"if(between(t,{s:.3f},{e:.3f}),{fy_term},{fy_expr})"

    expr = scale_terms[0]
    for nxt in scale_terms[1:]:
        expr = f"max({expr},{nxt})"
    return expr, fx_expr, fy_expr


def _build_flash_brightness_expr(effects: List[EffectItem]) -> str:
    """Build FFmpeg eq brightness expression for Flash Burst effects."""
    flashes = [fx for fx in effects if fx.kind == "flash" and fx.endMs > fx.startMs]
    if not flashes:
        return ""
    terms: List[str] = []
    for fx in flashes:
        s = fx.startMs / 1000.0
        e = fx.endMs / 1000.0
        d = max(0.05, e - s)
        raw_str = float(fx.settings.get("strength", 1.35))
        intensity = max(0.25, min(0.80, (raw_str - 0.85) * 0.9))
        u = f"((t-{s:.3f})/{d:.3f})"
        terms.append(f"if(between(t,{s:.3f},{e:.3f}),{intensity:.3f}*pow(max(0,1-{u}),2.2),0)")
    expr = terms[0]
    for nxt in terms[1:]:
        expr = f"max({expr},{nxt})"
    return expr


@dataclass
class ExportOptions:
    output_mp4: Path
    output_srt: Optional[Path] = None
    aspect_mode: Optional[str] = None  # None uses project.canvas.aspectMode; else "source" | "9:16"
    burn_subtitles: bool = True
    crf: int = 20
    preset: str = "medium"


@dataclass
class ExportResult:
    mp4_path: Path
    srt_path: Optional[Path]
    probe_info: MediaInfo


class VideoExporter:
    """Renders captioned MP4 with mixed/ducked voiceovers, icons, zoom/pop, and 9:16 crop via FFmpeg."""

    def __init__(self, ffmpeg_exe: Optional[Path] = None, ffprobe_exe: Optional[Path] = None) -> None:
        env = discover_environment()
        self.ffmpeg = ffmpeg_exe or env.ffmpeg
        self.ffprobe = ffprobe_exe or env.ffprobe

    def export(
        self,
        project: Project,
        storage: ProjectStorage,
        options: ExportOptions,
        progress_cb: Optional[Callable[[int, str], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> ExportResult:
        if not self.ffmpeg or not self.ffmpeg.exists():
            raise RuntimeError("FFmpeg not found. Install FFmpeg (Gyan.FFmpeg) to export video.")
        if not self.ffprobe or not self.ffprobe.exists():
            raise RuntimeError("FFprobe not found. Install FFmpeg (Gyan.FFmpeg) to verify exports.")

        source_path = storage.resolve_path(project.sourceMedia)
        if not source_path.exists():
            raise FileNotFoundError(f"Source video not found: {source_path}. Relink source media before exporting.")

        if cancel_check and cancel_check():
            raise ExportCancelled("Export cancelled.")

        src_info = probe_media(source_path, self.ffprobe)
        aspect = options.aspect_mode or project.canvas.aspectMode
        canvas_cfg = CanvasSettings(
            aspectMode=aspect,
            cropXNorm=project.canvas.cropXNorm,
            cropYNorm=project.canvas.cropYNorm,
        )
        geom = compute_canvas_geometry(
            src_info.width or project.sourceWidth,
            src_info.height or project.sourceHeight,
            canvas_cfg,
        )
        total_ms = max(1, src_info.duration_ms or project.sourceDurationMs)

        out_mp4 = Path(options.output_mp4).resolve()
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        tmp_mp4 = out_mp4.parent / f".cuclip_tmp_{uuid.uuid4().hex[:8]}.mp4"

        if progress_cb:
            progress_cb(3, "Preparing subtitle and filter graph...")

        with tempfile.TemporaryDirectory(prefix="cuclip_exp_") as work_dir:
            work_path = Path(work_dir)
            ass_path: Optional[Path] = None
            if options.burn_subtitles and project.cues:
                ass_path = write_ass(project, work_path / "captions.ass", geom.out_w, geom.out_h)

            cmd: List[str] = [
                str(self.ffmpeg),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-progress",
                "pipe:1",
                "-i",
                str(source_path),
            ]

            # Gather valid icon inputs
            icon_inputs: List[tuple[int, EffectItem, Path]] = []
            next_input_idx = 1
            for fx in project.effects:
                if fx.kind == "icon" and fx.endMs > fx.startMs:
                    icon_path = _resolve_icon_asset(fx.assetRef, storage)
                    if icon_path and icon_path.exists():
                        cmd.extend(["-i", str(icon_path)])
                        icon_inputs.append((next_input_idx, fx, icon_path))
                        next_input_idx += 1

            # Gather valid voice clip inputs
            voice_inputs: List[tuple[int, object, Path]] = []
            for vc in project.voiceClips:
                vpath = storage.resolve_path(vc.audioPath)
                if vpath.exists() and vc.durationMs > 0:
                    cmd.extend(["-i", str(vpath)])
                    voice_inputs.append((next_input_idx, vc, vpath))
                    next_input_idx += 1

            # Build video filtergraph
            v_filters: List[str] = []
            v_chain: List[str] = []
            if geom.aspect_mode == "9:16":
                v_chain.append(f"crop={geom.crop_w}:{geom.crop_h}:{geom.crop_x}:{geom.crop_y}")
                v_chain.append(f"scale={geom.out_w}:{geom.out_h}:flags=lanczos")
            else:
                v_chain.append(f"scale={geom.out_w}:{geom.out_h}:flags=lanczos")

            # Zoom/pop/drift/shake effects (exact curve matching Preview)
            z_expr, fx_expr, fy_expr = _build_zoom_pop_expr(project.effects)
            if z_expr:
                v_chain.append(f"scale=w='trunc((iw*({z_expr}))/2)*2':h='trunc((ih*({z_expr}))/2)*2':eval=frame")
                v_chain.append(f"crop={geom.out_w}:{geom.out_h}:'(iw-ow)*({fx_expr})':'(ih-oh)*({fy_expr})'")

            # Flash Burst effects
            flash_expr = _build_flash_brightness_expr(project.effects)
            if flash_expr:
                v_chain.append(f"eq=brightness='{flash_expr}':eval=frame")

            # Focus Vignette effects
            vigs = [fx for fx in project.effects if fx.kind == "vignette" and fx.endMs > fx.startMs]
            if vigs:
                vig_cond = "+".join(f"between(t,{fx.startMs / 1000.0:.3f},{fx.endMs / 1000.0:.3f})" for fx in vigs)
                v_chain.append(f"vignette=angle=PI/3.4:enable='{vig_cond}'")

            v_chain.append("format=yuv420p")
            cur_v = "vbase"
            v_filters.append(f"[0:v]{','.join(v_chain)}[{cur_v}]")

            # Icon overlays
            base_dim = min(geom.out_w, geom.out_h)
            for idx_num, (inp_i, fx, _icon_p) in enumerate(icon_inputs):
                scale_setting = max(0.08, min(0.45, float(fx.settings.get("scale", 0.18))))
                icon_px = max(24, int(round(base_dim * scale_setting)))
                x_norm = max(0.05, min(0.95, float(fx.settings.get("xNorm", 0.82))))
                y_norm = max(0.05, min(0.95, float(fx.settings.get("yNorm", 0.22))))
                ox = max(0, min(geom.out_w - icon_px, int(round(geom.out_w * x_norm - icon_px / 2.0))))
                oy = max(0, min(geom.out_h - icon_px, int(round(geom.out_h * y_norm - icon_px / 2.0))))
                s_sec = fx.startMs / 1000.0
                e_sec = fx.endMs / 1000.0
                ic_lbl = f"ic{idx_num}"
                nxt_v = f"vo{idx_num}"
                v_filters.append(f"[{inp_i}:v]scale={icon_px}:{icon_px}:flags=lanczos,format=rgba[{ic_lbl}]")
                v_filters.append(
                    f"[{cur_v}][{ic_lbl}]overlay=x={ox}:y={oy}:enable='between(t,{s_sec:.3f},{e_sec:.3f})':format=auto[{nxt_v}]"
                )
                cur_v = nxt_v

            # Burned-in ASS subtitles via libass
            if ass_path is not None and ass_path.exists():
                esc_ass = _escape_filter_path(ass_path)
                nxt_v = "vsub"
                v_filters.append(f"[{cur_v}]ass=filename='{esc_ass}'[{nxt_v}]")
                cur_v = nxt_v

            # Build audio filtergraph
            a_filters: List[str] = []
            audio_map_label: Optional[str] = None

            if src_info.has_audio or voice_inputs:
                mix_labels: List[str] = []
                if src_info.has_audio:
                    vol_expr = build_ducking_volume_expr(project.voiceClips, project.audioMix)
                    a_filters.append(
                        f"[0:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                        f"volume='{vol_expr}':eval=frame[agame]"
                    )
                    mix_labels.append("[agame]")
                else:
                    # Source video is silent, synthesize silent stereo bed of source length
                    dur_s = total_ms / 1000.0
                    a_filters.append(
                        f"anullsrc=r=48000:cl=stereo,atrim=duration={dur_s:.3f}[asilent]"
                    )
                    mix_labels.append("[asilent]")

                for v_idx, (inp_i, vc, _vp) in enumerate(voice_inputs):
                    delay_ms = max(0, int(vc.startMs))
                    gain = max(0.0, float(vc.gain))
                    vlbl = f"av{v_idx}"
                    a_filters.append(
                        f"[{inp_i}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                        f"volume={gain:.4f},adelay={delay_ms}|{delay_ms}[{vlbl}]"
                    )
                    mix_labels.append(f"[{vlbl}]")

                if len(mix_labels) == 1:
                    audio_map_label = mix_labels[0]
                else:
                    a_filters.append(
                        f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:"
                        f"dropout_transition=0:normalize=0,alimiter=limit=0.95[amixed]"
                    )
                    audio_map_label = "[amixed]"

            filter_complex = ";".join(v_filters + a_filters)
            cmd.extend(["-filter_complex", filter_complex, "-map", f"[{cur_v}]"])
            if audio_map_label:
                cmd.extend(["-map", audio_map_label, "-c:a", "aac", "-b:a", "192k", "-ar", "48000"])
            else:
                cmd.append("-an")

            cmd.extend(
                [
                    "-c:v",
                    "libx264",
                    "-preset",
                    options.preset,
                    "-crf",
                    str(options.crf),
                    "-pix_fmt",
                    "yuv420p",
                    "-movflags",
                    "+faststart",
                    "-shortest",
                    str(tmp_mp4),
                ]
            )

            if progress_cb:
                progress_cb(8, "Rendering video with FFmpeg...")

            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=_no_window_flags(),
            )

            try:
                assert proc.stdout is not None
                for line in proc.stdout:
                    if cancel_check and cancel_check():
                        proc.terminate()
                        try:
                            proc.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                        raise ExportCancelled("Export cancelled by user.")
                    line = line.strip()
                    if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
                        val_str = line.split("=", 1)[1].strip()
                        if val_str.isdigit():
                            cur_ms = int(val_str) // 1000
                            pct = 8 + int(min(1.0, cur_ms / float(total_ms)) * 84)
                            if progress_cb:
                                progress_cb(pct, f"Rendering... {cur_ms / 1000.0:.1f}s / {total_ms / 1000.0:.1f}s")
                _, stderr = proc.communicate()
                if cancel_check and cancel_check():
                    raise ExportCancelled("Export cancelled by user.")
                if proc.returncode != 0:
                    raise RuntimeError(f"FFmpeg export failed (exit {proc.returncode}): {(stderr or '').strip()}")
            except ExportCancelled:
                if tmp_mp4.exists():
                    tmp_mp4.unlink(missing_ok=True)
                raise
            except Exception:
                if tmp_mp4.exists():
                    tmp_mp4.unlink(missing_ok=True)
                raise

            # Verify temporary rendered MP4 before replacing destination
            if progress_cb:
                progress_cb(94, "Verifying rendered MP4 streams...")
            if not tmp_mp4.exists() or tmp_mp4.stat().st_size < 1024:
                tmp_mp4.unlink(missing_ok=True)
                raise RuntimeError("Exported MP4 appears empty or missing.")

            verified = probe_media(tmp_mp4, self.ffprobe)
            if not verified.has_video or verified.duration_ms <= 0:
                tmp_mp4.unlink(missing_ok=True)
                raise RuntimeError("Rendered MP4 verification failed: missing video stream or zero duration.")

            os.replace(tmp_mp4, out_mp4)
            verified.path = out_mp4

        srt_written: Optional[Path] = None
        if options.output_srt is not None:
            srt_written = export_srt(project, options.output_srt)

        if progress_cb:
            progress_cb(100, f"Export complete: {out_mp4.name}")

        return ExportResult(mp4_path=out_mp4, srt_path=srt_written, probe_info=verified)
