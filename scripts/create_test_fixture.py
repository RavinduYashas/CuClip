"""Generates a reproducible 30-second gameplay-style test clip (1280x720, 30fps) with spoken speech + game bed."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cuclip.config import discover_environment  # noqa: E402
from cuclip.voice.espeak_engine import EspeakEngine  # noqa: E402


def create_sample_clip(output_mp4: Path, duration_sec: int = 30) -> Path:
    env = discover_environment()
    if not env.ffmpeg or not env.ffmpeg.exists():
        raise RuntimeError("FFmpeg not found. Run scripts/fetch_tools.py first.")

    output_mp4 = Path(output_mp4).resolve()
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    espeak = EspeakEngine()

    with tempfile.TemporaryDirectory(prefix="cuclip_fix_") as tmp:
        tmp_dir = Path(tmp)
        speech_wavs = []
        if espeak.is_available():
            # Generate two clear spoken lines inside the clip (at 1.0s and 10.5s) to exercise ASR + My Words + Parachute cue
            w1, _ = espeak.synthesize_to_wav(
                "Welcome back to Los Santos bike jump challenge.",
                tmp_dir / "line1.wav",
                language="en",
                variant_suffix="m3",
                speed_wpm=150,
            )
            w2, _ = espeak.synthesize_to_wav(
                "Watch the parachute open right over the city.",
                tmp_dir / "line2.wav",
                language="en",
                variant_suffix="m3",
                speed_wpm=150,
            )
            speech_wavs = [(1000, w1), (10500, w2)]

        cmd = [
            str(env.ffmpeg),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            # Animated 1280x720 30fps test video source (visual motion makes zoom/crop clearly inspectable)
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size=1280x720:rate=30:duration={duration_sec}",
            # Subtle ambient game-audio tone bed
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=220:sample_rate=48000:duration={duration_sec}",
        ]
        for _delay, wp in speech_wavs:
            cmd.extend(["-i", str(wp)])

        if speech_wavs:
            a_parts = ["[1:a]volume=0.14,aformat=sample_fmts=fltp:channel_layouts=stereo[bed]"]
            mix_in = ["[bed]"]
            for idx, (delay_ms, _wp) in enumerate(speech_wavs, start=2):
                a_parts.append(
                    f"[{idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                    f"volume=1.1,adelay={delay_ms}|{delay_ms}[sp{idx}]"
                )
                mix_in.append(f"[sp{idx}]")
            a_parts.append(f"{''.join(mix_in)}amix=inputs={len(mix_in)}:duration=first:normalize=0[aout]")
            filter_audio = ";".join(a_parts)
            cmd.extend(["-filter_complex", filter_audio, "-map", "0:v", "-map", "[aout]"])
        else:
            cmd.extend(["-map", "0:v", "-map", "1:a", "-af", "volume=0.18"])

        cmd.extend(
            [
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-t",
                str(duration_sec),
                str(output_mp4),
            ]
        )
        subprocess.run(cmd, check=True)
    return output_mp4


if __name__ == "__main__":
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else (ROOT / "tests" / "fixtures" / "sample_gta_30s.mp4")
    out = create_sample_clip(dest)
    print(f"Created reproducible test clip: {out}")
