"""Local offline speech-to-text transcription via faster-whisper (CTranslate2 CPU int8)."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Callable, List, Optional, Sequence

import numpy as np

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

from cuclip.config import discover_environment, get_models_dir
from cuclip.project.models import Cue, WordTiming, new_id
from .alignment import count_graphemes

AVAILABLE_MODELS = [
    ("tiny", "Tiny (~75 MB, fastest, lower Sinhala accuracy)"),
    ("base", "Base (~145 MB, fast)"),
    ("small", "Small (~480 MB, recommended balance for Sinhala/English)"),
    ("medium", "Medium (~1.5 GB, higher accuracy, slower on CPU)"),
]


class TranscriptionCancelled(Exception):
    pass


def _no_window_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def is_valid_ct2_model_dir(path: Path) -> bool:
    """Check whether a directory contains a valid CTranslate2 Whisper model."""
    p = Path(path)
    if not p.is_dir():
        return False
    if (p / "model.bin").exists():
        return True
    # HuggingFace cache snapshots layout
    snaps = p / "snapshots"
    if snaps.is_dir():
        for child in snaps.iterdir():
            if child.is_dir() and (child / "model.bin").exists():
                return True
    return False


def find_cached_model_path(
    model_name: str,
    models_dir: Optional[Path] = None,
    custom_model_dir: str = "",
) -> Optional[Path]:
    """Return a local model directory path if already cached/imported, else None."""
    if custom_model_dir:
        custom = Path(custom_model_dir)
        if is_valid_ct2_model_dir(custom):
            return custom

    root = Path(models_dir) if models_dir else get_models_dir()
    if not root.exists():
        return None

    # Direct named folder (e.g. models/small/model.bin)
    direct = root / model_name
    if is_valid_ct2_model_dir(direct):
        return direct

    # HuggingFace hub cache layout inside download_root (models--Systran--faster-whisper-<size>)
    for child in root.iterdir():
        if not child.is_dir():
            continue
        lname = child.name.lower()
        if f"faster-whisper-{model_name.lower()}" in lname or lname == model_name.lower():
            if (child / "model.bin").exists():
                return child
            snaps = child / "snapshots"
            if snaps.is_dir():
                for snap in snaps.iterdir():
                    if snap.is_dir() and (snap / "model.bin").exists():
                        return snap
    return None


def extract_audio_16k_wav(
    media_path: Path,
    out_wav: Path,
    ffmpeg_exe: Optional[Path] = None,
) -> Path:
    """Extract mono 16 kHz PCM WAV from video/audio using FFmpeg."""
    ffmpeg = ffmpeg_exe or discover_environment().ffmpeg
    if not ffmpeg or not ffmpeg.exists():
        raise RuntimeError("FFmpeg not found. Install FFmpeg to extract audio for transcription.")

    cmd = [
        str(ffmpeg),
        "-y",
        "-v",
        "error",
        "-i",
        str(media_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(out_wav),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=_no_window_flags(),
        timeout=300,
    )
    if proc.returncode != 0 or not out_wav.exists():
        stderr = (proc.stderr or "").strip()
        if "does not contain any stream" in stderr.lower() or "output file does not contain" in stderr.lower():
            raise RuntimeError("Source media has no audio track to transcribe.")
        raise RuntimeError(f"Audio extraction failed: {stderr}")
    return out_wav


def segment_words_into_cues(
    words: Sequence[WordTiming],
    style_id: str = "gaming_pop",
    max_chars: int = 44,
    max_words: int = 8,
    max_duration_ms: int = 4200,
    pause_threshold_ms: int = 550,
) -> List[Cue]:
    """Group word-level timestamps into bottom-aligned 1- or 2-line readable caption cues."""
    cues: List[Cue] = []
    if not words:
        return cues

    buf: List[WordTiming] = []

    def flush() -> None:
        if not buf:
            return
        text = " ".join(w.text.strip() for w in buf if w.text.strip())
        if not text:
            buf.clear()
            return
        start_ms = max(0, int(buf[0].startMs))
        end_ms = max(start_ms + 120, int(buf[-1].endMs))
        cue = Cue(
            id=new_id("cue"),
            startMs=start_ms,
            endMs=end_ms,
            text=text,
            words=[WordTiming(text=w.text.strip(), startMs=w.startMs, endMs=w.endMs) for w in buf if w.text.strip()],
            styleId=style_id,
            alignmentValid=True,
        )
        cue.clamp_words()
        cues.append(cue)
        buf.clear()

    for w in words:
        tok = w.text.strip()
        if not tok:
            continue
        clean_w = WordTiming(text=tok, startMs=max(0, int(w.startMs)), endMs=max(0, int(w.endMs)))
        if buf:
            prev = buf[-1]
            pause_ms = clean_w.startMs - prev.endMs
            projected_text = " ".join([x.text for x in buf] + [tok])
            projected_dur = clean_w.endMs - buf[0].startMs
            ends_sentence = prev.text.endswith((".", "!", "?", "।"))
            if (
                pause_ms >= pause_threshold_ms
                or ends_sentence
                or len(buf) >= max_words
                or count_graphemes(projected_text) > max_chars
                or projected_dur > max_duration_ms
            ):
                flush()
        buf.append(clean_w)
    flush()
    return cues


class TranscriptionEngine:
    """Manages local faster-whisper model download, import, caching, and transcription."""

    def __init__(self, models_dir: Optional[Path] = None) -> None:
        self.models_dir = Path(models_dir) if models_dir else get_models_dir()
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self._cached_key: Optional[str] = None
        self._cached_model = None

    def get_model_path(self, model_name: str, custom_model_dir: str = "") -> Optional[Path]:
        return find_cached_model_path(model_name, self.models_dir, custom_model_dir)

    def import_model_directory(self, source_dir: Path, target_name: str = "imported") -> Path:
        """Import a pre-downloaded local CTranslate2 Whisper model directory into CuClip's cache."""
        src = Path(source_dir).resolve()
        if not is_valid_ct2_model_dir(src):
            raise ValueError("Selected folder does not contain a valid CTranslate2 speech model (missing model.bin).")
        dest = self.models_dir / target_name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(src, dest)
        return dest

    def _load_model(
        self,
        model_name: str,
        custom_model_dir: str = "",
        allow_download: bool = False,
        progress_cb: Optional[Callable[[int, str], None]] = None,
    ):
        from faster_whisper import WhisperModel

        cached_path = self.get_model_path(model_name, custom_model_dir)
        model_ref = str(cached_path) if cached_path else model_name
        key = f"{model_ref}|int8"
        if self._cached_model is not None and self._cached_key == key:
            return self._cached_model

        if cached_path is None and not allow_download:
            raise RuntimeError(
                f"Speech model '{model_name}' is not downloaded locally yet.\n"
                f"Cache directory: {self.models_dir}\n"
                "Download it once from Setup / Speech Model or import an existing model folder for offline use."
            )

        if progress_cb:
            if cached_path:
                progress_cb(12, f"Loading local speech model ({cached_path.name})...")
            else:
                progress_cb(10, f"Downloading speech model '{model_name}' to {self.models_dir}...")

        model = WhisperModel(
            model_ref,
            device="cpu",
            compute_type="int8",
            download_root=str(self.models_dir),
            local_files_only=bool(cached_path is not None and not allow_download),
        )
        self._cached_model = model
        self._cached_key = key
        return model

    def download_model(
        self,
        model_name: str = "small",
        progress_cb: Optional[Callable[[int, str], None]] = None,
    ) -> Path:
        """Download and cache a multilingual faster-whisper model once for subsequent offline use."""
        self._load_model(model_name, allow_download=True, progress_cb=progress_cb)
        cached = self.get_model_path(model_name)
        if progress_cb:
            progress_cb(100, f"Speech model '{model_name}' ready offline.")
        return cached or self.models_dir

    def transcribe_media(
        self,
        media_path: Path,
        language: Optional[str] = None,  # None=Auto, "si"=Sinhala, "en"=English
        model_name: str = "small",
        custom_model_dir: str = "",
        style_id: str = "gaming_pop",
        allow_download: bool = False,
        duration_ms: int = 0,
        progress_cb: Optional[Callable[[int, str], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> tuple[List[Cue], str]:
        """Extract audio and transcribe with word-level timestamps using local faster-whisper.

        Returns (cues, detected_language).
        """
        if cancel_check and cancel_check():
            raise TranscriptionCancelled("Transcription cancelled.")

        if progress_cb:
            progress_cb(5, "Extracting 16 kHz audio track...")

        with tempfile.TemporaryDirectory(prefix="cuclip_asr_") as tmp:
            wav_path = Path(tmp) / "audio_16k.wav"
            extract_audio_16k_wav(media_path, wav_path)

            if cancel_check and cancel_check():
                raise TranscriptionCancelled("Transcription cancelled.")

            model = self._load_model(
                model_name=model_name,
                custom_model_dir=custom_model_dir,
                allow_download=allow_download,
                progress_cb=progress_cb,
            )

            if progress_cb:
                lang_label = {"si": "Sinhala", "en": "English"}.get(language or "", "Auto")
                progress_cb(22, f"Transcribing locally ({lang_label}, CPU int8)...")

            # Load extracted 16kHz mono PCM WAV directly into float32 numpy array
            # (avoids PyAV version incompatibilities inside faster_whisper.decode_audio)
            with wave.open(str(wav_path), "rb") as wf:
                raw_pcm = wf.readframes(wf.getnframes())
            audio_f32 = np.frombuffer(raw_pcm, dtype=np.int16).astype(np.float32) / 32768.0

            lang_arg = language if language in ("si", "en") else None
            segments, info = model.transcribe(
                audio_f32,
                language=lang_arg,
                word_timestamps=True,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 400},
                beam_size=5,
            )

            all_words: List[WordTiming] = []
            total_sec = max(1.0, (duration_ms / 1000.0) if duration_ms > 0 else float(getattr(info, "duration", 1.0) or 1.0))

            for seg in segments:
                if cancel_check and cancel_check():
                    raise TranscriptionCancelled("Transcription cancelled.")
                seg_words = getattr(seg, "words", None) or []
                if seg_words:
                    for w in seg_words:
                        tok = (w.word or "").strip()
                        if not tok:
                            continue
                        s_ms = max(0, int(round(float(w.start) * 1000)))
                        e_ms = max(s_ms + 30, int(round(float(w.end) * 1000)))
                        all_words.append(WordTiming(text=tok, startMs=s_ms, endMs=e_ms))
                else:
                    # Fallback if segment had text without per-word timings
                    toks = (seg.text or "").strip().split()
                    if toks:
                        s_ms = max(0, int(round(float(seg.start) * 1000)))
                        e_ms = max(s_ms + 100, int(round(float(seg.end) * 1000)))
                        step = max(1, (e_ms - s_ms) // len(toks))
                        for idx, tok in enumerate(toks):
                            ws = s_ms + idx * step
                            we = e_ms if idx == len(toks) - 1 else ws + step
                            all_words.append(WordTiming(text=tok, startMs=ws, endMs=we))

                if progress_cb:
                    pct = 22 + int(min(1.0, float(seg.end) / total_sec) * 72)
                    progress_cb(pct, f"Transcribed up to {seg.end:.1f}s...")

            if cancel_check and cancel_check():
                raise TranscriptionCancelled("Transcription cancelled.")

            cues = segment_words_into_cues(all_words, style_id=style_id)
            detected = str(getattr(info, "language", lang_arg or "unknown"))
            if progress_cb:
                progress_cb(100, f"Generated {len(cues)} caption cue(s) ({detected}).")
            return cues, detected
