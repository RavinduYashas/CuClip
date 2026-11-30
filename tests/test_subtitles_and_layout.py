"""Tests for Sinhala grapheme clustering, word alignment, SRT/ASS generation, 9:16 crop, Zoom/Pop, and ducking."""

from __future__ import annotations

from pathlib import Path

import pytest

from cuclip.project.models import AudioMixSettings, CanvasSettings, Cue, EffectItem, Project, VoiceClip, WordTiming
from cuclip.rendering.subtitles import build_srt_content, export_srt, generate_ass
from cuclip.timeline.layout import (
    build_ducking_volume_expr,
    compute_canvas_geometry,
    compute_game_gain_at,
    compute_zoom_pop_at,
    merge_narration_intervals,
)
from cuclip.transcription.alignment import (
    apply_cue_text_edit,
    apply_my_word_suggestion,
    find_my_words_suggestions,
    realign_cue_proportional,
    split_sinhala_graphemes,
    wrap_cue_lines,
)


def test_sinhala_grapheme_clusters_and_wrapping() -> None:
    # Sinhala word with kombuva, al-lakuna + ZWJ rakaransaya (ක්‍රීඩාව = ක් + ZWJ + ර + ී + ඩ + ා + ව)
    word = "ක්\u200dරීඩාව"
    clusters = split_sinhala_graphemes(word)
    assert clusters == ["ක්\u200dරී", "ඩා", "ව"]

    sentence = "අද අපි Los Santos වලින් සුපිරි bike jump එකක් කරමු"
    lines = wrap_cue_lines(sentence, max_chars_per_line=26, max_lines=2)
    assert len(lines) == 2
    assert " ".join(lines) == sentence


def test_edit_invalidation_and_realignment() -> None:
    cue = Cue(
        id="c1",
        startMs=1000,
        endMs=3000,
        text="welcome to los santos",
        words=[
            WordTiming("welcome", 1000, 1500),
            WordTiming("to", 1500, 1800),
            WordTiming("los", 1800, 2300),
            WordTiming("santos", 2300, 3000),
        ],
        alignmentValid=True,
    )
    # Same token count keeps alignment valid and updates spelling
    assert apply_cue_text_edit(cue, "Welcome to Los Santos") is True
    assert cue.words[2].text == "Los"
    assert cue.words[3].text == "Santos"

    # Changing phrase length invalidates word alignment (fallback to line highlight)
    assert apply_cue_text_edit(cue, "Welcome back to Los Santos city") is False
    assert cue.alignmentValid is False

    # Re-aligning proportionally keeps every word strictly inside cue bounds
    words = realign_cue_proportional(cue)
    assert cue.alignmentValid is True
    assert len(words) == 6
    assert words[0].startMs == 1000
    assert words[-1].endMs == 3000
    for w in words:
        assert cue.startMs <= w.startMs <= w.endMs <= cue.endMs


def test_my_words_suggestions() -> None:
    cues = [Cue(id="c1", startMs=0, endMs=2000, text="Hello from los santos and yashzxp")]
    my_words = {"los santos": "Los Santos", "yashzxp": "YashzXP"}
    sugs = find_my_words_suggestions(cues, my_words)
    assert len(sugs) == 2
    for s in sugs:
        apply_my_word_suggestion(cues[0], s.wrong, s.correct)
    assert cues[0].text == "Hello from Los Santos and YashzXP"


def test_ass_active_word_highlight_and_line_fallback(tmp_path: Path) -> None:
    project = Project()
    # Cue 1 has valid word timings -> Gaming Pop emits active-word highlight overrides
    c1 = Cue(
        id="c1",
        startMs=1000,
        endMs=2200,
        text="පැරෂුට් අරින්න",
        words=[
            WordTiming("පැරෂුට්", 1000, 1600),
            WordTiming("අරින්න", 1600, 2200),
        ],
        styleId="gaming_pop",
        alignmentValid=True,
    )
    # Cue 2 is typed narration without word alignment -> single clean line Dialogue (no faked word timings)
    c2 = Cue(
        id="c2",
        startMs=4000,
        endMs=6500,
        text="මේ බලන්න සුපිරි jump එක!",
        words=[],
        styleId="gaming_pop",
        linkedVoiceId="v1",
        alignmentValid=False,
    )
    project.cues = [c1, c2]

    ass = generate_ass(project, 1280, 720)
    assert "PlayResX: 1280" in ass
    assert "පැරෂුට්" in ass
    assert r"{\c&H246BD9&\b1}පැරෂුට්{\r}" in ass
    assert "මේ බලන්න සුපිරි jump එක!" in ass

    srt_path = export_srt(project, tmp_path / "out.srt")
    srt_text = srt_path.read_text(encoding="utf-8")
    assert "00:00:01,000 --> 00:00:02,200" in srt_text
    assert "මේ බලන්න සුපිරි jump එක!" in srt_text


def test_shared_layout_crop_zoom_and_ducking() -> None:
    # 9:16 crop of 1280x720 source
    g_src = compute_canvas_geometry(1280, 720, CanvasSettings(aspectMode="source"))
    assert (g_src.out_w, g_src.out_h) == (1280, 720)

    g_reel = compute_canvas_geometry(1280, 720, CanvasSettings(aspectMode="9:16", cropXNorm=0.5))
    assert (g_reel.out_w, g_reel.out_h) == (1080, 1920)
    assert g_reel.crop_h == 720
    assert g_reel.crop_w == 404  # 720 * 9/16 = 405 -> even 404
    assert g_reel.crop_x == (1280 - 404) // 2

    # Zoom effect curve peaks inside hold window and returns to 1.0 outside
    fx = [EffectItem(id="z1", kind="zoom", startMs=5000, endMs=7000, settings={"strength": 1.30})]
    assert compute_zoom_pop_at(fx, 4000).scale == pytest.approx(1.0)
    assert compute_zoom_pop_at(fx, 6000).scale == pytest.approx(1.30)
    assert compute_zoom_pop_at(fx, 8000).scale == pytest.approx(1.0)

    # Overlapping narration clips merge into one clean ducking interval
    clips = [
        VoiceClip(id="v1", audioPath="a.wav", startMs=4000, durationMs=2500),
        VoiceClip(id="v2", audioPath="b.wav", startMs=6000, durationMs=2000),
    ]
    assert merge_narration_intervals(clips) == [(4000, 8000)]

    mix = AudioMixSettings(gameAudioGain=1.0, duckingEnabled=True, duckingGain=0.25, duckingRampMs=200)
    assert compute_game_gain_at(3000, clips, mix) == pytest.approx(1.0)
    assert compute_game_gain_at(3900, clips, mix) == pytest.approx(0.625)  # midpoint of ramp down
    assert compute_game_gain_at(5000, clips, mix) == pytest.approx(0.25)
    assert compute_game_gain_at(8100, clips, mix) == pytest.approx(0.625)  # midpoint of ramp up
    assert compute_game_gain_at(9000, clips, mix) == pytest.approx(1.0)
    expr = build_ducking_volume_expr(clips, mix)
    assert "between(t,4.000,8.000)" in expr
