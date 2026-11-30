"""Sentence splitting for Paste Full Script (supports Sinhala, English, and mixed scripts)."""

from __future__ import annotations

import re
from typing import List


def split_script_sentences(script: str) -> List[str]:
    """Split a multi-line or paragraph script into editable sentence lines without altering spelling."""
    if not script or not script.strip():
        return []

    sentences: List[str] = []
    # Respect explicit line breaks first, then split on sentence-ending punctuation
    for raw_line in script.splitlines():
        line = " ".join(raw_line.strip().split())
        if not line:
            continue
        # Split after ., !, ?, or Sinhala/Indic danda । followed by whitespace
        parts = re.split(r"(?<=[.!?।])\s+", line)
        for p in parts:
            cleaned = p.strip()
            if cleaned:
                sentences.append(cleaned)
    return sentences
