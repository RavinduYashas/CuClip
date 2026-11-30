"""Local eSpeak NG voiceover synthesis, script splitting, and Qt Multimedia microphone recording."""

from .espeak_engine import (
    VOICE_PRESETS,
    EspeakEngine,
    EspeakVoicePreset,
    VoiceVariantInfo,
)
from .script_splitter import split_script_sentences

__all__ = [
    "VOICE_PRESETS",
    "EspeakEngine",
    "EspeakVoicePreset",
    "VoiceVariantInfo",
    "split_script_sentences",
]
