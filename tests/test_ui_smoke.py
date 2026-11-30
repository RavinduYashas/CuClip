"""Headless PySide6 UI smoke test: verifies brand assets, Dark/Light theme switching, theme persistence, and caption style independence."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from cuclip.project.models import Cue
from cuclip.project.user_store import UserStore
from cuclip.ui.main_window import MainWindow


def test_ui_themes_brand_and_style_independence(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    store = UserStore(tmp_path / "ui_user.json")
    assert store.theme == "dark"

    win = MainWindow(user_store=store)
    assert win.brand_assets["icon_png"].exists()
    assert win.brand_assets["icon_svg"].exists()
    assert win.brand_assets["icon_ico"].exists()

    # Record initial exported caption style colors
    initial_fill = win.project.get_style().fillColor
    initial_active = win.project.get_style().activeWordColor

    # Switch to Light theme -> persists to UserStore AND does not mutate exported subtitle style colors!
    win.toggle_theme()
    assert store.theme == "light"
    assert "Dark" in win.btn_theme.text()
    assert win.project.get_style().fillColor == initial_fill
    assert win.project.get_style().activeWordColor == initial_active

    # Switch back to Dark theme
    win.toggle_theme()
    assert store.theme == "dark"
    assert "Light" in win.btn_theme.text()

    # Add a Sinhala cue and verify transcript panel + preview refresh cleanly without crash
    win.project.cues.append(Cue(id="c_ui", startMs=500, endMs=2500, text="සිංහල + English UI test", alignmentValid=False))
    win._on_project_modified()
    assert win.transcript_panel.cue_list.count() == 1

    # Switch canvas aspect ratio to 9:16 and verify crop control becomes visible
    idx_916 = win.preview.aspect_combo.findData("9:16")
    win.preview.aspect_combo.setCurrentIndex(idx_916)
    assert win.project.canvas.aspectMode == "9:16"
    assert win.preview.crop_slider.isVisibleTo(win.preview)

    win.preview.stop_all()
    win.close()
    win.deleteLater()
    app.processEvents()
