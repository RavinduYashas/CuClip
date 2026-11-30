"""QApplication bootstrap for CuClip."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from cuclip import __app_name__, __version__
from cuclip.brand import ensure_brand_assets
from cuclip.config import get_app_root, get_brand_dir
from cuclip.project.user_store import UserStore
from cuclip.ui.main_window import MainWindow
from cuclip.ui.themes import apply_theme


def run_app(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv if argv is None else argv)
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(args)
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setOrganizationName("CuClip")

    # Set standalone five-segment copper citrus icon for taskbar and windows
    brand = ensure_brand_assets(get_brand_dir(), project_root=get_app_root())
    if brand.get("icon_png") and brand["icon_png"].exists():
        app.setWindowIcon(QIcon(str(brand["icon_png"])))

    user_store = UserStore()
    apply_theme(app, user_store.theme)

    window = MainWindow(user_store=user_store)
    # Optional CLI arg: open a project.json or import a video directly
    if len(args) > 1:
        arg_path = Path(args[1])
        if arg_path.exists():
            if arg_path.suffix.lower() == ".json" or arg_path.is_dir():
                window.load_project(arg_path)
            else:
                window.import_video(str(arg_path))

    window.show()
    return app.exec()
