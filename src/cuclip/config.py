"""Application paths, tool discovery, and runtime configuration for CuClip."""

from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def get_app_root() -> Path:
    """Return the root directory containing assets (supports both source checkout and PyInstaller bundle)."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    # src/cuclip/config.py -> repo root
    return Path(__file__).resolve().parents[2]


def get_user_data_dir() -> Path:
    """Return persistent per-user data directory for settings, global presets, My Words, and cached models."""
    override = os.environ.get("CUCLIP_DATA_DIR")
    if override:
        path = Path(override)
    else:
        appdata = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if appdata:
            path = Path(appdata) / "CuClip"
        else:
            path = Path.home() / ".cuclip"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_models_dir() -> Path:
    d = get_user_data_dir() / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_assets_dir() -> Path:
    return get_app_root() / "assets"


def get_brand_dir() -> Path:
    return get_assets_dir() / "brand"


def get_icons_dir() -> Path:
    return get_assets_dir() / "icons"


def get_fonts_dir() -> Path:
    return get_assets_dir() / "fonts"


def _search_executable(name: str, extra_candidates: list[Path]) -> Optional[Path]:
    # 1. Check bundled tools directory beside executable / app root
    for base in [
        get_app_root() / "tools",
        Path(sys.executable).resolve().parent / "tools",
        Path(sys.executable).resolve().parent,
    ]:
        for sub in [
            base / f"{name}.exe",
            base / name / f"{name}.exe",
            base / name / "bin" / f"{name}.exe",
            base / "ffmpeg" / "bin" / f"{name}.exe",
            base / "espeak-ng" / f"{name}.exe",
        ]:
            if sub.exists():
                return sub

    # 2. Check PATH
    found = shutil.which(name)
    if found:
        return Path(found)

    # 3. Check known Windows install locations (including winget packages)
    for cand in extra_candidates:
        if cand.exists():
            return cand

    # 4. Search winget links/packages directory
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        winget_links = Path(local_app) / "Microsoft" / "WinGet" / "Links" / f"{name}.exe"
        if winget_links.exists():
            return winget_links
        winget_pkgs = Path(local_app) / "Microsoft" / "WinGet" / "Packages"
        if winget_pkgs.exists():
            for match in winget_pkgs.rglob(f"{name}.exe"):
                return match

    return None


def find_ffmpeg() -> Optional[Path]:
    return _search_executable(
        "ffmpeg",
        [
            Path(r"C:\ffmpeg\bin\ffmpeg.exe"),
            Path(r"C:\Program Files\ffmpeg\bin\ffmpeg.exe"),
            Path(r"C:\ProgramData\chocolatey\bin\ffmpeg.exe"),
        ],
    )


def find_ffprobe() -> Optional[Path]:
    ff = find_ffmpeg()
    if ff and (ff.parent / "ffprobe.exe").exists():
        return ff.parent / "ffprobe.exe"
    return _search_executable(
        "ffprobe",
        [
            Path(r"C:\ffmpeg\bin\ffprobe.exe"),
            Path(r"C:\Program Files\ffmpeg\bin\ffprobe.exe"),
            Path(r"C:\ProgramData\chocolatey\bin\ffprobe.exe"),
        ],
    )


def find_espeak_ng() -> Optional[Path]:
    return _search_executable(
        "espeak-ng",
        [
            Path(r"C:\Program Files\eSpeak NG\espeak-ng.exe"),
            Path(r"C:\Program Files (x86)\eSpeak NG\espeak-ng.exe"),
        ],
    )


def find_espeak_data_dir(espeak_exe: Optional[Path] = None) -> Optional[Path]:
    exe = espeak_exe or find_espeak_ng()
    candidates = []
    if exe:
        candidates.extend([
            exe.parent / "espeak-ng-data",
            exe.parent.parent / "share" / "espeak-ng-data",
        ])
    candidates.extend([
        get_app_root() / "tools" / "espeak-ng" / "espeak-ng-data",
        Path(r"C:\Program Files\eSpeak NG\espeak-ng-data"),
        Path(r"C:\Program Files (x86)\eSpeak NG\espeak-ng-data"),
    ])
    for c in candidates:
        if c.exists() and c.is_dir():
            return c
    return None


def find_sinhala_font() -> tuple[str, Optional[Path]]:
    """Return preferred Sinhala-capable font family name and its font file path if found."""
    search_dirs = [
        get_fonts_dir(),
        Path(r"C:\Windows\Fonts"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts",
    ]
    preferred = [
        ("Noto Sans Sinhala", ["NotoSansSinhala-Regular.ttf", "NotoSansSinhala-VariableFont_wdth,wght.ttf"]),
        ("Nirmala UI", ["Nirmala.ttc", "NirmalaB.ttf", "NirmalaS.ttf"]),
        ("Iskoola Pota", ["iskpota.ttf", "iskpotab.ttf"]),
    ]
    for family, filenames in preferred:
        for d in search_dirs:
            if not d.exists():
                continue
            for fn in filenames:
                p = d / fn
                if p.exists():
                    return family, p
    return "Nirmala UI", None


@dataclass
class EnvironmentPaths:
    ffmpeg: Optional[Path]
    ffprobe: Optional[Path]
    espeak_ng: Optional[Path]
    espeak_data: Optional[Path]
    models_dir: Path
    sinhala_font_family: str
    sinhala_font_path: Optional[Path]


def discover_environment() -> EnvironmentPaths:
    espeak = find_espeak_ng()
    font_family, font_path = find_sinhala_font()
    return EnvironmentPaths(
        ffmpeg=find_ffmpeg(),
        ffprobe=find_ffprobe(),
        espeak_ng=espeak,
        espeak_data=find_espeak_data_dir(espeak),
        models_dir=get_models_dir(),
        sinhala_font_family=font_family,
        sinhala_font_path=font_path,
    )
