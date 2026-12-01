"""Crisp HiDPI SVG UI icons for CuClip, dynamically tinted for Dark/Light themes."""

from __future__ import annotations

from functools import lru_cache
from typing import Dict

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# Minimal Lucide-style rounded-stroke SVG path definitions (24x24 viewBox, stroke-linecap/linejoin=round)
_SVG_PATHS: Dict[str, str] = {
    "transcript": (
        '<rect x="3" y="5" width="18" height="14" rx="3"/>'
        '<line x1="7" y1="12" x2="13" y2="12"/>'
        '<line x1="15" y1="12" x2="17" y2="12"/>'
        '<line x1="7" y1="15.5" x2="10" y2="15.5"/>'
        '<line x1="12" y1="15.5" x2="17" y2="15.5"/>'
    ),
    "styles": (
        '<circle cx="12" cy="12" r="9"/>'
        '<circle cx="9.5" cy="9.5" r="1.2" fill="currentColor"/>'
        '<circle cx="14.5" cy="9.5" r="1.2" fill="currentColor"/>'
        '<circle cx="8.5" cy="14" r="1.2" fill="currentColor"/>'
        '<path d="M14 14.5c0-1.1.9-2 2-2h4.7"/>'
    ),
    "words": (
        '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v17H6.5A2.5 2.5 0 0 0 4 22z"/>'
        '<line x1="8" y1="8" x2="16" y2="8"/>'
        '<line x1="8" y1="12" x2="14" y2="12"/>'
    ),
    "voiceover": (
        '<rect x="9" y="3" width="6" height="11" rx="3"/>'
        '<path d="M5 11a7 7 0 0 0 14 0"/>'
        '<line x1="12" y1="18" x2="12" y2="21"/>'
        '<line x1="8.5" y1="21" x2="15.5" y2="21"/>'
    ),
    "effects": (
        '<path d="M12 3l1.9 4.6L18.5 9.5l-4.6 1.9L12 16l-1.9-4.6L5.5 9.5l4.6-1.9z"/>'
        '<path d="M19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9z"/>'
    ),
    "setup": (
        '<line x1="4" y1="7" x2="20" y2="7"/>'
        '<line x1="4" y1="12" x2="20" y2="12"/>'
        '<line x1="4" y1="17" x2="20" y2="17"/>'
        '<circle cx="9" cy="7" r="2" fill="currentColor"/>'
        '<circle cx="15" cy="12" r="2" fill="currentColor"/>'
        '<circle cx="11" cy="17" r="2" fill="currentColor"/>'
    ),
    "import_video": (
        '<rect x="3" y="5" width="18" height="14" rx="3"/>'
        '<path d="M12 9v6"/><path d="M9 12h6"/>'
    ),
    "open_folder": (
        '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
    ),
    "save": (
        '<path d="M5 3h11l4 4v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/>'
        '<rect x="7" y="13" width="10" height="8" rx="1"/>'
        '<rect x="7" y="3" width="8" height="5" rx="1"/>'
    ),
    "export": (
        '<path d="M12 3v12"/>'
        '<path d="M7.5 7.5L12 3l4.5 4.5"/>'
        '<path d="M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/>'
    ),
    "sun": (
        '<circle cx="12" cy="12" r="4"/>'
        '<line x1="12" y1="2.5" x2="12" y2="5"/>'
        '<line x1="12" y1="19" x2="12" y2="21.5"/>'
        '<line x1="4.9" y1="4.9" x2="6.7" y2="6.7"/>'
        '<line x1="17.3" y1="17.3" x2="19.1" y2="19.1"/>'
        '<line x1="2.5" y1="12" x2="5" y2="12"/>'
        '<line x1="19" y1="12" x2="21.5" y2="12"/>'
        '<line x1="4.9" y1="19.1" x2="6.7" y2="17.3"/>'
        '<line x1="17.3" y1="6.7" x2="19.1" y2="4.9"/>'
    ),
    "moon": (
        '<path d="M20 14.5A8.5 8.5 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>'
    ),
    "play": (
        '<polygon points="7,5 19,12 7,19" fill="currentColor"/>'
    ),
    "pause": (
        '<rect x="6" y="5" width="4" height="14" rx="1.2" fill="currentColor"/>'
        '<rect x="14" y="5" width="4" height="14" rx="1.2" fill="currentColor"/>'
    ),
    "rewind": (
        '<polygon points="11,6 4,12 11,18"/>'
        '<polygon points="19,6 12,12 19,18"/>'
    ),
    "forward": (
        '<polygon points="5,6 12,12 5,18"/>'
        '<polygon points="13,6 20,12 13,18"/>'
    ),
    "volume": (
        '<polygon points="4,9 9,9 14,5 14,19 9,15 4,15"/>'
        '<path d="M17.5 8.5a5 5 0 0 1 0 7"/>'
    ),
    "zoom_in": (
        '<circle cx="11" cy="11" r="7"/>'
        '<line x1="16.5" y1="16.5" x2="21" y2="21"/>'
        '<line x1="8" y1="11" x2="14" y2="11"/>'
        '<line x1="11" y1="8" x2="11" y2="14"/>'
    ),
    "zoom_out": (
        '<circle cx="11" cy="11" r="7"/>'
        '<line x1="16.5" y1="16.5" x2="21" y2="21"/>'
        '<line x1="8" y1="11" x2="14" y2="11"/>'
    ),
    "plus": (
        '<line x1="12" y1="5" x2="12" y2="19"/>'
        '<line x1="5" y1="12" x2="19" y2="12"/>'
    ),
    "split": (
        '<line x1="12" y1="4" x2="12" y2="20" stroke-dasharray="3 2"/>'
        '<path d="M4 9l3 3-3 3"/>'
        '<path d="M20 9l-3 3 3 3"/>'
    ),
    "merge": (
        '<path d="M5 6l5 6-5 6"/>'
        '<path d="M19 6l-5 6 5 6"/>'
    ),
    "trash": (
        '<polyline points="4,7 20,7"/>'
        '<path d="M6 7l1 13a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-13"/>'
        '<path d="M9 7V4h6v3"/>'
    ),
    "listen": (
        '<path d="M4 14v-2a8 8 0 0 1 16 0v2"/>'
        '<rect x="3" y="14" width="4" height="6" rx="1.8"/>'
        '<rect x="17" y="14" width="4" height="6" rx="1.8"/>'
    ),
    "refresh": (
        '<path d="M20 11a8 8 0 1 0 2 5.3"/>'
        '<polyline points="20,4 20,11 13,11"/>'
    ),
    "sparkles": (
        '<path d="M12 3l1.8 4.4L18 9.2l-4.2 1.8L12 15.4l-1.8-4.4L6 9.2l4.2-1.8z"/>'
        '<path d="M18.5 14.5l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z"/>'
    ),
    "undo": (
        '<path d="M9 14L4 9l5-5"/>'
        '<path d="M20 20v-7a4 4 0 0 0-4-4H4"/>'
    ),
    "redo": (
        '<path d="M15 14l5-5-5-5"/>'
        '<path d="M4 20v-7a4 4 0 0 1 4-4h12"/>'
    ),
    "scissors": (
        '<circle cx="6" cy="6" r="3"/>'
        '<circle cx="6" cy="18" r="3"/>'
        '<line x1="20" y1="4" x2="8.12" y2="15.88"/>'
        '<line x1="14.47" y1="14.48" x2="20" y2="20"/>'
        '<line x1="8.12" y1="8.12" x2="12" y2="12"/>'
    ),
    "safe_zone": (
        '<rect x="6" y="2.5" width="12" height="19" rx="2.5"/>'
        '<rect x="8.5" y="5.5" width="7" height="11" rx="1" stroke-dasharray="2 2"/>'
    ),
    "mute": (
        '<polygon points="4,9 9,9 14,5 14,19 9,15 4,15"/>'
        '<line x1="17" y1="9" x2="22" y2="15"/>'
        '<line x1="22" y1="9" x2="17" y2="15"/>'
    ),
    "check": (
        '<polyline points="20,6 9,17 4,12"/>'
    ),
    "clock": (
        '<circle cx="12" cy="12" r="9"/>'
        '<polyline points="12,7 12,12 15.5,14"/>'
    ),
}


