"""Instant Dark and Light theme stylesheets implementing the exact CuClip Build Guide palette."""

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
    hover_bg = "#353A42" if is_dark else "#E6E4DC"
    input_bg = "#1C1F23" if is_dark else "#FFFFFF"
    selected_text = "#FFFFFF"

    return f"""
    QMainWindow, QDialog, QWidget {{
        background-color: {base};
        color: {text};
        font-family: "Segoe UI", "Nirmala UI", sans-serif;
        font-size: 13px;
    }}
    QFrame#HeaderBar {{
        background-color: {panel};
        border-bottom: 1px solid {border};
    }}
    QFrame#ToolRail {{
        background-color: {panel};
        border-right: 1px solid {border};
    }}
    QFrame#PanelSurface, QGroupBox {{
        background-color: {panel};
        border: 1px solid {border};
        border-radius: 8px;
    }}
    QGroupBox {{
        margin-top: 10px;
        padding: 10px 8px 8px 8px;
        font-weight: 600;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        subcontrol-position: top left;
        left: 10px;
        padding: 0 4px;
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
        border-radius: 6px;
        padding: 6px 12px;
        font-weight: 500;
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
        opacity: 0.6;
    }}
    QPushButton#PrimaryButton {{
        background-color: {UI_ACCENT};
        color: #FFFFFF;
        border: 1px solid {LOGO_COPPER};
        font-weight: 600;
    }}
    QPushButton#PrimaryButton:hover {{
        background-color: {UI_ACCENT_HOVER};
    }}
    QPushButton#DangerButton {{
        background-color: {DANGER_RED};
        color: #FFFFFF;
        border: none;
        font-weight: 600;
    }}
    QPushButton#RailButton {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 8px;
        padding: 8px 4px;
        font-size: 11px;
        font-weight: 600;
        color: {muted};
        min-height: 46px;
    }}
    QPushButton#RailButton:hover {{
        background-color: {hover_bg};
        color: {text};
    }}
    QPushButton#RailButton:checked {{
        background-color: {UI_ACCENT};
        color: #FFFFFF;
        border-color: {LOGO_COPPER};
    }}
    QPushButton#ThemeToggle {{
        background-color: {elevated};
        color: {text};
        border: 1px solid {border};
        border-radius: 6px;
        padding: 6px 10px;
        font-weight: 600;
    }}
    QPushButton#ThemeToggle:hover {{
        border-color: {UI_ACCENT};
    }}
    QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
        background-color: {input_bg};
        color: {text};
        border: 1px solid {border};
        border-radius: 6px;
        padding: 5px 8px;
        selection-background-color: {UI_ACCENT};
        selection-color: {selected_text};
    }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
        border: 1px solid {UI_ACCENT};
    }}
    QComboBox QAbstractItemView {{
        background-color: {elevated};
        color: {text};
        border: 1px solid {border};
        selection-background-color: {UI_ACCENT};
        selection-color: {selected_text};
    }}
    QListWidget, QTableWidget, QTreeWidget {{
        background-color: {input_bg};
        color: {text};
        border: 1px solid {border};
        border-radius: 6px;
        outline: none;
    }}
    QListWidget::item, QTableWidget::item {{
        padding: 6px;
        border-bottom: 1px solid {border};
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
        padding: 5px 8px;
        font-weight: 600;
    }}
    QTabWidget::pane {{
        border: 1px solid {border};
        border-radius: 6px;
        background-color: {panel};
    }}
    QTabBar::tab {{
        background-color: {base};
        color: {muted};
        border: 1px solid {border};
        border-bottom: none;
        border-top-left-radius: 6px;
        border-top-right-radius: 6px;
        padding: 6px 12px;
        margin-right: 2px;
        font-weight: 600;
    }}
    QTabBar::tab:selected {{
        background-color: {UI_ACCENT};
        color: #FFFFFF;
        border-color: {LOGO_COPPER};
    }}
    QSlider::groove:horizontal {{
        height: 6px;
        background: {border};
        border-radius: 3px;
    }}
    QSlider::sub-page:horizontal {{
        background: {UI_ACCENT};
        border-radius: 3px;
    }}
    QSlider::handle:horizontal {{
        background: {text};
        border: 2px solid {UI_ACCENT};
        width: 14px;
        height: 14px;
        margin: -5px 0;
        border-radius: 7px;
    }}
    QProgressBar {{
        background-color: {input_bg};
        border: 1px solid {border};
        border-radius: 5px;
        text-align: center;
        color: {text};
        height: 18px;
    }}
    QProgressBar::chunk {{
        background-color: {UI_ACCENT};
        border-radius: 4px;
    }}
    QCheckBox::indicator {{
        width: 16px;
        height: 16px;
        border-radius: 4px;
        border: 1px solid {border};
        background-color: {input_bg};
    }}
    QCheckBox::indicator:checked {{
        background-color: {UI_ACCENT};
        border-color: {LOGO_COPPER};
    }}
    QScrollBar:vertical, QScrollBar:horizontal {{
        background: {base};
        width: 10px;
        height: 10px;
        border: none;
    }}
    QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
        background: {border};
        border-radius: 5px;
        min-height: 24px;
        min-width: 24px;
    }}
    QScrollBar::handle:hover {{
        background: {WAVEFORM_TEAL};
    }}
    QScrollBar::add-line, QScrollBar::sub-line {{
        width: 0;
        height: 0;
    }}
    QSplitter::handle {{
        background-color: {border};
    }}
    QStatusBar {{
        background-color: {panel};
        color: {muted};
        border-top: 1px solid {border};
    }}
    """


def apply_theme(app: QApplication, theme: str) -> None:
    """Apply dark or light stylesheet immediately across the entire application."""
    app.setStyleSheet(build_stylesheet(theme))
