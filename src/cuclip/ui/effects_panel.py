"""CapCut-style 3-tab Effects & Icons Studio: Auto Effects, Auto Icons, 6 Pro Effects, 20+ Glossy Stickers."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Dict, Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from cuclip.brand import DARK_TEXT, LIGHT_TEXT, OVERLAY_ICON_META, UI_ACCENT, ensure_overlay_icons
from cuclip.config import get_icons_dir
from cuclip.project.models import EffectItem, Project, new_id
from cuclip.project.user_store import DEFAULT_KEYWORD_ICONS, UserStore
from cuclip.timeline.auto_fx import PRO_EFFECT_CATALOG, auto_add_effects, auto_add_icons, clear_auto_effects
from cuclip.timeline.controller import find_icon_suggestions
from cuclip.ui.icons import svg_icon
from cuclip.ui.preview_widget import format_timecode
from cuclip.ui.widgets import SmoothSlider


class _EffectCard(QFrame):
    """Clickable CapCut-style effect card."""

    clicked = Signal(str)

    def __init__(self, kind: str, title: str, subtitle: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.kind = kind
        self.setObjectName("EffectCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(56)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(2)

        self.title_lbl = QLabel(title)
        self.title_lbl.setStyleSheet("font-weight: 600; font-size: 12px; background: transparent;")
        self.sub_lbl = QLabel(subtitle)
        self.sub_lbl.setObjectName("MutedLabel")
        self.sub_lbl.setStyleSheet("font-size: 10px; background: transparent;")
        lay.addWidget(self.title_lbl)
        lay.addWidget(self.sub_lbl)

        self.setStyleSheet(
            "QFrame#EffectCard { border: 1px solid rgba(128,136,150,0.28); border-radius: 9px; "
            "background-color: rgba(128,136,150,0.08); }"
            f"QFrame#EffectCard:hover {{ border: 1px solid {UI_ACCENT}; background-color: rgba(217,107,36,0.12); }}"
        )

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.kind)
        super().mousePressEvent(event)


class EffectsPanel(QWidget):
    """3-tab Effects & Icons panel with separate Auto Effects & Auto Icons engines and visual pickers."""

    project_modified = Signal()
    seek_requested = Signal(int)
    status_message = Signal(str)

    def __init__(self, user_store: UserStore, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.user_store = user_store
        self._project: Optional[Project] = None
        self._playhead_ms: int = 0
        self._selected_fx_id: Optional[str] = None
        self._updating_ui = False
        self._is_dark = True

        self._icon_paths: Dict[str, Path] = ensure_overlay_icons(get_icons_dir())
        self._build_ui()
        self.apply_theme_icons(True)

    def _wrap_scroll(self, inner: QWidget) -> QScrollArea:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QScrollArea.Shape.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sc.setWidget(inner)
        return sc

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 4, 6, 6)
        root.setSpacing(6)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._wrap_scroll(self._build_effects_tab()), "Effects")
        self.tabs.addTab(self._wrap_scroll(self._build_icons_tab()), "Icons")
        self.tabs.addTab(self._wrap_scroll(self._build_keywords_tab()), "Keywords")
        root.addWidget(self.tabs, 1)

    # ------------------------------------------------------------------
    # TAB 1: EFFECTS (Auto Add Effects + 6 Pro Effect Cards + Inspector)
    # ------------------------------------------------------------------
    def _build_effects_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 8, 6, 8)
        lay.setSpacing(12)

        # Smart Auto Add Effects bar
        auto_box = QGroupBox("Auto Effects")
        auto_lay = QVBoxLayout(auto_box)
        auto_lay.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.setSpacing(6)
        self.intensity_combo = QComboBox()
        self.intensity_combo.addItem("Subtle", "subtle")
        self.intensity_combo.addItem("Balanced", "balanced")
        self.intensity_combo.addItem("Hype", "hype")
        self.intensity_combo.setCurrentIndex(1)
        self.intensity_combo.setMinimumWidth(94)
        self.intensity_combo.setToolTip("Auto Effects pacing & strength")
        top_row.addWidget(self.intensity_combo)

        self.btn_auto_fx = QPushButton("Auto Add Effects")
        self.btn_auto_fx.setObjectName("PrimaryButton")
        self.btn_auto_fx.setIconSize(QSize(15, 15))
        self.btn_auto_fx.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_auto_fx.setToolTip("Automatically place Zoom, Pop, Shake, Flash & Drift effects across your video")
        self.btn_auto_fx.clicked.connect(self._on_auto_add_effects)
        top_row.addWidget(self.btn_auto_fx, 1)

        self.btn_clear_auto_fx = QPushButton("")
        self.btn_clear_auto_fx.setObjectName("CompactButton")
        self.btn_clear_auto_fx.setFixedWidth(32)
        self.btn_clear_auto_fx.setIconSize(QSize(14, 14))
        self.btn_clear_auto_fx.setToolTip("Clear auto-added effects (keeps manual effects)")
        self.btn_clear_auto_fx.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_auto_fx.clicked.connect(lambda: self._on_clear_auto("fx"))
        top_row.addWidget(self.btn_clear_auto_fx)
        auto_lay.addLayout(top_row)

        self.auto_fx_status = QLabel("Adds rhythm-synced Zoom, Pop, Shake, Flash & Drift automatically.")
        self.auto_fx_status.setObjectName("MutedLabel")
        self.auto_fx_status.setWordWrap(True)
        auto_lay.addWidget(self.auto_fx_status)
        lay.addWidget(auto_box)

        # 6 Pro Effect Cards (click to add at playhead)
        lib_box = QGroupBox("Add Effect at Playhead")
        grid = QGridLayout(lib_box)
        grid.setSpacing(8)
        for idx, (kind, name, desc, _dur, _str) in enumerate(PRO_EFFECT_CATALOG):
            card = _EffectCard(kind, name, desc)
            card.clicked.connect(self._add_timed_effect)
            grid.addWidget(card, idx // 2, idx % 2)
        lay.addWidget(lib_box)

        # Active Timeline Effects List & Inspector
        fx_box = QGroupBox("Timeline Effects & Inspector")
        fx_lay = QVBoxLayout(fx_box)
        fx_lay.setSpacing(8)

        self.fx_list = QListWidget()
        self.fx_list.setWordWrap(True)
        self.fx_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.fx_list.setMaximumHeight(112)
        self.fx_list.currentItemChanged.connect(self._on_fx_selected)
        fx_lay.addWidget(self.fx_list)

        form = QFormLayout()
        form.setSpacing(8)

        t_row = QHBoxLayout()
        t_row.setSpacing(6)
        self.fx_start_spin = QSpinBox()
        self.fx_start_spin.setRange(0, 3_600_000)
        self.fx_start_spin.setSingleStep(100)
        self.fx_start_spin.setSuffix(" ms")
        self.fx_start_spin.valueChanged.connect(self._on_fx_field_changed)
        t_row.addWidget(self.fx_start_spin, 1)

        self.fx_end_spin = QSpinBox()
        self.fx_end_spin.setRange(100, 3_600_000)
        self.fx_end_spin.setSingleStep(100)
        self.fx_end_spin.setSuffix(" ms")
        self.fx_end_spin.valueChanged.connect(self._on_fx_field_changed)
        t_row.addWidget(self.fx_end_spin, 1)
        form.addRow("Timing:", t_row)

        str_row = QHBoxLayout()
        str_row.setSpacing(8)
        self.fx_strength_slider = SmoothSlider(Qt.Orientation.Horizontal)
        self.fx_strength_slider.setRange(105, 180)
        self.fx_strength_slider.setValue(122)
        self.fx_strength_slider.valueChanged.connect(self._on_fx_slider_changed)
        self.fx_strength_lbl = QLabel("1.22x")
        self.fx_strength_lbl.setMinimumWidth(42)
        str_row.addWidget(self.fx_strength_slider, 1)
        str_row.addWidget(self.fx_strength_lbl)
        form.addRow("Strength:", str_row)

        x_row = QHBoxLayout()
        x_row.setSpacing(8)
        self.fx_x_slider = SmoothSlider(Qt.Orientation.Horizontal)
        self.fx_x_slider.setRange(8, 92)
        self.fx_x_slider.setValue(50)
        self.fx_x_slider.valueChanged.connect(self._on_fx_slider_changed)
        self.fx_x_lbl = QLabel("50%")
        self.fx_x_lbl.setMinimumWidth(36)
        x_row.addWidget(self.fx_x_slider, 1)
        x_row.addWidget(self.fx_x_lbl)
        form.addRow("Focus X:", x_row)

        y_row = QHBoxLayout()
        y_row.setSpacing(8)
        self.fx_y_slider = SmoothSlider(Qt.Orientation.Horizontal)
        self.fx_y_slider.setRange(8, 92)
        self.fx_y_slider.setValue(50)
        self.fx_y_slider.valueChanged.connect(self._on_fx_slider_changed)
        self.fx_y_lbl = QLabel("50%")
        self.fx_y_lbl.setMinimumWidth(36)
        y_row.addWidget(self.fx_y_slider, 1)
        y_row.addWidget(self.fx_y_lbl)
        form.addRow("Focus Y:", y_row)
        fx_lay.addLayout(form)

        self.btn_del_fx = QPushButton("Delete Selected Effect")
        self.btn_del_fx.setIconSize(QSize(14, 14))
        self.btn_del_fx.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_del_fx.clicked.connect(self._on_delete_fx)
        fx_lay.addWidget(self.btn_del_fx)
        lay.addWidget(fx_box)
        lay.addStretch()
        return w

    # ------------------------------------------------------------------
    # TAB 2: ICONS (Auto Add Icons + 20 Glossy Sticker Grid + Custom PNG)
    # ------------------------------------------------------------------
    def _build_icons_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 8, 6, 8)
        lay.setSpacing(12)

        # Smart Auto Add Icons bar
        auto_ic_box = QGroupBox("Auto Icons")
        auto_ic_lay = QVBoxLayout(auto_ic_box)
        auto_ic_lay.setSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.btn_auto_icons = QPushButton("Auto Add Icons")
        self.btn_auto_icons.setObjectName("PrimaryButton")
        self.btn_auto_icons.setIconSize(QSize(15, 15))
        self.btn_auto_icons.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_auto_icons.setToolTip("Scan Sinhala & English transcript words and place matching sticker icons automatically")
        self.btn_auto_icons.clicked.connect(self._on_auto_add_icons)
        row.addWidget(self.btn_auto_icons, 1)

        self.btn_clear_auto_icons = QPushButton("")
        self.btn_clear_auto_icons.setObjectName("CompactButton")
        self.btn_clear_auto_icons.setFixedWidth(32)
        self.btn_clear_auto_icons.setIconSize(QSize(14, 14))
        self.btn_clear_auto_icons.setToolTip("Clear auto-added icons")
        self.btn_clear_auto_icons.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_auto_icons.clicked.connect(lambda: self._on_clear_auto("icon"))
        row.addWidget(self.btn_clear_auto_icons)
        auto_ic_lay.addLayout(row)

        self.auto_icon_status = QLabel("Matches Sinhala & English keywords at spoken timestamps. Drag icons directly on the video!")
        self.auto_icon_status.setObjectName("MutedLabel")
        self.auto_icon_status.setWordWrap(True)
        auto_ic_lay.addWidget(self.auto_icon_status)
        lay.addWidget(auto_ic_box)

        # Visual Sticker Icon Grid (click to place at playhead)
        grid_box = QGroupBox("Sticker Icons (Click to Add at Playhead)")
        grid_v = QVBoxLayout(grid_box)
        grid_v.setSpacing(8)

        grid = QGridLayout()
        grid.setSpacing(6)
        icon_names = list(OVERLAY_ICON_META.keys())
        for idx, name in enumerate(icon_names):
            label, _cat = OVERLAY_ICON_META[name]
            btn = QPushButton(label)
            btn.setObjectName("CompactButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumHeight(36)
            btn.setIconSize(QSize(24, 24))
            p = self._icon_paths.get(name)
            if p and p.exists():
                btn.setIcon(QIcon(str(p)))
            btn.setToolTip(f"Add {label} sticker at playhead")
            btn.clicked.connect(lambda _chk=False, ic=name: self._add_icon_at_playhead(ic))
            grid.addWidget(btn, idx // 3, idx % 3)
        grid_v.addLayout(grid)

        self.btn_import_png = QPushButton("Import Custom PNG Sticker...")
        self.btn_import_png.setIconSize(QSize(14, 14))
        self.btn_import_png.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_import_png.clicked.connect(self._on_import_custom_icon)
        grid_v.addWidget(self.btn_import_png)
        lay.addWidget(grid_box)

        # Transcript Suggestions
        sug_box = QGroupBox("Matched Suggestions in Transcript")
        sug_lay = QVBoxLayout(sug_box)
        sug_lay.setSpacing(8)
        self.sug_list = QListWidget()
        self.sug_list.setWordWrap(True)
        self.sug_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sug_list.setMaximumHeight(105)
        sug_lay.addWidget(self.sug_list)

        sug_btn_row = QHBoxLayout()
        sug_btn_row.setSpacing(6)
        btn_place_spoken = QPushButton("Place at Cue")
        btn_place_spoken.setObjectName("PrimaryButton")
        btn_place_spoken.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_place_spoken.clicked.connect(lambda: self._place_selected_suggestion(use_playhead=False))
        btn_place_ph = QPushButton("Place at Playhead")
        btn_place_ph.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_place_ph.clicked.connect(lambda: self._place_selected_suggestion(use_playhead=True))
        sug_btn_row.addWidget(btn_place_spoken, 1)
        sug_btn_row.addWidget(btn_place_ph, 1)
        sug_lay.addLayout(sug_btn_row)
        lay.addWidget(sug_box)
        lay.addStretch()
        return w

    # ------------------------------------------------------------------
    # TAB 3: KEYWORDS (Sinhala/English Keyword -> Icon Mapping)
    # ------------------------------------------------------------------
    def _build_keywords_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 8, 6, 8)
        lay.setSpacing(12)

        kw_box = QGroupBox("Keyword → Icon Auto-Match Rules")
        kw_lay = QVBoxLayout(kw_box)
        kw_lay.setSpacing(8)

        hint = QLabel("When Auto Add Icons runs, any matching Sinhala or English word places its mapped sticker.")
        hint.setObjectName("MutedLabel")
        hint.setWordWrap(True)
        kw_lay.addWidget(hint)

        map_row = QHBoxLayout()
        map_row.setSpacing(6)
        self.kw_edit = QLineEdit()
        self.kw_edit.setPlaceholderText("Word (e.g. parachute / ගිනි)")
        self.icon_combo = QComboBox()
        self.icon_combo.setIconSize(QSize(18, 18))
        for icon_name, (label, _cat) in OVERLAY_ICON_META.items():
            p = self._icon_paths.get(icon_name)
            ic = QIcon(str(p)) if (p and p.exists()) else QIcon()
            self.icon_combo.addItem(ic, label, icon_name)
        btn_add_kw = QPushButton("Map")
        btn_add_kw.setObjectName("PrimaryButton")
        btn_add_kw.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add_kw.clicked.connect(self._on_add_keyword_map)
        map_row.addWidget(self.kw_edit, 1)
        map_row.addWidget(self.icon_combo)
        map_row.addWidget(btn_add_kw)
        kw_lay.addLayout(map_row)

        self.kw_list = QListWidget()
        self.kw_list.setWordWrap(True)
        self.kw_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.kw_list.setMinimumHeight(180)
        kw_lay.addWidget(self.kw_list)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        self.btn_rem_kw = QPushButton("Remove Selected")
        self.btn_rem_kw.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rem_kw.clicked.connect(self._on_remove_keyword_map)
        btn_defaults = QPushButton("Load Built-in Si/En Pack")
        btn_defaults.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_defaults.setToolTip("Add all 50+ built-in Sinhala & English keyword-to-icon mappings")
        btn_defaults.clicked.connect(self._on_load_default_keywords)
        btn_row.addWidget(self.btn_rem_kw, 1)
        btn_row.addWidget(btn_defaults, 1)
        kw_lay.addLayout(btn_row)

        lay.addWidget(kw_box)
        lay.addStretch()
        return w

    # ------------------------------------------------------------------
    # Public API & Theme Icons
    # ------------------------------------------------------------------
    def apply_theme_icons(self, is_dark: bool) -> None:
        self._is_dark = is_dark
        fg = DARK_TEXT if is_dark else LIGHT_TEXT
        self.btn_auto_fx.setIcon(svg_icon("sparkles", "#FFFFFF", 15))
        self.btn_auto_icons.setIcon(svg_icon("sparkles", "#FFFFFF", 15))
        self.btn_clear_auto_fx.setIcon(svg_icon("trash", fg, 14))
        self.btn_clear_auto_icons.setIcon(svg_icon("trash", fg, 14))
        self.btn_del_fx.setIcon(svg_icon("trash", fg, 14))
        self.btn_import_png.setIcon(svg_icon("import", fg, 14))

    def bind_project(self, project: Project) -> None:
        self._project = project
        self.refresh_all()

    def set_playhead_ms(self, pos_ms: int) -> None:
        self._playhead_ms = max(0, int(pos_ms))

    def select_effect(self, fx_id: str) -> None:
        self._selected_fx_id = fx_id
        for i in range(self.fx_list.count()):
            if self.fx_list.item(i).data(Qt.ItemDataRole.UserRole) == fx_id:
                self.fx_list.setCurrentRow(i)
                break
        self._populate_fx_editor()

    def refresh_all(self) -> None:
        self._refresh_keywords_and_suggestions()
        self._refresh_fx_list()

    # ------------------------------------------------------------------
    # Refresh & Inspector
    # ------------------------------------------------------------------
    def _refresh_keywords_and_suggestions(self) -> None:
        self.kw_list.clear()
        mapping = self.user_store.get_keyword_icons()
        for kw, ic in sorted(mapping.items()):
            label = OVERLAY_ICON_META.get(ic, (ic, ""))[0]
            item = QListWidgetItem(f"{kw}  →  {label}")
            p = self._icon_paths.get(ic)
            if p and p.exists():
                item.setIcon(QIcon(str(p)))
            item.setData(Qt.ItemDataRole.UserRole, kw)
            self.kw_list.addItem(item)

        self.sug_list.clear()
        if not self._project:
            return
        effective_map = dict(DEFAULT_KEYWORD_ICONS)
        effective_map.update(mapping)
        for s in find_icon_suggestions(self._project, effective_map):
            label = OVERLAY_ICON_META.get(s.icon_ref, (s.icon_ref, ""))[0]
            item = QListWidgetItem(
                f"[{format_timecode(s.suggested_start_ms)}] '{s.keyword}' → {label}  ({s.cue_text[:24]})"
            )
            p = self._icon_paths.get(s.icon_ref)
            if p and p.exists():
                item.setIcon(QIcon(str(p)))
            item.setData(Qt.ItemDataRole.UserRole, s)
            self.sug_list.addItem(item)

    def _refresh_fx_list(self) -> None:
        self._updating_ui = True
        try:
            self.fx_list.clear()
            if not self._project:
                return
            self._project.sort_tracks()
            sel_row = -1
            for idx, fx in enumerate(self._project.effects):
                auto_tag = " [Auto]" if fx.settings.get("auto") else ""
                if fx.kind == "icon":
                    desc = OVERLAY_ICON_META.get(fx.assetRef, (Path(fx.assetRef).stem or "icon", ""))[0]
                else:
                    desc = f"{float(fx.settings.get('strength', 1.22)):.2f}x"
                item = QListWidgetItem(
                    f"[{format_timecode(fx.startMs)} - {format_timecode(fx.endMs)}] {fx.kind.upper()} ({desc}){auto_tag}"
                )
                if fx.kind == "icon":
                    p = self._icon_paths.get(fx.assetRef)
                    if p and p.exists():
                        item.setIcon(QIcon(str(p)))
                item.setData(Qt.ItemDataRole.UserRole, fx.id)
                self.fx_list.addItem(item)
                if fx.id == self._selected_fx_id:
                    sel_row = idx
            if sel_row >= 0:
                self.fx_list.setCurrentRow(sel_row)
            elif self.fx_list.count() > 0:
                self.fx_list.setCurrentRow(0)
                self._selected_fx_id = self.fx_list.item(0).data(Qt.ItemDataRole.UserRole)
            self._populate_fx_editor()
        finally:
            self._updating_ui = False

    def _populate_fx_editor(self) -> None:
        fx = self._project.get_effect(self._selected_fx_id) if (self._project and self._selected_fx_id) else None
        has = fx is not None
        for w in (self.fx_start_spin, self.fx_end_spin, self.fx_strength_slider, self.fx_x_slider, self.fx_y_slider):
            w.setEnabled(has)
        if not fx:
            return
        self.fx_start_spin.setValue(fx.startMs)
        self.fx_end_spin.setValue(fx.endMs)
        is_icon = fx.kind == "icon"
        self.fx_strength_slider.setEnabled(not is_icon)
        sv = int(round(float(fx.settings.get("strength", 1.22)) * 100))
        self.fx_strength_slider.setValue(max(105, min(180, sv)))
        self.fx_strength_lbl.setText(f"{sv / 100.0:.2f}x")
        xv = int(round(float(fx.settings.get("xNorm", 0.82 if is_icon else 0.5)) * 100))
        yv = int(round(float(fx.settings.get("yNorm", 0.22 if is_icon else 0.5)) * 100))
        self.fx_x_slider.setValue(max(8, min(92, xv)))
        self.fx_y_slider.setValue(max(8, min(92, yv)))
        self.fx_x_lbl.setText(f"{xv}%")
        self.fx_y_lbl.setText(f"{yv}%")

    # ------------------------------------------------------------------
    # Actions: Auto Effects, Auto Icons, Manual Add, Keywords
    # ------------------------------------------------------------------
    def _on_auto_add_effects(self) -> None:
        if not self._project:
            return
        intensity = str(self.intensity_combo.currentData() or "balanced")
        added = auto_add_effects(self._project, intensity=intensity)
        if added:
            self._selected_fx_id = added[0].id
            msg = f"Added {len(added)} {intensity} effects! (Ctrl+Z to undo)"
            self.auto_fx_status.setText(msg)
            self._refresh_fx_list()
            self.project_modified.emit()
            self.status_message.emit(msg)
        else:
            msg = "No free timeline slots found — import a video or clear existing auto effects first."
            self.auto_fx_status.setText(msg)
            self.status_message.emit(msg)

    def _on_auto_add_icons(self) -> None:
        if not self._project:
            return
        added = auto_add_icons(self._project, keyword_map=self.user_store.get_keyword_icons())
        if added:
            self._selected_fx_id = added[0].id
            preview_pairs = [
                f"'{fx.settings.get('label', '')}'→{OVERLAY_ICON_META.get(fx.assetRef, (fx.assetRef, ''))[0]}"
                for fx in added[:4]
            ]
            suffix = " ..." if len(added) > 4 else ""
            msg = f"Placed {len(added)} matched icons: {', '.join(preview_pairs)}{suffix}"
            self.auto_icon_status.setText(msg)
            self._refresh_fx_list()
            self.project_modified.emit()
            self.seek_requested.emit(added[0].startMs + 250)
            self.status_message.emit(msg)
        else:
            msg = "No matching words found in captions — generate captions first or map custom words in Keywords tab."
            self.auto_icon_status.setText(msg)
            self.status_message.emit(msg)

    def _on_clear_auto(self, mode: str) -> None:
        if not self._project:
            return
        removed = clear_auto_effects(self._project, mode=mode)
        if removed > 0:
            self._refresh_fx_list()
            self.project_modified.emit()
            if mode == "fx":
                self.auto_fx_status.setText(f"Cleared {removed} auto effects.")
            else:
                self.auto_icon_status.setText(f"Cleared {removed} auto icons.")

    def _add_timed_effect(self, kind: str) -> None:
        if not self._project:
            return
        defaults = {k: (dur, strength) for k, _n, _d, dur, strength in PRO_EFFECT_CATALOG}
        base_dur, base_str = defaults.get(kind, (1400, 1.22))
        s = self._playhead_ms
        e = s + base_dur
        if self._project.sourceDurationMs > 0:
            e = min(e, self._project.sourceDurationMs)
        fx = EffectItem(
            id=new_id("fx"),
            kind=kind,
            startMs=s,
            endMs=max(s + 250, e),
            settings={
                "strength": base_str,
                "xNorm": 0.5,
                "yNorm": 0.48,
                "label": kind.title(),
            },
        )
        self._project.effects.append(fx)
        self._selected_fx_id = fx.id
        self._refresh_fx_list()
        self.project_modified.emit()

    def _add_icon_at_playhead(self, icon_ref: str) -> None:
        if not self._project:
            return
        s = self._playhead_ms
        e = s + 1600
        if self._project.sourceDurationMs > 0:
            e = min(e, self._project.sourceDurationMs)
        fx = EffectItem(
            id=new_id("fx"),
            kind="icon",
            startMs=s,
            endMs=max(s + 300, e),
            assetRef=icon_ref,
            settings={"xNorm": 0.82, "yNorm": 0.22, "scale": 0.18, "label": icon_ref},
        )
        self._project.effects.append(fx)
        self._selected_fx_id = fx.id
        self._refresh_fx_list()
        self.project_modified.emit()

    def _on_import_custom_icon(self) -> None:
        if not self._project:
            return
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Import Custom PNG / Sticker Icon",
            "",
            "Images (*.png *.webp *.jpg *.jpeg);;All Files (*.*)",
        )
        if not path_str:
            return
        src = Path(path_str)
        dest_dir = get_icons_dir() / "custom"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / src.name
        try:
            shutil.copy2(src, dest)
            asset_ref = str(dest)
        except Exception:
            asset_ref = str(src)
        self._add_icon_at_playhead(asset_ref)

    def _on_add_keyword_map(self) -> None:
        kw = self.kw_edit.text().strip()
        ic = str(self.icon_combo.currentData() or "fire")
        if not kw:
            return
        self.user_store.set_keyword_icon(kw, ic)
        self.kw_edit.clear()
        self._refresh_keywords_and_suggestions()

    def _on_remove_keyword_map(self) -> None:
        item = self.kw_list.currentItem()
        if not item:
            return
        self.user_store.remove_keyword_icon(str(item.data(Qt.ItemDataRole.UserRole)))
        self._refresh_keywords_and_suggestions()

    def _on_load_default_keywords(self) -> None:
        for kw, ic in DEFAULT_KEYWORD_ICONS.items():
            self.user_store.set_keyword_icon(kw, ic)
        self._refresh_keywords_and_suggestions()

    def _place_selected_suggestion(self, use_playhead: bool) -> None:
        if not self._project:
            return
        item = self.sug_list.currentItem()
        if not item:
            return
        sug = item.data(Qt.ItemDataRole.UserRole)
        start = self._playhead_ms if use_playhead else sug.suggested_start_ms
        end = start + 1500
        if self._project.sourceDurationMs > 0:
            end = min(end, self._project.sourceDurationMs)
        fx = EffectItem(
            id=new_id("fx"),
            kind="icon",
            startMs=start,
            endMs=max(start + 300, end),
            assetRef=sug.icon_ref,
            settings={"xNorm": 0.82, "yNorm": 0.22, "scale": 0.18, "label": sug.keyword},
        )
        self._project.effects.append(fx)
        self._selected_fx_id = fx.id
        self._refresh_fx_list()
        self.project_modified.emit()

    def _on_fx_selected(self, current: Optional[QListWidgetItem], _prev) -> None:
        if self._updating_ui or not current or not self._project:
            return
        fid = str(current.data(Qt.ItemDataRole.UserRole))
        self._selected_fx_id = fid
        self._updating_ui = True
        try:
            self._populate_fx_editor()
        finally:
            self._updating_ui = False
        fx = self._project.get_effect(fid)
        if fx:
            self.seek_requested.emit(fx.startMs)

    def _on_fx_field_changed(self) -> None:
        if self._updating_ui or not self._project or not self._selected_fx_id:
            return
        fx = self._project.get_effect(self._selected_fx_id)
        if not fx:
            return
        s = self.fx_start_spin.value()
        e = max(s + 150, self.fx_end_spin.value())
        fx.startMs = s
        fx.endMs = e
        self._refresh_fx_list()
        self.project_modified.emit()

    def _on_fx_slider_changed(self) -> None:
        if self._updating_ui or not self._project or not self._selected_fx_id:
            return
        fx = self._project.get_effect(self._selected_fx_id)
        if not fx:
            return
        sv = self.fx_strength_slider.value() / 100.0
        xv = self.fx_x_slider.value() / 100.0
        yv = self.fx_y_slider.value() / 100.0
        self.fx_strength_lbl.setText(f"{sv:.2f}x")
        self.fx_x_lbl.setText(f"{int(round(xv * 100))}%")
        self.fx_y_lbl.setText(f"{int(round(yv * 100))}%")
        fx.settings["strength"] = round(sv, 2)
        fx.settings["xNorm"] = round(xv, 2)
        fx.settings["yNorm"] = round(yv, 2)
        self.project_modified.emit()

    def _on_delete_fx(self) -> None:
        if not self._project or not self._selected_fx_id:
            return
        self._project.effects = [fx for fx in self._project.effects if fx.id != self._selected_fx_id]
        self._selected_fx_id = None
        self._refresh_fx_list()
        self.project_modified.emit()
