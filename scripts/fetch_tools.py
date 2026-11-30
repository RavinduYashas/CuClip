"""Reproducible downloader/unpacker for local Windows FFmpeg (with libass) and eSpeak NG into ./tools/."""

from __future__ import annotations

import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
DOWNLOADS = TOOLS / "downloads"

FFMPEG_URL = "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/latest/ffmpeg-n8.1-latest-win64-gpl-8.1.zip"
ESPEAK_URL = "https://github.com/espeak-ng/espeak-ng/releases/download/1.52.0/espeak-ng.msi"


def download_file(url: str, dest: Path, label: str) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "CuClip-Setup/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        last_pct = -10
        with open(dest, "wb") as out:
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if total > 0:
                    pct = int((done / total) * 100)
                    if pct >= last_pct + 10:
                        print(f"[{label}] {pct}% ({done / 1_048_576:.1f} / {total / 1_048_576:.1f} MB)", flush=True)
                        last_pct = pct
    print(f"[{label}] Downloaded {dest.name} ({dest.stat().st_size / 1_048_576:.1f} MB)", flush=True)
    return dest


def setup_espeak() -> None:
    target = TOOLS / "espeak-ng"
    exe = target / "espeak-ng.exe"
    if exe.exists() and (target / "espeak-ng-data").is_dir():
        print(f"[eSpeak NG] Already present at {exe}", flush=True)
        return

    target.mkdir(parents=True, exist_ok=True)
    msi_path = DOWNLOADS / "espeak-ng.msi"
    download_file(ESPEAK_URL, msi_path, "eSpeak NG")

    print("[eSpeak NG] Unpacking MSI locally (no elevation needed)...", flush=True)
    subprocess.run(
        ["msiexec.exe", "/a", str(msi_path), "/qn", f"TARGETDIR={target}"],
        check=True,
    )
    nested = next(target.rglob("espeak-ng.exe"), None)
    if nested is None:
        raise RuntimeError("espeak-ng.exe not found after unpacking MSI.")
    if nested.parent != target:
        for item in nested.parent.iterdir():
            dest = target / item.name
            if item.is_dir():
                shutil.copytree(item, dest, dirs_exist_ok=True)
            else:
                shutil.copy2(item, dest)
    print(f"[eSpeak NG] Ready at {target / 'espeak-ng.exe'}", flush=True)


def setup_ffmpeg() -> None:
    target = TOOLS / "ffmpeg"
    ff = target / "ffmpeg.exe"
    fp = target / "ffprobe.exe"
    if ff.exists() and fp.exists():
        print(f"[FFmpeg] Already present at {ff}", flush=True)
        return

    target.mkdir(parents=True, exist_ok=True)
    zip_path = DOWNLOADS / "ffmpeg-win64-gpl.zip"
    download_file(FFMPEG_URL, zip_path, "FFmpeg")

    print("[FFmpeg] Extracting ffmpeg.exe and ffprobe.exe...", flush=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.namelist():
            low = member.lower()
            if low.endswith("/bin/ffmpeg.exe"):
                with zf.open(member) as src, open(ff, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            elif low.endswith("/bin/ffprobe.exe"):
                with zf.open(member) as src, open(fp, "wb") as dst:
                    shutil.copyfileobj(src, dst)
    if not ff.exists() or not fp.exists():
        raise RuntimeError("Failed to extract ffmpeg.exe / ffprobe.exe from archive.")
    print(f"[FFmpeg] Ready at {ff}", flush=True)


def main() -> int:
    setup_espeak()
    setup_ffmpeg()
    shutil.rmtree(DOWNLOADS, ignore_errors=True)
    print("\nVerifying binaries...", flush=True)
    subprocess.run(
        [str(TOOLS / "espeak-ng" / "espeak-ng.exe"), "--path", str(TOOLS / "espeak-ng"), "--version"],
        check=True,
    )
    out = subprocess.check_output([str(TOOLS / "ffmpeg" / "ffmpeg.exe"), "-version"], text=True)
    print(out.splitlines()[0], flush=True)
    filters = subprocess.check_output([str(TOOLS / "ffmpeg" / "ffmpeg.exe"), "-hide_banner", "-filters"], text=True)
    has_ass = " ass " in filters
    print(f"FFmpeg libass filter present: {has_ass}", flush=True)
    return 0 if has_ass else 1


if __name__ == "__main__":
    raise SystemExit(main())
