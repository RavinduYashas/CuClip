# CuClip

Local Windows desktop video subtitling and voiceover editor for Sinhala and English creators.

- **100% Local & Offline**: After the one-time speech model download (or local model directory import), video import, Sinhala/English transcription, voiceover synthesis, editing, saving, and MP4/SRT export work without an internet connection or API key.
- **Tech Stack**: Python 3.11+, PySide6, Qt Multimedia, faster-whisper (CTranslate2 CPU `int8`), eSpeak NG, FFmpeg/FFprobe (`libass`), JSON projects, PyInstaller.

## Project Structure

```text
CuClip/
├── assets/
│   ├── brand/          # Approved 5-segment copper citrus icon (.png, .svg, .ico)
│   ├── fonts/          # Optional custom fonts (defaults to Windows Nirmala UI / Noto Sans Sinhala)
│   └── icons/          # Overlay icons for keyword-to-icon suggestions
├── packaging/
│   ├── cuclip.spec     # Reproducible PyInstaller Windows build spec
│   └── build_windows.ps1
├── scripts/
│   ├── setup_windows.ps1
│   ├── fetch_tools.py  # Downloads portable FFmpeg (with libass) & eSpeak NG into tools/
│   ├── launch.ps1
│   └── create_test_fixture.py
├── src/cuclip/
│   ├── media/          # FFprobe inspection, startup diagnostics, audio waveform peaks
│   ├── project/        # Data models, atomic JSON storage, per-user settings/presets/My Words
│   ├── rendering/      # UTF-8 SRT, Sinhala-safe ASS generator, FFmpeg export pipeline
│   ├── timeline/       # Single shared layout/crop/zoom/ducking math & track controller
│   ├── transcription/  # Local faster-whisper engine, Sinhala grapheme-safe alignment
│   ├── ui/             # PySide6 desktop window, preview, timeline, panels, dark/light themes
│   └── voice/          # Local eSpeak NG synthesis, script splitter, Qt Multimedia mic recorder
└── tests/              # Automated unit, end-to-end pipeline, and UI smoke tests
```

## Windows PowerShell Setup

```powershell
# 1. Create virtual environment, install dependencies, and fetch local FFmpeg + eSpeak NG
.\scripts\setup_windows.ps1
```

## Launch CuClip

```powershell
.\scripts\launch.ps1
# or directly:
.\.venv\Scripts\python.exe -m cuclip
```

### Custom Brand Lockup PNG
If you have the external `Minimal copper citrus CuClip lockup.png` artwork, place it in `assets/brand/` (or the repository root) and CuClip will automatically display it in the header bar while using the five-segment citrus icon for the Windows taskbar.

### First-Time Offline Speech Model Setup
1. Click **Setup / Model** on the left tool rail (or click **Generate Captions** on a video).
2. Choose a multilingual `faster-whisper` model (`small` recommended for Sinhala/English) and click **Download Model**, or click **Import Model Folder...** to import an existing CTranslate2 model directory.
3. Models are cached under `%LOCALAPPDATA%\CuClip\models`. Once cached, CuClip operates fully offline.

## Run Tests

```powershell
.\.venv\Scripts\pytest.exe -v
```

## Build Standalone Windows Executable (PyInstaller)

```powershell
.\packaging\build_windows.ps1
# Run the packaged desktop executable:
.\dist\CuClip\CuClip.exe
```
