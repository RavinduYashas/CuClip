"""Timeline editing operations: linked voice-caption moves, cue split/merge, conflicts, icon suggestions."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional

from cuclip.project.models import Cue, Project, VoiceClip, new_id
from cuclip.transcription.alignment import tokenize_words


@dataclass
class PlacementConflict:
    overlaps_clip_ids: List[str]
    exceeds_video_end: bool
    overflow_ms: int


def check_clip_placement(
    project: Project,
    start_ms: int,
    duration_ms: int,
    exclude_clip_id: Optional[str] = None,
) -> PlacementConflict:
    """Detect whether placing or regenerating a narration clip overlaps another clip or exceeds video end."""
    end_ms = start_ms + max(0, duration_ms)
    overlaps: List[str] = []
    for clip in project.voiceClips:
        if exclude_clip_id and clip.id == exclude_clip_id:
            continue
        if start_ms < clip.endMs and end_ms > clip.startMs:
            overlaps.append(clip.id)

    exceeds = project.sourceDurationMs > 0 and end_ms > project.sourceDurationMs
    overflow = max(0, end_ms - project.sourceDurationMs) if exceeds else 0
    return PlacementConflict(
        overlaps_clip_ids=overlaps,
        exceeds_video_end=exceeds,
        overflow_ms=overflow,
    )


def move_voice_clip(project: Project, clip_id: str, new_start_ms: int) -> bool:
    """Move a narration clip and shift all linked subtitle cues by the exact same delta."""
    clip = project.get_voice_clip(clip_id)
    if clip is None:
        return False

    clamped_start = max(0, int(new_start_ms))
    delta_ms = clamped_start - clip.startMs
    if delta_ms == 0:
        return False

    clip.startMs = clamped_start
    for cue in project.cues:
        if cue.linkedVoiceId == clip.id:
            cue.startMs = max(0, cue.startMs + delta_ms)
            cue.endMs = max(cue.startMs + 50, cue.endMs + delta_ms)
            for w in cue.words:
                w.startMs = max(cue.startMs, w.startMs + delta_ms)
                w.endMs = max(w.startMs, w.endMs + delta_ms)
            cue.clamp_words()

    project.sort_tracks()
    return True


def shift_overlapping_clips(project: Project, anchor_clip_id: str, gap_ms: int = 120) -> None:
    """Push subsequent overlapping narration clips (and their linked captions) forward cleanly."""
    project.sort_tracks()
    anchor = project.get_voice_clip(anchor_clip_id)
    if anchor is None:
        return

    cursor_end = anchor.endMs + gap_ms
    for clip in list(project.voiceClips):
        if clip.id == anchor.id:
            continue
        if clip.startMs >= anchor.startMs and clip.startMs < cursor_end:
            move_voice_clip(project, clip.id, cursor_end)
            cursor_end = clip.endMs + gap_ms


def find_free_caption_track(
    project: Project,
    start_ms: int,
    end_ms: int,
    exclude_cue_id: Optional[str] = None,
    preferred_track: int = 0,
) -> int:
    """Return preferred_track if free in [start_ms, end_ms), else the lowest non-overlapping caption lane."""
    s = max(0, int(start_ms))
    e = max(s + 50, int(end_ms))
    pref = max(0, int(preferred_track))

    def _lane_free(lane: int) -> bool:
        for other in project.cues:
            if exclude_cue_id and other.id == exclude_cue_id:
                continue
            if other.track != lane:
                continue
            if s < other.endMs and e > other.startMs:
                return False
        return True

    if _lane_free(pref):
        return pref
    lane = 0
    while not _lane_free(lane):
        lane += 1
    return lane


def pack_overlapping_cues(project: Project) -> int:
    """Resolve any same-track overlaps by moving colliding cues to the lowest free row below.

    Preserves non-overlapping cues on their existing rows before placing colliding cues.
    Returns the total number of caption rows in use (>= 1).
    """
    occupied: Dict[int, List[tuple[int, int]]] = {}
    colliding: List[Cue] = []
    for cue in sorted(project.cues, key=lambda c: (c.track, c.startMs, c.endMs)):
        lane = max(0, int(cue.track))
        if any(cue.startMs < oe and cue.endMs > os_ for os_, oe in occupied.get(lane, [])):
            colliding.append(cue)
        else:
            cue.track = lane
            occupied.setdefault(lane, []).append((cue.startMs, cue.endMs))

    for cue in colliding:
        lane = max(0, int(cue.track))
        while any(cue.startMs < oe and cue.endMs > os_ for os_, oe in occupied.get(lane, [])):
            lane += 1
        cue.track = lane
        occupied.setdefault(lane, []).append((cue.startMs, cue.endMs))

    return max(1, (max(occupied.keys()) + 1) if occupied else 1)


def move_cue(
    project: Project,
    cue_id: str,
    new_start_ms: int,
    new_track: Optional[int] = None,
    auto_avoid_overlap: bool = False,
) -> bool:
    """Move a caption horizontally in time and/or vertically to another caption row."""
    cue = project.get_cue(cue_id)
    if cue is None:
        return False
    dur = max(100, cue.endMs - cue.startMs)
    s = max(0, int(new_start_ms))
    if project.sourceDurationMs > 0:
        s = min(s, max(0, project.sourceDurationMs - dur))
    delta = s - cue.startMs
    target_track = max(0, int(new_track)) if new_track is not None else cue.track
    if auto_avoid_overlap:
        target_track = find_free_caption_track(project, s, s + dur, exclude_cue_id=cue.id, preferred_track=target_track)

    if delta == 0 and target_track == cue.track:
        return False

    cue.startMs = s
    cue.endMs = s + dur
    cue.track = target_track
    for w in cue.words:
        w.startMs = max(cue.startMs, w.startMs + delta)
        w.endMs = max(w.startMs, w.endMs + delta)
    cue.clamp_words()
    project.sort_tracks()
    return True


def resize_cue(project: Project, cue_id: str, new_start_ms: int, new_end_ms: int) -> bool:
    """Adjust cue start/end handles and clamp word timestamps strictly inside cue bounds."""
    cue = project.get_cue(cue_id)
    if cue is None:
        return False
    s = max(0, int(new_start_ms))
    e = max(s + 100, int(new_end_ms))
    if project.sourceDurationMs > 0:
        e = min(e, project.sourceDurationMs)
        s = min(s, max(0, e - 100))
    cue.startMs = s
    cue.endMs = e
    cue.clamp_words()
    project.sort_tracks()
    return True


def split_cue(project: Project, cue_id: str, split_ms: Optional[int] = None) -> Optional[tuple[Cue, Cue]]:
    """Split a cue into two cues around split_ms (or midpoint), preserving words and spellings."""
    cue = project.get_cue(cue_id)
    if cue is None:
        return None
    words = tokenize_words(cue.text)
    if len(words) < 2 or (cue.endMs - cue.startMs) < 240:
        return None

    mid = split_ms if (split_ms is not None and cue.startMs + 100 < split_ms < cue.endMs - 100) else (cue.startMs + cue.endMs) // 2

    if cue.words and cue.alignmentValid and len(cue.words) == len(words):
        # Split on word boundary nearest to mid
        split_idx = 1
        for i, w in enumerate(cue.words):
            if i > 0 and w.startMs >= mid:
                split_idx = i
                break
        else:
            split_idx = max(1, len(words) // 2)
        left_words = cue.words[:split_idx]
        right_words = cue.words[split_idx:]
        split_time = max(cue.startMs + 100, min(cue.endMs - 100, right_words[0].startMs))
        left_text = " ".join(w.text for w in left_words)
        right_text = " ".join(w.text for w in right_words)
    else:
        split_idx = max(1, len(words) // 2)
        split_time = mid
        left_text = " ".join(words[:split_idx])
        right_text = " ".join(words[split_idx:])
        left_words = []
        right_words = []

    second = Cue(
        id=new_id("cue"),
        startMs=split_time,
        endMs=cue.endMs,
        text=right_text,
        words=right_words,
        styleId=cue.styleId,
        linkedVoiceId=cue.linkedVoiceId,
        alignmentValid=bool(right_words),
        track=cue.track,
        posXNorm=cue.posXNorm,
        posYNorm=cue.posYNorm,
    )
    cue.endMs = split_time
    cue.text = left_text
    cue.words = left_words
    cue.alignmentValid = bool(left_words)
    cue.clamp_words()
    second.clamp_words()

    project.cues.append(second)
    project.sort_tracks()
    return cue, second


def merge_cues(project: Project, first_cue_id: str, second_cue_id: str) -> Optional[Cue]:
    """Merge two cues into a single combined cue while keeping chronological word timings."""
    c1 = project.get_cue(first_cue_id)
    c2 = project.get_cue(second_cue_id)
    if c1 is None or c2 is None or c1.id == c2.id:
        return None
    if c2.startMs < c1.startMs:
        c1, c2 = c2, c1

    c1.text = f"{c1.text.strip()} {c2.text.strip()}".strip()
    c1.endMs = max(c1.endMs, c2.endMs)
    if c1.alignmentValid and c2.alignmentValid and c1.words and c2.words:
        c1.words = list(c1.words) + list(c2.words)
    else:
        c1.words = []
        c1.alignmentValid = False
    c1.clamp_words()

    project.cues = [c for c in project.cues if c.id != c2.id]
    project.sort_tracks()
    return c1


@dataclass
class IconSuggestion:
    cue_id: str
    keyword: str
    icon_ref: str
    suggested_start_ms: int
    suggested_duration_ms: int
    cue_text: str


def find_icon_suggestions(project: Project, keyword_icons: Dict[str, str]) -> List[IconSuggestion]:
    """Find occurrences of mapped keywords (e.g. 'parachute') in cues and suggest icon placements."""
    suggestions: List[IconSuggestion] = []
    if not keyword_icons:
        return suggestions

    for cue in project.cues:
        for kw, icon_ref in keyword_icons.items():
            if not kw or not icon_ref:
                continue
            # Match case-insensitively (works for both English and Sinhala Unicode strings)
            if re.search(re.escape(kw), cue.text, re.IGNORECASE):
                start_ms = cue.startMs
                # If exact word timing exists for this keyword, anchor suggestion to the spoken word!
                if cue.alignmentValid and cue.words:
                    for w in cue.words:
                        if re.search(re.escape(kw), w.text, re.IGNORECASE):
                            start_ms = w.startMs
                            break
                suggestions.append(
                    IconSuggestion(
                        cue_id=cue.id,
                        keyword=kw,
                        icon_ref=icon_ref,
                        suggested_start_ms=start_ms,
                        suggested_duration_ms=1400,
                        cue_text=cue.text,
                    )
                )
    return suggestions
