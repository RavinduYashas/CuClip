"""Lightweight background video thumbnail strip extraction for the timeline Video track."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional

from cuclip.config import discover_environment


def _no_window_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def extract_video_thumbnails(
    media_path: Path,
    duration_ms: int,
    count: int = 12,
    thumb_height: int = 44,
    ffmpeg_exe: Optional[Path] = None,
) -> List[bytes]:
    """Extract evenly spaced JPEG thumbnail bytes from a video clip using FFmpeg."""
    resolved = Path(media_path)
    if not resolved.exists() or duration_ms <= 0:
        return []
    ffmpeg = ffmpeg_exe or discover_environment().ffmpeg
    if not ffmpeg or not ffmpeg.exists():
        return []

    dur_s = max(1.0, duration_ms / 1000.0)
    fps = max(0.05, min(1.5, count / dur_s))

    with tempfile.TemporaryDirectory(prefix="cuclip_thumbs_") as tmp:
        out_pattern = str(Path(tmp) / "thumb_%03d.jpg")
        # -skip_frame nokey decodes keyframes only -> 10-15x faster on 1080p/4K HEVC/H.264!
        cmd = [
            str(ffmpeg),
            "-v",
            "error",
            "-skip_frame",
            "nokey",
            "-i",
            str(resolved),
            "-vf",
            f"fps={fps:.4f},scale=-2:{thumb_height}",
            "-vsync",
            "vfr",
            "-q:v",
            "7",
            "-frames:v",
            str(count),
            out_pattern,
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                creationflags=_no_window_flags(),
                timeout=30,
            )
            if proc.returncode != 0:
                return []
            frames: List[bytes] = []
            for jpg in sorted(Path(tmp).glob("thumb_*.jpg")):
                frames.append(jpg.read_bytes())
            return frames
        except Exception:
            return []
