"""Voiceover & Audio panel: Text to Voice (eSpeak NG + Paste Full Script), Record My Voice, Import Audio, Ducking."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QFont
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from cuclip.brand import DARK_TEXT, LIGHT_TEXT
from cuclip.media.probe import probe_media
from cuclip.project.models import Cue, Project, VoiceClip, VoiceSettings, new_id
from cuclip.project.storage import ProjectStorage
from cuclip.timeline.controller import check_clip_placement, move_voice_clip, shift_overlapping_clips
from cuclip.ui.icons import svg_icon
from cuclip.ui.preview_widget import format_timecode
from cuclip.ui.widgets import SmoothSlider, ToggleSwitch
from cuclip.ui.workers import BatchTtsWorker, TtsWorker
from cuclip.voice.espeak_engine import PRESET_BY_NAME, VOICE_PRESETS, EspeakEngine
from cuclip.voice.recorder import VoiceRecorder
from cuclip.voice.script_splitter import split_script_sentences


class VoiceoverPanel(QWidget):
    """Provides Text to Voice, Record My Voice, Import Audio, per-line regeneration, full-script splitting, and ducking."""

    project_modified = Signal()
    voice_clips_changed = Signal()
    seek_requested = Signal(int)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._project: Optional[Project] = None
        self._storage: Optional[ProjectStorage] = None
        self._playhead_ms: int = 0
        self._selected_clip_id: Optional[str] = None
        self._updating_ui = False

        self.espeak = EspeakEngine()
        self.recorder = VoiceRecorder(self)
        self.recorder.recording_started.connect(self._on_rec_started)
        self.recorder.recording_stopped.connect(self._on_rec_stopped)
        self.recorder.error_occurred.connect(self._on_rec_error)
        self.recorder.duration_changed.connect(lambda ms: self.rec_status_lbl.setText(f"Recording... {format_timecode(ms)}"))

        # Audition audio player
        self._audition_player = QMediaPlayer(self)
        self._audition_out = QAudioOutput(self)
        self._audition_out.setVolume(0.95)
        self._audition_player.setAudioOutput(self._audition_out)

        self._audition_dir = Path(tempfile.mkdtemp(prefix="cuclip_aud_"))
        self._last_recorded_wav: Optional[Path] = None
        self._imported_preview_path: Optional[Path] = None
        self._tts_worker: Optional[TtsWorker] = None
        self._batch_worker: Optional[BatchTtsWorker] = None

        self._build_ui()
        self._populate_variants_and_mics()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 8)
        root.setSpacing(14)

        self.playhead_lbl = QLabel("Insert at Playhead: 00:00.0")
        self.playhead_lbl.setObjectName("StatusBadgeWarn")
        root.addWidget(self.playhead_lbl)

        self.mode_tabs = QTabWidget()
        root.addWidget(self.mode_tabs)

        # --- Tab 1: Text to Voice (single line + Paste Full Script) ---
        tts_tab = QWidget()
        tts_lay = QVBoxLayout(tts_tab)
        tts_lay.setSpacing(6)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Language:"))
        self.tts_lang = QComboBox()
        self.tts_lang.addItem("Sinhala (සිංහල)", "si")
        self.tts_lang.addItem("English", "en")
        row1.addWidget(self.tts_lang)

        row1.addWidget(QLabel("Preset:"))
        self.tts_preset = QComboBox()
        for pr in VOICE_PRESETS:
            self.tts_preset.addItem(pr.name, pr.name)
        self.tts_preset.currentIndexChanged.connect(self._on_preset_changed)
        row1.addWidget(self.tts_preset, 1)
        tts_lay.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(6)
        row2.addWidget(QLabel("Voice:"))
        self.tts_variant = QComboBox()
        self.tts_variant.setMinimumWidth(82)
        row2.addWidget(self.tts_variant, 1)

        row2.addWidget(QLabel("Speed:"))
        self.tts_speed = QSpinBox()
        self.tts_speed.setRange(90, 280)
        self.tts_speed.setValue(148)
        self.tts_speed.setSuffix(" wpm")
        self.tts_speed.setMinimumWidth(78)
        row2.addWidget(self.tts_speed)

        row2.addWidget(QLabel("Pitch:"))
        self.tts_pitch = QSpinBox()
        self.tts_pitch.setRange(10, 95)
        self.tts_pitch.setValue(36)
        self.tts_pitch.setMinimumWidth(52)
        row2.addWidget(self.tts_pitch)
        tts_lay.addLayout(row2)

        self.tts_text = QLineEdit()
        self.tts_text.setFont(QFont("Nirmala UI", 10))
        self.tts_text.setPlaceholderText("Type Sinhala or English line...")
        tts_lay.addWidget(self.tts_text)

        self.tts_add_caption_chk = ToggleSwitch("Add linked subtitle (preserves exact spelling)")
        self.tts_add_caption_chk.setChecked(True)
        tts_lay.addWidget(self.tts_add_caption_chk)

        tts_btns = QHBoxLayout()
        tts_btns.setSpacing(6)
        self.btn_listen_tts = QPushButton("Listen")
        self.btn_listen_tts.clicked.connect(self._on_audition_tts)
        self.btn_insert_tts = QPushButton("Insert at Playhead")
        self.btn_insert_tts.setObjectName("PrimaryButton")
        self.btn_insert_tts.clicked.connect(self._on_insert_tts)
        tts_btns.addWidget(self.btn_listen_tts)
        tts_btns.addWidget(self.btn_insert_tts, 1)
        tts_lay.addLayout(tts_btns)

        # Paste Full Script section
        script_box = QGroupBox("Paste Full Script (Multi-Line)")
        sc_lay = QVBoxLayout(script_box)
        self.full_script_edit = QPlainTextEdit()
        self.full_script_edit.setFont(QFont("Nirmala UI", 10))
        self.full_script_edit.setMaximumHeight(76)
        self.full_script_edit.setPlaceholderText("Paste multiple Sinhala/English sentences here...")
        sc_lay.addWidget(self.full_script_edit)

        sc_btns = QHBoxLayout()
        sc_btns.setSpacing(6)
        btn_split_preview = QPushButton("Split Lines")
        btn_split_preview.clicked.connect(self._on_split_full_script)
        self.btn_gen_script = QPushButton("Generate All")
        self.btn_gen_script.clicked.connect(self._on_generate_full_script)
        sc_btns.addWidget(btn_split_preview, 1)
        sc_btns.addWidget(self.btn_gen_script, 1)
        sc_lay.addLayout(sc_btns)
        tts_lay.addWidget(script_box)

        self.tts_status = QLabel("Local eSpeak NG (100% offline).")
        self.tts_status.setObjectName("MutedLabel")
        self.tts_status.setWordWrap(True)
        tts_lay.addWidget(self.tts_status)

        self.mode_tabs.addTab(tts_tab, "Text to Voice")

        # --- Tab 2: Record My Voice ---
        rec_tab = QWidget()
        rec_lay = QVBoxLayout(rec_tab)
        mic_row = QHBoxLayout()
        mic_row.addWidget(QLabel("Mic:"))
        self.mic_combo = QComboBox()
        self.mic_combo.setMinimumWidth(120)
        mic_row.addWidget(self.mic_combo, 1)
        btn_ref_mic = QPushButton("Refresh")
        btn_ref_mic.setObjectName("CompactButton")
        btn_ref_mic.clicked.connect(self._populate_variants_and_mics)
        mic_row.addWidget(btn_ref_mic)
        rec_lay.addLayout(mic_row)

        rec_btns = QHBoxLayout()
        rec_btns.setSpacing(6)
        self.btn_rec_start = QPushButton("Record")
        self.btn_rec_start.setObjectName("PrimaryButton")
        self.btn_rec_start.clicked.connect(self._on_rec_start_clicked)
        self.btn_rec_stop = QPushButton("Stop")
        self.btn_rec_stop.setObjectName("CompactButton")
        self.btn_rec_stop.setEnabled(False)
        self.btn_rec_stop.clicked.connect(self.recorder.stop)
        self.btn_rec_listen = QPushButton("Listen")
        self.btn_rec_listen.setObjectName("CompactButton")
        self.btn_rec_listen.setEnabled(False)
        self.btn_rec_listen.clicked.connect(self._on_rec_listen)
        self.btn_rec_retake = QPushButton("Retake")
        self.btn_rec_retake.setObjectName("CompactButton")
        self.btn_rec_retake.setEnabled(False)
        self.btn_rec_retake.clicked.connect(self._on_rec_retake)
        for b in (self.btn_rec_start, self.btn_rec_stop, self.btn_rec_listen, self.btn_rec_retake):
            rec_btns.addWidget(b, 1)
        rec_lay.addLayout(rec_btns)

        self.rec_caption_edit = QLineEdit()
        self.rec_caption_edit.setFont(QFont("Nirmala UI", 10))
        self.rec_caption_edit.setPlaceholderText("Optional linked caption text for this recording...")
        rec_lay.addWidget(self.rec_caption_edit)

        self.btn_rec_insert = QPushButton("Insert Recording at Playhead")
        self.btn_rec_insert.setEnabled(False)
        self.btn_rec_insert.clicked.connect(self._on_rec_insert)
        rec_lay.addWidget(self.btn_rec_insert)

        self.rec_status_lbl = QLabel("Select a microphone and press Start Recording.")
        self.rec_status_lbl.setObjectName("MutedLabel")
        self.rec_status_lbl.setWordWrap(True)
        rec_lay.addWidget(self.rec_status_lbl)
        rec_lay.addStretch()
        self.mode_tabs.addTab(rec_tab, "Record My Voice")

        # --- Tab 3: Import Audio ---
        imp_tab = QWidget()
        imp_lay = QVBoxLayout(imp_tab)
        imp_pick = QHBoxLayout()
        self.imp_path_edit = QLineEdit()
        self.imp_path_edit.setReadOnly(True)
        self.imp_path_edit.setPlaceholderText("Choose a phone voice note (WAV, MP3, M4A, OGG)...")
        btn_imp_browse = QPushButton("Choose Audio...")
        btn_imp_browse.clicked.connect(self._on_import_browse)
        imp_pick.addWidget(self.imp_path_edit, 1)
        imp_pick.addWidget(btn_imp_browse)
        imp_lay.addLayout(imp_pick)

        self.imp_caption_edit = QLineEdit()
        self.imp_caption_edit.setFont(QFont("Nirmala UI", 10))
        self.imp_caption_edit.setPlaceholderText("Optional linked caption text...")
        imp_lay.addWidget(self.imp_caption_edit)

        imp_btns = QHBoxLayout()
        self.btn_imp_listen = QPushButton("Listen Preview")
        self.btn_imp_listen.setEnabled(False)
        self.btn_imp_listen.clicked.connect(self._on_import_listen)
        self.btn_imp_insert = QPushButton("Insert Audio at Playhead")
        self.btn_imp_insert.setObjectName("PrimaryButton")
        self.btn_imp_insert.setEnabled(False)
        self.btn_imp_insert.clicked.connect(self._on_import_insert)
        imp_btns.addWidget(self.btn_imp_listen)
        imp_btns.addWidget(self.btn_imp_insert, 1)
        imp_lay.addLayout(imp_btns)
        imp_lay.addStretch()
        self.mode_tabs.addTab(imp_tab, "Import Audio")

        # --- Inserted Voice Clips & Independent Line Regeneration ---
        clips_box = QGroupBox("Narration Clips && Per-Line Revision")
        cl_lay = QVBoxLayout(clips_box)
        self.clip_list = QListWidget()
        self.clip_list.setMaximumHeight(105)
        self.clip_list.setWordWrap(True)
        self.clip_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.clip_list.setFont(QFont("Nirmala UI", 9))
        self.clip_list.currentItemChanged.connect(self._on_clip_selected)
        cl_lay.addWidget(self.clip_list)

        rev_form = QFormLayout()
        self.clip_script_edit = QLineEdit()
        self.clip_script_edit.setFont(QFont("Nirmala UI", 10))
        rev_form.addRow("Line:", self.clip_script_edit)

        clip_timing = QHBoxLayout()
        clip_timing.setSpacing(6)
        self.clip_start_spin = QSpinBox()
        self.clip_start_spin.setRange(0, 3_600_000)
        self.clip_start_spin.setSingleStep(100)
        self.clip_start_spin.setSuffix(" ms")
        self.clip_start_spin.valueChanged.connect(self._on_clip_start_changed)
        clip_timing.addWidget(self.clip_start_spin, 1)

        clip_timing.addWidget(QLabel("Gain:"))
        self.clip_gain_spin = QDoubleSpinBox()
        self.clip_gain_spin.setRange(0.1, 2.5)
        self.clip_gain_spin.setSingleStep(0.1)
        self.clip_gain_spin.setValue(1.0)
        self.clip_gain_spin.valueChanged.connect(self._on_clip_gain_changed)
        clip_timing.addWidget(self.clip_gain_spin, 1)
        rev_form.addRow("Pos:", clip_timing)
        cl_lay.addLayout(rev_form)

        clip_acts = QHBoxLayout()
        clip_acts.setSpacing(6)
        self.btn_regen_clip = QPushButton("Regenerate Line")
        self.btn_regen_clip.setToolTip("Regenerate selected line using current voice, preset, and speed")
        self.btn_regen_clip.clicked.connect(self._on_regenerate_selected_clip)
        self.btn_del_clip = QPushButton("Delete")
        self.btn_del_clip.clicked.connect(self._on_delete_selected_clip)
        clip_acts.addWidget(self.btn_regen_clip, 1)
        clip_acts.addWidget(self.btn_del_clip)
        cl_lay.addLayout(clip_acts)
        root.addWidget(clips_box)

        # --- Audio Ducking & Game Audio Mix ---
        mix_box = QGroupBox("Game Audio Mix && Ducking")
        mx_lay = QVBoxLayout(mix_box)
        self.duck_chk = ToggleSwitch("Duck game audio during narration")
        self.duck_chk.setChecked(True)
        self.duck_chk.toggled.connect(self._on_mix_changed)
        mx_lay.addWidget(self.duck_chk)

        duck_row = QHBoxLayout()
        duck_row.setSpacing(6)
        duck_row.addWidget(QLabel("Duck Level:"))
        self.duck_slider = SmoothSlider(Qt.Orientation.Horizontal)
        self.duck_slider.setRange(5, 90)
        self.duck_slider.setValue(25)
        self.duck_slider.valueChanged.connect(self._on_mix_changed)
        duck_row.addWidget(self.duck_slider, 1)
        self.duck_pct_lbl = QLabel("25%")
        self.duck_pct_lbl.setMinimumWidth(34)
        duck_row.addWidget(self.duck_pct_lbl)
        mx_lay.addLayout(duck_row)
        root.addWidget(mix_box)

    def _populate_variants_and_mics(self) -> None:
        self.espeak = EspeakEngine()
        self.tts_variant.clear()
        for v in self.espeak.list_installed_variants():
            self.tts_variant.addItem(v.label, v.code)
        # Apply default preset selection
        self._on_preset_changed()

        self.mic_combo.clear()
        mics = VoiceRecorder.list_microphones()
        if not mics:
            self.mic_combo.addItem("No microphone detected", -1)
            self.rec_status_lbl.setText("No microphone found. Connect a mic or use Text to Voice / Import Audio.")
        else:
            default_idx = 0
            for m in mics:
                tag = " (Default)" if m.is_default else ""
                self.mic_combo.addItem(f"{m.description}{tag}", m.index)
                if m.is_default:
                    default_idx = m.index
            self.mic_combo.setCurrentIndex(default_idx)
            self.rec_status_lbl.setText("Microphone ready.")

    def apply_theme_icons(self, is_dark: bool) -> None:
        fg = DARK_TEXT if is_dark else LIGHT_TEXT
        self.btn_listen_tts.setIcon(svg_icon("listen", fg, 15))
        self.btn_insert_tts.setIcon(svg_icon("plus", "#FFFFFF", 15))
        self.btn_regen_clip.setIcon(svg_icon("refresh", fg, 14))
        self.btn_del_clip.setIcon(svg_icon("trash", fg, 14))
        self.btn_rec_start.setIcon(svg_icon("voiceover", "#FFFFFF", 15))
        self.btn_rec_listen.setIcon(svg_icon("listen", fg, 14))
        self.btn_imp_listen.setIcon(svg_icon("listen", fg, 14))
        self.btn_imp_insert.setIcon(svg_icon("plus", "#FFFFFF", 15))

    def bind_project(self, project: Project, storage: ProjectStorage) -> None:
        self._project = project
        self._storage = storage
        self._updating_ui = True
        try:
            self.duck_chk.setChecked(project.audioMix.duckingEnabled)
            pct = int(round(project.audioMix.duckingGain * 100))
            self.duck_slider.setValue(pct)
            self.duck_pct_lbl.setText(f"{pct}%")
        finally:
            self._updating_ui = False
        self.refresh_clips()

    def set_playhead_ms(self, pos_ms: int) -> None:
        self._playhead_ms = max(0, int(pos_ms))
        self.playhead_lbl.setText(f"Insert at Playhead: {format_timecode(self._playhead_ms)}")

    def select_voice_clip(self, clip_id: str) -> None:
        self._selected_clip_id = clip_id
        for i in range(self.clip_list.count()):
            if self.clip_list.item(i).data(Qt.ItemDataRole.UserRole) == clip_id:
                self.clip_list.setCurrentRow(i)
                break
        self._populate_clip_editor()

    def refresh_clips(self) -> None:
        self._updating_ui = True
        try:
            self.clip_list.clear()
            if not self._project:
                return
            self._project.sort_tracks()
            sel_row = -1
            for idx, vc in enumerate(self._project.voiceClips):
                label = f"[{format_timecode(vc.startMs)} | {vc.durationMs / 1000.0:.1f}s] ({vc.type}) {vc.script or Path(vc.audioPath).name}"
                item = QListWidgetItem(label)
                item.setData(Qt.ItemDataRole.UserRole, vc.id)
                self.clip_list.addItem(item)
                if vc.id == self._selected_clip_id:
                    sel_row = idx
            if sel_row >= 0:
                self.clip_list.setCurrentRow(sel_row)
            elif self.clip_list.count() > 0:
                self.clip_list.setCurrentRow(0)
                self._selected_clip_id = self.clip_list.item(0).data(Qt.ItemDataRole.UserRole)
            self._populate_clip_editor()
        finally:
            self._updating_ui = False

    def _populate_clip_editor(self) -> None:
        vc = self._project.get_voice_clip(self._selected_clip_id) if (self._project and self._selected_clip_id) else None
        has = vc is not None
        self.clip_script_edit.setEnabled(has)
        self.clip_start_spin.setEnabled(has)
        self.clip_gain_spin.setEnabled(has)
        self.btn_regen_clip.setEnabled(bool(vc and vc.type == "tts"))
        self.btn_del_clip.setEnabled(has)
        if not vc:
            self.clip_script_edit.clear()
            return
        self.clip_script_edit.setText(vc.script)
        self.clip_start_spin.setValue(vc.startMs)
        self.clip_gain_spin.setValue(vc.gain)

    def _on_preset_changed(self) -> None:
        name = str(self.tts_preset.currentData() or "Deep Narrator")
        pr = PRESET_BY_NAME.get(name)
        if not pr:
            return
        self.tts_speed.setValue(pr.speed_wpm)
        self.tts_pitch.setValue(pr.pitch)
        v_idx = self.tts_variant.findData(pr.variant_suffix)
        if v_idx >= 0:
            self.tts_variant.setCurrentIndex(v_idx)

    def _current_voice_settings(self) -> VoiceSettings:
        lang = str(self.tts_lang.currentData() or "si")
        var = str(self.tts_variant.currentData() or "")
        return VoiceSettings(
            language=lang,
            presetName=str(self.tts_preset.currentData() or "Deep Narrator"),
            voiceVariant=f"{lang}+{var}" if var else lang,
            speedWpm=self.tts_speed.value(),
            pitch=self.tts_pitch.value(),
        )

    def _on_audition_tts(self) -> None:
        text = self.tts_text.text().strip()
        if not text:
            QMessageBox.information(self, "Enter Text", "Type a Sinhala or English sentence to audition.")
            return
        out_wav = self._audition_dir / "audition.wav"
        self.btn_listen_tts.setEnabled(False)
        self.tts_status.setText("Synthesizing audition...")
        self._tts_worker = TtsWorker(
            self.espeak,
            text=text,
            output_wav=out_wav,
            language=str(self.tts_lang.currentData() or "si"),
            variant_suffix=str(self.tts_variant.currentData() or ""),
            speed_wpm=self.tts_speed.value(),
            pitch=self.tts_pitch.value(),
            parent=self,
        )
        self._tts_worker.finished_ok.connect(self._on_audition_ready)
        self._tts_worker.failed.connect(self._on_tts_failed)
        self._tts_worker.start()

    def _on_audition_ready(self, wav_path: str, dur_ms: int) -> None:
        self.btn_listen_tts.setEnabled(True)
        self.tts_status.setText(f"Playing audition ({dur_ms / 1000.0:.2f}s)...")
        self._play_preview_audio(Path(wav_path))

    def _on_tts_failed(self, err: str) -> None:
        self.btn_listen_tts.setEnabled(True)
        self.btn_insert_tts.setEnabled(True)
        self.btn_regen_clip.setEnabled(True)
        self.tts_status.setText(f"TTS error: {err}")
        QMessageBox.warning(self, "Voice Synthesis Error", err)

    def _play_preview_audio(self, path: Path) -> None:
        self._audition_player.stop()
        self._audition_player.setSource(QUrl.fromLocalFile(str(path.resolve())))
        self._audition_player.play()

    def _check_and_handle_conflicts(self, clip: VoiceClip) -> None:
        if not self._project:
            return
        conflict = check_clip_placement(self._project, clip.startMs, clip.durationMs, exclude_clip_id=clip.id)
        if not conflict.overlaps_clip_ids and not conflict.exceeds_video_end:
            return
        msgs = []
        if conflict.overlaps_clip_ids:
            msgs.append(f"This clip overlaps {len(conflict.overlaps_clip_ids)} other narration clip(s).")
        if conflict.exceeds_video_end:
            msgs.append(f"This clip extends {conflict.overflow_ms / 1000.0:.2f}s past the end of the source video.")
        box = QMessageBox(self)
        box.setWindowTitle("Narration Timing Notice")
        box.setText("\n".join(msgs) + "\n\nHow would you like to handle it?")
        btn_shift = box.addButton("Shift Later Clips Forward", QMessageBox.ButtonRole.AcceptRole)
        btn_keep = box.addButton("Keep Overlapping / As-Is", QMessageBox.ButtonRole.ActionRole)
        box.exec()
        if box.clickedButton() == btn_shift:
            shift_overlapping_clips(self._project, clip.id)
        elif box.clickedButton() == btn_keep:
            pass

    def _insert_voice_clip_and_caption(
        self,
        rel_audio_path: str,
        start_ms: int,
        duration_ms: int,
        clip_type: str,
        script: str,
        voice_settings: Optional[VoiceSettings] = None,
        create_caption: bool = True,
    ) -> VoiceClip:
        assert self._project is not None
        clip = VoiceClip(
            id=new_id("voice"),
            audioPath=rel_audio_path,
            startMs=max(0, int(start_ms)),
            durationMs=max(100, int(duration_ms)),
            gain=1.0,
            type=clip_type,
            script=script,
            voiceSettings=voice_settings or VoiceSettings(),
        )
        self._project.voiceClips.append(clip)
        if create_caption and script.strip():
            # Preserve exact typed spelling; word highlight stays off unless word-level alignment exists
            cue = Cue(
                id=new_id("cue"),
                startMs=clip.startMs,
                endMs=clip.endMs,
                text=script.strip(),
                words=[],
                styleId=self._project.activeStyleId,
                linkedVoiceId=clip.id,
                alignmentValid=False,
            )
            self._project.cues.append(cue)
        self._project.sort_tracks()
        self._check_and_handle_conflicts(clip)
        self._selected_clip_id = clip.id
        self.refresh_clips()
        self.voice_clips_changed.emit()
        self.project_modified.emit()
        return clip

    def _on_insert_tts(self) -> None:
        if not self._project or not self._storage:
            return
        text = self.tts_text.text().strip()
        if not text:
            QMessageBox.information(self, "Enter Text", "Type a Sinhala or English sentence first.")
            return
        cid = new_id("tts")
        out_wav = self._storage.tts_dir / f"{cid}.wav"
        settings = self._current_voice_settings()
        insert_ms = self._playhead_ms
        add_cap = self.tts_add_caption_chk.isChecked()

        self.btn_insert_tts.setEnabled(False)
        self.tts_status.setText("Generating narration clip...")

        self._tts_worker = TtsWorker(
            self.espeak,
            text=text,
            output_wav=out_wav,
            language=settings.language,
            variant_suffix=str(self.tts_variant.currentData() or ""),
            speed_wpm=settings.speedWpm,
            pitch=settings.pitch,
            parent=self,
        )

        def _done(path_str: str, dur_ms: int) -> None:
            self.btn_insert_tts.setEnabled(True)
            rel = self._storage.to_relative_path(Path(path_str))
            self._insert_voice_clip_and_caption(
                rel_audio_path=rel,
                start_ms=insert_ms,
                duration_ms=dur_ms,
                clip_type="tts",
                script=text,
                voice_settings=settings,
                create_caption=add_cap,
            )
            self.tts_status.setText(f"Inserted clip at {format_timecode(insert_ms)} ({dur_ms / 1000.0:.2f}s).")

        self._tts_worker.finished_ok.connect(_done)
        self._tts_worker.failed.connect(self._on_tts_failed)
        self._tts_worker.start()

    def _on_split_full_script(self) -> None:
        lines = split_script_sentences(self.full_script_edit.toPlainText())
        if not lines:
            return
        self.full_script_edit.setPlainText("\n".join(lines))
        self.tts_status.setText(f"Split into {len(lines)} editable sentence line(s).")

    def _on_generate_full_script(self) -> None:
        if not self._project or not self._storage:
            return
        lines = split_script_sentences(self.full_script_edit.toPlainText())
        if not lines:
            QMessageBox.information(self, "Empty Script", "Paste one or more sentences first.")
            return
        settings = self._current_voice_settings()
        start_cursor = self._playhead_ms
        add_cap = self.tts_add_caption_chk.isChecked()
        self.btn_gen_script.setEnabled(False)

        self._batch_worker = BatchTtsWorker(
            self.espeak,
            lines=lines,
            output_dir=self._storage.tts_dir,
            language=settings.language,
            variant_suffix=str(self.tts_variant.currentData() or ""),
            speed_wpm=settings.speedWpm,
            pitch=settings.pitch,
            parent=self,
        )
        self._batch_worker.progress.connect(lambda _p, m: self.tts_status.setText(m))

        def _done(results: list) -> None:
            self.btn_gen_script.setEnabled(True)
            cur_ms = start_cursor
            for text_line, wav_str, dur_ms in results:
                rel = self._storage.to_relative_path(Path(wav_str))
                clip = VoiceClip(
                    id=new_id("voice"),
                    audioPath=rel,
                    startMs=cur_ms,
                    durationMs=max(100, dur_ms),
                    gain=1.0,
                    type="tts",
                    script=text_line,
                    voiceSettings=VoiceSettings.from_dict(settings.to_dict()),
                )
                self._project.voiceClips.append(clip)
                if add_cap:
                    self._project.cues.append(
                        Cue(
                            id=new_id("cue"),
                            startMs=clip.startMs,
                            endMs=clip.endMs,
                            text=text_line,
                            words=[],
                            styleId=self._project.activeStyleId,
                            linkedVoiceId=clip.id,
                            alignmentValid=False,
                        )
                    )
                cur_ms += dur_ms + 200
            self._project.sort_tracks()
            self.refresh_clips()
            self.voice_clips_changed.emit()
            self.project_modified.emit()
            self.tts_status.setText(f"Inserted {len(results)} separately movable script clip(s).")

        self._batch_worker.finished_ok.connect(_done)
        self._batch_worker.failed.connect(lambda e: (self.btn_gen_script.setEnabled(True), self._on_tts_failed(e)))
        self._batch_worker.start()

    # --- Record My Voice ---
    def _on_rec_start_clicked(self) -> None:
        if not self._storage:
            return
        dev_idx = self.mic_combo.currentData()
        if dev_idx is None or int(dev_idx) < 0:
            QMessageBox.warning(self, "No Microphone", "No microphone detected on this PC.")
            return
        out_path = self._audition_dir / f"rec_{new_id('mic')}.wav"
        try:
            self.recorder.start(out_path, device_index=int(dev_idx))
        except Exception as exc:
            QMessageBox.warning(self, "Recording Error", str(exc))

    def _on_rec_started(self) -> None:
        self.btn_rec_start.setEnabled(False)
        self.btn_rec_stop.setEnabled(True)
        self.btn_rec_listen.setEnabled(False)
        self.btn_rec_insert.setEnabled(False)
        self.rec_status_lbl.setText("Recording...")

    def _on_rec_stopped(self, path_str: str) -> None:
        self._last_recorded_wav = Path(path_str)
        self.btn_rec_start.setEnabled(True)
        self.btn_rec_stop.setEnabled(False)
        ok = self._last_recorded_wav.exists()
        self.btn_rec_listen.setEnabled(ok)
        self.btn_rec_retake.setEnabled(ok)
        self.btn_rec_insert.setEnabled(ok)
        self.rec_status_lbl.setText(f"Recorded take ready ({self._last_recorded_wav.name}). Listen or Retake.")

    def _on_rec_error(self, msg: str) -> None:
        self.btn_rec_start.setEnabled(True)
        self.btn_rec_stop.setEnabled(False)
        self.rec_status_lbl.setText(f"Mic error: {msg}")

    def _on_rec_listen(self) -> None:
        if self._last_recorded_wav and self._last_recorded_wav.exists():
            self._play_preview_audio(self._last_recorded_wav)

    def _on_rec_retake(self) -> None:
        self._last_recorded_wav = None
        self.btn_rec_listen.setEnabled(False)
        self.btn_rec_insert.setEnabled(False)
        self._on_rec_start_clicked()

    def _on_rec_insert(self) -> None:
        if not self._project or not self._storage or not self._last_recorded_wav or not self._last_recorded_wav.exists():
            return
        rel = self._storage.copy_into_subdir(self._last_recorded_wav, "recorded")
        resolved = self._storage.resolve_path(rel)
        try:
            dur_ms = probe_media(resolved).duration_ms
        except Exception:
            dur_ms = 2000
        cap = self.rec_caption_edit.text().strip()
        self._insert_voice_clip_and_caption(
            rel_audio_path=rel,
            start_ms=self._playhead_ms,
            duration_ms=dur_ms,
            clip_type="recorded",
            script=cap,
            create_caption=bool(cap),
        )
        self.rec_caption_edit.clear()
        self.rec_status_lbl.setText("Inserted microphone recording at playhead.")

    # --- Import Audio ---
    def _on_import_browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import Voice Audio",
            "",
            "Audio Files (*.wav *.mp3 *.m4a *.aac *.ogg *.flac);;All Files (*.*)",
        )
        if not path:
            return
        self._imported_preview_path = Path(path)
        self.imp_path_edit.setText(str(self._imported_preview_path))
        self.btn_imp_listen.setEnabled(True)
        self.btn_imp_insert.setEnabled(True)

    def _on_import_listen(self) -> None:
        if self._imported_preview_path and self._imported_preview_path.exists():
            self._play_preview_audio(self._imported_preview_path)

    def _on_import_insert(self) -> None:
        if not self._project or not self._storage or not self._imported_preview_path:
            return
        rel = self._storage.copy_into_subdir(self._imported_preview_path, "imported")
        resolved = self._storage.resolve_path(rel)
        try:
            dur_ms = probe_media(resolved).duration_ms
        except Exception as exc:
            QMessageBox.warning(self, "Audio Probe Failed", str(exc))
            return
        cap = self.imp_caption_edit.text().strip()
        self._insert_voice_clip_and_caption(
            rel_audio_path=rel,
            start_ms=self._playhead_ms,
            duration_ms=dur_ms,
            clip_type="imported",
            script=cap,
            create_caption=bool(cap),
        )
        self.imp_caption_edit.clear()

    # --- Clip Inspector & Regeneration ---
    def _on_clip_selected(self, current: Optional[QListWidgetItem], _prev) -> None:
        if self._updating_ui or current is None:
            return
        self._selected_clip_id = str(current.data(Qt.ItemDataRole.UserRole))
        self._updating_ui = True
        try:
            self._populate_clip_editor()
        finally:
            self._updating_ui = False
        if self._project:
            vc = self._project.get_voice_clip(self._selected_clip_id)
            if vc:
                self.seek_requested.emit(vc.startMs)

    def _on_clip_start_changed(self, val: int) -> None:
        if self._updating_ui or not self._project or not self._selected_clip_id:
            return
        if move_voice_clip(self._project, self._selected_clip_id, val):
            self.refresh_clips()
            self.project_modified.emit()

    def _on_clip_gain_changed(self, val: float) -> None:
        if self._updating_ui or not self._project or not self._selected_clip_id:
            return
        vc = self._project.get_voice_clip(self._selected_clip_id)
        if vc:
            vc.gain = float(val)
            self.project_modified.emit()

    def _on_regenerate_selected_clip(self) -> None:
        if not self._project or not self._storage or not self._selected_clip_id:
            return
        vc = self._project.get_voice_clip(self._selected_clip_id)
        if not vc or vc.type != "tts":
            return
        new_text = self.clip_script_edit.text().strip()
        if not new_text:
            return
        settings = self._current_voice_settings()
        out_wav = self._storage.tts_dir / f"{vc.id}_rev_{new_id('r')[-4:]}.wav"
        self.btn_regen_clip.setEnabled(False)
        self.tts_status.setText("Regenerating selected line...")

        self._tts_worker = TtsWorker(
            self.espeak,
            text=new_text,
            output_wav=out_wav,
            language=settings.language,
            variant_suffix=str(self.tts_variant.currentData() or ""),
            speed_wpm=settings.speedWpm,
            pitch=settings.pitch,
            parent=self,
        )

        def _done(path_str: str, dur_ms: int) -> None:
            self.btn_regen_clip.setEnabled(True)
            vc.audioPath = self._storage.to_relative_path(Path(path_str))
            vc.durationMs = max(100, dur_ms)
            vc.script = new_text
            vc.voiceSettings = settings
            # Update linked cues' text (preserving spelling) and recalculated duration
            for cue in self._project.cues:
                if cue.linkedVoiceId == vc.id:
                    cue.text = new_text
                    cue.startMs = vc.startMs
                    cue.endMs = vc.endMs
                    cue.words = []
                    cue.alignmentValid = False
            self._check_and_handle_conflicts(vc)
            self.refresh_clips()
            self.voice_clips_changed.emit()
            self.project_modified.emit()
            self.tts_status.setText(f"Regenerated line ({dur_ms / 1000.0:.2f}s).")

        self._tts_worker.finished_ok.connect(_done)
        self._tts_worker.failed.connect(self._on_tts_failed)
        self._tts_worker.start()

    def _on_delete_selected_clip(self) -> None:
        if not self._project or not self._selected_clip_id:
            return
        cid = self._selected_clip_id
        self._project.voiceClips = [v for v in self._project.voiceClips if v.id != cid]
        self._project.cues = [c for c in self._project.cues if c.linkedVoiceId != cid]
        self._selected_clip_id = None
        self.refresh_clips()
        self.voice_clips_changed.emit()
        self.project_modified.emit()

    def _on_mix_changed(self) -> None:
        if self._updating_ui or not self._project:
            return
        self._project.audioMix.duckingEnabled = self.duck_chk.isChecked()
        pct = self.duck_slider.value()
        self._project.audioMix.duckingGain = pct / 100.0
        self.duck_pct_lbl.setText(f"{pct}%")
        self.project_modified.emit()
