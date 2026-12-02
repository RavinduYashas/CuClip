"""Per-user persistent settings separate from project files: theme, global presets, My Words, keyword icons."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

from cuclip.config import get_user_data_dir
from .models import StylePreset

DEFAULT_MY_WORDS: Dict[str, str] = {
    "los santos": "Los Santos",
    "yashzxp": "YashzXP",
    "yashz xp": "YashzXP",
    "cuclip": "CuClip",
}

DEFAULT_KEYWORD_ICONS: Dict[str, str] = {
    "parachute": "parachute",
    "පැරෂුට්": "parachute",
    "fire": "fire",
    "lit": "fire",
    "ගිනි": "fire",
    "සුපිරි": "fire",
    "පට්ට": "fire",
    "win": "trophy",
    "victory": "trophy",
    "champion": "trophy",
    "ජය": "trophy",
    "දින්නා": "trophy",
    "king": "crown",
    "boss": "crown",
    "රජ": "crown",
    "bike": "bike",
    "බයික්": "bike",
    "car": "car",
    "කාර්": "car",
    "rocket": "rocket",
    "speed": "bolt",
    "fast": "bolt",
    "වේගෙන්": "bolt",
    "power": "bolt",
    "headshot": "target",
    "kill": "target",
    "shoot": "target",
    "jump": "star",
    "wow": "sparkle",
    "amazing": "sparkle",
    "luxury": "sparkle",
    "special": "sparkle",
    "danger": "alert",
    "warning": "alert",
    "watch out": "alert",
    "අවධානය": "alert",
    "love": "heart",
    "ආදරේ": "heart",
    "wedding": "heart",
    "laugh": "laugh",
    "funny": "laugh",
    "හිනා": "laugh",
    "like": "thumbsup",
    "ලයික්": "thumbsup",
    "clap": "clap",
    "subscribe": "subscribe",
    "follow": "subscribe",
    "bell": "bell",
    "money": "money",
    "price": "money",
    "සල්ලි": "money",
    "free": "money",
    "done": "check",
    "verified": "check",
}


class UserStore:
    """Persists UI theme, global caption style presets, My Words dictionary, and keyword->icon map."""

    def __init__(self, settings_path: Optional[Path] = None) -> None:
        self.path = settings_path or (get_user_data_dir() / "user_settings.json")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data = self._load()

    def _default_data(self) -> dict:
        return {
            "theme": "dark",  # dark | light
            "whisperModel": "small",  # multilingual model default
            "customModelDir": "",
            "lastProjectDir": "",
            "globalStylePresets": [],
            "myWords": dict(DEFAULT_MY_WORDS),
            "keywordIcons": dict(DEFAULT_KEYWORD_ICONS),
        }

    def _load(self) -> dict:
        defaults = self._default_data()
        if not self.path.exists():
            return defaults
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                defaults.update(loaded)
        except Exception:
            return defaults
        return defaults

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.data, ensure_ascii=False, indent=2)
        fd, tmp_name = tempfile.mkstemp(prefix=".user_", suffix=".tmp", dir=str(self.path.parent))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, self.path)
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise

    @property
    def theme(self) -> str:
        t = str(self.data.get("theme", "dark")).lower()
        return t if t in ("dark", "light") else "dark"

    @theme.setter
    def theme(self, value: str) -> None:
        self.data["theme"] = "light" if value == "light" else "dark"
        self.save()

    @property
    def whisper_model(self) -> str:
        return str(self.data.get("whisperModel", "small"))

    @whisper_model.setter
    def whisper_model(self, value: str) -> None:
        self.data["whisperModel"] = value
        self.save()

    @property
    def custom_model_dir(self) -> str:
        return str(self.data.get("customModelDir", ""))

    @custom_model_dir.setter
    def custom_model_dir(self, value: str) -> None:
        self.data["customModelDir"] = value
        self.save()

    def get_global_presets(self) -> List[StylePreset]:
        return [StylePreset.from_dict(p) for p in self.data.get("globalStylePresets", [])]

    def save_global_preset(self, preset: StylePreset) -> None:
        presets = self.get_global_presets()
        updated = False
        for i, existing in enumerate(presets):
            if existing.id == preset.id or existing.name.lower() == preset.name.lower():
                presets[i] = preset
                updated = True
                break
        if not updated:
            presets.append(preset)
        self.data["globalStylePresets"] = [p.to_dict() for p in presets]
        self.save()

    def delete_global_preset(self, preset_id: str) -> None:
        presets = [p for p in self.get_global_presets() if p.id != preset_id]
        self.data["globalStylePresets"] = [p.to_dict() for p in presets]
        self.save()

    def get_my_words(self) -> Dict[str, str]:
        return dict(self.data.get("myWords", {}))

    def set_my_word(self, wrong: str, correct: str) -> None:
        key = wrong.strip().lower()
        if not key or not correct.strip():
            return
        words = self.get_my_words()
        words[key] = correct.strip()
        self.data["myWords"] = words
        self.save()

    def remove_my_word(self, wrong: str) -> None:
        words = self.get_my_words()
        words.pop(wrong.strip().lower(), None)
        self.data["myWords"] = words
        self.save()

    def get_keyword_icons(self) -> Dict[str, str]:
        return dict(self.data.get("keywordIcons", {}))

    def set_keyword_icon(self, keyword: str, icon_ref: str) -> None:
        key = keyword.strip().lower()
        if not key or not icon_ref.strip():
            return
        mapping = self.get_keyword_icons()
        mapping[key] = icon_ref.strip()
        self.data["keywordIcons"] = mapping
        self.save()

    def remove_keyword_icon(self, keyword: str) -> None:
        mapping = self.get_keyword_icons()
        mapping.pop(keyword.strip().lower(), None)
        self.data["keywordIcons"] = mapping
        self.save()
