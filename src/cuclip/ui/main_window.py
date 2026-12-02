"""Main CuClip desktop window assembling the left tool rail, brand header, preview, right panel, and timeline."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QIcon, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStatusBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from cuclip import __app_name__, __version__
from cuclip.brand import DARK_MUTED, DARK_TEXT, LIGHT_MUTED, LIGHT_TEXT, LOGO_COPPER, ensure_brand_assets
from cuclip.config import get_app_root, get_brand_dir, get_models_dir, get_user_data_dir
from cuclip.media.probe import check_environment, probe_media
from cuclip.project.models import Project
from cuclip.project.storage import ProjectStorage
from cuclip.project.user_store import UserStore
from cuclip.timeline.controller import split_cue
from cuclip.transcription.engine import TranscriptionEngine
from cuclip.ui.dialogs import ExportDialog, SetupDialog
from cuclip.ui.effects_panel import EffectsPanel
from cuclip.ui.icons import stateful_rail_icon, svg_icon
from cuclip.ui.preview_widget import PreviewWidget
from cuclip.ui.themes import apply_theme
from cuclip.ui.timeline_widget import TimelineWidget
from cuclip.ui.transcript_panel import TranscriptPanel
from cuclip.ui.voiceover_panel import VoiceoverPanel
from cuclip.ui.widgets import SmoothStackedWidget, ToastBanner
from cuclip.ui.workers import EnvCheckWorker, ThumbnailWorker, TranscribeWorker, WaveformWorker


class MainWindow(QMainWindow):
    """Primary CuClip desktop editor window."""

    def __init__(self, user_store: Optional[UserStore] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.user_store = user_store or UserStore()
        self.asr_engine = TranscriptionEngine(models_dir=get_models_dir())
        self.brand_assets = ensure_brand_assets(get_brand_dir(), project_root=get_app_root())

        # Start with a clean working project directory until user saves to a chosen folder
        self._temp_project_dir = Path(tempfile.mkdtemp(prefix="cuclip_proj_"))
        self.storage = ProjectStorage(self._temp_project_dir)
        self.project = Project()
        self._is_saved_location = False
        self._dirty = False

        self._transcribe_worker: Optional[TranscribeWorker] = None
        self._waveform_workers: Dict[str, WaveformWorker] = {}
        self._thumb_worker: Optional[ThumbnailWorker] = None
        self._env_worker: Optional[EnvCheckWorker] = None

        # Undo / Redo snapshot history
        self._undo_stack: List[str] = []
        self._redo_stack: List[str] = []
        self._last_snapshot: str = json.dumps(self.project.to_dict(), ensure_ascii=False)
        self._restoring_history: bool = False

        self.setWindowTitle(f"{__app_name__} {__version__}")
        self.resize(1360, 840)
        self.setMinimumSize(1040, 720)
        if self.brand_assets.get("icon_png") and self.brand_assets["icon_png"].exists():
            self.setWindowIcon(QIcon(str(self.brand_assets["icon_png"])))

        self._build_ui()
        self.toast = ToastBanner(self)

        # Auto-save draft every 60 seconds when edits are pending
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(60_000)
        self._autosave_timer.timeout.connect(self._on_autosave_tick)
        self._autosave_timer.start()

        self._bind_project_to_widgets()
        self._apply_current_theme()
        self._run_startup_check()

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # --- Top Header Bar (CapCut-inspired sleek compact density) ---
        header = QFrame()
        header.setObjectName("HeaderBar")
        header.setFixedHeight(48)
        h_lay = QHBoxLayout(header)
        h_lay.setContentsMargins(14, 5, 14, 5)
        h_lay.setSpacing(8)

        # Approved CuClip lockup (theme-aware transparent dark/light PNGs, custom PNG, or fallback icon + text)
        self.brand_container = QHBoxLayout()
        self.brand_container.setSpacing(7)
        self.logo_icon_lbl = QLabel()
        self.logo_text_lbl = QLabel()
        self._has_image_lockup = bool(
            ("lockup_dark" in self.brand_assets and "lockup_light" in self.brand_assets)
            or "custom_lockup" in self.brand_assets
        )
        if self._has_image_lockup:
            self.logo_text_lbl.setVisible(False)
        else:
            pm = QPixmap(str(self.brand_assets["icon_png"])).scaled(26, 26, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.logo_icon_lbl.setPixmap(pm)
            self.logo_text_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.brand_container.addWidget(self.logo_icon_lbl)
        self.brand_container.addWidget(self.logo_text_lbl)
        h_lay.addLayout(self.brand_container)

        h_lay.addSpacing(8)
        self.project_name_lbl = QLabel("Untitled Project")
        self.project_name_lbl.setObjectName("MutedLabel")
        self.project_name_lbl.setMinimumWidth(40)
        self.project_name_lbl.setSizePolicy(
            self.project_name_lbl.sizePolicy().horizontalPolicy().Ignored,
            self.project_name_lbl.sizePolicy().verticalPolicy(),
        )
        h_lay.addWidget(self.project_name_lbl, 1)

        self.btn_import = QPushButton("Import Video")
        self.btn_import.setIconSize(QSize(16, 16))
        self.btn_import.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_import.clicked.connect(self.open_video_dialog)
        h_lay.addWidget(self.btn_import)

        self.btn_open_proj = QPushButton("Open")
        self.btn_open_proj.setIconSize(QSize(16, 16))
        self.btn_open_proj.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_proj.clicked.connect(self.open_project_dialog)
        h_lay.addWidget(self.btn_open_proj)

        self.btn_save_proj = QPushButton("Save")
        self.btn_save_proj.setIconSize(QSize(16, 16))
        self.btn_save_proj.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save_proj.clicked.connect(self.save_project)
        h_lay.addWidget(self.btn_save_proj)

        # Sun/Moon instant theme switch right beside Export (per PDF section 01)
        self.btn_theme = QPushButton()
        self.btn_theme.setObjectName("ThemeToggle")
        self.btn_theme.setIconSize(QSize(16, 16))
        self.btn_theme.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_theme.setToolTip("Switch Dark / Light editor theme (exported subtitle colors stay independent)")
        self.btn_theme.clicked.connect(self.toggle_theme)
        h_lay.addWidget(self.btn_theme)

        self.btn_export = QPushButton("Export MP4 / SRT")
        self.btn_export.setObjectName("PrimaryButton")
        self.btn_export.setIconSize(QSize(16, 16))
        self.btn_export.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export.clicked.connect(self.open_export_dialog)
        h_lay.addWidget(self.btn_export)

        outer.addWidget(header)

        # --- Workspace Body: Slim Left Tool Rail + Rounded Preview/Right/Timeline Cards ---
        body = QHBoxLayout()
        body.setContentsMargins(8, 8, 8, 6)
        body.setSpacing(8)

        rail = QFrame()
        rail.setObjectName("ToolRail")
        rail.setFixedWidth(74)
        rail_lay = QVBoxLayout(rail)
        rail_lay.setContentsMargins(6, 8, 6, 8)
        rail_lay.setSpacing(6)

        self.rail_group = QButtonGroup(self)
        self.rail_group.setExclusive(True)

        self._rail_specs = [
            ("Transcript", "transcript", 0, 0),
            ("Styles", "styles", 0, 1),
            ("My Words", "words", 0, 2),
            ("Voiceover", "voiceover", 1, 0),
            ("Effects", "effects", 2, 0),
        ]
        self._rail_buttons: list[QToolButton] = []
        for idx, (label, _icon_name, stack_idx, sub_tab) in enumerate(self._rail_specs):
            btn = QToolButton()
            btn.setObjectName("RailButton")
            btn.setText(label)
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            btn.setIconSize(QSize(17, 17))
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked, s=stack_idx, t=sub_tab: self._switch_right_panel(s, t))
            self.rail_group.addButton(btn, idx)
            rail_lay.addWidget(btn)
            self._rail_buttons.append(btn)
        self._rail_buttons[0].setChecked(True)

        rail_lay.addStretch()
        self.btn_setup = QToolButton()
        self.btn_setup.setObjectName("RailButton")
        self.btn_setup.setText("Setup")
        self.btn_setup.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.btn_setup.setIconSize(QSize(17, 17))
        self.btn_setup.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_setup.clicked.connect(self.open_setup_dialog)
        rail_lay.addWidget(self.btn_setup)

        body.addWidget(rail)

        # Main vertical splitter: Top (Preview Card + Right Card) / Bottom (Shared Timeline Card)
        v_split = QSplitter(Qt.Orientation.Vertical)
        v_split.setHandleWidth(8)
        v_split.setChildrenCollapsible(False)

        # Horizontal splitter: Central Video Preview | Right Context Panel
        h_split = QSplitter(Qt.Orientation.Horizontal)
        h_split.setHandleWidth(8)
        h_split.setChildrenCollapsible(False)

        preview_card = QFrame()
        preview_card.setObjectName("WorkspaceCard")
        pv_lay = QVBoxLayout(preview_card)
        pv_lay.setContentsMargins(6, 6, 6, 6)
        self.preview = PreviewWidget(self)
        self.preview.file_dropped.connect(self.import_video)
        self.preview.position_changed.connect(self._on_playhead_changed)
        self.preview.preview_dragging.connect(self._on_live_preview_dirty)
        self.preview.canvas_changed.connect(self._on_canvas_committed)
        pv_lay.addWidget(self.preview)
        h_split.addWidget(preview_card)

        right_card = QFrame()
        right_card.setObjectName("WorkspaceCard")
        rc_lay = QVBoxLayout(right_card)
        rc_lay.setContentsMargins(6, 6, 6, 6)
        self.right_stack = SmoothStackedWidget()
        self.right_stack.setMinimumWidth(340)

        def _wrap_scroll(widget: QWidget) -> QScrollArea:
            sa = QScrollArea()
            sa.setWidgetResizable(True)
            sa.setFrameShape(QFrame.Shape.NoFrame)
            sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            sa.setWidget(widget)
            return sa

        # TranscriptPanel manages its own internal scrolling so top bar and bottom editor NEVER clip!
        self.transcript_panel = TranscriptPanel(self.user_store, self)
        self.transcript_panel.transcribe_requested.connect(self.start_transcription)
        self.transcript_panel.transcribe_cancel_requested.connect(self.cancel_transcription)
        self.transcript_panel.seek_requested.connect(self.preview.seek_ms)
        self.transcript_panel.cue_selected.connect(self._on_cue_selected)
        self.transcript_panel.style_preview_changed.connect(self._on_live_preview_dirty)
        self.transcript_panel.project_modified.connect(self._on_project_modified)
        self.right_stack.addWidget(self.transcript_panel)

        self.voiceover_panel = VoiceoverPanel(self)
        self.voiceover_panel.project_modified.connect(self._on_project_modified)
        self.voiceover_panel.voice_clips_changed.connect(self._on_voice_clips_changed)
        self.voiceover_panel.seek_requested.connect(self.preview.seek_ms)
        self.right_stack.addWidget(_wrap_scroll(self.voiceover_panel))

        self.effects_panel = EffectsPanel(self.user_store, self)
        self.effects_panel.project_modified.connect(self._on_project_modified)
        self.effects_panel.seek_requested.connect(self.preview.seek_ms)
        self.effects_panel.status_message.connect(lambda msg: self.toast.show_message(msg))
        self.right_stack.addWidget(self.effects_panel)

        rc_lay.addWidget(self.right_stack)
        h_split.addWidget(right_card)
        h_split.setStretchFactor(0, 3)
        h_split.setStretchFactor(1, 2)
        h_split.setSizes([740, 480])
        v_split.addWidget(h_split)

        timeline_card = QFrame()
        timeline_card.setObjectName("WorkspaceCard")
        tl_lay = QVBoxLayout(timeline_card)
        tl_lay.setContentsMargins(6, 4, 6, 6)
        self.timeline = TimelineWidget(self)
        self.timeline.setMinimumHeight(212)
        self.timeline.seek_requested.connect(self.preview.seek_ms)
        self.timeline.cue_selected.connect(self._on_timeline_cue_selected)
        self.timeline.voice_selected.connect(self._on_timeline_voice_selected)
        self.timeline.effect_selected.connect(self._on_timeline_effect_selected)
        self.timeline.timeline_dragging.connect(self._on_live_preview_dirty)
        self.timeline.timeline_edited.connect(self._on_timeline_edited)
        self.timeline.drag_started.connect(self._push_undo_snapshot)
        self.timeline.undo_requested.connect(self.undo)
        self.timeline.redo_requested.connect(self.redo)
        self.timeline.split_at_playhead_requested.connect(self.split_cue_at_playhead)
        self.timeline.delete_selected_requested.connect(self.delete_selected_timeline_item)
        tl_lay.addWidget(self.timeline)
        v_split.addWidget(timeline_card)
        v_split.setStretchFactor(0, 3)
        v_split.setStretchFactor(1, 1)
        v_split.setSizes([540, 224])

        body.addWidget(v_split, 1)
        outer.addLayout(body, 1)

        # Status bar
        self.status_bar = QStatusBar(self)
        self.setStatusBar(self.status_bar)
        self.env_status_lbl = QLabel("")
        self.status_bar.addPermanentWidget(self.env_status_lbl)

        # Pro Keyboard Shortcuts
        def _add_shortcut(seq, slot) -> None:
            act = QAction(self)
            act.setShortcut(seq)
            act.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            act.triggered.connect(slot)
            self.addAction(act)

        _add_shortcut(QKeySequence.StandardKey.Save, self.save_project)
        _add_shortcut(QKeySequence.StandardKey.Undo, self.undo)
        _add_shortcut(QKeySequence.StandardKey.Redo, self.redo)
        _add_shortcut(QKeySequence("Ctrl+Shift+Z"), self.redo)
        _add_shortcut(QKeySequence("Ctrl+E"), self.open_export_dialog)
        _add_shortcut(QKeySequence("Ctrl+B"), self.split_cue_at_playhead)
        _add_shortcut(Qt.Key.Key_Space, self._on_space_shortcut)
        _add_shortcut(Qt.Key.Key_Left, lambda: self._nudge_playhead(-500))
        _add_shortcut(Qt.Key.Key_Right, lambda: self._nudge_playhead(500))
        _add_shortcut(Qt.Key.Key_M, self._on_mute_shortcut)
        _add_shortcut(Qt.Key.Key_Delete, self._on_delete_shortcut)

    def _is_typing(self) -> bool:
        fw = QApplication.focusWidget()
        return bool(fw and (fw.inherits("QLineEdit") or fw.inherits("QPlainTextEdit") or fw.inherits("QTextEdit") or fw.inherits("QAbstractSpinBox")))

    def _on_space_shortcut(self) -> None:
        if self._is_typing():
            return
        self.preview.toggle_play_pause()

    def _nudge_playhead(self, delta_ms: int) -> None:
        if self._is_typing():
            return
        self.preview.seek_ms(self.preview.current_position_ms() + delta_ms)

    def _on_mute_shortcut(self) -> None:
        if self._is_typing():
            return
        self.preview.toggle_mute()

    def _on_delete_shortcut(self) -> None:
        if self._is_typing():
            return
        self.delete_selected_timeline_item()

    def _switch_right_panel(self, stack_idx: int, sub_tab: int = 0) -> None:
        self.right_stack.setCurrentIndexSmooth(stack_idx)
        if stack_idx == 0:
            self.transcript_panel.tabs.setCurrentIndex(sub_tab)

    def _update_brand_lockup(self) -> None:
        is_dark = self.user_store.theme == "dark"
        if self._has_image_lockup:
            key = "lockup_dark" if is_dark else "lockup_light"
            img_path = self.brand_assets.get(key) or self.brand_assets.get("custom_lockup")
            if img_path and img_path.exists():
                dpr = max(1.0, float(self.devicePixelRatioF()))
                target_h = int(round(26 * dpr))
                pm = QPixmap(str(img_path)).scaledToHeight(target_h, Qt.TransformationMode.SmoothTransformation)
                pm.setDevicePixelRatio(dpr)
                self.logo_icon_lbl.setPixmap(pm)
        else:
            clip_color = DARK_TEXT if is_dark else LIGHT_TEXT
            self.logo_text_lbl.setText(
                f"<span style='font-size:20px; font-weight:800; letter-spacing:-0.4px;'>"
                f"<span style='color:{LOGO_COPPER};'>Cu</span>"
                f"<span style='color:{clip_color};'>Clip</span></span>"
            )

        fg = DARK_TEXT if is_dark else LIGHT_TEXT
        muted = DARK_MUTED if is_dark else LIGHT_MUTED

        self.btn_import.setIcon(svg_icon("import_video", fg, 16))
        self.btn_open_proj.setIcon(svg_icon("open_folder", fg, 16))
        self.btn_save_proj.setIcon(svg_icon("save", fg, 16))
        self.btn_export.setIcon(svg_icon("export", "#FFFFFF", 16))

        self.btn_theme.setText("Light" if is_dark else "Dark")
        self.btn_theme.setIcon(svg_icon("sun" if is_dark else "moon", fg, 16))

        for btn, (_label, icon_name, _s, _t) in zip(self._rail_buttons, self._rail_specs):
            btn.setIcon(stateful_rail_icon(icon_name, muted, "#FFFFFF", 17))
        self.btn_setup.setIcon(svg_icon("setup", muted, 17))

        self.preview.apply_theme_icons(is_dark)
        self.timeline.apply_theme_icons(is_dark)
        self.transcript_panel.apply_theme_icons(is_dark)
        self.voiceover_panel.apply_theme_icons(is_dark)
        self.effects_panel.apply_theme_icons(is_dark)

    def _apply_current_theme(self) -> None:
        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_theme(app, self.user_store.theme)
        self.timeline.canvas.set_theme(self.user_store.theme)
        self._update_brand_lockup()

    def toggle_theme(self) -> None:
        self.user_store.theme = "light" if self.user_store.theme == "dark" else "dark"
        self._apply_current_theme()

    def _run_startup_check(self) -> None:
        self.env_status_lbl.setText("Checking local tools...")
        if self._env_worker and self._env_worker.isRunning():
            return
        self._env_worker = EnvCheckWorker(self.user_store, self)
        self._env_worker.finished_ok.connect(self._on_startup_check_done)
        self._env_worker.start()

    def _on_startup_check_done(self, report) -> None:
        ok_count = sum(1 for c in report.checks if c.ok)
        self.env_status_lbl.setText(f"Local Environment: {ok_count}/{len(report.checks)} ready")
        if not report.all_critical_ok:
            self.status_bar.showMessage("Some local tools need setup — click Setup on the left rail.", 8000)

    def _bind_project_to_widgets(self) -> None:
        self.preview.bind_project(self.project, self.storage)
        self.timeline.canvas.set_project(self.project)
        self.transcript_panel.bind_project(self.project)
        self.voiceover_panel.bind_project(self.project, self.storage)
        self.effects_panel.bind_project(self.project)
        self._update_title()
        self._reset_undo_history()
        # Stagger background FFmpeg workers slightly so QMediaPlayer displays the first video frame immediately
        QTimer.singleShot(150, self._schedule_all_waveforms)
        QTimer.singleShot(450, self._schedule_thumbnails)

    def _reset_undo_history(self) -> None:
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._last_snapshot = json.dumps(self.project.to_dict(), ensure_ascii=False)
        self.timeline.set_undo_redo_enabled(False, False)

    def _push_undo_snapshot(self) -> None:
        if self._restoring_history:
            return
        cur = json.dumps(self.project.to_dict(), ensure_ascii=False)
        if cur != self._last_snapshot:
            self._undo_stack.append(self._last_snapshot)
            if len(self._undo_stack) > 40:
                self._undo_stack.pop(0)
            self._redo_stack.clear()
            self._last_snapshot = cur
            self.timeline.set_undo_redo_enabled(bool(self._undo_stack), False)

    def undo(self) -> None:
        if not self._undo_stack:
            return
        self._restoring_history = True
        try:
            cur = json.dumps(self.project.to_dict(), ensure_ascii=False)
            self._redo_stack.append(cur)
            prev_raw = self._undo_stack.pop()
            self.project = Project.from_dict(json.loads(prev_raw))
            self._last_snapshot = prev_raw
            self._refresh_after_history_restore()
            self.toast.show_message("Undid last edit")
        finally:
            self._restoring_history = False

    def redo(self) -> None:
        if not self._redo_stack:
            return
        self._restoring_history = True
        try:
            cur = json.dumps(self.project.to_dict(), ensure_ascii=False)
            self._undo_stack.append(cur)
            nxt_raw = self._redo_stack.pop()
            self.project = Project.from_dict(json.loads(nxt_raw))
            self._last_snapshot = nxt_raw
            self._refresh_after_history_restore()
            self.toast.show_message("Redid edit")
        finally:
            self._restoring_history = False

    def _refresh_after_history_restore(self) -> None:
        self.preview.canvas.set_project(self.project, self.storage)
        self.preview.refresh_voice_players()
        self.timeline.canvas.set_project(self.project)
        self.transcript_panel.bind_project(self.project)
        self.voiceover_panel.bind_project(self.project, self.storage)
        self.effects_panel.bind_project(self.project)
        self.timeline.set_undo_redo_enabled(bool(self._undo_stack), bool(self._redo_stack))
        self._dirty = True
        self._update_title()

    def split_cue_at_playhead(self) -> None:
        pos = self.preview.current_position_ms()
        target_id = self.timeline.canvas.selected_ids()[0]
        target = self.project.get_cue(target_id) if target_id else None
        if target is None or not (target.startMs < pos < target.endMs):
            target = next((c for c in self.project.cues if c.startMs < pos < c.endMs), None)
        if target is None:
            self.toast.show_message("Move playhead inside a caption cue to split")
            return
        self._push_undo_snapshot()
        if split_cue(self.project, target.id, split_ms=pos):
            self._on_project_modified()
            self.toast.show_message("Split caption cue at playhead")

    def delete_selected_timeline_item(self) -> None:
        cue_id, voice_id, fx_id = self.timeline.canvas.selected_ids()
        if cue_id:
            self._push_undo_snapshot()
            self.project.cues = [c for c in self.project.cues if c.id != cue_id]
            self.timeline.canvas.set_selected_cue(None)
            self._on_project_modified()
            self.toast.show_message("Deleted caption cue")
        elif voice_id:
            self._push_undo_snapshot()
            self.project.voiceClips = [v for v in self.project.voiceClips if v.id != voice_id]
            self.project.cues = [c for c in self.project.cues if c.linkedVoiceId != voice_id]
            self.timeline.canvas.set_selected_voice(None)
            self._on_voice_clips_changed()
            self._on_project_modified()
            self.toast.show_message("Deleted narration clip & linked caption")
        elif fx_id:
            self._push_undo_snapshot()
            self.project.effects = [e for e in self.project.effects if e.id != fx_id]
            self.timeline.canvas.set_selected_effect(None)
            self._on_project_modified()
            self.toast.show_message("Deleted effect")

    def _on_autosave_tick(self) -> None:
        if not self._dirty or not self.project.sourceMedia:
            return
        try:
            if self._is_saved_location:
                self.storage.save(self.project)
                self._dirty = False
                self._update_title()
                self.status_bar.showMessage("Auto-saved project.", 3000)
            else:
                draft_path = get_user_data_dir() / "recovery_draft.json"
                draft_path.write_text(json.dumps(self.project.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _schedule_thumbnails(self) -> None:
        self.timeline.canvas.clear_thumbnails()
        if not self.project.sourceMedia or self.project.sourceDurationMs <= 0:
            return
        src = self.storage.resolve_path(self.project.sourceMedia)
        if not src.exists():
            return
        self._thumb_worker = ThumbnailWorker(src, self.project.sourceDurationMs, count=14, parent=self)
        self._thumb_worker.finished_ok.connect(self.timeline.canvas.set_thumbnails)
        self._thumb_worker.start()

    def _update_title(self) -> None:
        mark = "*" if self._dirty else ""
        self.project_name_lbl.setText(f"{self.project.name}{mark}")
        self.setWindowTitle(f"{__app_name__} — {self.project.name}{mark}")

    def _on_playhead_changed(self, pos_ms: int) -> None:
        self.timeline.canvas.set_playhead_ms(pos_ms)
        self.timeline.ensure_playhead_visible()
        self.transcript_panel.set_playhead_ms(pos_ms)
        self.voiceover_panel.set_playhead_ms(pos_ms)
        self.effects_panel.set_playhead_ms(pos_ms)

    def _on_cue_selected(self, cue_id: str) -> None:
        self.timeline.canvas.set_selected_cue(cue_id)

    def _on_timeline_cue_selected(self, cue_id: str) -> None:
        self._switch_right_panel(0, 0)
        self._rail_buttons[0].setChecked(True)
        self.transcript_panel.select_cue(cue_id)

    def _on_timeline_voice_selected(self, clip_id: str) -> None:
        self._switch_right_panel(1, 0)
        self._rail_buttons[3].setChecked(True)
        self.voiceover_panel.select_voice_clip(clip_id)

    def _on_timeline_effect_selected(self, fx_id: str) -> None:
        self._switch_right_panel(2, 0)
        self._rail_buttons[4].setChecked(True)
        self.effects_panel.select_effect(fx_id)

    def _on_live_preview_dirty(self) -> None:
        """Ultra-fast live update during slider/canvas/timeline drags (zero list rebuilds, zero JSON snapshots!)."""
        self._dirty = True
        self.preview.refresh_overlay()
        self.transcript_panel.sync_style_fields_from_project()

    def _on_canvas_committed(self) -> None:
        self._push_undo_snapshot()
        self._dirty = True
        self._update_title()
        self.preview.refresh_overlay()
        self.transcript_panel.sync_style_fields_from_project()

    def _on_timeline_edited(self) -> None:
        self._dirty = True
        self._update_title()
        self.preview.refresh_overlay()
        self.transcript_panel.refresh_all()
        self.voiceover_panel.refresh_clips()
        self.effects_panel.refresh_all()

    def _on_project_modified(self) -> None:
        self._push_undo_snapshot()
        self._dirty = True
        self._update_title()
        self.preview.refresh_overlay()
        self.timeline.canvas.set_project(self.project)
        self.transcript_panel.refresh_all()
        self.effects_panel.refresh_all()

    def _on_voice_clips_changed(self) -> None:
        self.preview.refresh_voice_players()
        self.timeline.canvas.set_project(self.project)
        self.transcript_panel.refresh_all()
        self._schedule_all_waveforms()

    def _schedule_waveform(self, key: str, media_path: Path) -> None:
        if not media_path.exists():
            return
        worker = WaveformWorker(key, media_path, bins=180, parent=self)
        worker.finished_ok.connect(self.timeline.canvas.set_waveform)
        self._waveform_workers[key] = worker
        worker.start()

    def _schedule_all_waveforms(self) -> None:
        if self.project.sourceMedia and self.project.sourceHasAudio:
            src = self.storage.resolve_path(self.project.sourceMedia)
            if src.exists():
                self._schedule_waveform("source", src)
        for vc in self.project.voiceClips:
            vp = self.storage.resolve_path(vc.audioPath)
            if vp.exists():
                self._schedule_waveform(vc.id, vp)

    # --- Media Import & Project Save/Open ---
    def open_video_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import Gameplay Video",
            "",
            "Video Files (*.mp4 *.mkv *.mov *.avi *.webm *.m4v);;All Files (*.*)",
        )
        if path:
            self.import_video(path)

    def import_video(self, path_str: str) -> None:
        media_path = Path(path_str).resolve()
        if not media_path.exists():
            QMessageBox.warning(self, "File Not Found", f"Video file not found:\n{media_path}")
            return
        try:
            info = probe_media(media_path)
        except Exception as exc:
            QMessageBox.critical(self, "Media Inspection Failed", str(exc))
            return

        if not info.has_video:
            QMessageBox.warning(self, "Invalid Video", "Selected file does not contain a video stream.")
            return

        self.project.sourceMedia = self.storage.to_relative_path(media_path)
        self.project.sourceDurationMs = info.duration_ms
        self.project.sourceWidth = info.width
        self.project.sourceHeight = info.height
        self.project.sourceFps = info.fps
        self.project.sourceHasAudio = info.has_audio
        if self.project.name == "Untitled CuClip Project":
            self.project.name = media_path.stem
        self._dirty = True

        self._bind_project_to_widgets()
        audio_note = "" if info.has_audio else " (Silent video: no source audio track)"
        self.status_bar.showMessage(
            f"Loaded {media_path.name} ({info.width}x{info.height}, {info.duration_ms / 1000.0:.1f}s){audio_note}",
            6000,
        )

    def save_project(self) -> bool:
        if not self._is_saved_location:
            folder = QFileDialog.getExistingDirectory(
                self,
                "Choose Folder for CuClip Project",
                self.user_store.data.get("lastProjectDir", ""),
            )
            if not folder:
                return False
            chosen_dir = Path(folder).resolve()
            # Migrate generated/recorded audio from temp workspace into chosen folder
            old_storage = self.storage
            new_storage = ProjectStorage(chosen_dir)
            for vc in self.project.voiceClips:
                old_abs = old_storage.resolve_path(vc.audioPath)
                if old_abs.exists():
                    cat = "tts" if vc.type == "tts" else ("recorded" if vc.type == "recorded" else "imported")
                    vc.audioPath = new_storage.copy_into_subdir(old_abs, cat)
            if self.project.sourceMedia:
                src_abs = old_storage.resolve_path(self.project.sourceMedia)
                if src_abs.exists():
                    self.project.sourceMedia = new_storage.to_relative_path(src_abs)
            self.storage = new_storage
            self._is_saved_location = True
            self.user_store.data["lastProjectDir"] = str(chosen_dir)
            self.user_store.save()

        try:
            saved_path = self.storage.save(self.project)
        except Exception as exc:
            QMessageBox.critical(self, "Save Failed", f"Could not save project.json:\n{exc}")
            return False

        self._dirty = False
        self._update_title()
        self.status_bar.showMessage(f"Saved atomically to {saved_path}", 5000)
        self.toast.show_message(f"Saved project: {self.project.name}")
        return True

    def open_project_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open CuClip Project",
            self.user_store.data.get("lastProjectDir", ""),
            "CuClip Project (project.json);;JSON Files (*.json)",
        )
        if path:
            self.load_project(Path(path))

    def load_project(self, path: Path) -> bool:
        try:
            storage, project = ProjectStorage.load(path)
        except Exception as exc:
            QMessageBox.critical(self, "Open Project Failed", str(exc))
            return False

        self.storage = storage
        self.project = project
        self._is_saved_location = True
        self._dirty = False

        # Support relinking moved source media
        if project.sourceMedia and not storage.source_media_exists(project):
            ans = QMessageBox.question(
                self,
                "Source Media Moved or Missing",
                f"Original source media could not be found:\n{project.sourceMedia}\n\nWould you like to relink it now?",
            )
            if ans == QMessageBox.StandardButton.Yes:
                new_path, _ = QFileDialog.getOpenFileName(
                    self,
                    "Relink Source Video",
                    "",
                    "Video Files (*.mp4 *.mkv *.mov *.avi *.webm *.m4v);;All Files (*.*)",
                )
                if new_path:
                    storage.relink_source_media(project, Path(new_path))
                    self._dirty = True

        self._bind_project_to_widgets()
        self.status_bar.showMessage(f"Opened project: {storage.project_file}", 5000)
        return True

    # --- Transcription (Off UI Thread) ---
    def start_transcription(self, language: Optional[str]) -> None:
        if not self.project.sourceMedia:
            QMessageBox.information(self, "No Video Loaded", "Import or drop a video clip before generating captions.")
            return
        src = self.storage.resolve_path(self.project.sourceMedia)
        if not src.exists():
            QMessageBox.warning(self, "Missing Media", "Source video file is missing. Relink it first.")
            return
        if not self.project.sourceHasAudio:
            QMessageBox.information(
                self,
                "Silent Video",
                "This video has no audio track to transcribe. You can still add Voiceover or manual captions.",
            )
            return

        model_name = self.user_store.whisper_model
        custom_dir = self.user_store.custom_model_dir
        cached = self.asr_engine.get_model_path(model_name, custom_dir)
        allow_download = False
        if cached is None:
            ans = QMessageBox.question(
                self,
                "Download Local Speech Model",
                f"Speech model '{model_name}' is not cached locally yet.\n\n"
                "Download it once now? After download, transcription works 100% offline with no API key.",
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
            allow_download = True

        self.transcript_panel.set_transcribing(True, 3, "Starting local faster-whisper transcription...")
        self._transcribe_worker = TranscribeWorker(
            engine=self.asr_engine,
            media_path=src,
            language=language,
            model_name=model_name,
            custom_model_dir=custom_dir,
            style_id=self.project.activeStyleId,
            duration_ms=self.project.sourceDurationMs,
            allow_download=allow_download,
            parent=self,
        )
        self._transcribe_worker.progress.connect(lambda pct, msg: self.transcript_panel.set_transcribing(True, pct, msg))
        self._transcribe_worker.finished_ok.connect(self._on_transcription_done)
        self._transcribe_worker.failed.connect(self._on_transcription_failed)
        self._transcribe_worker.cancelled.connect(self._on_transcription_cancelled)
        self._transcribe_worker.start()

    def cancel_transcription(self) -> None:
        if self._transcribe_worker and self._transcribe_worker.isRunning():
            self._transcribe_worker.request_cancel()
            self.transcript_panel.set_transcribing(True, 0, "Cancelling transcription...")

    def _on_transcription_done(self, cues: list, detected_lang: str) -> None:
        # Keep existing voiceover-linked cues, replace unlinked ASR cues
        voice_cues = [c for c in self.project.cues if c.linkedVoiceId]
        self.project.cues = voice_cues + list(cues)
        self.project.sort_tracks()
        self.transcript_panel.set_transcribing(False, 100, f"Generated {len(cues)} cue(s) (detected: {detected_lang}).")
        self._on_project_modified()
        self._run_startup_check()
        if not cues:
            self.toast.show_message("No spoken words detected in source audio", 3200)
        else:
            self.toast.show_message(f"Generated {len(cues)} caption cue(s) ({detected_lang})")

    def _on_transcription_failed(self, err: str) -> None:
        self.transcript_panel.set_transcribing(False, 0, f"Transcription failed: {err}")
        QMessageBox.warning(self, "Transcription Failed", err)

    def _on_transcription_cancelled(self) -> None:
        self.transcript_panel.set_transcribing(False, 0, "Transcription cancelled.")

    # --- Dialogs ---
    def open_setup_dialog(self) -> None:
        dlg = SetupDialog(self.user_store, self.asr_engine, self)
        dlg.exec()
        self._run_startup_check()

    def open_export_dialog(self) -> None:
        if not self.project.sourceMedia:
            QMessageBox.information(self, "Nothing to Export", "Import a video clip before exporting.")
            return
        if not self.storage.source_media_exists(self.project):
            QMessageBox.warning(self, "Missing Media", "Source video cannot be found. Relink it first.")
            return
        self.preview.stop_all()
        dlg = ExportDialog(self.project, self.storage, self)
        dlg.exec()

    def closeEvent(self, event) -> None:
        self.preview.stop_all()
        if self._transcribe_worker and self._transcribe_worker.isRunning():
            self._transcribe_worker.request_cancel()
            self._transcribe_worker.wait(2000)
        for w in [self._env_worker, self._thumb_worker, *self._waveform_workers.values()]:
            if w is not None and w.isRunning():
                w.wait(1500)
        super().closeEvent(event)
