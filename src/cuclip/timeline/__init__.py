"""Shared timeline layout math (preview + export) and track editing operations."""

from .controller import (
    IconSuggestion,
    PlacementConflict,
    check_clip_placement,
    find_icon_suggestions,
    merge_cues,
    move_voice_clip,
    resize_cue,
    shift_overlapping_clips,
    split_cue,
)
from .layout import (
    CanvasGeometry,
    IconRenderState,
    ZoomRenderState,
    build_ducking_volume_expr,
    compute_canvas_geometry,
    compute_game_gain_at,
    compute_icon_state_at,
    compute_zoom_pop_at,
    merge_narration_intervals,
)

__all__ = [
    "CanvasGeometry",
    "IconRenderState",
    "IconSuggestion",
    "PlacementConflict",
    "ZoomRenderState",
    "build_ducking_volume_expr",
    "check_clip_placement",
    "compute_canvas_geometry",
    "compute_game_gain_at",
    "compute_icon_state_at",
    "compute_zoom_pop_at",
    "find_icon_suggestions",
    "merge_cues",
    "merge_narration_intervals",
    "move_voice_clip",
    "resize_cue",
    "shift_overlapping_clips",
    "split_cue",
]
