"""Effects & Icons panel: editable keyword-to-icon suggestions + manually timed Zoom/Pop effects."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from cuclip.brand import ensure_overlay_icons
from cuclip.config import get_icons_dir
from cuclip.project.models import EffectItem, Project, new_id
from cuclip.project.user_store import UserStore
from cuclip.timeline.controller import find_icon_suggestions
from cuclip.ui.preview_widget import format_timecode


class EffectsPanel(QWidget):
    """Manages editable keyword-to-icon suggestions and frame-accurate Zoom/Pop effects."""

    project_modified = Signal()
    seek_requested = Signal(int)

    def __init__(self, user_store: UserStore, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.user_store = user_store
        self._project: Optional[Project] = None
        self._playhead_ms: int = 0
        self._selected_fx_id: Optional[str] = None
        self._updating_ui = False

        self._available_icons = sorted(ensure_overlay_icons(get_icons_dir()).keys())
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 8)
        root.setSpacing(14)

        # --- Keyword-to-Icon Suggestions ---
        sug_box = QGroupBox("Keyword-to-Icon Suggestions (e.g. parachute)")
        sug_lay = QVBoxLayout(sug_box)
        self.sug_list = QListWidget()
        self.sug_list.setWordWrap(True)
        self.sug_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sug_list.setMaximumHeight(96)
        sug_lay.addWidget(self.sug_list)

        sug_btn_row = QHBoxLayout()
        btn_place_spoken = QPushButton("Place at Spoken Cue")
        btn_place_spoken.setObjectName("PrimaryButton")
        btn_place_spoken.clicked.connect(lambda: self._place_selected_suggestion(use_playhead=False))
        btn_place_ph = QPushButton("Place at Playhead")
        btn_place_ph.clicked.connect(lambda: self._place_selected_suggestion(use_playhead=True))
        sug_btn_row.addWidget(btn_place_spoken)
        sug_btn_row.addWidget(btn_place_ph)
        sug_lay.addLayout(sug_btn_row)

        # Editable keyword -> icon mapping
        map_row = QHBoxLayout()
        self.kw_edit = QLineEdit()
        self.kw_edit.setPlaceholderText("Keyword (e.g. parachute)")
        self.icon_combo = QComboBox()
        for icon_name in self._available_icons:
            self.icon_combo.addItem(icon_name, icon_name)
        btn_add_kw = QPushButton("Map")
        btn_add_kw.clicked.connect(self._on_add_keyword_map)
        map_row.addWidget(self.kw_edit, 1)
        map_row.addWidget(self.icon_combo)
        map_row.addWidget(btn_add_kw)
        sug_lay.addLayout(map_row)

        self.kw_list = QListWidget()
        self.kw_list.setWordWrap(True)
        self.kw_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.kw_list.setMaximumHeight(76)
        sug_lay.addWidget(self.kw_list)
        btn_rem_kw = QPushButton("Remove Selected Keyword Mapping")
        btn_rem_kw.clicked.connect(self._on_remove_keyword_map)
        sug_lay.addWidget(btn_rem_kw)
        root.addWidget(sug_box)

        # --- Manual Timed Zoom / Pop / Icon Effects ---
        add_box = QGroupBox("Add Timed Effect at Playhead (Frame-Accurate)")
        add_lay = QHBoxLayout(add_box)
        btn_add_zoom = QPushButton("+ Zoom")
        btn_add_zoom.setObjectName("PrimaryButton")
        btn_add_zoom.clicked.connect(lambda: self._add_timed_effect("zoom"))
        btn_add_pop = QPushButton("+ Pop")
        btn_add_pop.clicked.connect(lambda: self._add_timed_effect("pop"))
        btn_add_icon = QPushButton("+ Icon")
        btn_add_icon.clicked.connect(lambda: self._add_timed_effect("icon"))
        add_lay.addWidget(btn_add_zoom)
        add_lay.addWidget(btn_add_pop)
        add_lay.addWidget(btn_add_icon)
        root.addWidget(add_box)

        # Active effects list + inspector
        fx_box = QGroupBox("Timeline Effects")
        fx_lay = QVBoxLayout(fx_box)
        self.fx_list = QListWidget()
        self.fx_list.setWordWrap(True)
        self.fx_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.fx_list.setMaximumHeight(110)
        self.fx_list.currentItemChanged.connect(self._on_fx_selected)
        fx_lay.addWidget(self.fx_list)

        form = QFormLayout()
        t_row = QHBoxLayout()
        self.fx_start_spin = QSpinBox()
        self.fx_start_spin.setRange(0, 3_600_000)
        self.fx_start_spin.setSingleStep(100)
        self.fx_start_spin.setSuffix(" ms")
        self.fx_start_spin.valueChanged.connect(self._on_fx_field_changed)
        t_row.addWidget(self.fx_start_spin)

        self.fx_end_spin = QSpinBox()
        self.fx_end_spin.setRange(100, 3_600_000)
        self.fx_end_spin.setSingleStep(100)
        self.fx_end_spin.setSuffix(" ms")
        self.fx_end_spin.valueChanged.connect(self._on_fx_field_changed)
        t_row.addWidget(self.fx_end_spin)
        form.addRow("Start / End:", t_row)

        self.fx_strength_spin = QDoubleSpinBox()
        self.fx_strength_spin.setRange(1.05, 1.85)
        self.fx_strength_spin.setSingleStep(0.05)
        self.fx_strength_spin.setValue(1.25)
        self.fx_strength_spin.valueChanged.connect(self._on_fx_field_changed)
        form.addRow("Zoom/Pop Strength:", self.fx_strength_spin)

        pos_row = QHBoxLayout()
        self.fx_x_spin = QDoubleSpinBox()
        self.fx_x_spin.setRange(0.1, 0.9)
        self.fx_x_spin.setSingleStep(0.05)
        self.fx_x_spin.setValue(0.82)
        self.fx_x_spin.valueChanged.connect(self._on_fx_field_changed)
        self.fx_y_spin = QDoubleSpinBox()
        self.fx_y_spin.setRange(0.1, 0.9)
        self.fx_y_spin.setSingleStep(0.05)
        self.fx_y_spin.setValue(0.22)
        self.fx_y_spin.valueChanged.connect(self._on_fx_field_changed)
        pos_row.addWidget(QLabel("X:"))
        pos_row.addWidget(self.fx_x_spin)
        pos_row.addWidget(QLabel("Y:"))
        pos_row.addWidget(self.fx_y_spin)
        form.addRow("Position / Focus:", pos_row)
        fx_lay.addLayout(form)

        btn_del_fx = QPushButton("Delete Selected Effect")
        btn_del_fx.clicked.connect(self._on_delete_fx)
        fx_lay.addWidget(btn_del_fx)
        root.addWidget(fx_box, 1)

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

    def _refresh_keywords_and_suggestions(self) -> None:
        self.kw_list.clear()
        mapping = self.user_store.get_keyword_icons()
        for kw, ic in sorted(mapping.items()):
            item = QListWidgetItem(f"{kw}  ->  {ic}")
            item.setData(Qt.ItemDataRole.UserRole, kw)
            self.kw_list.addItem(item)

        self.sug_list.clear()
        if not self._project:
            return
        for s in find_icon_suggestions(self._project, mapping):
            item = QListWidgetItem(
                f"[{format_timecode(s.suggested_start_ms)}] '{s.keyword}' -> icon:{s.icon_ref}  ({s.cue_text[:28]})"
            )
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
                desc = fx.assetRef if fx.kind == "icon" else f"{fx.settings.get('strength', 1.22):.2f}x"
                item = QListWidgetItem(
                    f"[{format_timecode(fx.startMs)} - {format_timecode(fx.endMs)}] {fx.kind.upper()} ({desc})"
                )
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
        for w in (self.fx_start_spin, self.fx_end_spin, self.fx_strength_spin, self.fx_x_spin, self.fx_y_spin):
            w.setEnabled(has)
        if not fx:
            return
        self.fx_start_spin.setValue(fx.startMs)
        self.fx_end_spin.setValue(fx.endMs)
        self.fx_strength_spin.setEnabled(fx.kind in ("zoom", "pop"))
        self.fx_strength_spin.setValue(float(fx.settings.get("strength", 1.22)))
        self.fx_x_spin.setValue(float(fx.settings.get("xNorm", 0.82 if fx.kind == "icon" else 0.5)))
        self.fx_y_spin.setValue(float(fx.settings.get("yNorm", 0.22 if fx.kind == "icon" else 0.5)))

    def _on_add_keyword_map(self) -> None:
        kw = self.kw_edit.text().strip()
        ic = str(self.icon_combo.currentData() or "parachute")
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

    def _place_selected_suggestion(self, use_playhead: bool) -> None:
        if not self._project:
            return
        item = self.sug_list.currentItem()
        if not item:
            return
        s = item.data(Qt.ItemDataRole.UserRole)
        start = self._playhead_ms if use_playhead else s.suggested_start_ms
        fx = EffectItem(
            id=new_id("fx"),
            kind="icon",
            startMs=start,
            endMs=start + s.suggested_duration_ms,
            assetRef=s.icon_ref,
            settings={"xNorm": 0.82, "yNorm": 0.22, "scale": 0.18, "keyword": s.keyword},
        )
        self._project.effects.append(fx)
        self._selected_fx_id = fx.id
        self._refresh_fx_list()
        self.seek_requested.emit(start)
        self.project_modified.emit()

    def _add_timed_effect(self, kind: str) -> None:
        if not self._project:
            return
        start = self._playhead_ms
        if kind == "icon":
            ic = str(self.icon_combo.currentData() or "parachute")
            fx = EffectItem(
                id=new_id("fx"),
                kind="icon",
                startMs=start,
                endMs=start + 1500,
                assetRef=ic,
                settings={"xNorm": 0.82, "yNorm": 0.22, "scale": 0.18},
            )
        elif kind == "pop":
            fx = EffectItem(
                id=new_id("fx"),
                kind="pop",
                startMs=start,
                endMs=start + 650,
                assetRef="",
                settings={"strength": 1.18, "xNorm": 0.5, "yNorm": 0.5, "label": "Pop"},
            )
        else:
            fx = EffectItem(
                id=new_id("fx"),
                kind="zoom",
                startMs=start,
                endMs=start + 1800,
                assetRef="",
                settings={"strength": 1.28, "xNorm": 0.5, "yNorm": 0.5, "label": "Zoom"},
            )
        self._project.effects.append(fx)
        self._selected_fx_id = fx.id
        self._refresh_fx_list()
        self.project_modified.emit()

    def _on_fx_selected(self, current: Optional[QListWidgetItem], _prev) -> None:
        if self._updating_ui or current is None:
            return
        self._selected_fx_id = str(current.data(Qt.ItemDataRole.UserRole))
        self._updating_ui = True
        try:
            self._populate_fx_editor()
        finally:
            self._updating_ui = False
        if self._project:
            fx = self._project.get_effect(self._selected_fx_id)
            if fx:
                self.seek_requested.emit(fx.startMs)

    def _on_fx_field_changed(self) -> None:
        if self._updating_ui or not self._project or not self._selected_fx_id:
            return
        fx = self._project.get_effect(self._selected_fx_id)
        if not fx:
            return
        fx.startMs = self.fx_start_spin.value()
        fx.endMs = max(fx.startMs + 150, self.fx_end_spin.value())
        fx.settings["strength"] = float(self.fx_strength_spin.value())
        fx.settings["xNorm"] = float(self.fx_x_spin.value())
        fx.settings["yNorm"] = float(self.fx_y_spin.value())
        self._refresh_fx_list()
        self.project_modified.emit()

    def _on_delete_fx(self) -> None:
        if not self._project or not self._selected_fx_id:
            return
        self._project.effects = [e for e in self._project.effects if e.id != self._selected_fx_id]
        self._selected_fx_id = None
        self._refresh_fx_list()
        self.project_modified.emit()
