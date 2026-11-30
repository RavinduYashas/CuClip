"""End-to-end Milestone 1 & 2 verification: fixture video, Sinhala narration at 00:04, save/reopen, Source + 9:16 MP4 & SRT export, silent video, cancelled export."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from create_test_fixture import create_sample_clip  # noqa: E402
from cuclip.config import discover_environment  # noqa: E402
from cuclip.media.probe import check_environment, probe_media  # noqa: E402
from cuclip.project.models import Cue, EffectItem, Project, VoiceClip, WordTiming  # noqa: E402
from cuclip.project.storage import ProjectStorage  # noqa: E402
from cuclip.rendering.exporter import ExportCancelled, ExportOptions, VideoExporter  # noqa: E402
from cuclip.transcription.alignment import apply_cue_text_edit  # noqa: E402
from cuclip.voice.espeak_engine import EspeakEngine  # noqa: E402


def _measure_audio_rms(ffmpeg_exe: Path, media_path: Path, start_s: float, duration_s: float) -> float:
    cmd = [
        str(ffmpeg_exe),
        "-v",
        "error",
        "-ss",
        f"{start_s:.3f}",
        "-t",
        f"{duration_s:.3f}",
        "-i",
        str(media_path),
        "-ac",
        "1",
        "-ar",
        "16000",
        "-f",
        "s16le",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=True)
    samples = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    if samples.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(samples ** 2)))


def test_full_end_to_end_export_both_ratios_and_reopen(tmp_path: Path) -> None:
    env = discover_environment()
    if not (env.ffmpeg and env.ffprobe and env.espeak_ng):
        pytest.skip("Local FFmpeg/FFprobe/eSpeak NG required for end-to-end export test")

    # 1. Create reproducible 10s sample clip (fast test runtime, full 1280x720 30fps with speech + game bed)
    src_video = create_sample_clip(tmp_path / "gta_jump_sample.mp4", duration_sec=10)
    src_info = probe_media(src_video)
    assert src_info.has_video and src_info.has_audio
    assert src_info.width == 1280 and src_info.height == 720

    # 2. Build project, simulate caption edit ("los santos" -> "Los Santos"), add Sinhala TTS at 00:04 (4000ms)
    proj_dir = tmp_path / "cuclip_e2e_proj"
    storage = ProjectStorage(proj_dir)
    project = Project(
        name="GTA Demo E2E",
        sourceMedia=storage.to_relative_path(src_video),
        sourceDurationMs=src_info.duration_ms,
        sourceWidth=src_info.width,
        sourceHeight=src_info.height,
        sourceFps=src_info.fps,
        sourceHasAudio=src_info.has_audio,
    )

    cue_asr = Cue(
        id="cue_asr_1",
        startMs=900,
        endMs=3400,
        text="Welcome back to los santos bike jump",
        words=[
            WordTiming("Welcome", 900, 1300),
            WordTiming("back", 1300, 1600),
            WordTiming("to", 1600, 1800),
            WordTiming("los", 1800, 2200),
            WordTiming("santos", 2200, 2600),
            WordTiming("bike", 2600, 3000),
            WordTiming("jump", 3000, 3400),
        ],
        styleId="gaming_pop",
        alignmentValid=True,
    )
    apply_cue_text_edit(cue_asr, "Welcome back to Los Santos bike jump")
    project.cues.append(cue_asr)

    # Synthesize Sinhala narration at 00:04 (4000ms)
    sinhala_line = "මෙන්න සුපිරි Los Santos පැනීම!"
    espeak = EspeakEngine()
    tts_wav, tts_dur_ms = espeak.synthesize_to_wav(
        sinhala_line,
        storage.tts_dir / "narration_4s.wav",
        language="si",
        variant_suffix="m3",
        speed_wpm=150,
    )
    vc = VoiceClip(
        id="voice_4s",
        audioPath=storage.to_relative_path(tts_wav),
        startMs=4000,
        durationMs=tts_dur_ms,
        gain=1.2,
        type="tts",
        script=sinhala_line,
    )
    project.voiceClips.append(vc)
    project.cues.append(
        Cue(
            id="cue_voice_4s",
            startMs=4000,
            endMs=4000 + tts_dur_ms,
            text=sinhala_line,
            words=[],
            styleId="gaming_pop",
            linkedVoiceId=vc.id,
            alignmentValid=False,
        )
    )
    # Add parachute icon overlay + frame-specific Zoom effect
    project.effects.append(
        EffectItem(id="fx_icon", kind="icon", startMs=4200, endMs=5800, assetRef="parachute", settings={"xNorm": 0.82, "yNorm": 0.22, "scale": 0.18})
    )
    project.effects.append(
        EffectItem(id="fx_zoom", kind="zoom", startMs=6000, endMs=7800, settings={"strength": 1.25, "xNorm": 0.5, "yNorm": 0.5})
    )
    project.audioMix.duckingEnabled = True
    project.audioMix.duckingGain = 0.22

    # 3. Save, close, and reopen project.json
    saved_json = storage.save(project)
    storage2, reopened = ProjectStorage.load(saved_json)
    assert reopened.cues[0].text == "Welcome back to Los Santos bike jump"
    assert reopened.cues[1].text == sinhala_line
    assert reopened.voiceClips[0].startMs == 4000

    # 4. Export Source-ratio MP4 + UTF-8 SRT
    exporter = VideoExporter()
    out_src_mp4 = tmp_path / "export_source.mp4"
    out_srt = tmp_path / "export_source.srt"
    res_src = exporter.export(
        reopened,
        storage2,
        ExportOptions(output_mp4=out_src_mp4, output_srt=out_srt, aspect_mode="source", preset="ultrafast"),
    )
    assert res_src.mp4_path.exists()
    assert res_src.probe_info.has_video and res_src.probe_info.has_audio
    assert (res_src.probe_info.width, res_src.probe_info.height) == (1280, 720)
    assert abs(res_src.probe_info.duration_ms - src_info.duration_ms) < 500

    # Verify UTF-8 SRT preserves edited English & Sinhala narration
    srt_text = out_srt.read_text(encoding="utf-8")
    assert "Welcome back to Los Santos bike jump" in srt_text
    assert sinhala_line in srt_text

    # Verify audible narration energy at 00:04.2s is significantly stronger than quiet bed at 00:08.8s
    rms_at_4s = _measure_audio_rms(env.ffmpeg, out_src_mp4, 4.1, 1.5)
    rms_at_8s = _measure_audio_rms(env.ffmpeg, out_src_mp4, 8.5, 1.0)
    assert rms_at_4s > rms_at_8s * 1.4, f"Expected audible narration at 4s ({rms_at_4s:.4f}) > bed ({rms_at_8s:.4f})"

    # 5. Export 9:16 vertical Reel MP4
    out_reel_mp4 = tmp_path / "export_9x16.mp4"
    res_reel = exporter.export(
        reopened,
        storage2,
        ExportOptions(output_mp4=out_reel_mp4, aspect_mode="9:16", preset="ultrafast"),
    )
    assert res_reel.mp4_path.exists()
    assert (res_reel.probe_info.width, res_reel.probe_info.height) == (1080, 1920)


def test_silent_video_and_cancelled_export(tmp_path: Path) -> None:
    env = discover_environment()
    if not (env.ffmpeg and env.ffprobe):
        pytest.skip("FFmpeg/FFprobe required")

    # Create silent video (no audio track)
    silent_mp4 = tmp_path / "silent.mp4"
    subprocess.run(
        [
            str(env.ffmpeg),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=#17191C:s=640x360:r=24:d=3",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(silent_mp4),
        ],
        check=True,
    )
    info = probe_media(silent_mp4)
    assert info.has_video and not info.has_audio

    storage = ProjectStorage(tmp_path / "silent_proj")
    project = Project(
        sourceMedia=storage.to_relative_path(silent_mp4),
        sourceDurationMs=info.duration_ms,
        sourceWidth=info.width,
        sourceHeight=info.height,
        sourceHasAudio=False,
    )
    project.cues.append(Cue(id="c1", startMs=200, endMs=2500, text="Silent clip caption • සිංහල", alignmentValid=False))

    exporter = VideoExporter()
    # Cancelled export should raise ExportCancelled and leave no partial destination file
    cancel_out = tmp_path / "cancelled.mp4"
    with pytest.raises(ExportCancelled):
        exporter.export(
            project,
            storage,
            ExportOptions(output_mp4=cancel_out, preset="ultrafast"),
            cancel_check=lambda: True,
        )
    assert not cancel_out.exists()

    # Normal export of silent video succeeds cleanly
    ok_out = tmp_path / "silent_out.mp4"
    res = exporter.export(project, storage, ExportOptions(output_mp4=ok_out, preset="ultrafast"))
    assert res.mp4_path.exists() and res.probe_info.has_video


def test_local_offline_faster_whisper_transcription(tmp_path: Path) -> None:
    from cuclip.transcription.engine import TranscriptionEngine

    engine = TranscriptionEngine()
    # Missing model raises clear actionable offline error when allow_download=False
    with pytest.raises(RuntimeError, match="not downloaded locally"):
        engine.transcribe_media(
            create_sample_clip(tmp_path / "asr_clip.mp4", duration_sec=6),
            language="en",
            model_name="nonexistent-model-xyz",
            allow_download=False,
        )

    # Real offline transcription using cached local model (allow_download=False!)
    cached_tiny = engine.get_model_path("tiny")
    if cached_tiny is None:
        pytest.skip("Local faster-whisper tiny model not cached")

    cues, detected = engine.transcribe_media(
        tmp_path / "asr_clip.mp4",
        language="en",
        model_name="tiny",
        allow_download=False,
        duration_ms=6000,
    )
    assert detected == "en"
    assert len(cues) >= 1
    assert all(c.alignmentValid and len(c.words) >= 1 for c in cues)
    for c in cues:
        for w in c.words:
            assert c.startMs <= w.startMs <= w.endMs <= c.endMs
