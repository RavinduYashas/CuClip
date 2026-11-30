"""Dialogs for Environment/Model Setup, Export (MP4 + UTF-8 SRT), Relink Media, and Conflict Resolution."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from cuclip.config import get_models_dir
from cuclip.media.probe import check_environment
from cuclip.project.models import Project
from cuclip.project.storage import ProjectStorage
from cuclip.project.user_store import UserStore
from cuclip.rendering.exporter import ExportOptions, ExportResult
from cuclip.transcription.engine import AVAILABLE_MODELS, TranscriptionEngine
from cuclip.ui.workers import ExportWorker, ModelDownloadWorker


class SetupDialog(QDialog):
    """Shows startup environment diagnostics and manages one-time offline speech model download/import."""

    def __init__(
        self,
        user_store: UserStore,
        asr_engine: TranscriptionEngine,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.user_store = user_store
        self.asr_engine = asr_engine
        self._dl_worker: Optional[ModelDownloadWorker] = None

        self.setWindowTitle("CuClip — Offline Setup & Diagnostics")
        self.resize(680, 460)
        self._build_ui()
        self.refresh_checks()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        title = QLabel("Local Environment & Offline Speech Model")
        title.setStyleSheet("font-size: 16px; font-weight: 700;")
        layout.addWidget(title)

        sub = QLabel(
            "CuClip runs 100% locally with no API key. Download the multilingual faster-whisper model once "
            "or import a local CTranslate2 model folder, then everything works completely offline."
        )
        sub.setWordWrap(True)
        sub.setObjectName("MutedLabel")
        layout.addWidget(sub)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Component", "Status", "Location / Details", "Action"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        layout.addWidget(self.table)

        model_row = QHBoxLayout()
        model_row.addWidget(QLabel("Speech Model:"))
        self.model_combo = QComboBox()
        for code, desc in AVAILABLE_MODELS:
            self.model_combo.addItem(f"{code} — {desc}", code)
        idx = self.model_combo.findData(self.user_store.whisper_model)
        if idx >= 0:
            self.model_combo.setCurrentIndex(idx)
        self.model_combo.currentIndexChanged.connect(self._on_model_changed)
        model_row.addWidget(self.model_combo, 1)

        self.btn_download = QPushButton("Download Model")
        self.btn_download.setObjectName("PrimaryButton")
        self.btn_download.clicked.connect(self._start_download)
        model_row.addWidget(self.btn_download)

        self.btn_import = QPushButton("Import Model Folder...")
        self.btn_import.clicked.connect(self._import_model_dir)
        model_row.addWidget(self.btn_import)
        layout.addLayout(model_row)

        cache_lbl = QLabel(f"Model cache folder: {get_models_dir()}")
        cache_lbl.setObjectName("MutedLabel")
        cache_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(cache_lbl)

        self.progress = QProgressBar()
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        self.status_lbl = QLabel("")
        self.status_lbl.setObjectName("MutedLabel")
        layout.addWidget(self.status_lbl)

        footer = QHBoxLayout()
        btn_refresh = QPushButton("Re-check")
        btn_refresh.clicked.connect(self.refresh_checks)
        footer.addWidget(btn_refresh)
        footer.addStretch()
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.accept)
        footer.addWidget(btn_close)
        layout.addLayout(footer)

    def _on_model_changed(self) -> None:
        code = self.model_combo.currentData()
        if code:
            self.user_store.whisper_model = str(code)
            self.refresh_checks()

    def refresh_checks(self) -> None:
        report = check_environment(self.user_store)
        self.table.setRowCount(len(report.checks))
        for row, chk in enumerate(report.checks):
            self.table.setItem(row, 0, QTableWidgetItem(chk.name))
            status_item = QTableWidgetItem("READY" if chk.ok else "SETUP NEEDED")
            self.table.setItem(row, 1, status_item)
            self.table.setItem(row, 2, QTableWidgetItem(chk.detail))
            self.table.setItem(row, 3, QTableWidgetItem("" if chk.ok else chk.action))
        self.table.resizeColumnsToContents()

    def _start_download(self) -> None:
        model_name = str(self.model_combo.currentData() or "small")
        self.user_store.whisper_model = model_name
        self.btn_download.setEnabled(False)
        self.btn_import.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setValue(5)
        self.status_lbl.setText(f"Downloading faster-whisper '{model_name}'...")

        self._dl_worker = ModelDownloadWorker(self.asr_engine, model_name, self)
        self._dl_worker.progress.connect(self._on_dl_progress)
        self._dl_worker.finished_ok.connect(self._on_dl_done)
        self._dl_worker.failed.connect(self._on_dl_failed)
        self._dl_worker.start()

    def _on_dl_progress(self, pct: int, msg: str) -> None:
        self.progress.setValue(pct)
        self.status_lbl.setText(msg)

    def _on_dl_done(self, path_str: str) -> None:
        self.btn_download.setEnabled(True)
        self.btn_import.setEnabled(True)
        self.progress.setValue(100)
        self.status_lbl.setText(f"Model cached locally at: {path_str}")
        self.refresh_checks()

    def _on_dl_failed(self, err: str) -> None:
        self.btn_download.setEnabled(True)
        self.btn_import.setEnabled(True)
        self.progress.setVisible(False)
        self.status_lbl.setText(f"Download failed: {err}")
        QMessageBox.warning(self, "Model Download Failed", err)

    def _import_model_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Local CTranslate2 Whisper Model Folder")
        if not folder:
            return
        try:
            imported = self.asr_engine.import_model_directory(Path(folder), target_name="imported")
            self.user_store.custom_model_dir = str(imported)
            self.status_lbl.setText(f"Imported model to: {imported}")
            self.refresh_checks()
        except Exception as exc:
            QMessageBox.warning(self, "Import Failed", str(exc))


class ExportDialog(QDialog):
    """Exports captioned MP4 (Source or 9:16) and UTF-8 SRT off the UI thread with cancel & verification."""

    def __init__(
        self,
        project: Project,
        storage: ProjectStorage,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.project = project
        self.storage = storage
        self._worker: Optional[ExportWorker] = None
        self.export_result: Optional[ExportResult] = None

        self.setWindowTitle("Export Video & Subtitles")
        self.resize(540, 340)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        form = QFormLayout()

        default_dir = self.storage.project_dir / "exports"
        default_dir.mkdir(parents=True, exist_ok=True)
        stem = Path(self.project.sourceMedia).stem if self.project.sourceMedia else "cuclip_export"

        mp4_row = QHBoxLayout()
        self.mp4_edit = QLineEdit(str(default_dir / f"{stem}_captioned.mp4"))
        btn_mp4 = QPushButton("Browse...")
        btn_mp4.clicked.connect(self._pick_mp4)
        mp4_row.addWidget(self.mp4_edit, 1)
        mp4_row.addWidget(btn_mp4)
        form.addRow("MP4 Output:", mp4_row)

        self.srt_check = QCheckBox("Also export portable UTF-8 SRT file")
        self.srt_check.setChecked(True)
        form.addRow("", self.srt_check)

        srt_row = QHBoxLayout()
        self.srt_edit = QLineEdit(str(default_dir / f"{stem}_captioned.srt"))
        btn_srt = QPushButton("Browse...")
        btn_srt.clicked.connect(self._pick_srt)
        srt_row.addWidget(self.srt_edit, 1)
        srt_row.addWidget(btn_srt)
        form.addRow("SRT Output:", srt_row)

        self.aspect_combo = QComboBox()
        self.aspect_combo.addItem("Original Source Aspect Ratio", "source")
        self.aspect_combo.addItem("9:16 Vertical Reel (Cropped)", "9:16")
        idx = self.aspect_combo.findData(self.project.canvas.aspectMode)
        if idx >= 0:
            self.aspect_combo.setCurrentIndex(idx)
        form.addRow("Aspect Ratio:", self.aspect_combo)

        self.burn_check = QCheckBox("Burn styled subtitles into MP4 video")
        self.burn_check.setChecked(True)
        form.addRow("", self.burn_check)

        self.quality_combo = QComboBox()
        self.quality_combo.addItem("High Quality (CRF 18)", 18)
        self.quality_combo.addItem("Balanced (CRF 20)", 20)
        self.quality_combo.addItem("Compact Fast (CRF 23)", 23)
        self.quality_combo.setCurrentIndex(1)
        form.addRow("Video Quality:", self.quality_combo)

        layout.addLayout(form)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        layout.addWidget(self.progress)

        self.status_lbl = QLabel("Ready to export. Original source media will never be modified.")
        self.status_lbl.setObjectName("MutedLabel")
        layout.addWidget(self.status_lbl)

        btns = QHBoxLayout()
        btns.addStretch()
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self._on_cancel)
        btns.addWidget(self.btn_cancel)

        self.btn_export = QPushButton("Start Export")
        self.btn_export.setObjectName("PrimaryButton")
        self.btn_export.clicked.connect(self._start_export)
        btns.addWidget(self.btn_export)
        layout.addLayout(btns)

    def _pick_mp4(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save Captioned MP4", self.mp4_edit.text(), "MP4 Video (*.mp4)")
        if path:
            self.mp4_edit.setText(path)
            if self.srt_check.isChecked():
                self.srt_edit.setText(str(Path(path).with_suffix(".srt")))

    def _pick_srt(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save UTF-8 SRT", self.srt_edit.text(), "SubRip Subtitles (*.srt)")
        if path:
            self.srt_edit.setText(path)

    def _start_export(self) -> None:
        mp4_path = Path(self.mp4_edit.text().strip())
        if not mp4_path.name:
            QMessageBox.warning(self, "Missing Output Path", "Please choose an output MP4 filename.")
            return
        srt_path = Path(self.srt_edit.text().strip()) if self.srt_check.isChecked() and self.srt_edit.text().strip() else None

        opts = ExportOptions(
            output_mp4=mp4_path,
            output_srt=srt_path,
            aspect_mode=str(self.aspect_combo.currentData()),
            burn_subtitles=self.burn_check.isChecked(),
            crf=int(self.quality_combo.currentData()),
        )
        self.btn_export.setEnabled(False)
        self.progress.setValue(2)
        self.status_lbl.setText("Starting background FFmpeg export...")

        self._worker = ExportWorker(self.project, self.storage, opts, self)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_ok.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.cancelled.connect(self._on_cancelled)
        self._worker.start()

    def _on_progress(self, pct: int, msg: str) -> None:
        self.progress.setValue(pct)
        self.status_lbl.setText(msg)

    def _on_done(self, result: ExportResult) -> None:
        self.export_result = result
        self.btn_export.setEnabled(True)
        self.progress.setValue(100)
        dur_s = result.probe_info.duration_ms / 1000.0
        srt_msg = f"\nSRT: {result.srt_path}" if result.srt_path else ""
        self.status_lbl.setText(f"Verified MP4 ({result.probe_info.width}x{result.probe_info.height}, {dur_s:.1f}s)")
        QMessageBox.information(
            self,
            "Export Complete",
            f"Export verified and saved!\n\nMP4: {result.mp4_path}\n"
            f"Resolution: {result.probe_info.width}x{result.probe_info.height}\n"
            f"Duration: {dur_s:.2f}s{srt_msg}",
        )
        self.accept()

    def _on_failed(self, err: str) -> None:
        self.btn_export.setEnabled(True)
        self.status_lbl.setText(f"Export failed: {err}")
        QMessageBox.critical(self, "Export Failed", err)

    def _on_cancelled(self) -> None:
        self.btn_export.setEnabled(True)
        self.progress.setValue(0)
        self.status_lbl.setText("Export cancelled. Temporary file cleaned up.")

    def _on_cancel(self) -> None:
        if self._worker and self._worker.isRunning():
            self.status_lbl.setText("Cancelling export...")
            self._worker.request_cancel()
        else:
            self.reject()
