"""Tests for local eSpeak NG Sinhala/English synthesis, script splitting, and linked voice-caption moves."""

from __future__ import annotations

from pathlib import Path

import pytest

from cuclip.project.models import Cue, Project, VoiceClip
from cuclip.timeline.controller import (
    check_clip_placement,
    find_icon_suggestions,
    merge_cues,
    move_voice_clip,
    shift_overlapping_clips,
    split_cue,
)
from cuclip.voice.espeak_engine import VOICE_PRESETS, EspeakEngine
from cuclip.voice.script_splitter import split_script_sentences


def test_espeak_sinhala_and_english_presets(tmp_path: Path) -> None:
    engine = EspeakEngine()
    if not engine.is_available():
        pytest.skip("eSpeak NG not installed in environment")

    variants = engine.list_installed_variants()
    assert len(variants) >= 1

    # Audition mixed Sinhala/English sentence across all 3 proposed presets
    text = "අද අපි Los Santos bike jump එක බලමු!"
    durations = []
    for preset in VOICE_PRESETS:
        out_wav = tmp_path / f"{preset.name.lower().replace(' ', '_')}.wav"
        path, dur_ms = engine.synthesize_to_wav(
            text=text,
            output_wav=out_wav,
            language="si",
            variant_suffix=preset.variant_suffix,
            speed_wpm=preset.speed_wpm,
            pitch=preset.pitch,
        )
        assert path.exists()
        assert path.stat().st_size > 1000
        assert dur_ms > 500
        durations.append(dur_ms)

    # Fast Gaming (192 wpm) should be shorter than Deep Narrator (148 wpm)
    assert durations[2] < durations[0]


def test_script_splitter_mixed_languages() -> None:
    script = "අද අපි Los Santos වලට යමු! Parachute එක ready ද? Let's go.\nමෙන්න අන්තිම jump එක."
    lines = split_script_sentences(script)
    assert lines == [
        "අද අපි Los Santos වලට යමු!",
        "Parachute එක ready ද?",
        "Let's go.",
        "මෙන්න අන්තිම jump එක.",
    ]


def test_linked_voice_clip_move_and_overlap_handling() -> None:
    project = Project(sourceDurationMs=15_000)
    v1 = VoiceClip(id="v1", audioPath="audio/tts/v1.wav", startMs=4000, durationMs=2500, script="පළමු පේළිය")
    v2 = VoiceClip(id="v2", audioPath="audio/tts/v2.wav", startMs=7000, durationMs=2500, script="දෙවන පේළිය")
    c1 = Cue(id="c1", startMs=4000, endMs=6500, text="පළමු පේළිය", linkedVoiceId="v1", alignmentValid=False)
    c2 = Cue(id="c2", startMs=7000, endMs=9500, text="දෙවන පේළිය", linkedVoiceId="v2", alignmentValid=False)
    project.voiceClips = [v1, v2]
    project.cues = [c1, c2]

    # Moving v1 to 5500ms must move linked c1 by +1500ms automatically!
    assert move_voice_clip(project, "v1", 5500) is True
    assert v1.startMs == 5500
    assert c1.startMs == 5500 and c1.endMs == 8000

    # Check overlap conflict with v2 (which starts at 7000ms)
    conflict = check_clip_placement(project, v1.startMs, v1.durationMs, exclude_clip_id="v1")
    assert "v2" in conflict.overlaps_clip_ids
    assert not conflict.exceeds_video_end

    # Shift overlapping clips moves v2 AND c2 cleanly after v1
    shift_overlapping_clips(project, "v1", gap_ms=100)
    assert v2.startMs == 8100
    assert c2.startMs == 8100 and c2.endMs == 10600

    # Check exceed video end detection
    end_conflict = check_clip_placement(project, 14_000, 2500)
    assert end_conflict.exceeds_video_end is True
    assert end_conflict.overflow_ms == 1500


def test_cue_split_merge_and_icon_suggestions() -> None:
    project = Project(sourceDurationMs=20_000)
    cue = Cue(id="c1", startMs=2000, endMs=6000, text="Watch the parachute open right now")
    project.cues = [cue]

    sugs = find_icon_suggestions(project, {"parachute": "parachute"})
    assert len(sugs) == 1
    assert sugs[0].icon_ref == "parachute"

    res = split_cue(project, "c1", split_ms=4000)
    assert res is not None
    left, right = res
    assert len(project.cues) == 2
    assert left.endMs == right.startMs == 4000

    merged = merge_cues(project, left.id, right.id)
    assert merged is not None
    assert len(project.cues) == 1
    assert merged.text == "Watch the parachute open right now"


