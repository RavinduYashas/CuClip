"""Smooth animated UI widgets (fade-transition stacked container)."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEasingCurve, QPropertyAnimation
from PySide6.QtWidgets import QGraphicsOpacityEffect, QStackedWidget, QWidget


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
