"""Multi-track shared-playhead timeline with video thumbnail strip, CapCut mini-toolbar, hover highlights, and drag tooltips."""

from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPainterPath, QPen, QPixmap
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
from cuclip.timeline.controller import move_cue, move_voice_clip, pack_overlapping_cues, resize_cue
from cuclip.ui.icons import svg_icon
from cuclip.ui.preview_widget import format_timecode
from cuclip.ui.widgets import SmoothSlider


class TimelineCanvas(QWidget):
    """Interactive timeline surface with video thumbnails, shared playhead, hover highlights, and live drag tooltips."""

    seek_requested = Signal(int)
    cue_selected = Signal(str)
    voice_selected = Signal(str)
    effect_selected = Signal(str)
    timeline_dragging = Signal()  # lightweight live-preview signal during mouseMove
    timeline_edited = Signal()  # emitted on mouseRelease to refresh side panels once
    drag_started = Signal()  # emitted once when a drag begins (for Undo snapshot)

    HEADER_W = 104
    RULER_H = 22
    TRACK_H = 32
    TRACK_GAP = 4

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._project: Optional[Project] = None
        self._theme: str = "dark"
        self._playhead_ms: int = 0
        self._px_per_sec: float = 54.0
        self._waveforms: Dict[str, List[float]] = {}
        self._thumbnails: List[QPixmap] = []
        self._thumb_strip_cache: Optional[QPixmap] = None
        self._thumb_strip_key: tuple[int, int] = (0, 0)

        self._selected_cue_id: Optional[str] = None
        self._selected_voice_id: Optional[str] = None
        self._selected_effect_id: Optional[str] = None
        self._hover_id: Optional[str] = None

        # Drag state
        self._drag_mode: Optional[str] = None
        self._drag_item_id: Optional[str] = None
        self._drag_offset_ms: int = 0
        self._drag_start_x: float = 0.0
        self._drag_start_y: float = 0.0
        self._drag_moved: bool = False
        self._drag_target_track: int = 0
        self._drag_badge_text: str = ""
        self._drag_badge_x: float = 0.0
        self._drag_badge_y: float = 0.0

        self.setMouseTracking(True)
        self.setMinimumHeight(self.RULER_H + 4 * (self.TRACK_H + self.TRACK_GAP) + 12)

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self.update()

    def set_project(self, project: Optional[Project]) -> None:
        self._project = project
        if self._project is not None:
            pack_overlapping_cues(self._project)
        self._update_size()
        self.update()

    def set_playhead_ms(self, pos_ms: int) -> None:
        self._playhead_ms = max(0, int(pos_ms))
        self.update()

    def playhead_x(self) -> float:
        return self._ms_to_x(self._playhead_ms)

    def set_waveform(self, key: str, peaks: List[float]) -> None:
        self._waveforms[key] = peaks
        self.update()

    def set_thumbnails(self, jpeg_list: List[bytes]) -> None:
        pixmaps: List[QPixmap] = []
        for raw in jpeg_list:
            pm = QPixmap()
            if pm.loadFromData(raw):
                pixmaps.append(pm)
        self._thumbnails = pixmaps
        self._thumb_strip_cache = None
        self._thumb_strip_key = (0, 0)
        self.update()

    def clear_thumbnails(self) -> None:
        self._thumbnails = []
        self._thumb_strip_cache = None
        self._thumb_strip_key = (0, 0)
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

    def selected_ids(self) -> tuple[Optional[str], Optional[str], Optional[str]]:
        return self._selected_cue_id, self._selected_voice_id, self._selected_effect_id

    def set_zoom(self, px_per_sec: float) -> None:
        self._px_per_sec = max(16.0, min(220.0, px_per_sec))
        self._update_size()
        self.update()

    def zoom_level(self) -> float:
        return self._px_per_sec

    def _base_caption_lanes(self) -> int:
        if not self._project or not self._project.cues:
            return 1
        return max(1, max(c.track for c in self._project.cues) + 1)

    def caption_lane_count(self) -> int:
        """Number of caption rows currently rendered (adds +1 drop row while dragging a caption)."""
        base = self._base_caption_lanes()
        if self._drag_mode == "cue_move" and self._drag_moved:
            return max(base + 1, self._drag_target_track + 1)
        return base

    def _fx_row_index(self) -> int:
        return 1 + self.caption_lane_count()

    def _vo_row_index(self) -> int:
        return 2 + self.caption_lane_count()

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

    def _update_size(self) -> None:
        sec = self._duration_ms() / 1000.0
        needed_w = int(self.HEADER_W + sec * self._px_per_sec + 120)
        self.setMinimumWidth(max(720, needed_w))
        total_rows = 3 + self.caption_lane_count()
        needed_h = self.RULER_H + total_rows * (self.TRACK_H + self.TRACK_GAP) + 12
        self.setMinimumHeight(needed_h)

    def _update_width(self) -> None:
        self._update_size()

    def _ms_to_x(self, ms: int) -> float:
        return self.HEADER_W + (ms / 1000.0) * self._px_per_sec

    def _x_to_ms(self, x: float) -> int:
        raw = ((x - self.HEADER_W) / self._px_per_sec) * 1000.0
        return max(0, int(round(raw)))

    def _track_y(self, idx: int) -> float:
        return self.RULER_H + 4 + idx * (self.TRACK_H + self.TRACK_GAP)

    def leaveEvent(self, event) -> None:
        if self._hover_id is not None:
            self._hover_id = None
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        is_dark = self._theme != "light"
        bg = QColor(DARK_BASE if is_dark else LIGHT_BASE)
        panel = QColor(DARK_PANEL if is_dark else LIGHT_PANEL)
        border = QColor(DARK_BORDER if is_dark else LIGHT_BORDER)
        text = QColor(DARK_TEXT if is_dark else LIGHT_TEXT)
        muted = QColor(DARK_MUTED if is_dark else LIGHT_MUTED)
        track_bg = QColor("#1C1F24" if is_dark else "#EAE8E1")

        w = self.width()
        h = self.height()
        p.fillRect(0, 0, w, h, bg)

        # Ruler
        p.fillRect(0, 0, w, self.RULER_H, panel)
        p.setPen(border)
        p.drawLine(0, self.RULER_H, w, self.RULER_H)

        dur_ms = self._duration_ms()
        step_sec = 1 if self._px_per_sec >= 60 else (2 if self._px_per_sec >= 28 else 5)
        p.setFont(QFont("Nirmala UI", 8))
        for sec in range(0, int(dur_ms // 1000) + step_sec + 1, step_sec):
            x = self._ms_to_x(sec * 1000)
            if x > w:
                break
            p.setPen(border)
            p.drawLine(int(x), self.RULER_H - 7, int(x), self.RULER_H)
            p.setPen(muted)
            p.drawText(int(x) + 3, self.RULER_H - 7, f"{sec // 60:02d}:{sec % 60:02d}")

        cap_lanes = self.caption_lane_count()
        base_lanes = self._base_caption_lanes()
        labels: List[str] = ["Video / Audio"]
        for lane in range(cap_lanes):
            if lane >= base_lanes:
                labels.append("+ New Row")
            elif lane == 0:
                labels.append("Captions")
            else:
                labels.append(f"Captions {lane + 1}")
        labels.extend(["Icons / FX", "Narration"])

        for i, lbl in enumerate(labels):
            ty = self._track_y(i)
            is_drop_lane = (1 <= i <= cap_lanes) and (i - 1 >= base_lanes)
            p.fillRect(QRectF(0, ty, self.HEADER_W, self.TRACK_H), panel)
            lane_bg = QColor("#242933" if is_dark else "#E5E2D9") if is_drop_lane else track_bg
            p.fillRect(QRectF(self.HEADER_W, ty, w - self.HEADER_W, self.TRACK_H), lane_bg)
            p.setPen(QPen(QColor(UI_ACCENT), 1.0, Qt.PenStyle.DashLine) if is_drop_lane else border)
            p.drawRect(QRectF(0, ty, self.HEADER_W, self.TRACK_H))
            if is_drop_lane:
                p.drawRect(QRectF(self.HEADER_W, ty, w - self.HEADER_W - 1, self.TRACK_H))
            p.setPen(QColor(UI_ACCENT) if is_drop_lane else text)
            p.setFont(QFont("Nirmala UI", 8, QFont.Weight.DemiBold))
            p.drawText(QRectF(8, ty, self.HEADER_W - 12, self.TRACK_H), Qt.AlignmentFlag.AlignVCenter, lbl)

        if self._project is not None:
            self._paint_source_track(p, self._track_y(0))
            self._paint_captions_track(p, is_dark)
            self._paint_effects_track(p, self._track_y(self._fx_row_index()), is_dark)
            self._paint_narration_track(p, self._track_y(self._vo_row_index()), is_dark)

        # Shared playhead line spanning all tracks with soft rounded pill handle
        px = self._ms_to_x(self._playhead_ms)
        p.setPen(QPen(QColor(UI_ACCENT), 2.2))
        p.drawLine(int(px), 10, int(px), h)
        p.setBrush(QColor(UI_ACCENT))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(px - 5.5, 1, 11, 11), 5, 5)

        # Live floating timestamp badge during drag
        if self._drag_badge_text:
            p.setFont(QFont("Nirmala UI", 8, QFont.Weight.Bold))
            bw = p.fontMetrics().horizontalAdvance(self._drag_badge_text) + 14
            bh = 20
            bx = max(self.HEADER_W + 4, min(w - bw - 6, self._drag_badge_x - bw / 2.0))
            by = max(2, self._drag_badge_y - bh - 4)
            badge_rect = QRectF(bx, by, bw, bh)
            p.setBrush(QColor(23, 25, 28, 238))
            p.setPen(QPen(QColor(UI_ACCENT), 1.2))
            p.drawRoundedRect(badge_rect, 6, 6)
            p.setPen(QColor("#FFFFFF"))
            p.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, self._drag_badge_text)

    def _paint_waveform_inside(self, p: QPainter, rect: QRectF, peaks: List[float], color: QColor) -> None:
        if not peaks or rect.width() < 4:
            return
        p.setPen(QPen(color, 1.3))
        mid_y = rect.center().y()
        max_amp = (rect.height() - 6) / 2.0
        n = len(peaks)
        step_x = rect.width() / max(1, n)
        for i, amp in enumerate(peaks):
            x = rect.left() + i * step_x
            h = max(1.2, amp * max_amp)
            p.drawLine(int(x), int(mid_y - h), int(x), int(mid_y + h))

    def _paint_source_track(self, p: QPainter, ty: float) -> None:
        if not self._project or self._project.sourceDurationMs <= 0:
            return
        x0 = self._ms_to_x(0)
        x1 = self._ms_to_x(self._project.sourceDurationMs)
        rect = QRectF(x0, ty + 2, max(8.0, x1 - x0), self.TRACK_H - 4)

        p.save()
        clip_path = QPainterPath()
        clip_path.addRoundedRect(rect, 7, 7)
        p.setClipPath(clip_path)
        p.fillRect(rect, QColor("#242D30"))

        # Draw cached CapCut-style video thumbnail filmstrip (built once per width, zero scaling at 30fps!)
        if self._thumbnails:
            rw = max(12, int(round(rect.width())))
            rh = max(12, int(round(rect.height())))
            if self._thumb_strip_cache is None or self._thumb_strip_key != (rw, rh):
                strip = QPixmap(rw, rh)
                strip.fill(QColor("#242D30"))
                sp = QPainter(strip)
                sp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                tile_w = rw / float(len(self._thumbnails))
                for idx, pm in enumerate(self._thumbnails):
                    tw = max(8, int(round(tile_w)) + 1)
                    tx = int(round(idx * tile_w))
                    scaled = pm.scaled(
                        tw,
                        rh,
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                    sx = max(0, (scaled.width() - tw) // 2)
                    sy = max(0, (scaled.height() - rh) // 2)
                    sp.drawPixmap(tx, 0, scaled, sx, sy, tw, rh)
                sp.fillRect(0, 0, rw, rh, QColor(15, 18, 22, 85))
                sp.end()
                self._thumb_strip_cache = strip
                self._thumb_strip_key = (rw, rh)
            p.drawPixmap(int(rect.left()), int(rect.top()), self._thumb_strip_cache)

        peaks = self._waveforms.get("source")
        if peaks:
            wf_rect = QRectF(rect.left(), rect.bottom() - rect.height() * 0.45, rect.width(), rect.height() * 0.45) if self._thumbnails else rect
            self._paint_waveform_inside(p, wf_rect, peaks, QColor(WAVEFORM_TEAL))
        p.restore()

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(WAVEFORM_TEAL), 1))
        p.drawRoundedRect(rect, 7, 7)

    def _paint_captions_track(self, p: QPainter, is_dark: bool) -> None:
        assert self._project is not None
        p.setFont(QFont("Nirmala UI", 8))
        # Paint non-selected cues first so the selected/dragged cue always renders cleanly on top
        ordered = sorted(self._project.cues, key=lambda c: (c.id == self._selected_cue_id, c.track, c.startMs))
        for cue in ordered:
            ty = self._track_y(1 + max(0, cue.track))
            x0 = self._ms_to_x(cue.startMs)
            x1 = self._ms_to_x(cue.endMs)
            rect = QRectF(x0, ty + 2, max(12.0, x1 - x0), self.TRACK_H - 4)
            selected = cue.id == self._selected_cue_id
            hovered = cue.id == self._hover_id
            if selected:
                fill = QColor(UI_ACCENT)
                fg = QColor("#FFFFFF")
            elif cue.linkedVoiceId:
                fill = QColor("#3F6963" if hovered else ("#345752" if is_dark else "#CDE5E0"))
                fg = QColor("#FFFFFF" if is_dark else "#17191C")
            else:
                fill = QColor("#434955" if hovered else ("#333842" if is_dark else "#DCD9D0"))
                fg = QColor("#F5F3EF" if is_dark else "#25282C")

            p.setBrush(fill)
            p.setPen(QPen(QColor(UI_ACCENT if (selected or hovered) else "#505662"), 1.4 if (selected or hovered) else 1.0))
            p.drawRoundedRect(rect, 7, 7)

            # Soft pill edge drag handles
            p.setBrush(QColor("#FFFFFF" if selected else LOGO_COPPER))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(rect.left() + 1, rect.top() + 4, 3.5, rect.height() - 8), 2, 2)
            p.drawRoundedRect(QRectF(rect.right() - 4.5, rect.top() + 4, 3.5, rect.height() - 8), 2, 2)

            p.setPen(fg)
            p.drawText(rect.adjusted(6, 0, -6, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, cue.text)

    def _paint_effects_track(self, p: QPainter, ty: float, is_dark: bool) -> None:
        assert self._project is not None
        p.setFont(QFont("Nirmala UI", 8, QFont.Weight.DemiBold))
        palette = {
            "icon": ("#6B4C35", "#7F5C41"),
            "zoom": ("#4C446B", "#5D5382"),
            "pop": ("#3B5278", "#4A6694"),
            "shake": ("#7A3B4E", "#91475E"),
            "flash": ("#7A652E", "#947B38"),
            "drift": ("#2F5E5B", "#3B7571"),
            "vignette": ("#3C3F4D", "#4C5063"),
        }
        for fx in self._project.effects:
            x0 = self._ms_to_x(fx.startMs)
            x1 = self._ms_to_x(fx.endMs)
            rect = QRectF(x0, ty + 3, max(14.0, x1 - x0), self.TRACK_H - 6)
            selected = fx.id == self._selected_effect_id
            hovered = fx.id == self._hover_id
            norm_hex, hov_hex = palette.get(fx.kind, ("#4C446B", "#5D5382"))
            base_col = QColor(UI_ACCENT if selected else (hov_hex if hovered else norm_hex))
            p.setBrush(base_col)
            p.setPen(QPen(QColor("#FFFFFF" if selected else (UI_ACCENT if hovered else "#8A6D55")), 1.2))
            p.drawRoundedRect(rect, 7, 7)
            p.setPen(QColor("#FFFFFF"))
            label = f"{fx.kind.upper()}: {fx.assetRef or fx.settings.get('label', '')}".strip(": ")
            p.drawText(rect.adjusted(6, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter, label)

    def _paint_narration_track(self, p: QPainter, ty: float, is_dark: bool) -> None:
        assert self._project is not None
        p.setFont(QFont("Nirmala UI", 8))
        for vc in self._project.voiceClips:
            x0 = self._ms_to_x(vc.startMs)
            x1 = self._ms_to_x(vc.endMs)
            rect = QRectF(x0, ty + 2, max(14.0, x1 - x0), self.TRACK_H - 4)
            selected = vc.id == self._selected_voice_id
            hovered = vc.id == self._hover_id
            p.setBrush(QColor("#264641" if (is_dark and hovered) else ("#1F3834" if is_dark else "#D6ECE8")))
            p.setPen(QPen(QColor(UI_ACCENT if (selected or hovered) else WAVEFORM_TEAL), 2 if selected else 1.3))
            p.drawRoundedRect(rect, 7, 7)

            peaks = self._waveforms.get(vc.id)
            if peaks:
                self._paint_waveform_inside(p, rect, peaks, QColor(WAVEFORM_TEAL))

            p.setPen(QColor("#F5F3EF" if is_dark else "#17191C"))
            lbl = vc.script[:26] if vc.script else vc.type.upper()
            p.drawText(rect.adjusted(5, 1, -4, -1), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft, lbl)

    def _caption_lane_at_y(self, y: float) -> Optional[int]:
        """Return caption lane index (0, 1, 2, ...) if y is inside a caption row, else None."""
        lanes = self.caption_lane_count()
        for lane in range(lanes):
            ty = self._track_y(1 + lane)
            if ty <= y <= ty + self.TRACK_H:
                return lane
        return None

    def _update_hover(self, x: float, y: float) -> None:
        new_hover: Optional[str] = None
        cursor = Qt.CursorShape.ArrowCursor

        if self._project is not None and x >= self.HEADER_W:
            cap_lane = self._caption_lane_at_y(y)
            y_fx = self._track_y(self._fx_row_index())
            y_vo = self._track_y(self._vo_row_index())
            if cap_lane is not None:
                for cue in self._project.cues:
                    if cue.track != cap_lane:
                        continue
                    x0, x1 = self._ms_to_x(cue.startMs), self._ms_to_x(cue.endMs)
                    if x0 - 4 <= x <= x1 + 4:
                        new_hover = cue.id
                        cursor = Qt.CursorShape.SizeHorCursor if (abs(x - x0) <= 7 or abs(x - x1) <= 7) else Qt.CursorShape.OpenHandCursor
                        break
            elif y_fx <= y <= y_fx + self.TRACK_H:
                for fx in self._project.effects:
                    x0, x1 = self._ms_to_x(fx.startMs), self._ms_to_x(fx.endMs)
                    if x0 - 4 <= x <= x1 + 4:
                        new_hover = fx.id
                        cursor = Qt.CursorShape.SizeHorCursor if (abs(x - x0) <= 7 or abs(x - x1) <= 7) else Qt.CursorShape.OpenHandCursor
                        break
            elif y_vo <= y <= y_vo + self.TRACK_H:
                for vc in self._project.voiceClips:
                    x0, x1 = self._ms_to_x(vc.startMs), self._ms_to_x(vc.endMs)
                    if x0 <= x <= x1:
                        new_hover = vc.id
                        cursor = Qt.CursorShape.OpenHandCursor
                        break

        self.setCursor(cursor)
        if new_hover != self._hover_id:
            self._hover_id = new_hover
            self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        x = event.position().x()
        y = event.position().y()
        if x < self.HEADER_W:
            return

        click_ms = self._x_to_ms(x)
        if y < self._track_y(1) or self._project is None:
            self._drag_mode = "playhead"
            self.seek_requested.emit(click_ms)
            return

        cap_lane = self._caption_lane_at_y(y)
        if cap_lane is not None:
            for cue in self._project.cues:
                if cue.track != cap_lane:
                    continue
                x0 = self._ms_to_x(cue.startMs)
                x1 = self._ms_to_x(cue.endMs)
                if x0 - 4 <= x <= x1 + 4:
                    self._selected_cue_id = cue.id
                    self._selected_voice_id = None
                    self._selected_effect_id = None
                    self.cue_selected.emit(cue.id)
                    if abs(x - x0) <= 7:
                        self.drag_started.emit()
                        self._drag_mode = "cue_left"
                        self._drag_item_id = cue.id
                    elif abs(x - x1) <= 7:
                        self.drag_started.emit()
                        self._drag_mode = "cue_right"
                        self._drag_item_id = cue.id
                    else:
                        self._drag_mode = "cue_move"
                        self._drag_item_id = cue.id
                        self._drag_offset_ms = click_ms - cue.startMs
                        self._drag_start_x = x
                        self._drag_start_y = y
                        self._drag_moved = False
                        self._drag_target_track = cue.track
                    self.update()
                    return

        y_fx = self._track_y(self._fx_row_index())
        if y_fx <= y <= y_fx + self.TRACK_H:
            for fx in self._project.effects:
                x0 = self._ms_to_x(fx.startMs)
                x1 = self._ms_to_x(fx.endMs)
                if x0 - 4 <= x <= x1 + 4:
                    self._selected_effect_id = fx.id
                    self._selected_cue_id = None
                    self._selected_voice_id = None
                    self.effect_selected.emit(fx.id)
                    self.drag_started.emit()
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

        y_vo = self._track_y(self._vo_row_index())
        if y_vo <= y <= y_vo + self.TRACK_H:
            for vc in self._project.voiceClips:
                x0 = self._ms_to_x(vc.startMs)
                x1 = self._ms_to_x(vc.endMs)
                if x0 <= x <= x1:
                    self._selected_voice_id = vc.id
                    self._selected_cue_id = None
                    self._selected_effect_id = None
                    self.voice_selected.emit(vc.id)
                    self.drag_started.emit()
                    self._drag_mode = "voice_move"
                    self._drag_item_id = vc.id
                    self._drag_offset_ms = click_ms - vc.startMs
                    self.update()
                    return

        self._drag_mode = "playhead"
        self.seek_requested.emit(click_ms)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        x = event.position().x()
        y = event.position().y()
        if self._drag_mode is None or self._project is None:
            self._update_hover(x, y)
            return

        ms = self._x_to_ms(x)
        if self._drag_mode == "playhead":
            self.seek_requested.emit(ms)
        elif self._drag_mode == "cue_move" and self._drag_item_id:
            if not self._drag_moved:
                if abs(x - self._drag_start_x) < 4.0 and abs(y - self._drag_start_y) < 4.0:
                    return
                self._drag_moved = True
                self.drag_started.emit()
                self._update_size()
            cue = self._project.get_cue(self._drag_item_id)
            if cue:
                step = self.TRACK_H + self.TRACK_GAP
                base_lanes = self._base_caption_lanes()
                raw_lane = int((y - self._track_y(1)) // step)
                target_lane = max(0, min(base_lanes, raw_lane))
                self._drag_target_track = target_lane
                new_start = max(0, ms - self._drag_offset_ms)
                move_cue(self._project, cue.id, new_start, new_track=target_lane, auto_avoid_overlap=False)
                self._update_size()
                row_lbl = f"Row {cue.track + 1}"
                self._drag_badge_text = f"{row_lbl} • {format_timecode(cue.startMs)} → {format_timecode(cue.endMs)}"
                self._drag_badge_x = self._ms_to_x((cue.startMs + cue.endMs) // 2)
                self._drag_badge_y = self._track_y(1 + cue.track)
                self.update()
                self.timeline_dragging.emit()
        elif self._drag_mode == "cue_left" and self._drag_item_id:
            cue = self._project.get_cue(self._drag_item_id)
            if cue:
                resize_cue(self._project, cue.id, min(ms, cue.endMs - 100), cue.endMs)
                self._drag_badge_text = f"{format_timecode(cue.startMs)} → {format_timecode(cue.endMs)}"
                self._drag_badge_x = self._ms_to_x(cue.startMs)
                self._drag_badge_y = self._track_y(1 + cue.track)
                self.update()
                self.timeline_dragging.emit()
        elif self._drag_mode == "cue_right" and self._drag_item_id:
            cue = self._project.get_cue(self._drag_item_id)
            if cue:
                resize_cue(self._project, cue.id, cue.startMs, max(ms, cue.startMs + 100))
                self._drag_badge_text = f"{format_timecode(cue.startMs)} → {format_timecode(cue.endMs)}"
                self._drag_badge_x = self._ms_to_x(cue.endMs)
                self._drag_badge_y = self._track_y(1 + cue.track)
                self.update()
                self.timeline_dragging.emit()
        elif self._drag_mode == "voice_move" and self._drag_item_id:
            new_start = max(0, ms - self._drag_offset_ms)
            if move_voice_clip(self._project, self._drag_item_id, new_start):
                vc = self._project.get_voice_clip(self._drag_item_id)
                if vc:
                    self._drag_badge_text = f"{format_timecode(vc.startMs)} → {format_timecode(vc.endMs)}"
                    self._drag_badge_x = self._ms_to_x((vc.startMs + vc.endMs) // 2)
                    self._drag_badge_y = self._track_y(self._vo_row_index())
                self.update()
                self.timeline_dragging.emit()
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
                self._drag_badge_text = f"{format_timecode(fx.startMs)} → {format_timecode(fx.endMs)}"
                self._drag_badge_x = self._ms_to_x((fx.startMs + fx.endMs) // 2)
                self._drag_badge_y = self._track_y(self._fx_row_index())
                self.update()
                self.timeline_dragging.emit()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_mode is not None:
            mode = self._drag_mode
            item_id = self._drag_item_id
            moved = self._drag_moved
            self._drag_mode = None
            self._drag_item_id = None
            self._drag_moved = False
            self._drag_badge_text = ""

            if mode == "cue_move" and self._project and item_id:
                cue = self._project.get_cue(item_id)
                if cue:
                    if not moved:
                        # Plain click selects & seeks playhead to cue start
                        self.seek_requested.emit(cue.startMs)
                    else:
                        # Avoid burying cues on top of another cue on the same row
                        move_cue(self._project, cue.id, cue.startMs, new_track=cue.track, auto_avoid_overlap=True)
                self._update_size()
                self.update()
                if moved:
                    self.timeline_edited.emit()
            else:
                if mode in ("cue_left", "cue_right") and self._project is not None:
                    pack_overlapping_cues(self._project)
                    self._update_size()
                self.update()
                self.timeline_edited.emit()
        super().mouseReleaseEvent(event)


class TimelineWidget(QWidget):
    """Scrollable multi-track timeline container with CapCut-style mini-toolbar and smooth zoom slider."""

    seek_requested = Signal(int)
    cue_selected = Signal(str)
    voice_selected = Signal(str)
    effect_selected = Signal(str)
    timeline_dragging = Signal()
    timeline_edited = Signal()
    drag_started = Signal()
    undo_requested = Signal()
    redo_requested = Signal()
    split_at_playhead_requested = Signal()
    delete_selected_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(4)

        bar = QHBoxLayout()
        bar.setSpacing(6)

        self.btn_undo = QPushButton("")
        self.btn_undo.setObjectName("CompactButton")
        self.btn_undo.setToolTip("Undo (Ctrl+Z)")
        self.btn_undo.setFixedWidth(34)
        self.btn_undo.setIconSize(QSize(14, 14))
        self.btn_undo.setEnabled(False)
        self.btn_undo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_undo.clicked.connect(self.undo_requested.emit)
        bar.addWidget(self.btn_undo)

        self.btn_redo = QPushButton("")
        self.btn_redo.setObjectName("CompactButton")
        self.btn_redo.setToolTip("Redo (Ctrl+Y)")
        self.btn_redo.setFixedWidth(34)
        self.btn_redo.setIconSize(QSize(14, 14))
        self.btn_redo.setEnabled(False)
        self.btn_redo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_redo.clicked.connect(self.redo_requested.emit)
        bar.addWidget(self.btn_redo)

        self.btn_split = QPushButton("Split")
        self.btn_split.setObjectName("CompactButton")
        self.btn_split.setToolTip("Split cue at playhead (Ctrl+B)")
        self.btn_split.setIconSize(QSize(14, 14))
        self.btn_split.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_split.clicked.connect(self.split_at_playhead_requested.emit)
        bar.addWidget(self.btn_split)

        self.btn_del = QPushButton("Delete")
        self.btn_del.setObjectName("CompactButton")
        self.btn_del.setToolTip("Delete selected item (Del)")
        self.btn_del.setIconSize(QSize(14, 14))
        self.btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_del.clicked.connect(self.delete_selected_requested.emit)
        bar.addWidget(self.btn_del)

        bar.addSpacing(8)
        lbl = QLabel("Drag captions to move / stack rows • Drag edges to trim • Drag narration with linked captions")
        lbl.setObjectName("MutedLabel")
        bar.addWidget(lbl)
        bar.addStretch()

        self.btn_zout = QPushButton("")
        self.btn_zout.setObjectName("CompactButton")
        self.btn_zout.setToolTip("Zoom Out")
        self.btn_zout.setFixedWidth(30)
        self.btn_zout.setIconSize(QSize(14, 14))
        self.btn_zout.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zout.clicked.connect(lambda: self._step_zoom(-14))
        bar.addWidget(self.btn_zout)

        self.zoom_slider = SmoothSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(16, 200)
        self.zoom_slider.setValue(54)
        self.zoom_slider.setFixedWidth(104)
        self.zoom_slider.valueChanged.connect(lambda v: self.canvas.set_zoom(float(v)))
        bar.addWidget(self.zoom_slider)

        self.btn_zin = QPushButton("")
        self.btn_zin.setObjectName("CompactButton")
        self.btn_zin.setToolTip("Zoom In")
        self.btn_zin.setFixedWidth(30)
        self.btn_zin.setIconSize(QSize(14, 14))
        self.btn_zin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zin.clicked.connect(lambda: self._step_zoom(16))
        bar.addWidget(self.btn_zin)
        layout.addLayout(bar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.canvas = TimelineCanvas(self)
        self.canvas.seek_requested.connect(self.seek_requested.emit)
        self.canvas.cue_selected.connect(self.cue_selected.emit)
        self.canvas.voice_selected.connect(self.voice_selected.emit)
        self.canvas.effect_selected.connect(self.effect_selected.emit)
        self.canvas.timeline_dragging.connect(self.timeline_dragging.emit)
        self.canvas.timeline_edited.connect(self.timeline_edited.emit)
        self.canvas.drag_started.connect(self.drag_started.emit)
        self.scroll.setWidget(self.canvas)
        layout.addWidget(self.scroll, 1)

    def _step_zoom(self, delta: int) -> None:
        self.zoom_slider.setValue(max(16, min(200, self.zoom_slider.value() + delta)))

    def set_undo_redo_enabled(self, can_undo: bool, can_redo: bool) -> None:
        self.btn_undo.setEnabled(can_undo)
        self.btn_redo.setEnabled(can_redo)

    def ensure_playhead_visible(self) -> None:
        """Auto-scroll horizontal scrollbar smoothly when playhead approaches viewport edges."""
        sb = self.scroll.horizontalScrollBar()
        px = int(self.canvas.playhead_x())
        vp_w = self.scroll.viewport().width()
        cur = sb.value()
        if px > cur + vp_w - 60:
            sb.setValue(max(0, px - 120))
        elif px < cur + self.canvas.HEADER_W and cur > 0:
            sb.setValue(max(0, px - self.canvas.HEADER_W - 40))

    def apply_theme_icons(self, is_dark: bool) -> None:
        fg = DARK_TEXT if is_dark else LIGHT_TEXT
        self.btn_undo.setIcon(svg_icon("undo", fg, 14))
        self.btn_redo.setIcon(svg_icon("redo", fg, 14))
        self.btn_split.setIcon(svg_icon("scissors", fg, 14))
        self.btn_del.setIcon(svg_icon("trash", fg, 14))
        self.btn_zout.setIcon(svg_icon("zoom_out", fg, 14))
        self.btn_zin.setIcon(svg_icon("zoom_in", fg, 14))
