"""Sinhala-safe grapheme clustering, cue line wrapping, word alignment, and My Words suggestions."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple

from cuclip.project.models import Cue, WordTiming

# Zero-width joiner / non-joiner used heavily in Sinhala conjuncts (yansaya, rakaransaya, repaya, etc.)
_ZWJ = "\u200d"
_ZWNJ = "\u200c"
_SINHALA_VIRAMA = "\u0dca"


def split_sinhala_graphemes(text: str) -> List[str]:
    """Split text into visual grapheme clusters without breaking Sinhala vowel signs, virama, or ZWJ conjuncts."""
    clusters: List[str] = []
    i = 0
    n = len(text)
    while i < n:
        cluster = text[i]
        i += 1
        while i < n:
            ch = text[i]
            cat = unicodedata.category(ch)
            # Attach combining marks (Mn, Mc, Me) and Sinhala virama/ZWJ sequences
            if cat in ("Mn", "Mc", "Me") or ch in (_ZWJ, _ZWNJ):
                cluster += ch
                i += 1
                # If virama + ZWJ (or ZWJ) is followed by a Sinhala consonant, keep them together
                if ch == _ZWJ and i < n and ("\u0d80" <= text[i] <= "\u0dff"):
                    cluster += text[i]
                    i += 1
            elif cluster.endswith(_SINHALA_VIRAMA) and ch == _ZWJ:
                cluster += ch
                i += 1
            else:
                break
        clusters.append(cluster)
    return clusters


def count_graphemes(text: str) -> int:
    return len(split_sinhala_graphemes(text))


def tokenize_words(text: str) -> List[str]:
    """Tokenize by whitespace while keeping exact Sinhala/English spellings and grapheme clusters intact."""
    return [tok for tok in text.strip().split() if tok]


def wrap_cue_lines(text: str, max_chars_per_line: int = 34, max_lines: int = 2) -> List[str]:
    """Wrap cue text into balanced 1- or 2-line caption strings without splitting any word or grapheme."""
    clean = " ".join(text.strip().split())
    if not clean:
        return []
    if max_lines <= 1 or count_graphemes(clean) <= max_chars_per_line:
        return [clean]

    words = tokenize_words(clean)
    if len(words) <= 1:
        return [clean]

    # For 2 lines, choose the split point that balances visual grapheme lengths best
    if max_lines == 2:
        best_split = 1
        best_score = float("inf")
        for idx in range(1, len(words)):
            l1 = " ".join(words[:idx])
            l2 = " ".join(words[idx:])
            g1 = count_graphemes(l1)
            g2 = count_graphemes(l2)
            overflow = max(0, g1 - max_chars_per_line) + max(0, g2 - max_chars_per_line)
            score = overflow * 100 + abs(g1 - g2)
            if score < best_score:
                best_score = score
                best_split = idx
        return [" ".join(words[:best_split]), " ".join(words[best_split:])]

    lines: List[str] = []
    current: List[str] = []
    for w in words:
        trial = " ".join(current + [w])
        if current and count_graphemes(trial) > max_chars_per_line and len(lines) < max_lines - 1:
            lines.append(" ".join(current))
            current = [w]
        else:
            current.append(w)
    if current:
        lines.append(" ".join(current))
    return lines


def apply_cue_text_edit(cue: Cue, new_text: str) -> bool:
    """Apply an inline text edit to a cue.

    Returns True if existing word alignment remains valid, False if invalidated
    (so preview/export should fall back to line highlighting until re-aligned).
    """
    cleaned = " ".join(new_text.strip().split())
    cue.text = cleaned
    new_tokens = tokenize_words(cleaned)

    if not new_tokens:
        cue.words = []
        cue.alignmentValid = False
        return False

    if cue.words and len(cue.words) == len(new_tokens):
        # Preserve exact timings while keeping user's edited spelling for each token
        for w, tok in zip(cue.words, new_tokens):
            w.text = tok
        cue.clamp_words()
        # Keep existing validity if already valid
        return cue.alignmentValid

    # Token count changed -> existing word alignment is invalidated
    cue.alignmentValid = False
    return False


def realign_cue_proportional(cue: Cue) -> List[WordTiming]:
    """Re-align a cue's words proportionally across [startMs, endMs] using grapheme-cluster lengths."""
    cue.clamp_words()
    tokens = tokenize_words(cue.text)
    if not tokens:
        cue.words = []
        cue.alignmentValid = False
        return []

    total_ms = max(50, cue.endMs - cue.startMs)
    weights = [max(1, count_graphemes(t)) for t in tokens]
    weight_sum = sum(weights)

    words: List[WordTiming] = []
    cursor = float(cue.startMs)
    for idx, (tok, w_len) in enumerate(zip(tokens, weights)):
        if idx == len(tokens) - 1:
            end_ms = cue.endMs
        else:
            dur = total_ms * (w_len / weight_sum)
            end_ms = int(round(cursor + dur))
            end_ms = max(int(round(cursor)), min(end_ms, cue.endMs))
        start_ms = int(round(cursor))
        words.append(WordTiming(text=tok, startMs=start_ms, endMs=max(start_ms, end_ms)))
        cursor = float(end_ms)

    cue.words = words
    cue.alignmentValid = True
    cue.clamp_words()
    return cue.words


@dataclass
class MyWordSuggestion:
    cue_id: str
    wrong: str
    correct: str
    matched_text: str
    preview_text: str


def find_my_words_suggestions(cues: Sequence[Cue], my_words: Dict[str, str]) -> List[MyWordSuggestion]:
    """Scan cues for occurrences of My Words dictionary entries that differ in spelling or casing."""
    suggestions: List[MyWordSuggestion] = []
    if not my_words:
        return suggestions

    # Sort longest phrases first so multi-word names like "los santos" match before shorter ones
    sorted_entries = sorted(my_words.items(), key=lambda kv: len(kv[0]), reverse=True)
    for cue in cues:
        text = cue.text
        for wrong_key, correct_val in sorted_entries:
            if not wrong_key or not correct_val:
                continue
            pattern = re.compile(r"(?<!\w)" + re.escape(wrong_key) + r"(?!\w)", re.IGNORECASE)
            match = pattern.search(text)
            if match:
                matched = match.group(0)
                if matched != correct_val:
                    preview = pattern.sub(correct_val, text)
                    suggestions.append(
                        MyWordSuggestion(
                            cue_id=cue.id,
                            wrong=wrong_key,
                            correct=correct_val,
                            matched_text=matched,
                            preview_text=preview,
                        )
                    )
    return suggestions


def apply_my_word_suggestion(cue: Cue, wrong: str, correct: str) -> bool:
    """Apply a My Words correction to a cue and return whether the cue changed."""
    pattern = re.compile(r"(?<!\w)" + re.escape(wrong) + r"(?!\w)", re.IGNORECASE)
    updated = pattern.sub(correct, cue.text)
    if updated == cue.text:
        return False
    apply_cue_text_edit(cue, updated)
    return True
