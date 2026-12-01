"""Core immutable-ID, integer-millisecond project schema for CuClip."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

from cuclip.brand import UI_ACCENT

SCHEMA_VERSION = 1


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


@dataclass
class WordTiming:
    text: str
    startMs: int
    endMs: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "text": self.text,
            "startMs": int(self.startMs),
            "endMs": int(self.endMs),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "WordTiming":
        return cls(
            text=str(data.get("text", "")),
            startMs=int(data.get("startMs", 0)),
            endMs=int(data.get("endMs", 0)),
        )


@dataclass
class StylePreset:
    id: str
    name: str
    fontFamily: str = "Nirmala UI"
    fontSize: int = 54
    bold: bool = True
    italic: bool = False
    underline: bool = False
    fillColor: str = "#FFFFFF"
    outlineColor: str = "#111317"
    outlineWidth: float = 3.5
    activeWordColor: str = UI_ACCENT
    backgroundBox: bool = False
    backgroundColor: str = "#B017191C"
    placement: str = "bottom"  # bottom | middle | top
    marginV: int = 64
    posXNorm: Optional[float] = None  # custom on-canvas drag X center [0.08..0.92]
    posYNorm: Optional[float] = None  # custom on-canvas drag Y center [0.08..0.92]
    wordHighlight: bool = True
    maxLines: int = 2
    builtin: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StylePreset":
        px = data.get("posXNorm")
        py = data.get("posYNorm")
        return cls(
            id=str(data.get("id", new_id("style"))),
            name=str(data.get("name", "Custom")),
            fontFamily=str(data.get("fontFamily", "Nirmala UI")),
            fontSize=int(data.get("fontSize", 54)),
            bold=bool(data.get("bold", True)),
            italic=bool(data.get("italic", False)),
            underline=bool(data.get("underline", False)),
            fillColor=str(data.get("fillColor", "#FFFFFF")),
            outlineColor=str(data.get("outlineColor", "#111317")),
            outlineWidth=float(data.get("outlineWidth", 3.5)),
            activeWordColor=str(data.get("activeWordColor", UI_ACCENT)),
            backgroundBox=bool(data.get("backgroundBox", False)),
            backgroundColor=str(data.get("backgroundColor", "#B017191C")),
            placement=str(data.get("placement", "bottom")),
            marginV=int(data.get("marginV", 64)),
            posXNorm=float(px) if px is not None else None,
            posYNorm=float(py) if py is not None else None,
            wordHighlight=bool(data.get("wordHighlight", True)),
            maxLines=int(data.get("maxLines", 2)),
            builtin=bool(data.get("builtin", False)),
        )


def builtin_style_presets(default_font: str = "Nirmala UI") -> List[StylePreset]:
    return [
        StylePreset(
            id="gaming_pop",
            name="Gaming Pop",
            fontFamily=default_font,
            fontSize=58,
            bold=True,
            fillColor="#FFFFFF",
            outlineColor="#0E1014",
            outlineWidth=4.5,
            activeWordColor=UI_ACCENT,
            backgroundBox=False,
            backgroundColor="#9917191C",
            placement="bottom",
            marginV=72,
            wordHighlight=True,
            maxLines=2,
            builtin=True,
        ),
        StylePreset(
            id="clean_sinhala",
            name="Clean Sinhala",
            fontFamily=default_font,
            fontSize=46,
            bold=False,
            fillColor="#FAFAF8",
            outlineColor="#17191C",
            outlineWidth=2.5,
            activeWordColor=UI_ACCENT,
            backgroundBox=True,
            backgroundColor="#B817191C",
            placement="bottom",
            marginV=56,
            wordHighlight=False,
            maxLines=2,
            builtin=True,
        ),
    ]


@dataclass
class Cue:
    id: str
    startMs: int
    endMs: int
    text: str
    words: List[WordTiming] = field(default_factory=list)
    styleId: str = "gaming_pop"
    linkedVoiceId: Optional[str] = None
    alignmentValid: bool = True
    track: int = 0  # 0 = Captions, 1 = Captions 2, 2 = Captions 3, ...
    posXNorm: Optional[float] = None  # optional per-cue canvas X center [0.08..0.92]
    posYNorm: Optional[float] = None  # optional per-cue canvas Y center [0.08..0.92]

    def clamp_words(self) -> None:
        """Keep all word times inside their cue bounds."""
        self.startMs = max(0, int(self.startMs))
        self.endMs = max(self.startMs + 50, int(self.endMs))
        self.track = max(0, int(self.track))
        for w in self.words:
            w.startMs = max(self.startMs, min(int(w.startMs), self.endMs))
            w.endMs = max(w.startMs, min(int(w.endMs), self.endMs))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "startMs": int(self.startMs),
            "endMs": int(self.endMs),
            "text": self.text,
            "words": [w.to_dict() for w in self.words],
            "styleId": self.styleId,
            "linkedVoiceId": self.linkedVoiceId,
            "alignmentValid": bool(self.alignmentValid),
            "track": max(0, int(self.track)),
            "posXNorm": self.posXNorm,
            "posYNorm": self.posYNorm,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Cue":
        px = data.get("posXNorm")
        py = data.get("posYNorm")
        cue = cls(
            id=str(data.get("id", new_id("cue"))),
            startMs=int(data.get("startMs", 0)),
            endMs=int(data.get("endMs", 1000)),
            text=str(data.get("text", "")),
            words=[WordTiming.from_dict(w) for w in data.get("words", [])],
            styleId=str(data.get("styleId", "gaming_pop")),
            linkedVoiceId=data.get("linkedVoiceId"),
            alignmentValid=bool(data.get("alignmentValid", True)),
            track=max(0, int(data.get("track", 0))),
            posXNorm=float(px) if px is not None else None,
            posYNorm=float(py) if py is not None else None,
        )
        cue.clamp_words()
        return cue


@dataclass
class VoiceSettings:
    language: str = "si"  # si | en
    presetName: str = "Deep Narrator"
    voiceVariant: str = "si+m3"
    speedWpm: int = 155
    pitch: int = 45

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "VoiceSettings":
        return cls(
            language=str(data.get("language", "si")),
            presetName=str(data.get("presetName", "Deep Narrator")),
            voiceVariant=str(data.get("voiceVariant", "si+m3")),
            speedWpm=int(data.get("speedWpm", 155)),
            pitch=int(data.get("pitch", 45)),
        )


@dataclass
class VoiceClip:
    id: str
    audioPath: str  # project-relative path when inside project folder
    startMs: int
    durationMs: int
    gain: float = 1.0
    type: str = "tts"  # tts | recorded | imported
    script: str = ""
    voiceSettings: VoiceSettings = field(default_factory=VoiceSettings)

    @property
    def endMs(self) -> int:
        return int(self.startMs) + max(0, int(self.durationMs))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "audioPath": self.audioPath,
            "startMs": int(self.startMs),
            "durationMs": int(self.durationMs),
            "gain": float(self.gain),
            "type": self.type,
            "script": self.script,
            "voiceSettings": self.voiceSettings.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "VoiceClip":
        return cls(
            id=str(data.get("id", new_id("voice"))),
            audioPath=str(data.get("audioPath", "")),
            startMs=int(data.get("startMs", 0)),
            durationMs=int(data.get("durationMs", 0)),
            gain=float(data.get("gain", 1.0)),
            type=str(data.get("type", "tts")),
            script=str(data.get("script", "")),
            voiceSettings=VoiceSettings.from_dict(data.get("voiceSettings", {})),
        )


@dataclass
class EffectItem:
    id: str
    kind: str  # icon | zoom | pop
    startMs: int
    endMs: int
    assetRef: str = ""
    settings: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "startMs": int(self.startMs),
            "endMs": int(self.endMs),
            "assetRef": self.assetRef,
            "settings": dict(self.settings),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "EffectItem":
        return cls(
            id=str(data.get("id", new_id("fx"))),
            kind=str(data.get("kind", "zoom")),
            startMs=int(data.get("startMs", 0)),
            endMs=int(data.get("endMs", 1000)),
            assetRef=str(data.get("assetRef", "")),
            settings=dict(data.get("settings", {})),
        )


@dataclass
class CanvasSettings:
    aspectMode: str = "source"  # source | 9:16
    cropXNorm: float = 0.5  # horizontal focal center [0.0, 1.0]
    cropYNorm: float = 0.5

    def to_dict(self) -> Dict[str, Any]:
        return {
            "aspectMode": self.aspectMode,
            "cropXNorm": float(self.cropXNorm),
            "cropYNorm": float(self.cropYNorm),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CanvasSettings":
        return cls(
            aspectMode=str(data.get("aspectMode", "source")),
            cropXNorm=max(0.0, min(1.0, float(data.get("cropXNorm", 0.5)))),
            cropYNorm=max(0.0, min(1.0, float(data.get("cropYNorm", 0.5)))),
        )


@dataclass
class AudioMixSettings:
    gameAudioGain: float = 1.0
    duckingEnabled: bool = True
    duckingGain: float = 0.25
    duckingRampMs: int = 180

    def to_dict(self) -> Dict[str, Any]:
        return {
            "gameAudioGain": float(self.gameAudioGain),
            "duckingEnabled": bool(self.duckingEnabled),
            "duckingGain": float(self.duckingGain),
            "duckingRampMs": int(self.duckingRampMs),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AudioMixSettings":
        return cls(
            gameAudioGain=float(data.get("gameAudioGain", 1.0)),
            duckingEnabled=bool(data.get("duckingEnabled", True)),
            duckingGain=max(0.05, min(1.0, float(data.get("duckingGain", 0.25)))),
            duckingRampMs=max(20, int(data.get("duckingRampMs", 180))),
        )


@dataclass
class Project:
    schemaVersion: int = SCHEMA_VERSION
    name: str = "Untitled CuClip Project"
    sourceMedia: str = ""
    sourceDurationMs: int = 0
    sourceWidth: int = 1280
    sourceHeight: int = 720
    sourceFps: float = 30.0
    sourceHasAudio: bool = True
    canvas: CanvasSettings = field(default_factory=CanvasSettings)
    cues: List[Cue] = field(default_factory=list)
    stylePresets: List[StylePreset] = field(default_factory=builtin_style_presets)
    activeStyleId: str = "gaming_pop"
    voiceClips: List[VoiceClip] = field(default_factory=list)
    effects: List[EffectItem] = field(default_factory=list)
    audioMix: AudioMixSettings = field(default_factory=AudioMixSettings)

    def get_style(self, style_id: Optional[str] = None) -> StylePreset:
        target = style_id or self.activeStyleId
        for p in self.stylePresets:
            if p.id == target:
                return p
        return self.stylePresets[0] if self.stylePresets else builtin_style_presets()[0]

    def upsert_style(self, preset: StylePreset) -> None:
        for i, existing in enumerate(self.stylePresets):
            if existing.id == preset.id:
                self.stylePresets[i] = preset
                return
        self.stylePresets.append(preset)

    def get_cue(self, cue_id: str) -> Optional[Cue]:
        for c in self.cues:
            if c.id == cue_id:
                return c
        return None

    def get_voice_clip(self, clip_id: str) -> Optional[VoiceClip]:
        for v in self.voiceClips:
            if v.id == clip_id:
                return v
        return None

    def get_effect(self, effect_id: str) -> Optional[EffectItem]:
        for e in self.effects:
            if e.id == effect_id:
                return e
        return None

    def sort_tracks(self) -> None:
        self.cues.sort(key=lambda c: (c.startMs, c.endMs))
        self.voiceClips.sort(key=lambda v: (v.startMs, v.durationMs))
        self.effects.sort(key=lambda e: (e.startMs, e.endMs))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schemaVersion": int(self.schemaVersion),
            "name": self.name,
            "sourceMedia": self.sourceMedia,
            "sourceDurationMs": int(self.sourceDurationMs),
            "sourceWidth": int(self.sourceWidth),
            "sourceHeight": int(self.sourceHeight),
            "sourceFps": float(self.sourceFps),
            "sourceHasAudio": bool(self.sourceHasAudio),
            "canvas": self.canvas.to_dict(),
            "cues": [c.to_dict() for c in self.cues],
            "stylePresets": [p.to_dict() for p in self.stylePresets],
            "activeStyleId": self.activeStyleId,
            "voiceClips": [v.to_dict() for v in self.voiceClips],
            "effects": [e.to_dict() for e in self.effects],
            "audioMix": self.audioMix.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Project":
        presets = [StylePreset.from_dict(p) for p in data.get("stylePresets", [])]
        if not presets:
            presets = builtin_style_presets()
        else:
            existing_ids = {p.id for p in presets}
            for bp in builtin_style_presets():
                if bp.id not in existing_ids:
                    presets.insert(0, bp)
        proj = cls(
            schemaVersion=int(data.get("schemaVersion", SCHEMA_VERSION)),
            name=str(data.get("name", "Untitled CuClip Project")),
            sourceMedia=str(data.get("sourceMedia", "")),
            sourceDurationMs=int(data.get("sourceDurationMs", 0)),
            sourceWidth=int(data.get("sourceWidth", 1280)),
            sourceHeight=int(data.get("sourceHeight", 720)),
            sourceFps=float(data.get("sourceFps", 30.0)),
            sourceHasAudio=bool(data.get("sourceHasAudio", True)),
            canvas=CanvasSettings.from_dict(data.get("canvas", {})),
            cues=[Cue.from_dict(c) for c in data.get("cues", [])],
            stylePresets=presets,
            activeStyleId=str(data.get("activeStyleId", presets[0].id)),
            voiceClips=[VoiceClip.from_dict(v) for v in data.get("voiceClips", [])],
            effects=[EffectItem.from_dict(e) for e in data.get("effects", [])],
            audioMix=AudioMixSettings.from_dict(data.get("audioMix", {})),
        )
        proj.sort_tracks()
        return proj
