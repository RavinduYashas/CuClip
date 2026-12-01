"""Smooth animated UI widgets (fade-transition stacked container)."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QTimer, Property
from PySide6.QtGui import QColor, QFontMetricsF, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QSlider,
    QStackedWidget,
    QWidget,
)

from cuclip.brand import UI_ACCENT


class SmoothSlider(QSlider):
    """Custom anti-aliased circular-thumb slider with click-anywhere jump and smooth hover expansion."""

    def __init__(self, orientation: Qt.Orientation = Qt.Orientation.Horizontal, parent: Optional[QWidget] = None) -> None:
        super().__init__(orientation, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.setFixedHeight(22)
        self._hover_radius: float = 6.0
        self._hover_anim = QPropertyAnimation(self, b"thumbRadius", self)
        self._hover_anim.setDuration(130)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hovered = False

    def _get_thumb_radius(self) -> float:
        return self._hover_radius

    def _set_thumb_radius(self, r: float) -> None:
        self._hover_radius = r
        self.update()

    thumbRadius = Property(float, _get_thumb_radius, _set_thumb_radius)

    def _animate_radius(self, target: float) -> None:
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover_radius)
        self._hover_anim.setEndValue(target)
        self._hover_anim.start()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self._animate_radius(7.5)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self._animate_radius(6.0)
        super().leaveEvent(event)

    def _pos_to_value(self, x: float) -> int:
        pad = 9.0
        usable = max(1.0, self.width() - 2 * pad)
        frac = max(0.0, min(1.0, (x - pad) / usable))
        return int(round(self.minimum() + frac * (self.maximum() - self.minimum())))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.maximum() > self.minimum():
            self.setSliderDown(True)
            val = self._pos_to_value(event.position().x())
            self.setValue(val)
            self.sliderPressed.emit()
            self.sliderMoved.emit(val)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.isSliderDown() and self.maximum() > self.minimum():
            val = self._pos_to_value(event.position().x())
            self.setValue(val)
            self.sliderMoved.emit(val)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self.isSliderDown():
            self.setSliderDown(False)
            self.sliderReleased.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        pad = 9.0
        cy = self.height() / 2.0
        track_h = 4.5
        track_w = max(4.0, self.width() - 2 * pad)

        span = self.maximum() - self.minimum()
        frac = (self.value() - self.minimum()) / float(span) if span > 0 else 0.0
        frac = max(0.0, min(1.0, frac))
        thumb_x = pad + frac * track_w

        # Background track (subtle neutral pill)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(135, 142, 154, 72))
        p.drawRoundedRect(QRectF(pad, cy - track_h / 2.0, track_w, track_h), track_h / 2.0, track_h / 2.0)

        # Active copper-orange filled track
        accent = QColor(UI_ACCENT)
        if thumb_x > pad:
            p.setBrush(accent)
            p.drawRoundedRect(QRectF(pad, cy - track_h / 2.0, max(track_h, thumb_x - pad), track_h), track_h / 2.0, track_h / 2.0)

        # Soft copper glow halo when hovered or dragged
        r = self._hover_radius
        if self._hovered or self.isSliderDown():
            glow = QColor(UI_ACCENT)
            glow.setAlpha(60 if self.isSliderDown() else 42)
            p.setBrush(glow)
            p.drawEllipse(QPointF(thumb_x, cy), r + 3.5, r + 3.5)

        # Perfectly circular anti-aliased thumb
        p.setBrush(QColor("#FFFFFF"))
        p.setPen(QPen(accent, 2.2))
        p.drawEllipse(QPointF(thumb_x, cy), r, r)


class SmoothStackedWidget(QStackedWidget):
    """QStackedWidget with a subtle 160ms OutCubic fade-in when switching workspace panels."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._anim: Optional[QPropertyAnimation] = None

    def setCurrentIndexSmooth(self, index: int) -> None:
        if index == self.currentIndex() or index < 0 or index >= self.count():
            super().setCurrentIndex(index)
            return
        super().setCurrentIndex(index)
        widget = self.currentWidget()
        if widget is None:
            return
        effect = widget.graphicsEffect()
        if not isinstance(effect, QGraphicsOpacityEffect):
            effect = QGraphicsOpacityEffect(widget)
            widget.setGraphicsEffect(effect)
        effect.setOpacity(0.15)

        if self._anim is not None:
            self._anim.stop()
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(170)
        anim.setStartValue(0.15)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(lambda: widget.setGraphicsEffect(None))
        self._anim = anim
        anim.start()


