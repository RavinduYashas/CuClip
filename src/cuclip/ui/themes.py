"""Instant Dark and Light theme stylesheets with soft organic rounded geometry inspired by the CuClip citrus logo."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication

from cuclip.brand import (
    DANGER_RED,
    DARK_BASE,
    DARK_BORDER,
    DARK_ELEVATED,
    DARK_MUTED,
    DARK_PANEL,
    DARK_TEXT,
    LIGHT_BASE,
    LIGHT_BORDER,
    LIGHT_ELEVATED,
    LIGHT_MUTED,
    LIGHT_PANEL,
    LIGHT_TEXT,
    LOGO_COPPER,
    SUCCESS_GREEN,
    UI_ACCENT,
    UI_ACCENT_HOVER,
    WAVEFORM_TEAL,
)


def build_stylesheet(theme: str) -> str:
    is_dark = theme != "light"
    base = DARK_BASE if is_dark else LIGHT_BASE
    panel = DARK_PANEL if is_dark else LIGHT_PANEL
    elevated = DARK_ELEVATED if is_dark else LIGHT_ELEVATED
    border = DARK_BORDER if is_dark else LIGHT_BORDER
    text = DARK_TEXT if is_dark else LIGHT_TEXT
    muted = DARK_MUTED if is_dark else LIGHT_MUTED
    hover_bg = "#353B45" if is_dark else "#E5E2D9"
    input_bg = "#1B1E23" if is_dark else "#FFFFFF"
    selected_text = "#FFFFFF"

    return f"""
    QMainWindow, QDialog, QWidget {{
        background-color: {base};
        color: {text};
        font-family: "Nirmala UI", "Segoe UI", sans-serif;
        font-size: 13px;
    }}
    QFrame#HeaderBar {{
        background-color: {panel};
        border-bottom: 1px solid {border};
    }}
    QFrame#ToolRail {{
        background-color: {panel};
        border: 1px solid {border};
        border-radius: 16px;
    }}
    QFrame#WorkspaceCard {{
        background-color: {panel};
        border: 1px solid {border};
        border-radius: 16px;
    }}
    QFrame#PanelSurface, QGroupBox {{
        background-color: {panel};
        border: 1px solid {border};
        border-radius: 14px;
    }}
    QGroupBox {{
        margin-top: 12px;
        padding: 12px 10px 10px 10px;
        font-weight: 600;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        subcontrol-position: top left;
        left: 12px;
        padding: 0 6px;
        color: {text};
    }}
    QLabel {{
        background: transparent;
        color: {text};
    }}
    QLabel#MutedLabel {{
        color: {muted};
        font-size: 12px;
    }}
    QLabel#StatusBadgeOk {{
        color: {SUCCESS_GREEN};
        font-weight: 600;
    }}
    QLabel#StatusBadgeWarn {{
        color: {UI_ACCENT};
        font-weight: 600;
    }}
    QPushButton {{
        background-color: {elevated};
        color: {text};
        border: 1px solid {border};
        border-radius: 11px;
        padding: 7px 14px;
        min-height: 20px;
        font-weight: 600;
    }}
    QPushButton:hover {{
        background-color: {hover_bg};
        border-color: {UI_ACCENT};
    }}
    QPushButton:pressed {{
        background-color: {UI_ACCENT};
        color: {selected_text};
    }}
    QPushButton:disabled {{
        color: {muted};
        opacity: 0.55;
    }}
    QPushButton#PrimaryButton {{
        background-color: {UI_ACCENT};
        color: #FFFFFF;
        border: 1px solid {LOGO_COPPER};
        border-radius: 12px;
        padding: 8px 16px;
        font-weight: 700;
    }}
    QPushButton#PrimaryButton:hover {{
        background-color: {UI_ACCENT_HOVER};
        border-color: {UI_ACCENT_HOVER};
    }}
    QPushButton#PrimaryButton:pressed {{
        background-color: {LOGO_COPPER};
    }}
    QPushButton#CompactButton {{
        background-color: {elevated};
        color: {text};
        border: 1px solid {border};
        border-radius: 10px;
        padding: 5px 10px;
        min-height: 20px;
        font-weight: 600;
    }}
    QPushButton#CompactButton:hover {{
        background-color: {hover_bg};
        border-color: {UI_ACCENT};
    }}
    QPushButton#DangerButton {{
        background-color: {DANGER_RED};
        color: #FFFFFF;
        border: none;
        border-radius: 11px;
        padding: 7px 14px;
        font-weight: 600;
    }}
    QToolButton#RailButton {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 14px;
        padding: 8px 4px;
        font-size: 11px;
        font-weight: 600;
        color: {muted};
        min-height: 54px;
        min-width: 72px;
    }}
    QToolButton#RailButton:hover {{
        background-color: {hover_bg};
        color: {text};
        border-color: {border};
    }}
    QToolButton#RailButton:checked {{
        background-color: {UI_ACCENT};
        color: #FFFFFF;
        border-color: {LOGO_COPPER};
    }}
    QPushButton#ThemeToggle {{
        background-color: {elevated};
        color: {text};
        border: 1px solid {border};
        border-radius: 12px;
        padding: 7px 13px;
        font-weight: 600;
    }}
    QPushButton#ThemeToggle:hover {{
        background-color: {hover_bg};
        border-color: {UI_ACCENT};
    }}
    QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
        background-color: {input_bg};
        color: {text};
        border: 1px solid {border};
        border-radius: 10px;
        padding: 6px 10px;
        min-height: 20px;
        selection-background-color: {UI_ACCENT};
        selection-color: {selected_text};
    }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
        border: 1.5px solid {UI_ACCENT};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {elevated};
        color: {text};
        border: 1px solid {border};
        border-radius: 10px;
        padding: 4px;
        selection-background-color: {UI_ACCENT};
        selection-color: {selected_text};
    }}
    QListWidget, QTableWidget, QTreeWidget {{
        background-color: {input_bg};
        color: {text};
        border: 1px solid {border};
        border-radius: 12px;
        padding: 4px;
        outline: none;
    }}
    QListWidget::item, QTableWidget::item {{
        padding: 7px 9px;
        margin: 2px 0;
        border-radius: 9px;
        border: none;
    }}
    QListWidget::item:hover {{
        background-color: {hover_bg};
    }}
    QListWidget::item:selected, QTableWidget::item:selected {{
        background-color: {UI_ACCENT};
        color: {selected_text};
    }}
    QHeaderView::section {{
        background-color: {panel};
        color: {muted};
        border: none;
        border-bottom: 1px solid {border};
        padding: 6px 8px;
        font-weight: 600;
    }}
    QTabWidget::pane {{
        border: 1px solid {border};
        border-radius: 14px;
        background-color: {panel};
        top: -1px;
    }}
    QTabBar::tab {{
        background-color: {base};
        color: {muted};
        border: 1px solid {border};
        border-radius: 11px;
        padding: 7px 14px;
        margin-right: 5px;
        margin-bottom: 6px;
        font-weight: 600;
    }}
    QTabBar::tab:hover {{
        color: {text};
        border-color: {UI_ACCENT};
    }}
    QTabBar::tab:selected {{
        background-color: {UI_ACCENT};
        color: #FFFFFF;
        border-color: {LOGO_COPPER};
    }}
    QSlider::groove:horizontal {{
        height: 7px;
        background: {border};
        border-radius: 4px;
    }}
    QSlider::sub-page:horizontal {{
        background: {UI_ACCENT};
        border-radius: 4px;
    }}
    QSlider::handle:horizontal {{
        background: {text};
        border: 2.5px solid {UI_ACCENT};
        width: 15px;
        height: 15px;
        margin: -5px 0;
        border-radius: 9px;
    }}
    QProgressBar {{
        background-color: {input_bg};
        border: 1px solid {border};
        border-radius: 9px;
        text-align: center;
        color: {text};
        height: 18px;
    }}
    QProgressBar::chunk {{
        background-color: {UI_ACCENT};
        border-radius: 8px;
    }}
    QCheckBox::indicator {{
        width: 18px;
        height: 18px;
        border-radius: 6px;
        border: 1.5px solid {border};
        background-color: {input_bg};
    }}
    QCheckBox::indicator:checked {{
        background-color: {UI_ACCENT};
        border-color: {LOGO_COPPER};
    }}
    QScrollBar:vertical, QScrollBar:horizontal {{
        background: transparent;
        width: 10px;
        height: 10px;
        border: none;
    }}
    QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
        background: {border};
        border-radius: 5px;
        min-height: 26px;
        min-width: 26px;
    }}
    QScrollBar::handle:hover {{
        background: {WAVEFORM_TEAL};
    }}
    QScrollBar::add-line, QScrollBar::sub-line {{
        width: 0;
        height: 0;
    }}
    QSplitter::handle {{
        background-color: transparent;
    }}
    QStatusBar {{
        background-color: {panel};
        color: {muted};
        border-top: 1px solid {border};
        padding: 2px 10px;
    }}
    """


def apply_theme(app: QApplication, theme: str) -> None:
    """Apply dark or light stylesheet immediately across the entire application."""
    app.setStyleSheet(build_stylesheet(theme))
