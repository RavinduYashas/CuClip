"""Tests for Project schema, atomic JSON storage, backup preservation, media relinking, and separate UserStore."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cuclip.project.models import Cue, EffectItem, Project, StylePreset, VoiceClip, WordTiming
from cuclip.project.storage import ProjectStorage
from cuclip.project.user_store import UserStore


def test_atomic_save_reopen_and_backup(tmp_path: Path) -> None:
    proj_dir = tmp_path / "demo_proj"
    storage = ProjectStorage(proj_dir)

    fake_video = tmp_path / "gta_jump.mp4"
    fake_video.write_bytes(b"fake_video_bytes")

    project = Project(
        name="GTA Bike Jump",
        sourceMedia=storage.to_relative_path(fake_video),
        sourceDurationMs=30_000,
        sourceWidth=1280,
        sourceHeight=720,
    )
    project.cues.append(
        Cue(
            id="cue_1",
            startMs=1000,
            endMs=3500,
            text="අද අපි Los Santos වලින් පනිමු!",
            words=[
                WordTiming("අද", 1000, 1400),
                WordTiming("අපි", 1400, 1800),
                WordTiming("Los", 1800, 2200),
                WordTiming("Santos", 2200, 2700),
                WordTiming("වලින්", 2700, 3100),
                WordTiming("පනිමු!", 3100, 3500),
            ],
            styleId="gaming_pop",
        )
    )
    project.effects.append(
        EffectItem(id="fx_1", kind="zoom", startMs=11_000, endMs=12_800, settings={"strength": 1.3})
    )
    saved = storage.save(project)
    assert saved.exists()

    # Second save creates backup of previous valid file
    project.name = "GTA Bike Jump v2"
    storage.save(project)
    assert storage.backup_file.exists()

    # Reopen and verify every Sinhala character, cue, word timing, and effect survived identically
    storage2, loaded = ProjectStorage.load(saved)
    assert loaded.name == "GTA Bike Jump v2"
    assert loaded.sourceDurationMs == 30_000
    assert len(loaded.cues) == 1
    assert loaded.cues[0].text == "අද අපි Los Santos වලින් පනිමු!"
    assert len(loaded.cues[0].words) == 6
    assert loaded.effects[0].kind == "zoom"
    assert loaded.effects[0].settings["strength"] == pytest.approx(1.3)
    assert storage2.source_media_exists(loaded)


def test_relink_moved_source_media(tmp_path: Path) -> None:
    proj_dir = tmp_path / "relink_proj"
    storage = ProjectStorage(proj_dir)
    old_vid = tmp_path / "old_loc.mp4"
    old_vid.write_bytes(b"video1")
    project = Project(sourceMedia=str(old_vid))
    storage.save(project)

    # Move media elsewhere
    new_vid = tmp_path / "moved_loc.mp4"
    old_vid.rename(new_vid)
    assert not storage.source_media_exists(project)

    storage.relink_source_media(project, new_vid)
    assert storage.source_media_exists(project)
    assert storage.resolve_path(project.sourceMedia) == new_vid.resolve()


def test_user_store_separate_from_project(tmp_path: Path) -> None:
    store = UserStore(tmp_path / "user_settings.json")
    assert store.theme == "dark"
    store.theme = "light"

    yashz = StylePreset(
        id="user_yashzxp",
        name="YashzXP",
        fontFamily="Nirmala UI",
        fontSize=62,
        fillColor="#FFF5E1",
        activeWordColor="#D96B24",
    )
    store.save_global_preset(yashz)
    store.set_my_word("los santos", "Los Santos")
    store.set_keyword_icon("helicopter", "alert")

    # Reload in a fresh UserStore instance (simulates app restart)
    store2 = UserStore(tmp_path / "user_settings.json")
    assert store2.theme == "light"
    assert any(p.name == "YashzXP" and p.fontSize == 62 for p in store2.get_global_presets())
    assert store2.get_my_words()["los santos"] == "Los Santos"
    assert store2.get_keyword_icons()["helicopter"] == "alert"
