"""Multi-track shared-playhead timeline (Source Video, Captions, Icons/Effects, Narration Waveforms)."""

from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from cuclip.brand import (
    DARK_BASE,
    DARK_BORDER,
    DARK_MUTED,
    DARK_PANEL,
    DARK_TEXT,
    LIGHT_BASE,
    LIGHT_BORDER,
    LIGHT_MUTED,
    LIGHT_PANEL,
    LIGHT_TEXT,
    LOGO_COPPER,
    UI_ACCENT,
    WAVEFORM_TEAL,
)
from cuclip.project.models import Project
from cuclip.timeline.controller import move_voice_clip, resize_cue
from cuclip.ui.icons import svg_icon


class TimelineCanvas(QWidget):
    """Interactive timeline surface with shared playhead, cue start/end drag handles, and voice/effect dragging."""

    seek_requested = Signal(int)
    cue_selected = Signal(str)
    voice_selected = Signal(str)
    effect_selected = Signal(str)
    timeline_edited = Signal()

    HEADER_W = 104
    RULER_H = 22
    TRACK_H = 30
    TRACK_GAP = 4

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._project: Optional[Project] = None
        self._theme: str = "dark"
        self._playhead_ms: int = 0
        self._px_per_sec: float = 54.0
        self._waveforms: Dict[str, List[float]] = {}

        self._selected_cue_id: Optional[str] = None
        self._selected_voice_id: Optional[str] = None
        self._selected_effect_id: Optional[str] = None

        # Drag state
        self._drag_mode: Optional[str] = None  # playhead | cue_left | cue_right | voice_move | fx_move | fx_left | fx_right
        self._drag_item_id: Optional[str] = None
        self._drag_offset_ms: int = 0

        self.setMouseTracking(True)
        self.setMinimumHeight(self.RULER_H + 4 * (self.TRACK_H + self.TRACK_GAP) + 12)

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self.update()

    def set_project(self, project: Optional[Project]) -> None:
        self._project = project
        self._update_width()
        self.update()

    def set_playhead_ms(self, pos_ms: int) -> None:
        self._playhead_ms = max(0, int(pos_ms))
        self.update()

    def set_waveform(self, key: str, peaks: List[float]) -> None:
        self._waveforms[key] = peaks
        self.update()

    def set_selected_cue(self, cue_id: Optional[str]) -> None:
        self._selected_cue_id = cue_id
        self.update()

    def set_selected_voice(self, clip_id: Optional[str]) -> None:
        self._selected_voice_id = clip_id
        self.update()

    def set_selected_effect(self, fx_id: Optional[str]) -> None:
        self._selected_effect_id = fx_id
        self.update()

    def set_zoom(self, px_per_sec: float) -> None:
        self._px_per_sec = max(16.0, min(220.0, px_per_sec))
        self._update_width()
        self.update()

    def zoom_level(self) -> float:
        return self._px_per_sec

    def _duration_ms(self) -> int:
        dur = self._project.sourceDurationMs if self._project else 0
        if self._project:
            for c in self._project.cues:
                dur = max(dur, c.endMs)
            for v in self._project.voiceClips:
                dur = max(dur, v.endMs)
            for e in self._project.effects:
                dur = max(dur, e.endMs)
        return max(10_000, dur)

    def _update_width(self) -> None:
        sec = self._duration_ms() / 1000.0
        needed = int(self.HEADER_W + sec * self._px_per_sec + 120)
        self.setMinimumWidth(max(720, needed))

    def _ms_to_x(self, ms: int) -> float:
        return self.HEADER_W + (ms / 1000.0) * self._px_per_sec

    def _x_to_ms(self, x: float) -> int:
        raw = ((x - self.HEADER_W) / self._px_per_sec) * 1000.0
        return max(0, int(round(raw)))

    def _track_y(self, idx: int) -> float:
        return self.RULER_H + 4 + idx * (self.TRACK_H + self.TRACK_GAP)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        is_dark = self._theme != "light"
        bg = QColor(DARK_BASE if is_dark else LIGHT_BASE)
        panel = QColor(DARK_PANEL if is_dark else LIGHT_PANEL)
        border = QColor(DARK_BORDER if is_dark else LIGHT_BORDER)
        text = QColor(DARK_TEXT if is_dark else LIGHT_TEXT)
        muted = QColor(DARK_MUTED if is_dark else LIGHT_MUTED)
        track_bg = QColor("#1D2024" if is_dark else "#EAE8E1")

        w = self.width()
        h = self.height()
        p.fillRect(0, 0, w, h, bg)

        # Ruler
        p.fillRect(0, 0, w, self.RULER_H, panel)
        p.setPen(border)
        p.drawLine(0, self.RULER_H, w, self.RULER_H)

        # Ruler ticks
        dur_ms = self._duration_ms()
        step_sec = 1 if self._px_per_sec >= 60 else (2 if self._px_per_sec >= 28 else 5)
        p.setFont(QFont("Segoe UI", 9))
        for sec in range(0, int(dur_ms // 1000) + step_sec + 1, step_sec):
            x = self._ms_to_x(sec * 1000)
            if x > w:
                break
            p.setPen(border)
            p.drawLine(int(x), self.RULER_H - 9, int(x), self.RULER_H)
            p.setPen(muted)
            lbl = f"{sec // 60:02d}:{sec % 60:02d}"
            p.drawText(int(x) + 3, self.RULER_H - 9, lbl)

        labels = ["Video / Audio", "Captions", "Icons / FX", "Narration"]
        for i, lbl in enumerate(labels):
            ty = self._track_y(i)
            p.fillRect(QRectF(0, ty, self.HEADER_W, self.TRACK_H), panel)
            p.fillRect(QRectF(self.HEADER_W, ty, w - self.HEADER_W, self.TRACK_H), track_bg)
            p.setPen(border)
            p.drawRect(QRectF(0, ty, self.HEADER_W, self.TRACK_H))
            p.setPen(text)
            p.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
            p.drawText(QRectF(8, ty, self.HEADER_W - 12, self.TRACK_H), Qt.AlignmentFlag.AlignVCenter, lbl)

        if self._project is not None:
            self._paint_source_track(p, self._track_y(0))
            self._paint_captions_track(p, self._track_y(1), is_dark)
            self._paint_effects_track(p, self._track_y(2), is_dark)
            self._paint_narration_track(p, self._track_y(3), is_dark)

        # Shared playhead line spanning all tracks with soft rounded pill handle
        px = self._ms_to_x(self._playhead_ms)
        p.setPen(QPen(QColor(UI_ACCENT), 2.2))
        p.drawLine(int(px), 10, int(px), h)
        p.setBrush(QColor(UI_ACCENT))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(px - 6, 1, 12, 12), 5, 5)

    def _paint_waveform_inside(self, p: QPainter, rect: QRectF, peaks: List[float], color: QColor) -> None:
        if not peaks or rect.width() < 4:
            return
        p.setPen(QPen(color, 1.4))
        mid_y = rect.center().y()
        max_amp = (rect.height() - 8) / 2.0
        n = len(peaks)
        step_x = rect.width() / max(1, n)
        for i, amp in enumerate(peaks):
            x = rect.left() + i * step_x
            h = max(1.5, amp * max_amp)
            p.drawLine(int(x), int(mid_y - h), int(x), int(mid_y + h))

    def _paint_source_track(self, p: QPainter, ty: float) -> None:
        if not self._project or self._project.sourceDurationMs <= 0:
            return
        x0 = self._ms_to_x(0)
        x1 = self._ms_to_x(self._project.sourceDurationMs)
        rect = QRectF(x0, ty + 3, max(8.0, x1 - x0), self.TRACK_H - 6)
        p.setBrush(QColor("#2B3538"))
        p.setPen(QPen(QColor(WAVEFORM_TEAL), 1))
        p.drawRoundedRect(rect, 8, 8)

        peaks = self._waveforms.get("source")
        if peaks:
            self._paint_waveform_inside(p, rect, peaks, QColor(WAVEFORM_TEAL))

    def _paint_captions_track(self, p: QPainter, ty: float, is_dark: bool) -> None:
        assert self._project is not None
        p.setFont(QFont("Nirmala UI", 9))
        for cue in self._project.cues:
            x0 = self._ms_to_x(cue.startMs)
            x1 = self._ms_to_x(cue.endMs)
            rect = QRectF(x0, ty + 3, max(12.0, x1 - x0), self.TRACK_H - 6)
            selected = cue.id == self._selected_cue_id
            if selected:
                fill = QColor(UI_ACCENT)
                fg = QColor("#FFFFFF")
            elif cue.linkedVoiceId:
                fill = QColor("#365954" if is_dark else "#CDE5E0")
                fg = QColor("#FFFFFF" if is_dark else "#17191C")
            else:
                fill = QColor("#363B44" if is_dark else "#DCD9D0")
                fg = QColor("#F5F3EF" if is_dark else "#25282C")

            p.setBrush(fill)
            p.setPen(QPen(QColor(LOGO_COPPER if selected else "#505662"), 1.2))
            p.drawRoundedRect(rect, 8, 8)

            # Edge drag handles (soft rounded pills)
            p.setBrush(QColor("#FFFFFF" if selected else LOGO_COPPER))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(rect.left() + 1, rect.top() + 4, 4, rect.height() - 8), 2, 2)
            p.drawRoundedRect(QRectF(rect.right() - 5, rect.top() + 4, 4, rect.height() - 8), 2, 2)

            p.setPen(fg)
            p.drawText(rect.adjusted(6, 0, -6, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, cue.text)

    def _paint_effects_track(self, p: QPainter, ty: float, is_dark: bool) -> None:
        assert self._project is not None
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        for fx in self._project.effects:
            x0 = self._ms_to_x(fx.startMs)
            x1 = self._ms_to_x(fx.endMs)
            rect = QRectF(x0, ty + 4, max(14.0, x1 - x0), self.TRACK_H - 8)
            selected = fx.id == self._selected_effect_id
            base_col = QColor(UI_ACCENT if selected else ("#6B4C35" if fx.kind == "icon" else "#4C446B"))
            p.setBrush(base_col)
            p.setPen(QPen(QColor("#FFFFFF" if selected else "#8A6D55"), 1.2))
            p.drawRoundedRect(rect, 8, 8)
            p.setPen(QColor("#FFFFFF"))
            label = f"{fx.kind.upper()}: {fx.assetRef or fx.settings.get('label', '')}".strip(": ")
            p.drawText(rect.adjusted(6, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter, label)

    def _paint_narration_track(self, p: QPainter, ty: float, is_dark: bool) -> None:
        assert self._project is not None
        p.setFont(QFont("Nirmala UI", 8))
        for vc in self._project.voiceClips:
            x0 = self._ms_to_x(vc.startMs)
            x1 = self._ms_to_x(vc.endMs)
            rect = QRectF(x0, ty + 3, max(14.0, x1 - x0), self.TRACK_H - 6)
            selected = vc.id == self._selected_voice_id
            p.setBrush(QColor("#1F3834" if is_dark else "#D6ECE8"))
            p.setPen(QPen(QColor(UI_ACCENT if selected else WAVEFORM_TEAL), 2 if selected else 1.2))
            p.drawRoundedRect(rect, 8, 8)

            peaks = self._waveforms.get(vc.id)
            if peaks:
                self._paint_waveform_inside(p, rect, peaks, QColor(WAVEFORM_TEAL))

            p.setPen(QColor("#F5F3EF" if is_dark else "#17191C"))
            lbl = vc.script[:26] if vc.script else vc.type.upper()
            p.drawText(rect.adjusted(5, 1, -4, -1), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft, lbl)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        x = event.position().x()
        y = event.position().y()
        if x < self.HEADER_W:
            return

        click_ms = self._x_to_ms(x)
        # Ruler or Video track -> scrub playhead
        if y < self._track_y(1) or self._project is None:
            self._drag_mode = "playhead"
            self.seek_requested.emit(click_ms)
            return

        # Captions track
        y_cap = self._track_y(1)
        if y_cap <= y <= y_cap + self.TRACK_H:
            for cue in self._project.cues:
                x0 = self._ms_to_x(cue.startMs)
                x1 = self._ms_to_x(cue.endMs)
                if x0 - 4 <= x <= x1 + 4:
                    self._selected_cue_id = cue.id
                    self.cue_selected.emit(cue.id)
                    if abs(x - x0) <= 7:
                        self._drag_mode = "cue_left"
                        self._drag_item_id = cue.id
                    elif abs(x - x1) <= 7:
                        self._drag_mode = "cue_right"
                        self._drag_item_id = cue.id
                    else:
                        self._drag_mode = "playhead"
                        self.seek_requested.emit(cue.startMs)
                    self.update()
                    return

        # Effects track
        y_fx = self._track_y(2)
        if y_fx <= y <= y_fx + self.TRACK_H:
            for fx in self._project.effects:
                x0 = self._ms_to_x(fx.startMs)
                x1 = self._ms_to_x(fx.endMs)
                if x0 - 4 <= x <= x1 + 4:
                    self._selected_effect_id = fx.id
                    self.effect_selected.emit(fx.id)
                    if abs(x - x0) <= 7:
                        self._drag_mode = "fx_left"
                    elif abs(x - x1) <= 7:
                        self._drag_mode = "fx_right"
                    else:
                        self._drag_mode = "fx_move"
                        self._drag_offset_ms = click_ms - fx.startMs
                    self._drag_item_id = fx.id
                    self.update()
                    return

        # Narration track (drag to reposition clip + linked subtitles!)
        y_vo = self._track_y(3)
        if y_vo <= y <= y_vo + self.TRACK_H:
            for vc in self._project.voiceClips:
                x0 = self._ms_to_x(vc.startMs)
                x1 = self._ms_to_x(vc.endMs)
                if x0 <= x <= x1:
                    self._selected_voice_id = vc.id
                    self.voice_selected.emit(vc.id)
                    self._drag_mode = "voice_move"
                    self._drag_item_id = vc.id
                    self._drag_offset_ms = click_ms - vc.startMs
                    self.update()
                    return

        # Empty area -> scrub playhead
        self._drag_mode = "playhead"
        self.seek_requested.emit(click_ms)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_mode is None or self._project is None:
            return
        ms = self._x_to_ms(event.position().x())

        if self._drag_mode == "playhead":
            self.seek_requested.emit(ms)
        elif self._drag_mode == "cue_left" and self._drag_item_id:
            cue = self._project.get_cue(self._drag_item_id)
            if cue:
                resize_cue(self._project, cue.id, min(ms, cue.endMs - 100), cue.endMs)
                self.update()
                self.timeline_edited.emit()
        elif self._drag_mode == "cue_right" and self._drag_item_id:
            cue = self._project.get_cue(self._drag_item_id)
            if cue:
                resize_cue(self._project, cue.id, cue.startMs, max(ms, cue.startMs + 100))
                self.update()
                self.timeline_edited.emit()
        elif self._drag_mode == "voice_move" and self._drag_item_id:
            new_start = max(0, ms - self._drag_offset_ms)
            if move_voice_clip(self._project, self._drag_item_id, new_start):
                self.update()
                self.timeline_edited.emit()
        elif self._drag_mode in ("fx_move", "fx_left", "fx_right") and self._drag_item_id:
            fx = self._project.get_effect(self._drag_item_id)
            if fx:
                dur = max(150, fx.endMs - fx.startMs)
                if self._drag_mode == "fx_move":
                    fx.startMs = max(0, ms - self._drag_offset_ms)
                    fx.endMs = fx.startMs + dur
                elif self._drag_mode == "fx_left":
                    fx.startMs = max(0, min(ms, fx.endMs - 150))
                elif self._drag_mode == "fx_right":
                    fx.endMs = max(fx.startMs + 150, ms)
                self._project.sort_tracks()
                self.update()
                self.timeline_edited.emit()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_mode is not None:
            self._drag_mode = None
            self._drag_item_id = None
            self.timeline_edited.emit()
        super().mouseReleaseEvent(event)


class TimelineWidget(QWidget):
    """Scrollable multi-track timeline container with zoom controls."""

    seek_requested = Signal(int)
    cue_selected = Signal(str)
    voice_selected = Signal(str)
    effect_selected = Signal(str)
    timeline_edited = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(4)

        bar = QHBoxLayout()
        lbl = QLabel("Timeline (Shared Playhead • Drag cue edges to trim • Drag narration to move with linked captions)")
        lbl.setObjectName("MutedLabel")
        bar.addWidget(lbl)
        bar.addStretch()

        self.btn_zout = QPushButton("Zoom -")
        self.btn_zout.setObjectName("CompactButton")
        self.btn_zout.setMinimumWidth(86)
        self.btn_zout.setIconSize(QSize(14, 14))
        self.btn_zout.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zout.clicked.connect(lambda: self.canvas.set_zoom(self.canvas.zoom_level() * 0.78))
        bar.addWidget(self.btn_zout)

        self.btn_zin = QPushButton("Zoom +")
        self.btn_zin.setObjectName("CompactButton")
        self.btn_zin.setMinimumWidth(86)
        self.btn_zin.setIconSize(QSize(14, 14))
        self.btn_zin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zin.clicked.connect(lambda: self.canvas.set_zoom(self.canvas.zoom_level() * 1.28))
        bar.addWidget(self.btn_zin)
        layout.addLayout(bar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.canvas = TimelineCanvas(self)
        self.canvas.seek_requested.connect(self.seek_requested.emit)
        self.canvas.cue_selected.connect(self.cue_selected.emit)
        self.canvas.voice_selected.connect(self.voice_selected.emit)
        self.canvas.effect_selected.connect(self.effect_selected.emit)
        self.canvas.timeline_edited.connect(self.timeline_edited.emit)
        self.scroll.setWidget(self.canvas)
        layout.addWidget(self.scroll, 1)

    def apply_theme_icons(self, is_dark: bool) -> None:
        fg = DARK_TEXT if is_dark else LIGHT_TEXT
        self.btn_zout.setIcon(svg_icon("zoom_out", fg, 14))
        self.btn_zin.setIcon(svg_icon("zoom_in", fg, 14))