class ToggleSwitch(QCheckBox):
    """CapCut/iOS-style smooth sliding pill toggle switch (drop-in QCheckBox replacement)."""

    def __init__(self, text: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pos: float = 0.0
        self._anim = QPropertyAnimation(self, b"knobPos", self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._on_toggled)

    def _get_knob_pos(self) -> float:
        return self._pos

    def _set_knob_pos(self, val: float) -> None:
        self._pos = val
        self.update()

    knobPos = Property(float, _get_knob_pos, _set_knob_pos)

    def setChecked(self, checked: bool) -> None:
        super().setChecked(checked)
        self._pos = 1.0 if checked else 0.0
        self.update()

    def _on_toggled(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def sizeHint(self) -> QSize:
        fm = QFontMetricsF(self.font())
        text_w = int(fm.horizontalAdvance(self.text())) + (10 if self.text() else 0)
        return QSize(38 + text_w, max(24, int(fm.height()) + 6))

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        tw, th = 34.0, 18.0
        y0 = (self.height() - th) / 2.0
        track_rect = QRectF(1.0, y0, tw, th)

        # Interpolate track color from muted grey to copper accent
        off_col = QColor(125, 132, 145, 110)
        on_col = QColor(UI_ACCENT)
        r = int(off_col.red() + (on_col.red() - off_col.red()) * self._pos)
        g = int(off_col.green() + (on_col.green() - off_col.green()) * self._pos)
        b = int(off_col.blue() + (on_col.blue() - off_col.blue()) * self._pos)
        a = int(off_col.alpha() + (on_col.alpha() - off_col.alpha()) * self._pos)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(r, g, b, a))
        p.drawRoundedRect(track_rect, th / 2.0, th / 2.0)

        # Sliding circular white knob
        knob_d = 14.0
        kx = 3.0 + self._pos * (tw - knob_d - 4.0)
        ky = y0 + (th - knob_d) / 2.0
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QRectF(kx, ky, knob_d, knob_d))

        if self.text():
            p.setPen(self.palette().color(self.foregroundRole()))
            p.drawText(
                QRectF(tw + 9.0, 0, max(10.0, self.width() - tw - 10.0), self.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                self.text(),
            )


class ToastBanner(QFrame):
    """Non-blocking floating rounded toast notification with smooth fade-in and auto-dismiss."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setStyleSheet(
            "QFrame {"
            "  background-color: rgba(28, 31, 36, 238);"
            "  border: 1px solid #D96B24;"
            "  border-radius: 12px;"
            "}"
            "QLabel { color: #F5F3EF; font-weight: 600; font-size: 12px; background: transparent; }"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 9, 14, 9)
        self._label = QLabel("")
        lay.addWidget(self._label)

        self._effect = QGraphicsOpacityEffect(self)
        self._effect.setOpacity(0.0)
        self.setGraphicsEffect(self._effect)

        self._anim = QPropertyAnimation(self._effect, b"opacity", self)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.finished.connect(self._on_anim_finished)
        self._fading_out = False
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._fade_out)
        self.hide()

    def _on_anim_finished(self) -> None:
        if self._fading_out:
            self.hide()

    def show_message(self, text: str, duration_ms: int = 2400) -> None:
        self._label.setText(text)
        self.adjustSize()
        self._reposition()
        self.show()
        self.raise_()

        self._fading_out = False
        self._hide_timer.stop()
        self._anim.stop()
        self._anim.setDuration(160)
        self._anim.setStartValue(self._effect.opacity())
        self._anim.setEndValue(1.0)
        self._anim.start()
        self._hide_timer.start(duration_ms)

    def _reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        x = max(16, parent.width() - self.width() - 22)
        y = max(16, parent.height() - self.height() - 42)
        self.move(x, y)

    def _fade_out(self) -> None:
        self._fading_out = True
        self._anim.stop()
        self._anim.setDuration(220)
        self._anim.setStartValue(self._effect.opacity())
        self._anim.setEndValue(0.0)
        self._anim.start()
