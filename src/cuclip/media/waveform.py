"""Fast audio waveform peak extraction for timeline visualization."""

from __future__ import annotations

import subprocess
import wave
from pathlib import Path
from typing import List, Optional

import numpy as np

from cuclip.config import discover_environment


def _no_window_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _peaks_from_samples(samples: np.ndarray, bins: int) -> List[float]:
    if samples.size == 0 or bins <= 0:
        return [0.0] * max(1, bins)
    abs_s = np.abs(samples.astype(np.float32))
    max_val = float(np.max(abs_s))
    if max_val <= 1e-6:
        return [0.0] * bins
    abs_s /= max_val
    chunks = np.array_split(abs_s, bins)
    return [float(np.max(c)) if c.size else 0.0 for c in chunks]


def compute_waveform_peaks(
    audio_path: Path,
    bins: int = 160,
    ffmpeg_exe: Optional[Path] = None,
) -> List[float]:
    """Return normalized [0.0, 1.0] waveform peak values for an audio or video file."""
    resolved = Path(audio_path)
    if not resolved.exists():
        return [0.0] * bins

    # Fast path for standard 16-bit PCM WAV files (TTS & recorded audio)
    if resolved.suffix.lower() == ".wav":
        try:
            with wave.open(str(resolved), "rb") as wf:
                sampwidth = wf.getsampwidth()
                nchannels = wf.getnchannels()
                raw = wf.readframes(wf.getnframes())
                if sampwidth == 2 and raw:
                    arr = np.frombuffer(raw, dtype=np.int16)
                    if nchannels > 1:
                        arr = arr.reshape(-1, nchannels).mean(axis=1)
                    return _peaks_from_samples(arr, bins)
        except Exception:
            pass

    ffmpeg = ffmpeg_exe or discover_environment().ffmpeg
    if not ffmpeg or not ffmpeg.exists():
        return [0.0] * bins

    cmd = [
        str(ffmpeg),
        "-v",
        "error",
        "-i",
        str(resolved),
        "-ac",
        "1",
        "-ar",
        "8000",
        "-f",
        "s16le",
        "pipe:1",
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            creationflags=_no_window_flags(),
            timeout=30,
        )
        if proc.returncode != 0 or not proc.stdout:
            return [0.0] * bins
        arr = np.frombuffer(proc.stdout, dtype=np.int16)
        return _peaks_from_samples(arr, bins)
    except Exception:
        return [0.0] * bins
