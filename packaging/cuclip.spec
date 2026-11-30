# -*- mode: python ; coding: utf-8 -*-
"""Reproducible PyInstaller Windows build specification for CuClip (onedir distribution)."""

from pathlib import Path

block_cipher = None

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src"
ASSETS = ROOT / "assets"
TOOLS = ROOT / "tools"

datas = []
if ASSETS.exists():
    datas.append((str(ASSETS), "assets"))

# Bundle local portable FFmpeg and eSpeak NG if present in ./tools/
if (TOOLS / "ffmpeg").exists():
    datas.append((str(TOOLS / "ffmpeg"), "tools/ffmpeg"))
if (TOOLS / "espeak-ng").exists():
    datas.append((str(TOOLS / "espeak-ng"), "tools/espeak-ng"))

icon_file = ASSETS / "brand" / "cuclip_icon.ico"

a = Analysis(
    [str(SRC / "cuclip" / "__main__.py")],
    pathex=[str(SRC)],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "faster_whisper",
        "ctranslate2",
        "onnxruntime",
        "av",
        "PySide6.QtMultimedia",
        "PySide6.QtMultimediaWidgets",
        "PySide6.QtSvg",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick",
        "PySide6.Qt3DCore",
        "PySide6.Qt3DRender",
        "PySide6.QtCharts",
        "PySide6.QtQuick",
        "PySide6.QtQml",
        "tkinter",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CuClip",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(icon_file) if icon_file.exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="CuClip",
)
