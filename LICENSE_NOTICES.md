# CuClip — Dependency Versions & Distribution Notices

When distributing the packaged Windows executable (`dist/CuClip`), keep this notice alongside the build.

| Component | Purpose | License / Distribution Notice |
|---|---|---|
| **Python** (3.13) | Runtime | PSF License |
| **PySide6 / Qt 6** (`PySide6`, `shiboken6`) | Desktop UI, Qt Multimedia playback & recording | LGPLv3 / GPLv3 (Qt Company) — dynamically linked |
| **faster-whisper** | Local speech-to-text interface | MIT License |
| **CTranslate2** | CPU `int8` inference backend | MIT License |
| **ONNX Runtime** | Silero VAD inference | MIT License |
| **Pillow** | Brand & icon image processing | HPND / MIT-CMU License |
| **NumPy** | Audio waveform peak analysis | BSD-3-Clause License |
| **eSpeak NG** (1.52.0) | Local Sinhala & English speech synthesis | GPLv3 (invoked as separate local binary in `tools/espeak-ng/`) |
| **FFmpeg / FFprobe** (BtbN GPL build with `libass`, `libx264`) | Media probing, audio mixing, subtitle burn-in, MP4 export | GPLv3 / LGPL (invoked as separate local binaries in `tools/ffmpeg/`) |
| **Windows Nirmala UI** | System Sinhala/Latin font | Included with Microsoft Windows (not redistributed in bundle) |
