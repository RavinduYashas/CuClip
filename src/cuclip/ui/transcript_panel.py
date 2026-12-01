"""Right-side Transcript, Caption Styles (Gaming Pop / Clean Sinhala / YashzXP), and My Words panel."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QColorDialog,
    QComboBox,
    QFormLayout,
    QFrame,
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
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from cuclip.brand import DARK_TEXT, LIGHT_TEXT
from cuclip.project.models import Cue, Project, StylePreset, new_id
from cuclip.project.user_store import UserStore
from cuclip.timeline.controller import find_free_caption_track, merge_cues, resize_cue, split_cue
from cuclip.transcription.alignment import (
    apply_cue_text_edit,
    apply_my_word_suggestion,
    find_my_words_suggestions,
    realign_cue_proportional,
)
from cuclip.ui.icons import svg_icon
from cuclip.ui.preview_widget import format_timecode
from cuclip.ui.widgets import SmoothSlider, ToggleSwitch


def _swatch_icon(hex_color: str, size: int = 14) -> QIcon:
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setBrush(QColor(hex_color))
    p.setPen(QColor(255, 255, 255, 140))
    p.drawEllipse(2, 2, size * 2 - 4, size * 2 - 4)
    p.end()
    pm.setDevicePixelRatio(2.0)
    return QIcon(pm)


class TranscriptPanel(QWidget):
    """Handles transcription trigger, click-to-seek cue editing, My Words corrections, and caption style presets."""

    transcribe_requested = Signal(object)  # None | "si" | "en"
    transcribe_cancel_requested = Signal()
    seek_requested = Signal(int)
    cue_selected = Signal(str)
    style_preview_changed = Signal()  # lightweight repaint-only signal (no widget rebuilds!)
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
        ed_lay.setContentsMargins(6, 6, 6, 6)
        ed_lay.setSpacing(6)

        text_row = QHBoxLayout()
        text_row.setSpacing(6)
        self.cue_text_edit = QLineEdit()
        self.cue_text_edit.setFont(QFont("Nirmala UI", 10))
        self.cue_text_edit.setPlaceholderText("Click a transcript line to edit Sinhala/English text...")
        self.cue_text_edit.editingFinished.connect(self._on_inline_text_commit)
        text_row.addWidget(self.cue_text_edit, 1)

        self.btn_commit_text = QPushButton("")
        self.btn_commit_text.setObjectName("CompactButton")
        self.btn_commit_text.setFixedWidth(32)
        self.btn_commit_text.setIconSize(QSize(14, 14))
        self.btn_commit_text.setToolTip("Apply edited text (Enter)")
        self.btn_commit_text.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_commit_text.clicked.connect(self._on_inline_text_commit)
        text_row.addWidget(self.btn_commit_text)
        ed_lay.addLayout(text_row)

        timing_row = QHBoxLayout()
        timing_row.setSpacing(5)
        timing_row.addWidget(QLabel("In:"))
        self.start_spin = QSpinBox()
        self.start_spin.setRange(0, 3_600_000)
        self.start_spin.setSingleStep(100)
        self.start_spin.setSuffix(" ms")
        self.start_spin.valueChanged.connect(self._on_timing_changed)
        timing_row.addWidget(self.start_spin, 1)

        self.btn_set_in = QPushButton("")
        self.btn_set_in.setObjectName("CompactButton")
        self.btn_set_in.setFixedWidth(28)
        self.btn_set_in.setIconSize(QSize(13, 13))
        self.btn_set_in.setToolTip("Set cue Start to current playhead")
        self.btn_set_in.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_set_in.clicked.connect(lambda: self._set_cue_edge_to_playhead("start"))
        timing_row.addWidget(self.btn_set_in)

        timing_row.addSpacing(4)
        timing_row.addWidget(QLabel("Out:"))
        self.end_spin = QSpinBox()
        self.end_spin.setRange(100, 3_600_000)
        self.end_spin.setSingleStep(100)
        self.end_spin.setSuffix(" ms")
        self.end_spin.valueChanged.connect(self._on_timing_changed)
        timing_row.addWidget(self.end_spin, 1)

        self.btn_set_out = QPushButton("")
        self.btn_set_out.setObjectName("CompactButton")
        self.btn_set_out.setFixedWidth(28)
        self.btn_set_out.setIconSize(QSize(13, 13))
        self.btn_set_out.setToolTip("Set cue End to current playhead")
        self.btn_set_out.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_set_out.clicked.connect(lambda: self._set_cue_edge_to_playhead("end"))
        timing_row.addWidget(self.btn_set_out)
        ed_lay.addLayout(timing_row)

        align_row = QHBoxLayout()
        self.align_lbl = QLabel("")
        self.align_lbl.setObjectName("MutedLabel")
        align_row.addWidget(self.align_lbl, 1)
        self.btn_realign = QPushButton("Re-align")
        self.btn_realign.setObjectName("CompactButton")
        self.btn_realign.setIconSize(QSize(13, 13))
        self.btn_realign.setToolTip("Re-align word timings across cue duration")
        self.btn_realign.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_realign.clicked.connect(self._on_realign_cue)
        align_row.addWidget(self.btn_realign)
        ed_lay.addLayout(align_row)

        act_row = QHBoxLayout()
        act_row.setSpacing(6)
        self.btn_add_cue = QPushButton("Add")
        self.btn_add_cue.setObjectName("CompactButton")
        self.btn_add_cue.setIconSize(QSize(14, 14))
        self.btn_add_cue.setToolTip("Add new caption cue at playhead")
        self.btn_add_cue.clicked.connect(self._on_add_manual_cue)
        self.btn_split_cue = QPushButton("Split")
        self.btn_split_cue.setObjectName("CompactButton")
        self.btn_split_cue.setIconSize(QSize(14, 14))
        self.btn_split_cue.setToolTip("Split selected cue (Ctrl+B)")
        self.btn_split_cue.clicked.connect(self._on_split_cue)
        self.btn_merge_cue = QPushButton("Merge")
        self.btn_merge_cue.setObjectName("CompactButton")
        self.btn_merge_cue.setIconSize(QSize(14, 14))
        self.btn_merge_cue.setToolTip("Merge selected cue with the next cue")
        self.btn_merge_cue.clicked.connect(self._on_merge_next)
        self.btn_del_cue = QPushButton("Delete")
        self.btn_del_cue.setObjectName("CompactButton")
        self.btn_del_cue.setIconSize(QSize(14, 14))
        self.btn_del_cue.setToolTip("Delete selected cue (Del)")
        self.btn_del_cue.clicked.connect(self._on_delete_cue)
        for b in (self.btn_add_cue, self.btn_split_cue, self.btn_merge_cue, self.btn_del_cue):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            act_row.addWidget(b, 1)
        ed_lay.addLayout(act_row)
        tr_lay.addWidget(ed_box)

        self.tabs.addTab(tr_tab, "Transcript")

        # --- Tab 2: Caption Styles (CapCut / Canva-style familiar controls, independent of UI theme) ---
        st_scroll = QScrollArea()
        st_scroll.setWidgetResizable(True)
        st_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        st_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        st_tab = QWidget()
        st_lay = QVBoxLayout(st_tab)
        st_lay.setContentsMargins(4, 4, 6, 8)
        st_lay.setSpacing(8)

        # Visual Preset Preview Cards (clean unclipped 2-label cards)
        self.preset_cards_row = QHBoxLayout()
        self.preset_cards_row.setSpacing(8)
        st_lay.addLayout(self.preset_cards_row)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        preset_row.addWidget(QLabel("Preset:"))
        self.preset_combo = QComboBox()
        self.preset_combo.currentIndexChanged.connect(self._on_preset_selected)
        preset_row.addWidget(self.preset_combo, 1)
        btn_save_preset = QPushButton("Save As...")
        btn_save_preset.setObjectName("CompactButton")
        btn_save_preset.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save_preset.clicked.connect(self._on_save_preset_as)
        preset_row.addWidget(btn_save_preset)
        st_lay.addLayout(preset_row)

        form = QFormLayout()
        form.setSpacing(8)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self.font_combo = QComboBox()
        self.font_combo.setEditable(True)
        for fam in ["Nirmala UI", "Noto Sans Sinhala", "Iskoola Pota", "Segoe UI", "Arial"]:
            self.font_combo.addItem(fam)
        self.font_combo.currentTextChanged.connect(self._on_style_field_changed)
        form.addRow("Font:", self.font_combo)

        # Size: SmoothSlider + compact SpinBox (familiar CapCut layout)
        size_row = QHBoxLayout()
        size_row.setSpacing(8)
        self.size_slider = SmoothSlider(Qt.Orientation.Horizontal)
        self.size_slider.setRange(22, 120)
        self.size_slider.valueChanged.connect(self._on_size_slider_changed)
        self.size_spin = QSpinBox()
        self.size_spin.setRange(22, 120)
        self.size_spin.setFixedWidth(82)
        self.size_spin.valueChanged.connect(self._on_size_spin_changed)
        size_row.addWidget(self.size_slider, 1)
        size_row.addWidget(self.size_spin)
        form.addRow("Size:", size_row)

        # Familiar Format buttons (B / I / U) + Position pills (Top / Mid / Bot)
        fmt_row = QHBoxLayout()
        fmt_row.setSpacing(5)
        fmt_btn_qss = (
            "QPushButton { min-width: 30px; max-width: 34px; min-height: 26px; padding: 2px; border-radius: 7px; }"
            "QPushButton:checked { background-color: #D96B24; color: #FFFFFF; border-color: #C5672B; }"
        )
        self.btn_bold = QPushButton("B")
        self.btn_bold.setCheckable(True)
        self.btn_bold.setToolTip("Bold")
        self.btn_bold.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_bold.setStyleSheet(fmt_btn_qss + "QPushButton { font-weight: 800; }")
        self.btn_bold.toggled.connect(self._on_style_field_changed)

        self.btn_italic = QPushButton("I")
        self.btn_italic.setCheckable(True)
        self.btn_italic.setToolTip("Italic")
        self.btn_italic.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_italic.setStyleSheet(fmt_btn_qss + "QPushButton { font-style: italic; font-weight: 700; }")
        self.btn_italic.toggled.connect(self._on_style_field_changed)

        self.btn_underline = QPushButton("U")
        self.btn_underline.setCheckable(True)
        self.btn_underline.setToolTip("Underline")
        self.btn_underline.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_underline.setStyleSheet(fmt_btn_qss + "QPushButton { text-decoration: underline; font-weight: 700; }")
        self.btn_underline.toggled.connect(self._on_style_field_changed)

        fmt_row.addWidget(self.btn_bold)
        fmt_row.addWidget(self.btn_italic)
        fmt_row.addWidget(self.btn_underline)
        fmt_row.addSpacing(8)

        pos_btn_qss = (
            "QPushButton { min-height: 26px; padding: 2px 8px; border-radius: 7px; font-size: 11px; }"
            "QPushButton:checked { background-color: #D96B24; color: #FFFFFF; border-color: #C5672B; }"
        )
        self.pos_group = QButtonGroup(self)
        self.pos_group.setExclusive(True)
        self._pos_buttons: dict[str, QPushButton] = {}
        for key, lbl in [("top", "Top"), ("middle", "Mid"), ("bottom", "Bot")]:
            pb = QPushButton(lbl)
            pb.setCheckable(True)
            pb.setCursor(Qt.CursorShape.PointingHandCursor)
            pb.setStyleSheet(pos_btn_qss)
            pb.clicked.connect(lambda _c, k=key: self._on_placement_clicked(k))
            self.pos_group.addButton(pb)
            fmt_row.addWidget(pb, 1)
            self._pos_buttons[key] = pb
        form.addRow("Style:", fmt_row)

        # Colors: Clean circular swatch buttons
        color_row = QHBoxLayout()
        color_row.setSpacing(6)
        self.btn_fill_col = QPushButton("Fill")
        self.btn_fill_col.setObjectName("CompactButton")
        self.btn_fill_col.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fill_col.clicked.connect(lambda: self._pick_style_color("fillColor"))
        self.btn_outline_col = QPushButton("Outline")
        self.btn_outline_col.setObjectName("CompactButton")
        self.btn_outline_col.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_outline_col.clicked.connect(lambda: self._pick_style_color("outlineColor"))
        self.btn_active_col = QPushButton("Active")
        self.btn_active_col.setObjectName("CompactButton")
        self.btn_active_col.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_active_col.clicked.connect(lambda: self._pick_style_color("activeWordColor"))
        for b in (self.btn_fill_col, self.btn_outline_col, self.btn_active_col):
            b.setIconSize(QSize(14, 14))
            color_row.addWidget(b, 1)
        form.addRow("Colors:", color_row)

        # Outline slider + compact value label
        out_row = QHBoxLayout()
        out_row.setSpacing(8)
        self.outline_slider = SmoothSlider(Qt.Orientation.Horizontal)
        self.outline_slider.setRange(0, 100)  # 0.0 .. 10.0
        self.outline_slider.valueChanged.connect(self._on_outline_slider_changed)
        self.outline_val_lbl = QLabel("3.5")
        self.outline_val_lbl.setFixedWidth(34)
        self.outline_val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        out_row.addWidget(self.outline_slider, 1)
        out_row.addWidget(self.outline_val_lbl)
        form.addRow("Outline:", out_row)

        # Margin V slider + compact SpinBox + Reset Position button
        mar_row = QHBoxLayout()
        mar_row.setSpacing(6)
        self.margin_slider = SmoothSlider(Qt.Orientation.Horizontal)
        self.margin_slider.setRange(16, 260)
        self.margin_slider.valueChanged.connect(self._on_margin_slider_changed)
        self.margin_spin = QSpinBox()
        self.margin_spin.setRange(16, 260)
        self.margin_spin.setFixedWidth(78)
        self.margin_spin.valueChanged.connect(self._on_margin_spin_changed)
        btn_reset_pos = QPushButton("Center")
        btn_reset_pos.setObjectName("CompactButton")
        btn_reset_pos.setToolTip("Reset dragged subtitle position back to centered alignment")
        btn_reset_pos.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_reset_pos.clicked.connect(self._on_reset_position)
        mar_row.addWidget(self.margin_slider, 1)
        mar_row.addWidget(self.margin_spin)
        mar_row.addWidget(btn_reset_pos)
        form.addRow("Offset:", mar_row)

        st_lay.addLayout(form)

        # Smooth ToggleSwitches
        self.word_hl_chk = ToggleSwitch("Word-by-word active highlight")
        self.word_hl_chk.toggled.connect(self._on_style_field_changed)
        st_lay.addWidget(self.word_hl_chk)

        self.bg_box_chk = ToggleSwitch("Background box (Clean Sinhala)")
        self.bg_box_chk.toggled.connect(self._on_style_field_changed)
        st_lay.addWidget(self.bg_box_chk)

        btn_apply_all = QPushButton("Apply Active Style to All Cues")
        btn_apply_all.setObjectName("PrimaryButton")
        btn_apply_all.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_apply_all.clicked.connect(self._on_apply_style_all)
        st_lay.addWidget(btn_apply_all)

        tip = QLabel("Tip: Click text on the video preview to drag its position or pull corners to resize.")
        tip.setWordWrap(True)
        tip.setObjectName("MutedLabel")
        st_lay.addWidget(tip)
        st_lay.addStretch()

        st_scroll.setWidget(st_tab)
        self.tabs.addTab(st_scroll, "Styles")

        # --- Tab 3: My Words Dictionary ---
        mw_tab = QWidget()
        mw_lay = QVBoxLayout(mw_tab)
        mw_lay.setContentsMargins(6, 4, 6, 8)
        mw_lay.setSpacing(12)

        sug_box = QGroupBox("Suggestions in Current Transcript")
        sug_lay = QVBoxLayout(sug_box)
        sug_lay.setSpacing(6)
        self.sug_hint_lbl = QLabel("No pending word fixes found in current transcript.")
        self.sug_hint_lbl.setObjectName("MutedLabel")
        sug_lay.addWidget(self.sug_hint_lbl)

        self.sug_list = QListWidget()
        self.sug_list.setWordWrap(True)
        self.sug_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sug_list.setMaximumHeight(130)
        sug_lay.addWidget(self.sug_list)

        sug_btns = QHBoxLayout()
        sug_btns.setSpacing(6)
        self.btn_apply_sug = QPushButton("Apply Selected")
        self.btn_apply_sug.setIconSize(QSize(14, 14))
        self.btn_apply_sug.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply_sug.clicked.connect(self._on_apply_selected_suggestion)
        self.btn_apply_all_sug = QPushButton("Apply All")
        self.btn_apply_all_sug.setObjectName("PrimaryButton")
        self.btn_apply_all_sug.setIconSize(QSize(14, 14))
        self.btn_apply_all_sug.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply_all_sug.clicked.connect(self._on_apply_all_suggestions)
        sug_btns.addWidget(self.btn_apply_sug, 1)
        sug_btns.addWidget(self.btn_apply_all_sug, 1)
        sug_lay.addLayout(sug_btns)
        mw_lay.addWidget(sug_box)

        dict_box = QGroupBox("My Words Dictionary (Global)")
        dict_lay = QVBoxLayout(dict_box)
        dict_lay.setSpacing(6)
        add_row = QHBoxLayout()
        add_row.setSpacing(5)
        self.wrong_edit = QLineEdit()
        self.wrong_edit.setPlaceholderText("Heard (e.g. los santos)")
        arrow_lbl = QLabel("→")
        arrow_lbl.setObjectName("MutedLabel")
        self.correct_edit = QLineEdit()
        self.correct_edit.setPlaceholderText("Correct (e.g. Los Santos)")
        self.btn_add_mw = QPushButton("Add")
        self.btn_add_mw.setObjectName("PrimaryButton")
        self.btn_add_mw.setIconSize(QSize(14, 14))
        self.btn_add_mw.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_mw.clicked.connect(self._on_add_my_word)
        add_row.addWidget(self.wrong_edit, 1)
        add_row.addWidget(arrow_lbl)
        add_row.addWidget(self.correct_edit, 1)
        add_row.addWidget(self.btn_add_mw)
        dict_lay.addLayout(add_row)

        self.mw_list = QListWidget()
        self.mw_list.setWordWrap(True)
        self.mw_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        dict_lay.addWidget(self.mw_list, 1)

        self.btn_rem_mw = QPushButton("Remove Selected")
        self.btn_rem_mw.setObjectName("CompactButton")
        self.btn_rem_mw.setIconSize(QSize(14, 14))
        self.btn_rem_mw.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rem_mw.clicked.connect(self._on_remove_my_word)
        dict_lay.addWidget(self.btn_rem_mw)
        mw_lay.addWidget(dict_box, 1)

        self.tabs.addTab(mw_tab, "My Words")

    def apply_theme_icons(self, is_dark: bool) -> None:
        fg = DARK_TEXT if is_dark else LIGHT_TEXT
        self.btn_transcribe.setIcon(svg_icon("sparkles", "#FFFFFF", 15))
        self.btn_commit_text.setIcon(svg_icon("check", fg, 14))
        self.btn_set_in.setIcon(svg_icon("clock", fg, 13))
        self.btn_set_out.setIcon(svg_icon("clock", fg, 13))
        self.btn_realign.setIcon(svg_icon("refresh", fg, 13))
        self.btn_add_cue.setIcon(svg_icon("plus", fg, 14))
        self.btn_split_cue.setIcon(svg_icon("split", fg, 14))
        self.btn_merge_cue.setIcon(svg_icon("merge", fg, 14))
        self.btn_del_cue.setIcon(svg_icon("trash", fg, 14))
        self.btn_apply_sug.setIcon(svg_icon("check", fg, 14))
        self.btn_apply_all_sug.setIcon(svg_icon("sparkles", "#FFFFFF", 14))
        self.btn_add_mw.setIcon(svg_icon("plus", "#FFFFFF", 14))
        self.btn_rem_mw.setIcon(svg_icon("trash", fg, 14))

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
                row_badge = f" [R{cue.track + 1}]" if cue.track > 0 else ""
                voice_badge = " [Voice]" if cue.linkedVoiceId else ""
                item = QListWidgetItem(f"[{format_timecode(cue.startMs)} - {format_timecode(cue.endMs)}]{row_badge}{voice_badge}  {cue.text}")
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

    def _set_cue_edge_to_playhead(self, edge: str) -> None:
        if not self._project or not self._selected_cue_id:
            return
        cue = self._project.get_cue(self._selected_cue_id)
        if not cue:
            return
        if edge == "start":
            new_s = max(0, min(self._playhead_ms, cue.endMs - 100))
            resize_cue(self._project, cue.id, new_s, cue.endMs)
        else:
            new_e = max(cue.startMs + 100, self._playhead_ms)
            resize_cue(self._project, cue.id, cue.startMs, new_e)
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
        end = max(start + 300, end)
        free_track = find_free_caption_track(self._project, start, end, preferred_track=0)
        # If stacked on an extra row at the same time, offset vertical position so it doesn't cover row 1 text
        pos_x = 0.5 if free_track > 0 else None
        pos_y = round(max(0.14, 0.72 - (free_track - 1) * 0.14), 4) if free_track > 0 else None
        cue = Cue(
            id=new_id("cue"),
            startMs=start,
            endMs=end,
            text="New caption / නව උපසිරැසිය",
            styleId=self._project.activeStyleId,
            alignmentValid=False,
            track=free_track,
            posXNorm=pos_x,
            posYNorm=pos_y,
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
            self._rebuild_preset_cards()
        finally:
            self._updating_ui = False

    def _rebuild_preset_cards(self) -> None:
        while self.preset_cards_row.count():
            item = self.preset_cards_row.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        if not self._project:
            return
        for preset in self._project.stylePresets[:4]:
            is_active = preset.id == self._project.activeStyleId
            card = QFrame()
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            card.setFixedHeight(58)
            border_c = "#D96B24" if is_active else "rgba(255,255,255,0.14)"
            bg_c = "#17191C" if not preset.backgroundBox else "#23272E"
            fg_c = preset.activeWordColor if preset.wordHighlight else preset.fillColor
            weight = "700" if preset.bold else "500"
            card.setStyleSheet(
                f"QFrame {{ background-color: {bg_c}; border: 2px solid {border_c}; border-radius: 10px; }}"
                f"QFrame:hover {{ border-color: #D96B24; }}"
            )
            inner = QVBoxLayout(card)
            inner.setContentsMargins(6, 6, 6, 6)
            inner.setSpacing(2)
            l_name = QLabel(preset.name)
            l_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
            l_name.setStyleSheet("color: #F5F3EF; font-size: 11px; font-weight: 700; border: none; background: transparent;")
            l_sample = QLabel("Aa සිංහල")
            l_sample.setAlignment(Qt.AlignmentFlag.AlignCenter)
            l_sample.setStyleSheet(f"color: {fg_c}; font-size: 12px; font-weight: {weight}; border: none; background: transparent;")
            inner.addWidget(l_name)
            inner.addWidget(l_sample)
            pid = preset.id
            card.mousePressEvent = lambda _ev, p=pid: self._select_preset_by_id(p)
            self.preset_cards_row.addWidget(card, 1)

    def _select_preset_by_id(self, preset_id: str) -> None:
        idx = self.preset_combo.findData(preset_id)
        if idx >= 0:
            self.preset_combo.setCurrentIndex(idx)

    def _populate_style_fields(self, st: StylePreset) -> None:
        self.font_combo.setCurrentText(st.fontFamily)
        self.size_spin.setValue(st.fontSize)
        self.size_slider.setValue(st.fontSize)
        self.btn_bold.setChecked(st.bold)
        self.btn_italic.setChecked(st.italic)
        self.btn_underline.setChecked(st.underline)
        self.word_hl_chk.setChecked(st.wordHighlight)
        self.bg_box_chk.setChecked(st.backgroundBox)
        self.outline_slider.setValue(int(round(st.outlineWidth * 10)))
        self.outline_val_lbl.setText(f"{st.outlineWidth:.1f}")
        for k, pb in self._pos_buttons.items():
            pb.setChecked(k == st.placement)
        self.margin_spin.setValue(st.marginV)
        self.margin_slider.setValue(st.marginV)
        self.btn_fill_col.setIcon(_swatch_icon(st.fillColor))
        self.btn_outline_col.setIcon(_swatch_icon(st.outlineColor))
        self.btn_active_col.setIcon(_swatch_icon(st.activeWordColor))

    def _on_size_slider_changed(self, val: int) -> None:
        if self._updating_ui or not self._project:
            return
        self._updating_ui = True
        self.size_spin.setValue(val)
        self._updating_ui = False
        self._project.get_style().fontSize = int(val)
        self.style_preview_changed.emit()

    def _on_size_spin_changed(self, val: int) -> None:
        if self._updating_ui or not self._project:
            return
        self._updating_ui = True
        self.size_slider.setValue(val)
        self._updating_ui = False
        self._project.get_style().fontSize = int(val)
        self.style_preview_changed.emit()

    def _on_outline_slider_changed(self, val: int) -> None:
        if self._updating_ui or not self._project:
            return
        w = round(val / 10.0, 1)
        self.outline_val_lbl.setText(f"{w:.1f}")
        self._project.get_style().outlineWidth = w
        self.style_preview_changed.emit()

    def _on_margin_slider_changed(self, val: int) -> None:
        if self._updating_ui or not self._project:
            return
        self._updating_ui = True
        self.margin_spin.setValue(val)
        self._updating_ui = False
        st = self._project.get_style()
        st.marginV = int(val)
        st.posXNorm = None
        st.posYNorm = None
        self.style_preview_changed.emit()

    def _on_margin_spin_changed(self, val: int) -> None:
        if self._updating_ui or not self._project:
            return
        self._updating_ui = True
        self.margin_slider.setValue(val)
        self._updating_ui = False
        st = self._project.get_style()
        st.marginV = int(val)
        st.posXNorm = None
        st.posYNorm = None
        self.style_preview_changed.emit()

    def _on_placement_clicked(self, placement: str) -> None:
        if self._updating_ui or not self._project:
            return
        st = self._project.get_style()
        st.placement = placement
        st.posXNorm = None
        st.posYNorm = None
        self.style_preview_changed.emit()

    def _on_reset_position(self) -> None:
        if not self._project:
            return
        st = self._project.get_style()
        st.posXNorm = None
        st.posYNorm = None
        self.style_preview_changed.emit()

    def sync_style_fields_from_project(self) -> None:
        """Lightweight sync of Size/Offset controls when resized on the video canvas."""
        if not self._project:
            return
        self._updating_ui = True
        try:
            self._populate_style_fields(self._project.get_style())
        finally:
            self._updating_ui = False

    def _on_preset_selected(self) -> None:
        if self._updating_ui or not self._project:
            return
        sid = str(self.preset_combo.currentData() or "gaming_pop")
        self._project.activeStyleId = sid
        self._updating_ui = True
        try:
            self._populate_style_fields(self._project.get_style(sid))
            self._rebuild_preset_cards()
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
        st.bold = self.btn_bold.isChecked()
        st.italic = self.btn_italic.isChecked()
        st.underline = self.btn_underline.isChecked()
        st.wordHighlight = self.word_hl_chk.isChecked()
        st.backgroundBox = self.bg_box_chk.isChecked()
        st.outlineWidth = round(self.outline_slider.value() / 10.0, 1)
        st.marginV = self.margin_spin.value()
        self.style_preview_changed.emit()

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
            self.sug_hint_lbl.setText("No pending word fixes found in current transcript.")
            return
        suggestions = find_my_words_suggestions(self._project.cues, words)
        if suggestions:
            self.sug_hint_lbl.setText(f"{len(suggestions)} suggested fix(es) ready to apply:")
        else:
            self.sug_hint_lbl.setText("All transcript words match your My Words dictionary.")
        for s in suggestions:
            item = QListWidgetItem(f"'{s.matched_text}'  →  '{s.correct}'   |   {s.preview_text}")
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
