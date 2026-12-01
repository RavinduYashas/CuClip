"""Background QThread workers keeping ASR, TTS, waveform extraction, and FFmpeg export off the UI thread."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QThread, Signal

from cuclip.media.probe import check_environment
from cuclip.media.thumbnails import extract_video_thumbnails
from cuclip.media.waveform import compute_waveform_peaks
from cuclip.project.models import Project
from cuclip.project.storage import ProjectStorage
from cuclip.project.user_store import UserStore
from cuclip.rendering.exporter import ExportCancelled, ExportOptions, VideoExporter
from cuclip.transcription.engine import TranscriptionCancelled, TranscriptionEngine
from cuclip.voice.espeak_engine import EspeakEngine


class TranscribeWorker(QThread):
    progress = Signal(int, str)
    finished_ok = Signal(list, str)  # (cues, detected_lang)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        engine: TranscriptionEngine,
        media_path: Path,
        language: Optional[str],
        model_name: str,
        custom_model_dir: str,
        style_id: str,
        duration_ms: int,
        allow_download: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.media_path = media_path
        self.language = language
        self.model_name = model_name
        self.custom_model_dir = custom_model_dir
        self.style_id = style_id
        self.duration_ms = duration_ms
        self.allow_download = allow_download
        self._cancel = threading.Event()

    def request_cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        try:
            cues, detected = self.engine.transcribe_media(
                media_path=self.media_path,
                language=self.language,
                model_name=self.model_name,
                custom_model_dir=self.custom_model_dir,
                style_id=self.style_id,
                allow_download=self.allow_download,
                duration_ms=self.duration_ms,
                progress_cb=lambda pct, msg: self.progress.emit(pct, msg),
                cancel_check=self._cancel.is_set,
            )
            self.finished_ok.emit(cues, detected)
        except TranscriptionCancelled:
            self.cancelled.emit()
        except Exception as exc:
            self.failed.emit(str(exc))


class ModelDownloadWorker(QThread):
    progress = Signal(int, str)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, engine: TranscriptionEngine, model_name: str, parent=None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.model_name = model_name

    def run(self) -> None:
        try:
            path = self.engine.download_model(
                self.model_name,
                progress_cb=lambda pct, msg: self.progress.emit(pct, msg),
            )
            self.finished_ok.emit(str(path))
        except Exception as exc:
            self.failed.emit(str(exc))


class TtsWorker(QThread):
    finished_ok = Signal(str, int)  # (wav_path, duration_ms)
    failed = Signal(str)

    def __init__(
        self,
        engine: EspeakEngine,
        text: str,
        output_wav: Path,
        language: str,
        variant_suffix: str,
        speed_wpm: int,
        pitch: int,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.text = text
        self.output_wav = output_wav
        self.language = language
        self.variant_suffix = variant_suffix
        self.speed_wpm = speed_wpm
        self.pitch = pitch

    def run(self) -> None:
        try:
            path, dur_ms = self.engine.synthesize_to_wav(
                text=self.text,
                output_wav=self.output_wav,
                language=self.language,
                variant_suffix=self.variant_suffix,
                speed_wpm=self.speed_wpm,
                pitch=self.pitch,
            )
            self.finished_ok.emit(str(path), int(dur_ms))
        except Exception as exc:
            self.failed.emit(str(exc))


class BatchTtsWorker(QThread):
    progress = Signal(int, str)
    finished_ok = Signal(list)  # list of (text, wav_path_str, duration_ms)
    failed = Signal(str)

    def __init__(
        self,
        engine: EspeakEngine,
        lines: List[str],
        output_dir: Path,
        language: str,
        variant_suffix: str,
        speed_wpm: int,
        pitch: int,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.lines = lines
        self.output_dir = output_dir
        self.language = language
        self.variant_suffix = variant_suffix
        self.speed_wpm = speed_wpm
        self.pitch = pitch

    def run(self) -> None:
        try:
            results = []
            total = max(1, len(self.lines))
            for idx, line in enumerate(self.lines):
                self.progress.emit(int((idx / total) * 95), f"Synthesizing line {idx + 1}/{total}...")
                out_wav = self.output_dir / f"script_line_{idx + 1:03d}_{id(self) % 10000}.wav"
                path, dur_ms = self.engine.synthesize_to_wav(
                    text=line,
                    output_wav=out_wav,
                    language=self.language,
                    variant_suffix=self.variant_suffix,
                    speed_wpm=self.speed_wpm,
                    pitch=self.pitch,
                )
                results.append((line, str(path), int(dur_ms)))
            self.progress.emit(100, f"Generated {len(results)} narration clip(s).")
            self.finished_ok.emit(results)
        except Exception as exc:
            self.failed.emit(str(exc))


class WaveformWorker(QThread):
    finished_ok = Signal(str, list)  # (key, peaks)

    def __init__(self, key: str, audio_path: Path, bins: int = 180, parent=None) -> None:
        super().__init__(parent)
        self.key = key
        self.audio_path = audio_path
        self.bins = bins

    def run(self) -> None:
        peaks = compute_waveform_peaks(self.audio_path, bins=self.bins)
        self.finished_ok.emit(self.key, peaks)


class ThumbnailWorker(QThread):
    finished_ok = Signal(list)  # list[bytes] JPEG frames

    def __init__(self, media_path: Path, duration_ms: int, count: int = 14, parent=None) -> None:
        super().__init__(parent)
        self.media_path = media_path
        self.duration_ms = duration_ms
        self.count = count

    def run(self) -> None:
        thumbs = extract_video_thumbnails(self.media_path, self.duration_ms, count=self.count)
        self.finished_ok.emit(thumbs)


class EnvCheckWorker(QThread):
    finished_ok = Signal(object)  # EnvironmentReport

    def __init__(self, user_store: UserStore, parent=None) -> None:
        super().__init__(parent)
        self.user_store = user_store

    def run(self) -> None:
        report = check_environment(self.user_store)
        self.finished_ok.emit(report)


class ExportWorker(QThread):
    progress = Signal(int, str)
    finished_ok = Signal(object)  # ExportResult
    failed = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        project: Project,
        storage: ProjectStorage,
        options: ExportOptions,
        parent=None,
    ) -> None:
        super().__init__(parent)
        # Snapshot project data so UI edits during export cannot race
        self.project_snapshot = Project.from_dict(project.to_dict())
        self.storage = storage
        self.options = options
        self._cancel = threading.Event()

    def request_cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        try:
            exporter = VideoExporter()
            result = exporter.export(
                project=self.project_snapshot,
                storage=self.storage,
                options=self.options,
                progress_cb=lambda pct, msg: self.progress.emit(pct, msg),
                cancel_check=self._cancel.is_set,
            )
            self.finished_ok.emit(result)
        except ExportCancelled:
            self.cancelled.emit()
        except Exception as exc:
            self.failed.emit(str(exc))
