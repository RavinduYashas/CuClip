"""FFprobe media inspection and startup dependency diagnostics."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from cuclip.config import discover_environment
from cuclip.project.user_store import UserStore


def _no_window_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class MediaInfo:
    path: Path
    duration_ms: int
    width: int
    height: int
    fps: float
    has_video: bool
    has_audio: bool
    video_codec: str = ""
    audio_codec: str = ""
    sample_rate: int = 0


def _parse_fps(rate_str: str) -> float:
    if not rate_str or rate_str == "0/0":
        return 30.0
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        try:
            d = float(den)
            return float(num) / d if d > 0 else 30.0
        except ValueError:
            return 30.0
    try:
        return float(rate_str)
    except ValueError:
        return 30.0


def probe_media(media_path: Path, ffprobe_exe: Optional[Path] = None) -> MediaInfo:
    """Inspect a video or audio file using FFprobe."""
    resolved = Path(media_path).resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"Media file not found: {resolved}")

    ffprobe = ffprobe_exe or discover_environment().ffprobe
    if not ffprobe or not ffprobe.exists():
        raise RuntimeError(
            "FFprobe was not found. Run scripts/setup_windows.ps1 or install FFmpeg (Gyan.FFmpeg) to inspect media."
        )

    cmd = [
        str(ffprobe),
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(resolved),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=_no_window_flags(),
        timeout=30,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"FFprobe failed for {resolved.name}: {proc.stderr.strip()}")

    data = json.loads(proc.stdout or "{}")
    fmt = data.get("format", {})
    streams = data.get("streams", [])

    duration_sec = 0.0
    if fmt.get("duration"):
        try:
            duration_sec = float(fmt["duration"])
        except ValueError:
            duration_sec = 0.0

    width = 0
    height = 0
    fps = 30.0
    has_video = False
    has_audio = False
    video_codec = ""
    audio_codec = ""
    sample_rate = 0

    for st in streams:
        ctype = st.get("codec_type")
        if ctype == "video" and not has_video:
            has_video = True
            width = int(st.get("width") or 0)
            height = int(st.get("height") or 0)
            fps = _parse_fps(str(st.get("avg_frame_rate") or st.get("r_frame_rate") or "30/1"))
            video_codec = str(st.get("codec_name") or "")
            if duration_sec <= 0 and st.get("duration"):
                try:
                    duration_sec = float(st["duration"])
                except ValueError:
                    pass
        elif ctype == "audio" and not has_audio:
            has_audio = True
            audio_codec = str(st.get("codec_name") or "")
            try:
                sample_rate = int(st.get("sample_rate") or 0)
            except ValueError:
                sample_rate = 0
            if duration_sec <= 0 and st.get("duration"):
                try:
                    duration_sec = float(st["duration"])
                except ValueError:
                    pass

    return MediaInfo(
        path=resolved,
        duration_ms=max(0, int(round(duration_sec * 1000))),
        width=width,
        height=height,
        fps=fps if fps > 0 else 30.0,
        has_video=has_video,
        has_audio=has_audio,
        video_codec=video_codec,
        audio_codec=audio_codec,
        sample_rate=sample_rate,
    )


@dataclass
class DependencyCheck:
    name: str
    ok: bool
    detail: str
    action: str = ""


@dataclass
class EnvironmentReport:
    checks: List[DependencyCheck] = field(default_factory=list)

    @property
    def all_critical_ok(self) -> bool:
        return all(c.ok for c in self.checks if c.name in ("FFmpeg", "FFprobe", "libass", "Sinhala Font"))

    @property
    def all_ok(self) -> bool:
        return all(c.ok for c in self.checks)


def check_libass(ffmpeg_exe: Optional[Path]) -> bool:
    if not ffmpeg_exe or not ffmpeg_exe.exists():
        return False
    try:
        proc = subprocess.run(
            [str(ffmpeg_exe), "-hide_banner", "-filters"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_no_window_flags(),
            timeout=15,
        )
        out = proc.stdout or ""
        return (" ass " in out) or (" subtitles " in out)
    except Exception:
        return False


def check_espeak_sinhala(espeak_exe: Optional[Path], data_dir: Optional[Path]) -> tuple[bool, str]:
    if not espeak_exe or not espeak_exe.exists():
        return False, "eSpeak NG not found"
    cmd = [str(espeak_exe), "--voices=si"]
    if data_dir and data_dir.exists():
        cmd.extend(["--path", str(data_dir.parent)])
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_no_window_flags(),
            timeout=10,
        )
        out = (proc.stdout or "").lower()
        if "sinhala" in out or " si " in out or "\tsi" in out:
            return True, f"{espeak_exe} (Sinhala + English ready)"
        return True, f"{espeak_exe} (installed; verify Sinhala voice data)"
    except Exception as exc:
        return False, f"eSpeak NG check failed: {exc}"


def check_whisper_model_ready(user_store: Optional[UserStore] = None) -> tuple[bool, str]:
    from cuclip.transcription.engine import find_cached_model_path

    env = discover_environment()
    model_name = user_store.whisper_model if user_store else "small"
    custom_dir = user_store.custom_model_dir if user_store else ""
    cached = find_cached_model_path(model_name, env.models_dir, custom_dir)
    if cached:
        return True, f"Ready offline: {cached}"
    return False, f"Not cached yet (cache dir: {env.models_dir})"


def check_environment(user_store: Optional[UserStore] = None) -> EnvironmentReport:
    """Check ffmpeg, ffprobe, libass, speech model, voice data, and Sinhala font at startup."""
    env = discover_environment()
    checks: List[DependencyCheck] = []

    checks.append(
        DependencyCheck(
            name="FFmpeg",
            ok=bool(env.ffmpeg and env.ffmpeg.exists()),
            detail=str(env.ffmpeg) if env.ffmpeg else "Missing",
            action="Install with: winget install Gyan.FFmpeg",
        )
    )
    checks.append(
        DependencyCheck(
            name="FFprobe",
            ok=bool(env.ffprobe and env.ffprobe.exists()),
            detail=str(env.ffprobe) if env.ffprobe else "Missing",
            action="Installed alongside FFmpeg (Gyan.FFmpeg).",
        )
    )
    libass_ok = check_libass(env.ffmpeg)
    checks.append(
        DependencyCheck(
            name="libass",
            ok=libass_ok,
            detail="ASS/libass subtitle filter available" if libass_ok else "ASS filter missing in FFmpeg build",
            action="Use a full FFmpeg Windows build with libass (Gyan.FFmpeg).",
        )
    )

    espeak_ok, espeak_detail = check_espeak_sinhala(env.espeak_ng, env.espeak_data)
    checks.append(
        DependencyCheck(
            name="eSpeak NG",
            ok=espeak_ok,
            detail=espeak_detail,
            action="Install with: winget install eSpeak-NG.eSpeak-NG",
        )
    )

    font_ok = env.sinhala_font_path is not None
    checks.append(
        DependencyCheck(
            name="Sinhala Font",
            ok=font_ok,
            detail=f"{env.sinhala_font_family} ({env.sinhala_font_path})" if font_ok else f"Fallback: {env.sinhala_font_family}",
            action="Install Noto Sans Sinhala or ensure Windows Nirmala UI is present.",
        )
    )

    model_ok, model_detail = check_whisper_model_ready(user_store)
    checks.append(
        DependencyCheck(
            name="Speech Model",
            ok=model_ok,
            detail=model_detail,
            action="Click 'Download / Import Model' once, then CuClip works fully offline.",
        )
    )

    return EnvironmentReport(checks=checks)
