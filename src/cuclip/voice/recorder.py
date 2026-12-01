"""Qt Multimedia microphone discovery and recording wrapper for Record My Voice."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtMultimedia import (
    QAudioDevice,
    QAudioInput,
    QMediaCaptureSession,
    QMediaDevices,
    QMediaFormat,
    QMediaRecorder,
)


@dataclass
class MicrophoneDevice:
    index: int
    description: str
    is_default: bool


class VoiceRecorder(QObject):
    """Wraps Qt Multimedia audio recording with start, stop, and device enumeration."""

    recording_started = Signal()
    recording_stopped = Signal(str)  # actual recorded file path
    error_occurred = Signal(str)
    duration_changed = Signal(int)  # ms

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        # Lazy-initialize Qt Multimedia capture/recorder on first record() so app startup
        # does not block probing Windows Media Foundation hardware video/audio encoders.
        self._capture: Optional[QMediaCaptureSession] = None
        self._audio_input: Optional[QAudioInput] = None
        self._recorder: Optional[QMediaRecorder] = None
        self._last_output_path: Optional[Path] = None

    def _ensure_recorder(self) -> None:
        if self._recorder is not None:
            return
        self._capture = QMediaCaptureSession(self)
        self._recorder = QMediaRecorder(self)
        self._capture.setRecorder(self._recorder)
        self._recorder.recorderStateChanged.connect(self._on_state_changed)
        self._recorder.errorOccurred.connect(self._on_error)
        self._recorder.durationChanged.connect(lambda ms: self.duration_changed.emit(int(ms)))

    @staticmethod
    def list_microphones() -> List[MicrophoneDevice]:
        devices = QMediaDevices.audioInputs()
        default_dev = QMediaDevices.defaultAudioInput()
        result: List[MicrophoneDevice] = []
        for idx, dev in enumerate(devices):
            result.append(
                MicrophoneDevice(
                    index=idx,
                    description=dev.description() or f"Microphone {idx + 1}",
                    is_default=(dev.id() == default_dev.id()),
                )
            )
        return result

    def is_recording(self) -> bool:
        return self._recorder is not None and self._recorder.recorderState() == QMediaRecorder.RecorderState.RecordingState

    def start(self, output_path: Path, device_index: int = 0) -> None:
        self._ensure_recorder()
        assert self._capture is not None and self._recorder is not None
        devices: List[QAudioDevice] = QMediaDevices.audioInputs()
        if not devices:
            msg = "No microphone detected on this PC. Connect a microphone or use Import Audio / Text to Voice."
            self.error_occurred.emit(msg)
            raise RuntimeError(msg)

        idx = max(0, min(device_index, len(devices) - 1))
        dev = devices[idx]
        if self._audio_input is not None:
            self._capture.setAudioInput(None)
            self._audio_input.deleteLater()

        self._audio_input = QAudioInput(dev, self)
        self._capture.setAudioInput(self._audio_input)

        out = Path(output_path).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        self._last_output_path = out

        fmt = QMediaFormat()
        fmt.setFileFormat(QMediaFormat.FileFormat.Wave)
        fmt.setAudioCodec(QMediaFormat.AudioCodec.Wave)
        self._recorder.setMediaFormat(fmt)
        self._recorder.setAudioSampleRate(44100)
        self._recorder.setAudioChannelCount(1)
        self._recorder.setOutputLocation(QUrl.fromLocalFile(str(out)))
        self._recorder.record()

    def stop(self) -> None:
        if self.is_recording():
            self._recorder.stop()

    def _on_state_changed(self, state: QMediaRecorder.RecorderState) -> None:
        if state == QMediaRecorder.RecorderState.RecordingState:
            self.recording_started.emit()
        elif state == QMediaRecorder.RecorderState.StoppedState:
            actual = self._recorder.actualLocation().toLocalFile()
            if actual:
                self.recording_stopped.emit(actual)
            elif self._last_output_path and self._last_output_path.exists():
                self.recording_stopped.emit(str(self._last_output_path))

    def _on_error(self, _err, err_str: str) -> None:
        self.error_occurred.emit(err_str or "Microphone recording error.")