def test_multi_row_captions_stacking_and_ass_layers() -> None:
    from cuclip.rendering.subtitles import generate_ass
    from cuclip.timeline.controller import find_free_caption_track, move_cue, pack_overlapping_cues

    project = Project(sourceDurationMs=20_000)
    c1 = Cue(id="c1", startMs=1000, endMs=5000, text="Main subtitle", track=0)
    project.cues.append(c1)

    # Overlapping cue auto-picks row 1, then row 2
    t2 = find_free_caption_track(project, 2000, 4500)
    assert t2 == 1
    c2 = Cue(id="c2", startMs=2000, endMs=4500, text="Top badge", track=t2, posXNorm=0.5, posYNorm=0.25)
    project.cues.append(c2)

    t3 = find_free_caption_track(project, 2500, 4000)
    assert t3 == 2
    c3 = Cue(id="c3", startMs=2500, endMs=4000, text="Third simultaneous text", track=0)
    project.cues.append(c3)

    # pack_overlapping_cues resolves c3 colliding with c1 on row 0 -> moves c3 to row 2
    lane_count = pack_overlapping_cues(project)
    assert lane_count == 3
    assert {c1.track, c2.track, c3.track} == {0, 1, 2}

    # move_cue with auto_avoid_overlap moves c3 cleanly to row 0 at a non-overlapping time
    assert move_cue(project, c3.id, 7000, new_track=0, auto_avoid_overlap=True)
    assert c3.track == 0 and c3.startMs == 7000

    # Serialization round-trip preserves track and per-cue posXNorm/posYNorm
    reloaded = Project.from_dict(project.to_dict())
    rc2 = reloaded.get_cue("c2")
    assert rc2 is not None
    assert rc2.track == 1
    assert rc2.posXNorm == 0.5 and rc2.posYNorm == 0.25

    # ASS export emits layer = track and per-cue \pos override
    ass = generate_ass(reloaded, 1080, 1920)
    assert "Dialogue: 1," in ass
    assert r"{\an5\pos(540,480)}" in ass


def test_auto_effects_auto_icons_and_pro_fx_math(tmp_path) -> None:
    from cuclip.brand import OVERLAY_ICON_META, ensure_overlay_icons
    from cuclip.rendering.exporter import _build_flash_brightness_expr, _build_zoom_pop_expr
    from cuclip.timeline.auto_fx import auto_add_effects, auto_add_icons, clear_auto_effects
    from cuclip.timeline.layout import compute_visual_fx_at, compute_zoom_pop_at

    # 1. All 32 glossy 3D Fluent glass sticker icons generate cleanly
    icons = ensure_overlay_icons(tmp_path / "icons")
    assert len(icons) == len(OVERLAY_ICON_META) >= 32
    assert all(p.exists() and p.stat().st_size > 200 for p in icons.values())

    # 2. Meaning-only Auto Add Icons: never spams unrelated icons on non-matching cues
    unrelated = Project(sourceDurationMs=10_000)
    unrelated.cues = [Cue(id="u1", startMs=1000, endMs=3000, text="The quiet grey stone sits calmly")]
    assert auto_add_icons(unrelated) == []

    # 3. Auto Add Effects & Semantic Auto Add Icons work independently and respect clear_auto_effects
    project = Project(sourceDurationMs=22_000)
    project.cues = [
        Cue(id="c1", startMs=500, endMs=3000, text="Welcome to our luxury special video!"),
        Cue(id="c2", startMs=4500, endMs=7500, text="මාර සුපිරි බයික් එකක් දින්නා!"),
        Cue(id="c3", startMs=9500, endMs=12500, text="Watch out for the fire and parachute"),
        Cue(id="c4", startMs=14500, endMs=18000, text="Like and subscribe for more!"),
    ]

    added_fx = auto_add_effects(project, intensity="hype")
    assert len(added_fx) >= 3
    assert all(fx.kind in ("zoom", "pop", "shake", "flash", "drift", "vignette") for fx in added_fx)

    added_icons = auto_add_icons(project)
    assert len(added_icons) >= 3
    assert all(fx.kind == "icon" for fx in added_icons)

    # Clear only auto icons -> auto effects remain intact
    removed_ic = clear_auto_effects(project, mode="icon")
    assert removed_ic == len(added_icons)
    assert len(project.effects) == len(added_fx)

    # Clear only auto effects
    removed_fx = clear_auto_effects(project, mode="fx")
    assert removed_fx == len(added_fx)
    assert len(project.effects) == 0

    # 3. Pro effect math (shake, drift, flash, vignette) + FFmpeg expressions
    from cuclip.project.models import EffectItem

    fx_list = [
        EffectItem(id="f1", kind="shake", startMs=1000, endMs=1600, settings={"strength": 1.15}),
        EffectItem(id="f2", kind="drift", startMs=2000, endMs=4000, settings={"strength": 1.16}),
        EffectItem(id="f3", kind="flash", startMs=5000, endMs=5400, settings={"strength": 1.45}),
        EffectItem(id="f4", kind="vignette", startMs=6000, endMs=8000, settings={"strength": 1.40}),
    ]
    sh = compute_zoom_pop_at(fx_list, 1200)
    assert sh.scale > 1.05
    dr = compute_zoom_pop_at(fx_list, 3000)
    assert dr.scale > 1.05
    fl = compute_visual_fx_at(fx_list, 5050)
    assert fl.flash_alpha > 0.2
    vg = compute_visual_fx_at(fx_list, 7000)
    assert vg.vignette_alpha > 0.2

    z_expr, fx_expr, fy_expr = _build_zoom_pop_expr(fx_list)
    assert "sin(2*PI*16*t)" in fx_expr and "cos(2*PI*19*t)" in fy_expr and z_expr
    flash_expr = _build_flash_brightness_expr(fx_list)
    assert "between(t,5.000,5.400)" in flash_expr
