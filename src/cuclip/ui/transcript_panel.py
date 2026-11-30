"""Right-side Transcript, Caption Styles (Gaming Pop / Clean Sinhala / YashzXP), and My Words panel."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from cuclip.brand import DARK_TEXT, LIGHT_TEXT
from cuclip.project.models import Cue, Project, StylePreset, new_id
from cuclip.project.user_store import UserStore
from cuclip.timeline.controller import merge_cues, resize_cue, split_cue
from cuclip.transcription.alignment import (
    apply_cue_text_edit,
    apply_my_word_suggestion,
    find_my_words_suggestions,
    realign_cue_proportional,
)
from cuclip.ui.icons import svg_icon
from cuclip.ui.preview_widget import format_timecode


class TranscriptPanel(QWidget):
    """Handles transcription trigger, click-to-seek cue editing, My Words corrections, and caption style presets."""

    transcribe_requested = Signal(object)  # None | "si" | "en"
    transcribe_cancel_requested = Signal()
    seek_requested = Signal(int)
    cue_selected = Signal(str)
    project_modified = Signal()

    def __init__(self, user_store: UserStore, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.user_store = user_store
        self._project: Optional[Project] = None
        self._playhead_ms: int = 0
        self._selected_cue_id: Optional[str] = None
        self._updating_ui = False

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs)

        # --- Tab 1: Transcript ---
        tr_tab = QWidget()
        tr_lay = QVBoxLayout(tr_tab)
        tr_lay.setSpacing(6)

        gen_row = QHBoxLayout()
        self.lang_combo = QComboBox()
        self.lang_combo.addItem("Auto (Si/En)", None)
        self.lang_combo.addItem("Sinhala (සිංහල)", "si")
        self.lang_combo.addItem("English", "en")
        gen_row.addWidget(self.lang_combo)

        self.btn_transcribe = QPushButton("Generate Captions")
        self.btn_transcribe.setObjectName("PrimaryButton")
        self.btn_transcribe.clicked.connect(self._on_generate_clicked)
        gen_row.addWidget(self.btn_transcribe, 1)

        self.btn_cancel_tr = QPushButton("Cancel")
        self.btn_cancel_tr.setVisible(False)
        self.btn_cancel_tr.clicked.connect(self.transcribe_cancel_requested.emit)
        gen_row.addWidget(self.btn_cancel_tr)
        tr_lay.addLayout(gen_row)

        self.tr_progress = QProgressBar()
        self.tr_progress.setVisible(False)
        tr_lay.addWidget(self.tr_progress)

        self.tr_status = QLabel("Import a video and click Generate Captions, or add cues manually.")
        self.tr_status.setObjectName("MutedLabel")
        self.tr_status.setWordWrap(True)
        tr_lay.addWidget(self.tr_status)

        self.cue_list = QListWidget()
        self.cue_list.setFont(QFont("Nirmala UI", 9))
        self.cue_list.setWordWrap(True)
        self.cue_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.cue_list.setMinimumHeight(64)
        self.cue_list.currentItemChanged.connect(self._on_cue_list_selected)
        self.cue_list.itemClicked.connect(self._on_cue_list_clicked)
        tr_lay.addWidget(self.cue_list, 1)

        # Selected Cue Inline Editor
        ed_box = QGroupBox("Edit Selected Cue")
        ed_box.setSizePolicy(ed_box.sizePolicy().horizontalPolicy(), ed_box.sizePolicy().verticalPolicy().Maximum)
        ed_lay = QVBoxLayout(ed_box)
        ed_lay.setContentsMargins(8, 8, 8, 8)
        ed_lay.setSpacing(6)
        self.cue_text_edit = QLineEdit()
        self.cue_text_edit.setFont(QFont("Nirmala UI", 10))
        self.cue_text_edit.setPlaceholderText("Click a transcript line to edit Sinhala/English text...")
        self.cue_text_edit.editingFinished.connect(self._on_inline_text_commit)
        ed_lay.addWidget(self.cue_text_edit)

        timing_row = QHBoxLayout()
        timing_row.addWidget(QLabel("Start (ms):"))
        self.start_spin = QSpinBox()
        self.start_spin.setRange(0, 3_600_000)
        self.start_spin.setSingleStep(100)
        self.start_spin.valueChanged.connect(self._on_timing_changed)
        timing_row.addWidget(self.start_spin)

        timing_row.addWidget(QLabel("End (ms):"))
        self.end_spin = QSpinBox()
        self.end_spin.setRange(100, 3_600_000)
        self.end_spin.setSingleStep(100)
        self.end_spin.valueChanged.connect(self._on_timing_changed)
        timing_row.addWidget(self.end_spin)
        ed_lay.addLayout(timing_row)

        align_row = QHBoxLayout()
        self.align_lbl = QLabel("")
        self.align_lbl.setObjectName("MutedLabel")
        align_row.addWidget(self.align_lbl, 1)
        self.btn_realign = QPushButton("Re-align Words")
        self.btn_realign.clicked.connect(self._on_realign_cue)
        align_row.addWidget(self.btn_realign)
        ed_lay.addLayout(align_row)

        act_row = QHBoxLayout()
        act_row.setSpacing(6)
        self.btn_add_cue = QPushButton("Add")
        self.btn_add_cue.setObjectName("CompactButton")
        self.btn_add_cue.setIconSize(QSize(14, 14))
        self.btn_add_cue.clicked.connect(self._on_add_manual_cue)
        self.btn_split_cue = QPushButton("Split")
        self.btn_split_cue.setObjectName("CompactButton")
        self.btn_split_cue.setIconSize(QSize(14, 14))
        self.btn_split_cue.clicked.connect(self._on_split_cue)
        self.btn_merge_cue = QPushButton("Merge")
        self.btn_merge_cue.setObjectName("CompactButton")
        self.btn_merge_cue.setIconSize(QSize(14, 14))
        self.btn_merge_cue.clicked.connect(self._on_merge_next)
        self.btn_del_cue = QPushButton("Delete")
        self.btn_del_cue.setObjectName("CompactButton")
        self.btn_del_cue.setIconSize(QSize(14, 14))
        self.btn_del_cue.clicked.connect(self._on_delete_cue)
        for b in (self.btn_add_cue, self.btn_split_cue, self.btn_merge_cue, self.btn_del_cue):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            act_row.addWidget(b)
        ed_lay.addLayout(act_row)
        tr_lay.addWidget(ed_box)

        self.tabs.addTab(tr_tab, "Transcript")

        # --- Tab 2: Caption Styles (independent of editor UI theme) ---
        st_tab = QWidget()
        st_lay = QVBoxLayout(st_tab)
        st_lay.setSpacing(6)

        note = QLabel("Exported caption styles are project settings independent of the Dark/Light UI theme.")
        note.setWordWrap(True)
        note.setObjectName("MutedLabel")
        st_lay.addWidget(note)

        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Preset:"))
        self.preset_combo = QComboBox()
        self.preset_combo.currentIndexChanged.connect(self._on_preset_selected)
        preset_row.addWidget(self.preset_combo, 1)
        btn_save_preset = QPushButton("Save As...")
        btn_save_preset.clicked.connect(self._on_save_preset_as)
        preset_row.addWidget(btn_save_preset)
        st_lay.addLayout(preset_row)

        form = QFormLayout()
        self.font_combo = QComboBox()
        self.font_combo.setEditable(True)
        for fam in ["Nirmala UI", "Noto Sans Sinhala", "Iskoola Pota", "Segoe UI", "Arial"]:
            self.font_combo.addItem(fam)
        self.font_combo.currentTextChanged.connect(self._on_style_field_changed)
        form.addRow("Font:", self.font_combo)

        self.size_spin = QSpinBox()
        self.size_spin.setRange(22, 120)
        self.size_spin.valueChanged.connect(self._on_style_field_changed)
        form.addRow("Size (px):", self.size_spin)

        self.bold_chk = QCheckBox("Bold text")
        self.bold_chk.toggled.connect(self._on_style_field_changed)
        form.addRow("", self.bold_chk)

        self.word_hl_chk = QCheckBox("Word-by-word active highlight")
        self.word_hl_chk.toggled.connect(self._on_style_field_changed)
        form.addRow("", self.word_hl_chk)

        self.bg_box_chk = QCheckBox("Translucent background box (Clean Sinhala)")
        self.bg_box_chk.toggled.connect(self._on_style_field_changed)
        form.addRow("", self.bg_box_chk)

        self.outline_spin = QDoubleSpinBox()
        self.outline_spin.setRange(0.0, 10.0)
        self.outline_spin.setSingleStep(0.5)
        self.outline_spin.valueChanged.connect(self._on_style_field_changed)
        form.addRow("Outline:", self.outline_spin)

        self.placement_combo = QComboBox()
        self.placement_combo.addItem("Bottom", "bottom")
        self.placement_combo.addItem("Middle", "middle")
        self.placement_combo.addItem("Top", "top")
        self.placement_combo.currentIndexChanged.connect(self._on_style_field_changed)
        form.addRow("Placement:", self.placement_combo)

        self.margin_spin = QSpinBox()
        self.margin_spin.setRange(16, 280)
        self.margin_spin.valueChanged.connect(self._on_style_field_changed)
        form.addRow("Margin V:", self.margin_spin)

        color_row = QHBoxLayout()
        self.btn_fill_col = QPushButton("Fill Color")
        self.btn_fill_col.clicked.connect(lambda: self._pick_style_color("fillColor"))
        self.btn_outline_col = QPushButton("Outline")
        self.btn_outline_col.clicked.connect(lambda: self._pick_style_color("outlineColor"))
        self.btn_active_col = QPushButton("Active Word")
        self.btn_active_col.clicked.connect(lambda: self._pick_style_color("activeWordColor"))
        color_row.addWidget(self.btn_fill_col)
        color_row.addWidget(self.btn_outline_col)
        color_row.addWidget(self.btn_active_col)
        form.addRow("Colors:", color_row)

        st_lay.addLayout(form)

        btn_apply_all = QPushButton("Apply Active Style to All Cues")
        btn_apply_all.setObjectName("PrimaryButton")
        btn_apply_all.clicked.connect(self._on_apply_style_all)
        st_lay.addWidget(btn_apply_all)
        st_lay.addStretch()

        self.tabs.addTab(st_tab, "Styles")

        # --- Tab 3: My Words Dictionary ---
        mw_tab = QWidget()
        mw_lay = QVBoxLayout(mw_tab)
        mw_lay.setSpacing(6)

        sug_box = QGroupBox("Suggestions in Current Transcript")
        sug_lay = QVBoxLayout(sug_box)
        self.sug_list = QListWidget()
        self.sug_list.setWordWrap(True)
        self.sug_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sug_list.setMaximumHeight(140)
        sug_lay.addWidget(self.sug_list)
        sug_btns = QHBoxLayout()
        btn_apply_sug = QPushButton("Apply Selected")
        btn_apply_sug.clicked.connect(self._on_apply_selected_suggestion)
        btn_apply_all_sug = QPushButton("Apply All")
        btn_apply_all_sug.setObjectName("PrimaryButton")
        btn_apply_all_sug.clicked.connect(self._on_apply_all_suggestions)
        sug_btns.addWidget(btn_apply_sug)
        sug_btns.addWidget(btn_apply_all_sug)
        sug_lay.addLayout(sug_btns)
        mw_lay.addWidget(sug_box)

        dict_box = QGroupBox("My Words Dictionary (Global)")
        dict_lay = QVBoxLayout(dict_box)
        add_row = QHBoxLayout()
        self.wrong_edit = QLineEdit()
        self.wrong_edit.setPlaceholderText("Heard / wrong (e.g. los santos)")
        self.correct_edit = QLineEdit()
        self.correct_edit.setPlaceholderText("Correct (e.g. Los Santos)")
        btn_add_mw = QPushButton("Save")
        btn_add_mw.clicked.connect(self._on_add_my_word)
        add_row.addWidget(self.wrong_edit)
        add_row.addWidget(self.correct_edit)
        add_row.addWidget(btn_add_mw)
        dict_lay.addLayout(add_row)

        self.mw_list = QListWidget()
        self.mw_list.setWordWrap(True)
        self.mw_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        dict_lay.addWidget(self.mw_list, 1)
        btn_rem_mw = QPushButton("Remove Selected Entry")
        btn_rem_mw.clicked.connect(self._on_remove_my_word)
        dict_lay.addWidget(btn_rem_mw)
        mw_lay.addWidget(dict_box, 1)

        self.tabs.addTab(mw_tab, "My Words")

    def apply_theme_icons(self, is_dark: bool) -> None:
        fg = DARK_TEXT if is_dark else LIGHT_TEXT
        self.btn_transcribe.setIcon(svg_icon("sparkles", "#FFFFFF", 15))
        self.btn_realign.setIcon(svg_icon("refresh", fg, 14))
        self.btn_add_cue.setIcon(svg_icon("plus", fg, 14))
        self.btn_split_cue.setIcon(svg_icon("split", fg, 14))
        self.btn_merge_cue.setIcon(svg_icon("merge", fg, 14))
        self.btn_del_cue.setIcon(svg_icon("trash", fg, 14))

    def bind_project(self, project: Project) -> None:
        self._project = project
        # Merge saved global presets (e.g. YashzXP) into project presets if not already present
        for gp in self.user_store.get_global_presets():
            if not any(p.id == gp.id for p in project.stylePresets):
                project.stylePresets.append(StylePreset.from_dict(gp.to_dict()))
        self.refresh_all()

    def set_playhead_ms(self, pos_ms: int) -> None:
        self._playhead_ms = max(0, int(pos_ms))

    def set_transcribing(self, active: bool, pct: int = 0, msg: str = "") -> None:
        self.btn_transcribe.setEnabled(not active)
        self.btn_cancel_tr.setVisible(active)
        self.tr_progress.setVisible(active)
        if active:
            self.tr_progress.setValue(pct)
        if msg:
            self.tr_status.setText(msg)

    def select_cue(self, cue_id: str) -> None:
        self._selected_cue_id = cue_id
        self._updating_ui = True
        try:
            for i in range(self.cue_list.count()):
                item = self.cue_list.item(i)
                if item.data(Qt.ItemDataRole.UserRole) == cue_id:
                    self.cue_list.setCurrentRow(i)
                    break
            self._populate_cue_editor()
        finally:
            self._updating_ui = False

    def refresh_all(self) -> None:
        self._refresh_cue_list()
        self._refresh_style_controls()
        self._refresh_my_words()

    def _refresh_cue_list(self) -> None:
        self._updating_ui = True
        try:
            self.cue_list.clear()
            if not self._project:
                return
            self._project.sort_tracks()
            sel_row = -1
            for idx, cue in enumerate(self._project.cues):
                badge = " [Voice]" if cue.linkedVoiceId else ""
                item = QListWidgetItem(f"[{format_timecode(cue.startMs)} - {format_timecode(cue.endMs)}]{badge}  {cue.text}")
                item.setData(Qt.ItemDataRole.UserRole, cue.id)
                self.cue_list.addItem(item)
                if cue.id == self._selected_cue_id:
                    sel_row = idx
            if sel_row >= 0:
                self.cue_list.setCurrentRow(sel_row)
            elif self.cue_list.count() > 0:
                self.cue_list.setCurrentRow(0)
                self._selected_cue_id = self.cue_list.item(0).data(Qt.ItemDataRole.UserRole)
            self._populate_cue_editor()
        finally:
            self._updating_ui = False

    def _populate_cue_editor(self) -> None:
        cue = self._project.get_cue(self._selected_cue_id) if (self._project and self._selected_cue_id) else None
        has = cue is not None
        self.cue_text_edit.setEnabled(has)
        self.start_spin.setEnabled(has)
        self.end_spin.setEnabled(has)
        self.btn_realign.setEnabled(has)
        if not cue:
            self.cue_text_edit.clear()
            self.align_lbl.setText("")
            return
        self.cue_text_edit.setText(cue.text)
        self.start_spin.setValue(cue.startMs)
        self.end_spin.setValue(cue.endMs)
        if cue.alignmentValid and cue.words:
            self.align_lbl.setText(f"Word timings ready ({len(cue.words)} words)")
        else:
            self.align_lbl.setText("Line highlight mode (no word alignment)")

    def _on_generate_clicked(self) -> None:
        self.transcribe_requested.emit(self.lang_combo.currentData())

    def _on_cue_list_selected(self, current: Optional[QListWidgetItem], _prev) -> None:
        if self._updating_ui or current is None:
            return
        cid = str(current.data(Qt.ItemDataRole.UserRole))
        self._selected_cue_id = cid
        self._updating_ui = True
        try:
            self._populate_cue_editor()
        finally:
            self._updating_ui = False
        self.cue_selected.emit(cid)

    def _on_cue_list_clicked(self, item: QListWidgetItem) -> None:
        if not self._project or item is None:
            return
        cid = str(item.data(Qt.ItemDataRole.UserRole))
        cue = self._project.get_cue(cid)
        if cue:
            self.seek_requested.emit(cue.startMs)

    def _on_inline_text_commit(self) -> None:
        if self._updating_ui or not self._project or not self._selected_cue_id:
            return
        cue = self._project.get_cue(self._selected_cue_id)
        if not cue:
            return
        new_text = self.cue_text_edit.text().strip()
        if new_text and new_text != cue.text:
            apply_cue_text_edit(cue, new_text)
            self._refresh_cue_list()
            self._refresh_my_words()
            self.project_modified.emit()

    def _on_timing_changed(self) -> None:
        if self._updating_ui or not self._project or not self._selected_cue_id:
            return
        s = self.start_spin.value()
        e = max(s + 100, self.end_spin.value())
        if resize_cue(self._project, self._selected_cue_id, s, e):
            self._refresh_cue_list()
            self.project_modified.emit()

    def _on_realign_cue(self) -> None:
        if not self._project or not self._selected_cue_id:
            return
        cue = self._project.get_cue(self._selected_cue_id)
        if cue:
            realign_cue_proportional(cue)
            self._populate_cue_editor()
            self.project_modified.emit()

    def _on_add_manual_cue(self) -> None:
        if not self._project:
            return
        start = self._playhead_ms
        end = start + 2500
        if self._project.sourceDurationMs > 0:
            end = min(end, self._project.sourceDurationMs)
        cue = Cue(
            id=new_id("cue"),
            startMs=start,
            endMs=max(start + 300, end),
            text="New caption / නව උපසිරැසිය",
            styleId=self._project.activeStyleId,
            alignmentValid=False,
        )
        self._project.cues.append(cue)
        self._selected_cue_id = cue.id
        self._refresh_cue_list()
        self.project_modified.emit()

    def _on_split_cue(self) -> None:
        if not self._project or not self._selected_cue_id:
            return
        res = split_cue(self._project, self._selected_cue_id, split_ms=self._playhead_ms)
        if res is None:
            QMessageBox.information(self, "Split Cue", "Select a cue with at least 2 words to split.")
            return
        self._refresh_cue_list()
        self.project_modified.emit()

    def _on_merge_next(self) -> None:
        if not self._project or not self._selected_cue_id:
            return
        self._project.sort_tracks()
        ids = [c.id for c in self._project.cues]
        if self._selected_cue_id not in ids:
            return
        idx = ids.index(self._selected_cue_id)
        if idx + 1 >= len(ids):
            return
        merge_cues(self._project, ids[idx], ids[idx + 1])
        self._refresh_cue_list()
        self.project_modified.emit()

    def _on_delete_cue(self) -> None:
        if not self._project or not self._selected_cue_id:
            return
        self._project.cues = [c for c in self._project.cues if c.id != self._selected_cue_id]
        self._selected_cue_id = None
        self._refresh_cue_list()
        self._refresh_my_words()
        self.project_modified.emit()

    # --- Styles ---
    def _refresh_style_controls(self) -> None:
        if not self._project:
            return
        self._updating_ui = True
        try:
            self.preset_combo.clear()
            for p in self._project.stylePresets:
                self.preset_combo.addItem(p.name, p.id)
            idx = self.preset_combo.findData(self._project.activeStyleId)
            self.preset_combo.setCurrentIndex(max(0, idx))
            self._populate_style_fields(self._project.get_style())
        finally:
            self._updating_ui = False

    def _populate_style_fields(self, st: StylePreset) -> None:
        self.font_combo.setCurrentText(st.fontFamily)
        self.size_spin.setValue(st.fontSize)
        self.bold_chk.setChecked(st.bold)
        self.word_hl_chk.setChecked(st.wordHighlight)
        self.bg_box_chk.setChecked(st.backgroundBox)
        self.outline_spin.setValue(st.outlineWidth)
        p_idx = self.placement_combo.findData(st.placement)
        self.placement_combo.setCurrentIndex(max(0, p_idx))
        self.margin_spin.setValue(st.marginV)
        self.btn_fill_col.setStyleSheet(f"border-left: 8px solid {st.fillColor};")
        self.btn_outline_col.setStyleSheet(f"border-left: 8px solid {st.outlineColor};")
        self.btn_active_col.setStyleSheet(f"border-left: 8px solid {st.activeWordColor};")

    def _on_preset_selected(self) -> None:
        if self._updating_ui or not self._project:
            return
        sid = str(self.preset_combo.currentData() or "gaming_pop")
        self._project.activeStyleId = sid
        self._updating_ui = True
        try:
            self._populate_style_fields(self._project.get_style(sid))
        finally:
            self._updating_ui = False
        # Also apply selected preset to all cues for instant WYSIWYG feedback
        for c in self._project.cues:
            c.styleId = sid
        self.project_modified.emit()

    def _on_style_field_changed(self) -> None:
        if self._updating_ui or not self._project:
            return
        st = self._project.get_style()
        st.fontFamily = self.font_combo.currentText().strip() or "Nirmala UI"
        st.fontSize = self.size_spin.value()
        st.bold = self.bold_chk.isChecked()
        st.wordHighlight = self.word_hl_chk.isChecked()
        st.backgroundBox = self.bg_box_chk.isChecked()
        st.outlineWidth = float(self.outline_spin.value())
        st.placement = str(self.placement_combo.currentData() or "bottom")
        st.marginV = self.margin_spin.value()
        self.project_modified.emit()

    def _pick_style_color(self, field_name: str) -> None:
        if not self._project:
            return
        st = self._project.get_style()
        cur = QColor(getattr(st, field_name, "#FFFFFF"))
        chosen = QColorDialog.getColor(cur, self, f"Pick {field_name}")
        if chosen.isValid():
            setattr(st, field_name, chosen.name().upper())
            self._populate_style_fields(st)
            self.project_modified.emit()

    def _on_save_preset_as(self) -> None:
        if not self._project:
            return
        name, ok = QInputDialog.getText(self, "Save Style Preset", "Preset name (e.g. YashzXP):")
        if not ok or not name.strip():
            return
        clean_name = name.strip()
        cur = self._project.get_style()
        preset_id = "user_" + "".join(ch.lower() if ch.isalnum() else "_" for ch in clean_name).strip("_")
        new_preset = StylePreset.from_dict(cur.to_dict())
        new_preset.id = preset_id or new_id("style")
        new_preset.name = clean_name
        new_preset.builtin = False

        self._project.upsert_style(new_preset)
        self._project.activeStyleId = new_preset.id
        for c in self._project.cues:
            c.styleId = new_preset.id
        self.user_store.save_global_preset(new_preset)
        self._refresh_style_controls()
        self.project_modified.emit()

    def _on_apply_style_all(self) -> None:
        if not self._project:
            return
        sid = self._project.activeStyleId
        for c in self._project.cues:
            c.styleId = sid
        self.project_modified.emit()

    # --- My Words ---
    def _refresh_my_words(self) -> None:
        self.mw_list.clear()
        words = self.user_store.get_my_words()
        for k, v in sorted(words.items()):
            item = QListWidgetItem(f"{k}  ->  {v}")
            item.setData(Qt.ItemDataRole.UserRole, k)
            self.mw_list.addItem(item)

        self.sug_list.clear()
        if not self._project:
            return
        suggestions = find_my_words_suggestions(self._project.cues, words)
        for s in suggestions:
            item = QListWidgetItem(f"'{s.matched_text}' -> '{s.correct}'  |  {s.preview_text}")
            item.setData(Qt.ItemDataRole.UserRole, (s.cue_id, s.wrong, s.correct))
            self.sug_list.addItem(item)

    def _on_add_my_word(self) -> None:
        w = self.wrong_edit.text().strip()
        c = self.correct_edit.text().strip()
        if not w or not c:
            return
        self.user_store.set_my_word(w, c)
        self.wrong_edit.clear()
        self.correct_edit.clear()
        self._refresh_my_words()

    def _on_remove_my_word(self) -> None:
        item = self.mw_list.currentItem()
        if not item:
            return
        key = str(item.data(Qt.ItemDataRole.UserRole))
        self.user_store.remove_my_word(key)
        self._refresh_my_words()

    def _on_apply_selected_suggestion(self) -> None:
        if not self._project:
            return
        item = self.sug_list.currentItem()
        if not item:
            return
        cue_id, wrong, correct = item.data(Qt.ItemDataRole.UserRole)
        cue = self._project.get_cue(cue_id)
        if cue and apply_my_word_suggestion(cue, wrong, correct):
            self._refresh_cue_list()
            self._refresh_my_words()
            self.project_modified.emit()

    def _on_apply_all_suggestions(self) -> None:
        if not self._project:
            return
        changed = False
        for i in range(self.sug_list.count()):
            cue_id, wrong, correct = self.sug_list.item(i).data(Qt.ItemDataRole.UserRole)
            cue = self._project.get_cue(cue_id)
            if cue and apply_my_word_suggestion(cue, wrong, correct):
                changed = True
        if changed:
            self._refresh_cue_list()
            self._refresh_my_words()
            self.project_modified.emit()
