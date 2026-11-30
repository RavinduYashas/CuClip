"""Local offline speech synthesis via eSpeak NG with Sinhala/English support and voice variant presets."""

from __future__ import annotations

import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from cuclip.config import discover_environment


def _no_window_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass(frozen=True)
class EspeakVoicePreset:
    name: str
    description: str
    variant_suffix: str  # e.g. m3, f3, m1 (applied if installed)
    speed_wpm: int
    pitch: int


VOICE_PRESETS: List[EspeakVoicePreset] = [
    EspeakVoicePreset(
        name="Deep Narrator",
        description="Lower pitch, steady storytelling pace",
        variant_suffix="m3",
        speed_wpm=148,
        pitch=36,
    ),
    EspeakVoicePreset(
        name="Bright",
        description="Clear, slightly brighter tone",
        variant_suffix="f3",
        speed_wpm=165,
        pitch=62,
    ),
    EspeakVoicePreset(
        name="Fast Gaming",
        description="Energetic, punchy pace for gameplay highlights",
        variant_suffix="m1",
        speed_wpm=192,
        pitch=54,
    ),
]

PRESET_BY_NAME: Dict[str, EspeakVoicePreset] = {p.name: p for p in VOICE_PRESETS}


@dataclass
class VoiceVariantInfo:
    code: str  # e.g. "default", "m1", "m3", "f3"
    label: str


def wav_duration_ms(wav_path: Path) -> int:
    """Read exact WAV duration in integer milliseconds."""
    with wave.open(str(wav_path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        if rate <= 0:
            return 0
        return max(1, int(round((frames / float(rate)) * 1000.0)))


class EspeakEngine:
    """Wraps local eSpeak NG CLI for Sinhala and English voiceover generation."""

    def __init__(
        self,
        espeak_exe: Optional[Path] = None,
        data_dir: Optional[Path] = None,
    ) -> None:
        env = discover_environment()
        self.espeak_exe = espeak_exe or env.espeak_ng
        self.data_dir = data_dir or env.espeak_data

    def is_available(self) -> bool:
        return bool(self.espeak_exe and self.espeak_exe.exists())

    def list_installed_variants(self) -> List[VoiceVariantInfo]:
        """Inspect installed eSpeak NG !v voice variants on disk."""
        variants = [VoiceVariantInfo(code="", label="Default")]
        v_dir = (self.data_dir / "voices" / "!v") if self.data_dir else None
        if v_dir and v_dir.is_dir():
            preferred_order = ["m1", "m2", "m3", "m4", "m5", "f1", "f2", "f3", "f4", "croak", "whisper"]
            found_files = {p.name for p in v_dir.iterdir() if p.is_file()}
            seen = set()
            for code in preferred_order:
                if code in found_files:
                    variants.append(VoiceVariantInfo(code=code, label=f"Variant +{code}"))
                    seen.add(code)
            for name in sorted(found_files):
                if name not in seen and not name.startswith("."):
                    variants.append(VoiceVariantInfo(code=name, label=f"Variant +{name}"))
        return variants

    def resolve_voice_arg(self, language: str, variant_suffix: str) -> str:
        """Build eSpeak NG -v argument using only installed variants."""
        base_lang = "si" if language.lower().startswith("si") else "en"
        suffix = (variant_suffix or "").strip().lstrip("+")
        if suffix and self.data_dir:
            v_file = self.data_dir / "voices" / "!v" / suffix
            if v_file.exists():
                return f"{base_lang}+{suffix}"
        return base_lang

    def synthesize_to_wav(
        self,
        text: str,
        output_wav: Path,
        language: str = "si",
        variant_suffix: str = "m3",
        speed_wpm: int = 155,
        pitch: int = 48,
    ) -> tuple[Path, int]:
        """Synthesize UTF-8 Sinhala or English text to a local WAV file and return (path, duration_ms)."""
        clean_text = text.strip()
        if not clean_text:
            raise ValueError("Cannot synthesize empty narration text.")
        if not self.is_available():
            raise RuntimeError(
                "eSpeak NG was not found. Install it with 'winget install eSpeak-NG.eSpeak-NG' "
                "or run scripts/setup_windows.ps1."
            )

        out = Path(output_wav).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        voice_arg = self.resolve_voice_arg(language, variant_suffix)
        speed = max(80, min(320, int(speed_wpm)))
        pitch_clamped = max(0, min(99, int(pitch)))

        cmd = [
            str(self.espeak_exe),
            "-v",
            voice_arg,
            "-s",
            str(speed),
            "-p",
            str(pitch_clamped),
            "-b",
            "1",  # UTF-8 input encoding (essential for Sinhala on Windows)
            "-w",
            str(out),
        ]
        if self.data_dir and self.data_dir.exists():
            cmd.extend(["--path", str(self.data_dir.parent)])

        # Pass text via UTF-8 stdin so Windows command-line codepage never mangles Sinhala characters
        proc = subprocess.run(
            cmd,
            input=clean_text.encode("utf-8"),
            capture_output=True,
            creationflags=_no_window_flags(),
            timeout=60,
        )
        if proc.returncode != 0 or not out.exists() or out.stat().st_size <= 44:
            stderr = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"eSpeak NG synthesis failed (voice={voice_arg}): {stderr}")

        dur_ms = wav_duration_ms(out)
        return out, dur_ms