@lru_cache(maxsize=256)
def _render_svg_pixmap(name: str, color: str, size: int) -> QPixmap:
    body = _SVG_PATHS.get(name, _SVG_PATHS["sparkles"])
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'width="{size * 2}" height="{size * 2}" fill="none" stroke="{color}" '
        f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" color="{color}">'
        f"{body}</svg>"
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pm = QPixmap(QSize(size * 2, size * 2))
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter)
    painter.end()
    pm.setDevicePixelRatio(2.0)
    return pm


def svg_icon(name: str, color: str = "#F5F3EF", size: int = 18) -> QIcon:
    """Return a crisp HiDPI QIcon for the given icon name and color."""
    return QIcon(_render_svg_pixmap(name, color, size))


def stateful_rail_icon(name: str, normal_color: str, active_color: str = "#FFFFFF", size: int = 20) -> QIcon:
    """Return a QIcon that automatically switches to white when a rail button is checked."""
    icon = QIcon()
    icon.addPixmap(_render_svg_pixmap(name, normal_color, size), QIcon.Mode.Normal, QIcon.State.Off)
    icon.addPixmap(_render_svg_pixmap(name, active_color, size), QIcon.Mode.Normal, QIcon.State.On)
    icon.addPixmap(_render_svg_pixmap(name, active_color, size), QIcon.Mode.Active, QIcon.State.On)
    return icon
