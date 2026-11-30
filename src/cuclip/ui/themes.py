"""Instant Dark and Light theme stylesheets with CapCut-inspired flat clean hierarchy and CuClip organic curves."""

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
)


def build_stylesheet(theme: str) -> str:
    is_dark = theme != "light"
    base = DARK_BASE if is_dark else LIGHT_BASE
    panel = DARK_PANEL if is_dark else LIGHT_PANEL
    elevated = DARK_ELEVATED if is_dark else LIGHT_ELEVATED
    border = DARK_BORDER if is_dark else LIGHT_BORDER
    text = DARK_TEXT if is_dark else LIGHT_TEXT
    muted = DARK_MUTED if is_dark else LIGHT_MUTED
    hover_bg = "#323740" if is_dark else "#E5E2D9"
    input_bg = "#1A1D21" if is_dark else "#FFFFFF"
    subtle_border = "rgba(255, 255, 255, 0.07)" if is_dark else "rgba(0, 0, 0, 0.08)"
    divider = "rgba(255, 255, 255, 0.13)" if is_dark else "rgba(0, 0, 0, 0.12)"
    selected_text = "#FFFFFF"

    scroll_idle = "rgba(180, 186, 196, 0.22)" if is_dark else "rgba(90, 95, 105, 0.22)"
    scroll_hover = "rgba(210, 215, 224, 0.58)" if is_dark else "rgba(60, 65, 75, 0.55)"
    scroll_active = UI_ACCENT

    return f"""
    QMainWindow, QDialog, QWidget {{
        background-color: {base};
        color: {text};
        font-family: "Nirmala UI", "Segoe UI", sans-serif;
        font-size: 12px;
    }}
    QScrollArea, QScrollArea > QWidget > QWidget, QStackedWidget {{
        background-color: transparent;
    }}
    QFrame#HeaderBar {{
        background-color: {panel};
        border-bottom: 1px solid {divider};
    }}
    QFrame#ToolRail {{
        background-color: {panel};
        border: 1px solid {subtle_border};
        border-radius: 14px;
    }}
    QFrame#WorkspaceCard {{
        background-color: {panel};
        border: 1px solid {subtle_border};
        border-radius: 14px;
    }}
    QFrame#PanelSurface {{
        background-color: {panel};
        border: 1px solid {subtle_border};
        border-radius: 12px;
    }}
    /* Clean CapCut-style borderless sections: full-width top divider line with title cleanly below it */
    QGroupBox {{
        background-color: transparent;
        border: none;
        border-top: 1px solid {divider};
        border-radius: 0px;
        margin-top: 12px;
        padding: 34px 2px 8px 2px;
        font-size: 12px;
        font-weight: 700;
    }}
    QGroupBox::title {{
        subcontrol-origin: padding;
        subcontrol-position: top left;
        left: 2px;
        top: 10px;
        padding: 0px;
        background-color: transparent;
        color: {text};
    }}
    QLabel {{
        background: transparent;
        color: {text};
        font-size: 12px;
    }}
    QLabel#MutedLabel {{
        color: {muted};
        font-size: 11px;
    }}
    QLabel#StatusBadgeOk {{
        color: {SUCCESS_GREEN};
        font-weight: 600;
        font-size: 11px;
    }}
    QLabel#StatusBadgeWarn {{
        color: {UI_ACCENT};
        font-weight: 600;
        font-size: 11px;
    }}
    QPushButton {{
        background-color: {elevated};
        color: {text};
        border: 1px solid {subtle_border};
        border-radius: 9px;
        padding: 5px 11px;
        min-height: 18px;
        font-size: 11.5px;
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
        opacity: 0.5;
    }}
    QPushButton#PrimaryButton {{
        background-color: {UI_ACCENT};
        color: #FFFFFF;
        border: none;
        border-radius: 9px;
        padding: 6px 13px;
        font-size: 11.5px;
        font-weight: 700;
    }}
    QPushButton#PrimaryButton:hover {{
        background-color: {UI_ACCENT_HOVER};
    }}
    QPushButton#PrimaryButton:pressed {{
        background-color: {LOGO_COPPER};
    }}
    QPushButton#CompactButton {{
        background-color: {elevated};
        color: {text};
        border: 1px solid {subtle_border};
        border-radius: 8px;
        padding: 4px 9px;
        min-height: 18px;
        font-size: 11px;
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
        border-radius: 9px;
        padding: 5px 11px;
        font-size: 11.5px;
        font-weight: 600;
    }}
    QToolButton#RailButton {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 11px;
        padding: 6px 2px;
        font-size: 10px;
        font-weight: 600;
        color: {muted};
        min-height: 44px;
        min-width: 56px;
    }}
    QToolButton#RailButton:hover {{
        background-color: {hover_bg};
        color: {text};
    }}
    QToolButton#RailButton:checked {{
        background-color: {UI_ACCENT};
        color: #FFFFFF;
    }}
    QPushButton#ThemeToggle {{
        background-color: {elevated};
        color: {text};
        border: 1px solid {subtle_border};
        border-radius: 9px;
        padding: 5px 10px;
        font-size: 11.5px;
        font-weight: 600;
    }}
    QPushButton#ThemeToggle:hover {{
        background-color: {hover_bg};
        border-color: {UI_ACCENT};
    }}
    QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
        background-color: {input_bg};
        color: {text};
        border: 1px solid {subtle_border};
        border-radius: 8px;
        padding: 5px 8px;
        min-height: 18px;
        font-size: 11.5px;
        selection-background-color: {UI_ACCENT};
        selection-color: {selected_text};
    }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
        border: 1px solid {UI_ACCENT};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 20px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {elevated};
        color: {text};
        border: 1px solid {border};
        border-radius: 8px;
        padding: 3px;
        font-size: 11.5px;
        selection-background-color: {UI_ACCENT};
        selection-color: {selected_text};
    }}
    QListWidget, QTableWidget, QTreeWidget {{
        background-color: {input_bg};
        color: {text};
        border: 1px solid {subtle_border};
        border-radius: 9px;
        padding: 3px;
        font-size: 11.5px;
        outline: none;
    }}
    QListWidget::item, QTableWidget::item {{
        padding: 5px 7px;
        margin: 1px 0;
        border-radius: 7px;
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
        border-bottom: 1px solid {divider};
        padding: 5px 7px;
        font-size: 11px;
        font-weight: 600;
    }}
    /* Clean CapCut-style flat underline tabs (no inner box border) */
    QTabWidget::pane {{
        border: none;
        border-top: 1px solid {divider};
        background-color: transparent;
        padding-top: 6px;
    }}
    QTabBar::tab {{
        background-color: transparent;
        color: {muted};
        border: none;
        border-bottom: 2px solid transparent;
        padding: 6px 12px;
        margin-right: 4px;
        font-size: 12px;
        font-weight: 600;
    }}
    QTabBar::tab:hover {{
        color: {text};
    }}
    QTabBar::tab:selected {{
        color: {UI_ACCENT};
        border-bottom: 2px solid {UI_ACCENT};
    }}
    QSlider::groove:horizontal {{
        height: 5px;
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
        width: 12px;
        height: 12px;
        margin: -4px 0;
        border-radius: 7px;
    }}
    QProgressBar {{
        background-color: {input_bg};
        border: 1px solid {subtle_border};
        border-radius: 7px;
        text-align: center;
        color: {text};
        font-size: 11px;
        height: 15px;
    }}
    QProgressBar::chunk {{
        background-color: {UI_ACCENT};
        border-radius: 6px;
    }}
    QCheckBox {{
        font-size: 11.5px;
    }}
    QCheckBox::indicator {{
        width: 15px;
        height: 15px;
        border-radius: 5px;
        border: 1.5px solid {border};
        background-color: {input_bg};
    }}
    QCheckBox::indicator:checked {{
        background-color: {UI_ACCENT};
        border-color: {LOGO_COPPER};
    }}
    /* CapCut-style slim floating pill scrollbars (subtle at rest, clear when scrolling/hovering) */
    QScrollBar:vertical {{
        background: transparent;
        width: 6px;
        margin: 3px 1px 3px 1px;
        border: none;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 6px;
        margin: 1px 3px 1px 3px;
        border: none;
    }}
    QScrollBar::handle:vertical {{
        background: {scroll_idle};
        border-radius: 3px;
        min-height: 28px;
    }}
    QScrollBar::handle:horizontal {{
        background: {scroll_idle};
        border-radius: 3px;
        min-width: 28px;
    }}
    QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{
        background: {scroll_hover};
    }}
    QScrollBar::handle:vertical:pressed, QScrollBar::handle:horizontal:pressed {{
        background: {scroll_active};
    }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
        background: transparent;
        width: 0;
        height: 0;
    }}
    QSplitter::handle {{
        background-color: transparent;
    }}
    QStatusBar {{
        background-color: {panel};
        color: {muted};
        border-top: 1px solid {divider};
        font-size: 11px;
        padding: 1px 10px;
    }}
    """


def apply_theme(app: QApplication, theme: str) -> None:
    """Apply dark or light stylesheet immediately across the entire application."""
    app.setStyleSheet(build_stylesheet(theme))
