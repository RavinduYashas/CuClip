"""Central video preview using Qt Multimedia with live Sinhala subtitles, 9:16 crop, icons, zoom/pop, and synced voiceover ducking."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QFontMetricsF,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoFrame, QVideoSink
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from cuclip.brand import DARK_TEXT, LIGHT_TEXT, LOGO_COPPER, UI_ACCENT, ensure_overlay_icons
from cuclip.config import get_icons_dir
from cuclip.project.models import Cue, Project, StylePreset, VoiceClip
from cuclip.project.storage import ProjectStorage
from cuclip.timeline.layout import (
    compute_canvas_geometry,
    compute_game_gain_at,
    compute_icon_state_at,
    compute_visual_fx_at,
    compute_zoom_pop_at,
)
from cuclip.transcription.alignment import tokenize_words, wrap_cue_lines
from cuclip.ui.icons import svg_icon
from cuclip.ui.widgets import SmoothSlider

VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".ts"}


def format_timecode(ms: int) -> str:
    ms = max(0, int(ms))
    total_s = ms // 1000
    tenths = (ms % 1000) // 100
    mins = total_s // 60
    secs = total_s % 60
    return f"{mins:02d}:{secs:02d}.{tenths}"


def _qcolor_from_hex(hex_str: str, fallback: str = "#FFFFFF") -> QColor:
    h = (hex_str or fallback).strip().lstrip("#")
    if len(h) == 8:
        a = int(h[0:2], 16)
        r = int(h[2:4], 16)
        g = int(h[4:6], 16)
        b = int(h[6:8], 16)
        return QColor(r, g, b, a)
    if len(h) == 6:
        return QColor("#" + h)
    return QColor(fallback)


class VideoCanvas(QWidget):
    """Paints live video frames with shared-layout 9:16 crop, Zoom/Pop, Icon overlays, and interactive draggable/resizable Sinhala captions."""

    file_dropped = Signal(str)
    clicked_canvas = Signal()
    style_dragging = Signal()
    style_changed = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setMinimumSize(280, 180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._frame_image: Optional[QImage] = None
        self._project: Optional[Project] = None
        self._storage: Optional[ProjectStorage] = None
        self._position_ms: int = 0
        self._is_playing: bool = False
        self._safe_zone_enabled: bool = False
        self._icon_cache: Dict[str, QPixmap] = {}

        # Direct on-canvas caption & icon manipulation state (CapCut / Canva style)
        self._caption_selected: bool = False
        self._selected_caption_cue_id: Optional[str] = None
        self._rendered_captions: List[tuple[QRectF, str, str]] = []  # (rect, cue_id, style_id)
        self._rendered_icons: List[tuple[QRectF, str]] = []  # (rect, effect_id)
        self._selected_icon_fx_id: Optional[str] = None
        self._last_video_rect: QRectF = QRectF()
        self._last_caption_rect: QRectF = QRectF()
        self._last_caption_style_id: Optional[str] = None
        self._drag_mode: Optional[str] = None  # "move" | "resize" | "icon_move"
        self._drag_per_cue: bool = False
        self._drag_start_pos: QPointF = QPointF()
        self._drag_orig_x_norm: float = 0.5
        self._drag_orig_y_norm: float = 0.85
        self._drag_orig_font_size: int = 54
        self._drag_orig_dist: float = 40.0
        self._snapped_center_x: bool = False

    def set_playing(self, playing: bool) -> None:
        playing = bool(playing)
        if self._is_playing != playing:
            self._is_playing = playing
            if not playing:
                # Re-render paused frame with smooth high-quality scaling
                self.update()

    def set_safe_zone_enabled(self, enabled: bool) -> None:
        self._safe_zone_enabled = bool(enabled)
        self.update()

    def set_caption_selected(self, selected: bool) -> None:
        self._caption_selected = bool(selected)
        self.update()

    def set_project(self, project: Optional[Project], storage: Optional[ProjectStorage]) -> None:
        self._project = project
        self._storage = storage
        self.update()

    def set_frame_image(self, image: Optional[QImage]) -> None:
        self._frame_image = image
        self.update()

    def set_position_ms(self, pos_ms: int) -> None:
        self._position_ms = max(0, int(pos_ms))
        self.update()

    def _get_icon_pixmap(self, asset_ref: str) -> Optional[QPixmap]:
        if asset_ref in self._icon_cache:
            return self._icon_cache[asset_ref]
        icons = ensure_overlay_icons(get_icons_dir())
        path: Optional[Path] = None
        if asset_ref in icons:
            path = icons[asset_ref]
        elif self._storage is not None:
            cand = self._storage.resolve_path(asset_ref)
            if cand.exists():
                path = cand
        if path is None:
            p = Path(asset_ref)
            if p.exists():
                path = p
        if path and path.exists():
            pm = QPixmap(str(path))
            if not pm.isNull():
                self._icon_cache[asset_ref] = pm
                return pm
        return None

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in VIDEO_EXTENSIONS:
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        for url in event.mimeData().urls():
            if url.isLocalFile():
                p = Path(url.toLocalFile())
                if p.suffix.lower() in VIDEO_EXTENSIONS:
                    self.file_dropped.emit(str(p))
                    event.acceptProposedAction()
                    return

    def _caption_corners(self) -> List[QPointF]:
        r = self._last_caption_rect
        return [r.topLeft(), r.topRight(), r.bottomLeft(), r.bottomRight()]

    def _hit_corner(self, pos: QPointF) -> int:
        if not self._caption_selected or self._last_caption_rect.isEmpty():
            return -1
        for idx, pt in enumerate(self._caption_corners()):
            if (pos - pt).manhattanLength() <= 16.0:
                return idx
        return -1

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._project is not None:
            pos = event.position()
            corner = self._hit_corner(pos)
            if corner >= 0 and self._last_caption_style_id:
                st = self._project.get_style(self._last_caption_style_id)
                self._drag_mode = "resize"
                self._drag_start_pos = pos
                self._drag_orig_font_size = st.fontSize
                center = self._last_caption_rect.center()
                dx = pos.x() - center.x()
                dy = pos.y() - center.y()
                self._drag_orig_dist = max(20.0, (dx * dx + dy * dy) ** 0.5)
                event.accept()
                return

            for cap_rect, cid, sid in reversed(self._rendered_captions):
                if cap_rect.adjusted(-8, -8, 8, 8).contains(pos):
                    self._caption_selected = True
                    self._selected_caption_cue_id = cid
                    self._last_caption_rect = cap_rect
                    self._last_caption_style_id = sid
                    self._drag_mode = "move"
                    self._drag_start_pos = pos
                    cue = self._project.get_cue(cid)
                    st = self._project.get_style(sid)
                    # Multi-text / extra-row cues move independently per cue; single row-1 cues move their style
                    self._drag_per_cue = bool(
                        cue is not None
                        and (len(self._rendered_captions) > 1 or cue.track > 0 or cue.posXNorm is not None)
                    )
                    vr = self._last_video_rect
                    if self._drag_per_cue and cue is not None and cue.posXNorm is not None and cue.posYNorm is not None:
                        self._drag_orig_x_norm = cue.posXNorm
                        self._drag_orig_y_norm = cue.posYNorm
                    elif not self._drag_per_cue and st.posXNorm is not None and st.posYNorm is not None:
                        self._drag_orig_x_norm = st.posXNorm
                        self._drag_orig_y_norm = st.posYNorm
                    elif vr.width() > 1 and vr.height() > 1:
                        c = cap_rect.center()
                        self._drag_orig_x_norm = max(0.08, min(0.92, (c.x() - vr.left()) / vr.width()))
                        self._drag_orig_y_norm = max(0.08, min(0.92, (c.y() - vr.top()) / vr.height()))
                    self.update()
                    event.accept()
                    return

            # Check sticker icon overlays for direct on-canvas drag-to-move
            for ic_rect, fx_id in reversed(self._rendered_icons):
                if ic_rect.adjusted(-6, -6, 6, 6).contains(pos):
                    fx = self._project.get_effect(fx_id)
                    if fx is not None:
                        self._caption_selected = False
                        self._selected_caption_cue_id = None
                        self._selected_icon_fx_id = fx_id
                        self._drag_mode = "icon_move"
                        self._drag_start_pos = pos
                        self._drag_orig_x_norm = float(fx.settings.get("xNorm", 0.82))
                        self._drag_orig_y_norm = float(fx.settings.get("yNorm", 0.22))
                        self.update()
                        event.accept()
                        return

            if self._caption_selected or self._selected_icon_fx_id:
                self._caption_selected = False
                self._selected_caption_cue_id = None
                self._selected_icon_fx_id = None
                self.update()
                event.accept()
                return

            self.clicked_canvas.emit()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        pos = event.position()
        if self._drag_mode is None:
            corner = self._hit_corner(pos)
            if corner in (0, 3):
                self.setCursor(Qt.CursorShape.SizeFDiagCursor)
            elif corner in (1, 2):
                self.setCursor(Qt.CursorShape.SizeBDiagCursor)
            elif any(r.adjusted(-6, -6, 6, 6).contains(pos) for r, _c, _s in self._rendered_captions) or any(
                r.adjusted(-6, -6, 6, 6).contains(pos) for r, _fid in self._rendered_icons
            ):
                self.setCursor(Qt.CursorShape.SizeAllCursor)
            else:
                self.setCursor(Qt.CursorShape.ArrowCursor)
            super().mouseMoveEvent(event)
            return

        if self._project is None:
            return
        vr = self._last_video_rect

        if self._drag_mode == "icon_move" and self._selected_icon_fx_id and vr.width() > 1 and vr.height() > 1:
            fx = self._project.get_effect(self._selected_icon_fx_id)
            if fx is not None:
                dx_norm = (pos.x() - self._drag_start_pos.x()) / vr.width()
                dy_norm = (pos.y() - self._drag_start_pos.y()) / vr.height()
                nx = max(0.08, min(0.92, self._drag_orig_x_norm + dx_norm))
                ny = max(0.08, min(0.92, self._drag_orig_y_norm + dy_norm))
                fx.settings["xNorm"] = round(nx, 4)
                fx.settings["yNorm"] = round(ny, 4)
                self.update()
                self.style_dragging.emit()
            return

        if not self._last_caption_style_id:
            return
        st = self._project.get_style(self._last_caption_style_id)

        if self._drag_mode == "move" and vr.width() > 1 and vr.height() > 1:
            dx_norm = (pos.x() - self._drag_start_pos.x()) / vr.width()
            dy_norm = (pos.y() - self._drag_start_pos.y()) / vr.height()
            nx = max(0.08, min(0.92, self._drag_orig_x_norm + dx_norm))
            ny = max(0.08, min(0.92, self._drag_orig_y_norm + dy_norm))
            # Magnetic horizontal center snap for effortless alignment
            if abs(nx - 0.5) < 0.025:
                nx = 0.5
                self._snapped_center_x = True
            else:
                self._snapped_center_x = False
            if self._drag_per_cue and self._selected_caption_cue_id:
                cue = self._project.get_cue(self._selected_caption_cue_id)
                if cue is not None:
                    cue.posXNorm = round(nx, 4)
                    cue.posYNorm = round(ny, 4)
            else:
                st.posXNorm = round(nx, 4)
                st.posYNorm = round(ny, 4)
            self.update()
            self.style_dragging.emit()
        elif self._drag_mode == "resize":
            center = self._last_caption_rect.center()
            dx = pos.x() - center.x()
            dy = pos.y() - center.y()
            cur_dist = max(12.0, (dx * dx + dy * dy) ** 0.5)
            ratio = cur_dist / max(20.0, self._drag_orig_dist)
            new_size = max(22, min(120, int(round(self._drag_orig_font_size * ratio))))
            if new_size != st.fontSize:
                st.fontSize = new_size
                self.update()
                self.style_dragging.emit()

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_mode is not None:
            self._drag_mode = None
            self._snapped_center_x = False
            self.update()
            self.style_changed.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # During active playback, fast scaling avoids CPU bilinear bottleneck on 1080p/4K frames;
        # when paused, SmoothPixmapTransform renders crisp inspection quality.
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, not self._is_playing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        w = self.width()
        h = self.height()
        # Soft organic rounded canvas container matching CuClip citrus logo feel
        clip_path = QPainterPath()
        clip_path.addRoundedRect(QRectF(0, 0, w, h), 14, 14)
        painter.setClipPath(clip_path)
        painter.fillRect(0, 0, w, h, QColor("#0F1114"))

        if self._project is None or not self._project.sourceMedia:
            self._paint_empty_state(painter, w, h)
            return

        src_w = self._frame_image.width() if (self._frame_image and not self._frame_image.isNull()) else max(2, self._project.sourceWidth)
        src_h = self._frame_image.height() if (self._frame_image and not self._frame_image.isNull()) else max(2, self._project.sourceHeight)
        geom = compute_canvas_geometry(src_w, src_h, self._project.canvas)

        # Fit output aspect ratio inside widget with clean padding
        pad = 12
        avail_w = max(10, w - 2 * pad)
        avail_h = max(10, h - 2 * pad)
        out_ratio = geom.out_w / float(geom.out_h)
        if avail_w / float(avail_h) > out_ratio:
            disp_h = avail_h
            disp_w = int(round(disp_h * out_ratio))
        else:
            disp_w = avail_w
            disp_h = int(round(disp_w / out_ratio))

        dx = (w - disp_w) // 2
        dy = (h - disp_h) // 2
        target_rect = QRectF(dx, dy, disp_w, disp_h)
        self._last_video_rect = target_rect
        self._last_caption_rect = QRectF()
        self._last_caption_style_id = None
        self._rendered_captions = []
        self._rendered_icons = []

        painter.save()
        painter.setClipRect(target_rect)
        painter.fillRect(target_rect, QColor("#000000"))

        if self._frame_image and not self._frame_image.isNull():
            # Apply shared Zoom/Pop math
            zoom = compute_zoom_pop_at(self._project.effects, self._position_ms)
            # Base crop rect from shared CanvasGeometry
            cx, cy, cw, ch = float(geom.crop_x), float(geom.crop_y), float(geom.crop_w), float(geom.crop_h)
            if zoom.scale > 1.001:
                zw = cw / zoom.scale
                zh = ch / zoom.scale
                zx = cx + (cw - zw) * zoom.focus_x_norm
                zy = cy + (ch - zh) * zoom.focus_y_norm
                src_rect = QRectF(zx, zy, zw, zh)
            else:
                src_rect = QRectF(cx, cy, cw, ch)
            painter.drawImage(target_rect, self._frame_image, src_rect)
        else:
            painter.setPen(QColor("#A7ADB7"))
            painter.drawText(target_rect, Qt.AlignmentFlag.AlignCenter, "Video loaded — press Play or Seek")

        # Paint Focus Vignette & Flash Burst visual effects matching FFmpeg export
        vfx = compute_visual_fx_at(self._project.effects, self._position_ms)
        if vfx.vignette_alpha > 0.01:
            painter.save()
            rad = max(target_rect.width(), target_rect.height()) * 0.68
            grad = QRadialGradient(target_rect.center(), rad)
            grad.setColorAt(0.35, QColor(0, 0, 0, 0))
            grad.setColorAt(1.0, QColor(0, 0, 0, int(min(220, round(255 * vfx.vignette_alpha)))))
            painter.fillRect(target_rect, grad)
            painter.restore()
        if vfx.flash_alpha > 0.01:
            painter.save()
            painter.fillRect(target_rect, QColor(255, 250, 240, int(min(220, round(255 * vfx.flash_alpha)))))
            painter.restore()

        # Paint active icon overlays using shared compute_icon_state_at()
        sx = disp_w / float(geom.out_w)
        sy = disp_h / float(geom.out_h)
        for fx in self._project.effects:
            st = compute_icon_state_at(fx, geom.out_w, geom.out_h, self._position_ms)
            if st is None:
                continue
            pm = self._get_icon_pixmap(st.asset_ref)
            if pm is None:
                continue
            painter.save()
            painter.setOpacity(st.opacity)
            icon_rect = QRectF(dx + st.x * sx, dy + st.y * sy, st.width * sx, st.height * sy)
            painter.drawPixmap(icon_rect.toRect(), pm)
            self._rendered_icons.append((icon_rect, fx.id))
            if self._selected_icon_fx_id == fx.id:
                painter.setOpacity(1.0)
                painter.setPen(QPen(QColor(UI_ACCENT), 1.6, Qt.PenStyle.DashLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(icon_rect.adjusted(-3, -3, 3, 3), 8, 8)
            painter.restore()

        # Paint active subtitles using exact Sinhala-capable font & project StylePreset (independent of UI theme)
        active_cues = sorted(
            [
                c for c in self._project.cues
                if c.startMs <= self._position_ms <= c.endMs and c.text.strip()
            ],
            key=lambda c: (c.track, c.startMs),
        )
        for cue in active_cues:
            style = self._project.get_style(cue.styleId)
            cap_rect = self._paint_cue(painter, target_rect, geom.out_w, geom.out_h, cue, style)
            if not cap_rect.isEmpty():
                self._rendered_captions.append((cap_rect, cue.id, style.id))
                if self._selected_caption_cue_id == cue.id or self._last_caption_rect.isEmpty():
                    self._last_caption_rect = cap_rect
                    self._last_caption_style_id = style.id

        # Magnetic center alignment guide while dragging caption
        if self._snapped_center_x and self._drag_mode == "move":
            painter.save()
            painter.setPen(QPen(QColor(UI_ACCENT), 1.3, Qt.PenStyle.DashLine))
            cx_line = target_rect.center().x()
            painter.drawLine(QPointF(cx_line, target_rect.top()), QPointF(cx_line, target_rect.bottom()))
            painter.restore()

        # Draw CapCut/Canva-style selection bounding box & 4 corner resize handles when selected
        if self._caption_selected and not self._last_caption_rect.isEmpty():
            painter.save()
            sel_rect = self._last_caption_rect
            painter.setPen(QPen(QColor(UI_ACCENT), 1.6, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(sel_rect, 6, 6)
            painter.setPen(QPen(QColor(UI_ACCENT), 2.0))
            painter.setBrush(QColor("#FFFFFF"))
            for pt in self._caption_corners():
                painter.drawEllipse(pt, 5.5, 5.5)
            painter.restore()

        painter.restore()

        # Optional 9:16 Reels / Shorts / TikTok safe-zone overlay guide
        if geom.aspect_mode == "9:16" and self._safe_zone_enabled:
            painter.save()
            # Top UI bar (~10%), Bottom caption/controls (~20%), Right action buttons (~14%)
            safe_rect = QRectF(
                target_rect.left() + target_rect.width() * 0.05,
                target_rect.top() + target_rect.height() * 0.10,
                target_rect.width() * 0.80,
                target_rect.height() * 0.69,
            )
            pen = QPen(QColor(255, 255, 255, 160), 1.3, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(safe_rect, 8, 8)
            painter.setFont(QFont("Nirmala UI", 8, QFont.Weight.DemiBold))
            painter.setPen(QColor(255, 255, 255, 190))
            painter.drawText(safe_rect.adjusted(6, 4, -6, -4), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft, "Reels / Shorts Safe Zone")
            painter.restore()

        # Crisp frame border (copper highlight in 9:16 crop preview mode)
        border_col = QColor(UI_ACCENT) if geom.aspect_mode == "9:16" else QColor("#383D45")
        painter.setPen(QPen(border_col, 2 if geom.aspect_mode == "9:16" else 1))
        painter.drawRect(target_rect)

    def _paint_empty_state(self, painter: QPainter, w: int, h: int) -> None:
        box = QRectF(w * 0.14, h * 0.20, w * 0.72, h * 0.60)
        pen = QPen(QColor(LOGO_COPPER), 2, Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(QColor(255, 255, 255, 6))
        painter.drawRoundedRect(box, 18, 18)

        f1 = QFont("Nirmala UI", 14, QFont.Weight.Bold)
        painter.setFont(f1)
        painter.setPen(QColor("#F5F3EF"))
        painter.drawText(
            QRectF(box.left(), box.top() + box.height() * 0.28, box.width(), 36),
            Qt.AlignmentFlag.AlignCenter,
            "Drop a gameplay video here or click Import Video",
        )
        f2 = QFont("Nirmala UI", 10)
        painter.setFont(f2)
        painter.setPen(QColor("#A7ADB7"))
        painter.drawText(
            QRectF(box.left(), box.top() + box.height() * 0.54, box.width(), 28),
            Qt.AlignmentFlag.AlignCenter,
            "Supports MP4, MKV, MOV, AVI • 100% Local Offline Editing",
        )

    def _paint_cue(
        self,
        painter: QPainter,
        rect: QRectF,
        out_w: int,
        out_h: int,
        cue: Cue,
        style: StylePreset,
    ) -> QRectF:
        scale_y = rect.height() / 1080.0
        font_px = max(13, int(round(style.fontSize * scale_y)))
        font = QFont(style.fontFamily)
        font.setPixelSize(font_px)
        font.setBold(bool(style.bold))
        font.setItalic(bool(style.italic))
        font.setUnderline(bool(style.underline))
        painter.setFont(font)
        fm = QFontMetricsF(font)

        max_chars = 22 if out_w < out_h else 36
        lines = wrap_cue_lines(cue.text, max_chars_per_line=max_chars, max_lines=style.maxLines)
        if not lines:
            return QRectF()

        line_h = fm.height() * 1.18
        total_h = line_h * len(lines)
        max_line_w = max(fm.horizontalAdvance(ln) for ln in lines)
        margin_v = max(12.0, style.marginV * scale_y)

        if cue.posXNorm is not None and cue.posYNorm is not None:
            center_x = rect.left() + rect.width() * max(0.05, min(0.95, cue.posXNorm))
            center_y = rect.top() + rect.height() * max(0.05, min(0.95, cue.posYNorm))
            top_y = center_y - total_h / 2.0
        elif style.posXNorm is not None and style.posYNorm is not None:
            center_x = rect.left() + rect.width() * max(0.05, min(0.95, style.posXNorm))
            center_y = rect.top() + rect.height() * max(0.05, min(0.95, style.posYNorm))
            top_y = center_y - total_h / 2.0 - (cue.track * (total_h + 14.0))
        else:
            center_x = rect.center().x()
            if style.placement == "top":
                top_y = rect.top() + margin_v + (cue.track * (total_h + 14.0))
            elif style.placement == "middle":
                top_y = rect.center().y() - total_h / 2.0 - (cue.track * (total_h + 14.0))
            else:
                top_y = rect.bottom() - margin_v - total_h - (cue.track * (total_h + 14.0))

        pad_x = max(10.0, font_px * 0.42)
        pad_y = max(6.0, font_px * 0.22)
        box_rect = QRectF(
            center_x - max_line_w / 2.0 - pad_x,
            top_y - pad_y,
            max_line_w + 2 * pad_x,
            total_h + 2 * pad_y,
        )

        # Optional translucent background box (used by Clean Sinhala preset)
        if style.backgroundBox:
            painter.setBrush(_qcolor_from_hex(style.backgroundColor, "#B817191C"))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(box_rect, 8, 8)

        fill_col = _qcolor_from_hex(style.fillColor, "#FFFFFF")
        outline_col = _qcolor_from_hex(style.outlineColor, "#111317")
        active_col = _qcolor_from_hex(style.activeWordColor, UI_ACCENT)
        outline_r = max(1.0, style.outlineWidth * scale_y * 0.75)

        can_highlight = (
            style.wordHighlight
            and cue.alignmentValid
            and len(cue.words) > 0
            and len(cue.words) == len(tokenize_words(cue.text))
        )

        # Find active word index if highlighting is valid
        active_idx: Optional[int] = None
        if can_highlight:
            for idx, w_obj in enumerate(cue.words):
                if w_obj.startMs <= self._position_ms <= w_obj.endMs:
                    active_idx = idx
                    break

        word_cursor = 0
        for row_i, line in enumerate(lines):
            baseline_y = top_y + row_i * line_h + fm.ascent()
            line_w = fm.horizontalAdvance(line)
            start_x = center_x - line_w / 2.0

            if not can_highlight or active_idx is None:
                self._draw_outlined_text(painter, start_x, baseline_y, line, fill_col, outline_col, outline_r, style.backgroundBox)
                word_cursor += len(tokenize_words(line))
                continue

            # Draw word-by-word keeping each full Sinhala word shaped intact
            tokens = tokenize_words(line)
            space_w = fm.horizontalAdvance(" ")
            x_pos = start_x
            for tok in tokens:
                col = active_col if word_cursor == active_idx else fill_col
                self._draw_outlined_text(painter, x_pos, baseline_y, tok, col, outline_col, outline_r, style.backgroundBox)
                x_pos += fm.horizontalAdvance(tok) + space_w
                word_cursor += 1

        return box_rect

    @staticmethod
    def _draw_outlined_text(
        painter: QPainter,
        x: float,
        y: float,
        text: str,
        fill_col: QColor,
        outline_col: QColor,
        outline_r: float,
        has_box: bool,
    ) -> None:
        # 8-direction outline preserves Qt's HarfBuzz/DirectWrite Sinhala glyph shaping cleanly!
        if not has_box and outline_r >= 0.8:
            painter.setPen(outline_col)
            offsets = [
                (-outline_r, 0), (outline_r, 0), (0, -outline_r), (0, outline_r),
                (-outline_r * 0.7, -outline_r * 0.7), (outline_r * 0.7, -outline_r * 0.7),
                (-outline_r * 0.7, outline_r * 0.7), (outline_r * 0.7, outline_r * 0.7),
            ]
            for ox, oy in offsets:
                painter.drawText(QPointF(x + ox, y + oy), text)
        painter.setPen(fill_col)
        painter.drawText(QPointF(x, y), text)


class PreviewWidget(QWidget):
    """Complete central video preview panel with Qt Multimedia playback, transport, 9:16 crop controls, and synced narration."""

    position_changed = Signal(int)  # ms
    file_dropped = Signal(str)
    preview_dragging = Signal()
    canvas_changed = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._project: Optional[Project] = None
        self._storage: Optional[ProjectStorage] = None
        self._duration_ms: int = 0
        self._master_volume: float = 0.85
        self._muted: bool = False
        self._is_dark: bool = True
        self._slider_dragging: bool = False

        # Primary video player (Qt Multimedia)
        self._player = QMediaPlayer(self)
        self._audio_out = QAudioOutput(self)
        self._audio_out.setVolume(self._master_volume)
        self._player.setAudioOutput(self._audio_out)

        self._video_sink = QVideoSink(self)
        self._player.setVideoSink(self._video_sink)
        self._video_sink.videoFrameChanged.connect(self._on_video_frame)

        self._player.positionChanged.connect(self._on_player_position)
        self._player.durationChanged.connect(self._on_player_duration)
        self._player.playbackStateChanged.connect(self._on_playback_state)

        # Synchronized narration clip players for live preview audio + ducking
        self._voice_players: Dict[str, tuple[QMediaPlayer, QAudioOutput]] = {}
        self._sync_timer = QTimer(self)
        self._sync_timer.setInterval(33)
        self._sync_timer.timeout.connect(self._sync_narration_and_ducking)

        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        self.canvas = VideoCanvas(self)
        self.canvas.file_dropped.connect(self.file_dropped.emit)
        self.canvas.clicked_canvas.connect(self.toggle_play_pause)
        self.canvas.style_dragging.connect(self.preview_dragging.emit)
        self.canvas.style_changed.connect(self.canvas_changed.emit)
        layout.addWidget(self.canvas, 1)

        # Seek bar
        seek_row = QHBoxLayout()
        self.time_lbl = QLabel("00:00.0 / 00:00.0")
        self.time_lbl.setMinimumWidth(118)
        seek_row.addWidget(self.time_lbl)

        self.seek_slider = SmoothSlider(Qt.Orientation.Horizontal)
        self.seek_slider.setRange(0, 0)
        self.seek_slider.sliderPressed.connect(self._on_slider_pressed)
        self.seek_slider.sliderReleased.connect(self._on_slider_released)
        self.seek_slider.sliderMoved.connect(self._on_slider_moved)
        seek_row.addWidget(self.seek_slider, 1)
        layout.addLayout(seek_row)

        # Transport + Aspect Ratio / Crop + Volume
        ctrl = QHBoxLayout()
        ctrl.setSpacing(6)
        self.btn_back = QPushButton("-2s")
        self.btn_back.setObjectName("CompactButton")
        self.btn_back.setMinimumWidth(54)
        self.btn_back.setIconSize(QSize(14, 14))
        self.btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_back.clicked.connect(lambda: self.seek_ms(self.current_position_ms() - 2000))
        ctrl.addWidget(self.btn_back)

        self.btn_play = QPushButton("Play")
        self.btn_play.setObjectName("PrimaryButton")
        self.btn_play.setMinimumWidth(84)
        self.btn_play.setIconSize(QSize(15, 15))
        self.btn_play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play.clicked.connect(self.toggle_play_pause)
        ctrl.addWidget(self.btn_play)

        self.btn_fwd = QPushButton("+2s")
        self.btn_fwd.setObjectName("CompactButton")
        self.btn_fwd.setMinimumWidth(54)
        self.btn_fwd.setIconSize(QSize(14, 14))
        self.btn_fwd.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fwd.clicked.connect(lambda: self.seek_ms(self.current_position_ms() + 2000))
        ctrl.addWidget(self.btn_fwd)

        ctrl.addSpacing(4)
        ctrl.addWidget(QLabel("Canvas:"))
        self.aspect_combo = QComboBox()
        self.aspect_combo.setMinimumWidth(98)
        self.aspect_combo.addItem("Source Ratio", "source")
        self.aspect_combo.addItem("9:16 Reel", "9:16")
        self.aspect_combo.currentIndexChanged.connect(self._on_aspect_changed)
        ctrl.addWidget(self.aspect_combo)

        self.crop_lbl = QLabel("Crop X:")
        ctrl.addWidget(self.crop_lbl)
        self.crop_slider = SmoothSlider(Qt.Orientation.Horizontal)
        self.crop_slider.setRange(0, 100)
        self.crop_slider.setValue(50)
        self.crop_slider.setMinimumWidth(60)
        self.crop_slider.setMaximumWidth(96)
        self.crop_slider.valueChanged.connect(self._on_crop_changed)
        ctrl.addWidget(self.crop_slider)

        self.btn_safe_zone = QPushButton("Safe")
        self.btn_safe_zone.setObjectName("CompactButton")
        self.btn_safe_zone.setCheckable(True)
        self.btn_safe_zone.setToolTip("Toggle 9:16 Reels / Shorts / TikTok safe-zone guide")
        self.btn_safe_zone.setIconSize(QSize(14, 14))
        self.btn_safe_zone.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_safe_zone.toggled.connect(self.canvas.set_safe_zone_enabled)
        ctrl.addWidget(self.btn_safe_zone)
        self._update_crop_visibility(False)

        ctrl.addStretch()
        self.btn_mute = QPushButton("")
        self.btn_mute.setObjectName("CompactButton")
        self.btn_mute.setFixedWidth(30)
        self.btn_mute.setToolTip("Mute / Unmute (M)")
        self.btn_mute.setIconSize(QSize(15, 15))
        self.btn_mute.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mute.clicked.connect(self.toggle_mute)
        ctrl.addWidget(self.btn_mute)

        self.vol_slider = SmoothSlider(Qt.Orientation.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(int(self._master_volume * 100))
        self.vol_slider.setMinimumWidth(56)
        self.vol_slider.setMaximumWidth(90)
        self.vol_slider.valueChanged.connect(self._on_volume_changed)
        ctrl.addWidget(self.vol_slider)

        layout.addLayout(ctrl)

    def toggle_mute(self) -> None:
        self._muted = not self._muted
        self._audio_out.setVolume(0.0 if self._muted else self._master_volume)
        self.apply_theme_icons(self._is_dark)

    def apply_theme_icons(self, is_dark: bool) -> None:
        self._is_dark = is_dark
        fg = DARK_TEXT if is_dark else LIGHT_TEXT
        self.btn_back.setIcon(svg_icon("rewind", fg, 14))
        self.btn_fwd.setIcon(svg_icon("forward", fg, 14))
        playing = self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        self.btn_play.setIcon(svg_icon("pause" if playing else "play", "#FFFFFF", 15))
        self.btn_safe_zone.setIcon(svg_icon("safe_zone", fg, 14))
        self.btn_mute.setIcon(svg_icon("mute" if self._muted else "volume", fg, 15))

    def _update_crop_visibility(self, visible: bool) -> None:
        self.crop_lbl.setVisible(visible)
        self.crop_slider.setVisible(visible)
        self.btn_safe_zone.setVisible(visible)

    def bind_project(self, project: Project, storage: ProjectStorage) -> None:
        self.stop_all()
        self._project = project
        self._storage = storage
        self.canvas.set_project(project, storage)

        # Sync canvas controls from project
        self.aspect_combo.blockSignals(True)
        idx = self.aspect_combo.findData(project.canvas.aspectMode)
        self.aspect_combo.setCurrentIndex(max(0, idx))
        self.aspect_combo.blockSignals(False)

        self.crop_slider.blockSignals(True)
        self.crop_slider.setValue(int(round(project.canvas.cropXNorm * 100)))
        self.crop_slider.blockSignals(False)
        self._update_crop_visibility(project.canvas.aspectMode == "9:16")

        self._duration_ms = max(0, project.sourceDurationMs)
        self.seek_slider.setRange(0, self._duration_ms)
        self.refresh_voice_players()

        if project.sourceMedia:
            media_path = storage.resolve_path(project.sourceMedia)
            if media_path.exists():
                self._player.setSource(QUrl.fromLocalFile(str(media_path)))
                self._player.pause()
                self.seek_ms(0)
            else:
                self._player.setSource(QUrl())
                self.canvas.set_frame_image(None)
        else:
            self._player.setSource(QUrl())
            self.canvas.set_frame_image(None)
        self._update_time_label(0)

    def refresh_overlay(self) -> None:
        self.canvas.update()

    def refresh_voice_players(self) -> None:
        """Rebuild lightweight Qt Multimedia audio players for all project narration clips."""
        for p, _a in self._voice_players.values():
            p.stop()
            p.deleteLater()
        self._voice_players.clear()

        if not self._project or not self._storage:
            return
        for vc in self._project.voiceClips:
            vpath = self._storage.resolve_path(vc.audioPath)
            if vpath.exists():
                vp = QMediaPlayer(self)
                ao = QAudioOutput(self)
                ao.setVolume(min(1.0, self._master_volume * vc.gain))
                vp.setAudioOutput(ao)
                vp.setSource(QUrl.fromLocalFile(str(vpath)))
                self._voice_players[vc.id] = (vp, ao)

    def stop_all(self) -> None:
        self._sync_timer.stop()
        self._player.stop()
        for vp, _ao in self._voice_players.values():
            vp.stop()

    def current_position_ms(self) -> int:
        return int(self._player.position())

    def toggle_play_pause(self) -> None:
        if not self._project or not self._project.sourceMedia:
            return
        if self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._player.pause()
            for vp, _ao in self._voice_players.values():
                vp.pause()
            self._sync_timer.stop()
        else:
            self._player.play()
            self._sync_timer.start()
            self._sync_narration_and_ducking()

    def seek_ms(self, pos_ms: int) -> None:
        clamped = max(0, min(self._duration_ms if self._duration_ms > 0 else pos_ms, int(pos_ms)))
        self._player.setPosition(clamped)
        self.canvas.set_position_ms(clamped)
        if not self._slider_dragging:
            self.seek_slider.blockSignals(True)
            self.seek_slider.setValue(clamped)
            self.seek_slider.blockSignals(False)
        self._update_time_label(clamped)
        self.position_changed.emit(clamped)
        # Re-sync voice players if currently playing
        for vp, _ao in self._voice_players.values():
            vp.pause()
        if self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._sync_narration_and_ducking()

    def _on_video_frame(self, frame: QVideoFrame) -> None:
        if frame.isValid():
            img = frame.toImage()
            if not img.isNull():
                self.canvas.set_frame_image(img)

    def _on_player_position(self, pos_ms: int) -> None:
        p = int(pos_ms)
        self.canvas.set_position_ms(p)
        if not self._slider_dragging:
            self.seek_slider.blockSignals(True)
            self.seek_slider.setValue(p)
            self.seek_slider.blockSignals(False)
        self._update_time_label(p)
        self.position_changed.emit(p)

    def _on_player_duration(self, dur_ms: int) -> None:
        if dur_ms > 0:
            self._duration_ms = int(dur_ms)
            self.seek_slider.setRange(0, self._duration_ms)
            self._update_time_label(self.current_position_ms())

    def _on_playback_state(self, state: QMediaPlayer.PlaybackState) -> None:
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.canvas.set_playing(playing)
        self.btn_play.setText("Pause" if playing else "Play")
        self.btn_play.setIcon(svg_icon("pause" if playing else "play", "#FFFFFF", 15))
        if not playing:
            self._sync_timer.stop()
            for vp, _ao in self._voice_players.values():
                vp.pause()

    def _sync_narration_and_ducking(self) -> None:
        if not self._project or self._player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
            return
        t_ms = int(self._player.position())
        game_gain = compute_game_gain_at(t_ms, self._project.voiceClips, self._project.audioMix)
        self._audio_out.setVolume(max(0.0, min(1.0, self._master_volume * game_gain)))

        for vc in self._project.voiceClips:
            pair = self._voice_players.get(vc.id)
            if pair is None:
                continue
            vp, ao = pair
            ao.setVolume(max(0.0, min(1.0, self._master_volume * vc.gain)))
            if vc.startMs <= t_ms < vc.endMs:
                desired_offset = t_ms - vc.startMs
                if vp.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                    vp.setPosition(desired_offset)
                    vp.play()
                elif abs(int(vp.position()) - desired_offset) > 220:
                    vp.setPosition(desired_offset)
            else:
                if vp.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                    vp.pause()

    def _on_slider_pressed(self) -> None:
        self._slider_dragging = True

    def _on_slider_moved(self, value: int) -> None:
        self.seek_ms(value)

    def _on_slider_released(self) -> None:
        self._slider_dragging = False
        self.seek_ms(self.seek_slider.value())

    def _on_volume_changed(self, value: int) -> None:
        self._master_volume = max(0.0, min(1.0, value / 100.0))
        self._audio_out.setVolume(self._master_volume)

    def _on_aspect_changed(self) -> None:
        if not self._project:
            return
        mode = str(self.aspect_combo.currentData() or "source")
        self._project.canvas.aspectMode = mode
        self._update_crop_visibility(mode == "9:16")
        self.canvas.update()
        self.canvas_changed.emit()

    def _on_crop_changed(self, val: int) -> None:
        if not self._project:
            return
        self._project.canvas.cropXNorm = max(0.0, min(1.0, val / 100.0))
        self.canvas.update()
        self.preview_dragging.emit()

    def _update_time_label(self, pos_ms: int) -> None:
        text = f"{format_timecode(pos_ms)} / {format_timecode(self._duration_ms)}"
        if self.time_lbl.text() != text:
            self.time_lbl.setText(text)
