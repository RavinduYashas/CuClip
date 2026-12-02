"""Smart offline Auto Add Effects & Auto Add Icons engines for CuClip."""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from cuclip.project.models import EffectItem, Project, new_id
from cuclip.project.user_store import DEFAULT_KEYWORD_ICONS
from cuclip.timeline.controller import find_icon_suggestions

# Standard pro effect catalog (id, display_name, short_desc, default_duration_ms, default_strength)
PRO_EFFECT_CATALOG: List[Tuple[str, str, str, int, float]] = [
    ("zoom", "Smooth Zoom", "Ease-in punch & hold", 1600, 1.24),
    ("pop", "Beat Pop", "Snappy punch-in bounce", 750, 1.18),
    ("shake", "Camera Shake", "High-energy impact shake", 550, 1.14),
    ("flash", "Flash Burst", "Crisp impact light flash", 380, 1.40),
    ("drift", "Slow Drift", "Cinematic push-in motion", 2600, 1.14),
    ("vignette", "Focus Vignette", "Dramatic edge spotlight", 2200, 1.38),
]

_HYPE_PATTERN = re.compile(
    r"(!|\?|\b(?:wow|insane|boom|clutch|win|victory|fire|lit|crazy|epic|amazing|special|"
    r"unforgettable|luxury|best|fast|power|headshot|knockout|pro|subscribe|follow|free)\b|"
    r"සුපිරි|මාර|පට්ට|දින්නා|ගිනි|අම්මෝ|ජය|වේගෙන්|අවධානය)",
    re.IGNORECASE,
)


def _overlaps_any(
    start_ms: int,
    end_ms: int,
    existing: List[EffectItem],
    min_gap_ms: int,
    kinds: Optional[set[str]] = None,
) -> bool:
    for fx in existing:
        if kinds is not None and fx.kind not in kinds:
            continue
        if start_ms < fx.endMs + min_gap_ms and end_ms > fx.startMs - min_gap_ms:
            return True
    return False


def auto_add_effects(project: Project, intensity: str = "balanced") -> List[EffectItem]:
    """Automatically place well-paced pro video effects across cues or video rhythm.

    intensity: 'subtle' | 'balanced' | 'hype'
    Returns the list of newly added EffectItem objects.
    """
    level = (intensity or "balanced").lower()
    if level == "subtle":
        min_gap_ms = 5200
        str_mult = 0.88
        cycle = ["zoom", "drift", "vignette"]
        hype_cycle = ["pop", "zoom"]
    elif level == "hype":
        min_gap_ms = 2100
        str_mult = 1.12
        cycle = ["pop", "zoom", "shake", "flash", "drift"]
        hype_cycle = ["shake", "flash", "pop"]
    else:
        min_gap_ms = 3400
        str_mult = 1.0
        cycle = ["zoom", "pop", "drift", "vignette", "flash"]
        hype_cycle = ["pop", "shake", "flash"]

    defaults = {k: (dur, strength) for k, _n, _d, dur, strength in PRO_EFFECT_CATALOG}
    non_icon_kinds = {k for k, *_ in PRO_EFFECT_CATALOG}
    total_dur = max(project.sourceDurationMs, max((c.endMs for c in project.cues), default=0))
    if total_dur <= 0:
        return []

    added: List[EffectItem] = []
    cycle_idx = 0
    hype_idx = 0

    def _try_add(kind: str, start_ms: int, max_end_ms: Optional[int] = None) -> bool:
        base_dur, base_str = defaults[kind]
        s = max(0, int(start_ms))
        dur = base_dur
        if max_end_ms is not None and max_end_ms > s + 250:
            dur = min(dur, max_end_ms - s)
        e = min(total_dur, s + max(280, dur))
        if e - s < 220:
            return False
        if _overlaps_any(s, e, project.effects, min_gap_ms=min_gap_ms, kinds=non_icon_kinds):
            return False
        strength = round(max(1.06, min(1.75, 1.0 + (base_str - 1.0) * str_mult)), 2)
        fx = EffectItem(
            id=new_id("fx"),
            kind=kind,
            startMs=s,
            endMs=e,
            settings={
                "strength": strength,
                "xNorm": 0.5,
                "yNorm": 0.48,
                "auto": True,
                "label": f"Auto {kind.title()}",
            },
        )
        project.effects.append(fx)
        added.append(fx)
        return True

    if project.cues:
        sorted_cues = sorted(project.cues, key=lambda c: (c.startMs, c.endMs))
        for idx, cue in enumerate(sorted_cues):
            is_hype = bool(_HYPE_PATTERN.search(cue.text or ""))
            if idx == 0:
                # Opening hook
                kind = "pop" if level == "hype" else "zoom"
                _try_add(kind, cue.startMs, cue.endMs)
            elif is_hype:
                kind = hype_cycle[hype_idx % len(hype_cycle)]
                if _try_add(kind, cue.startMs, cue.endMs):
                    hype_idx += 1
            else:
                kind = cycle[cycle_idx % len(cycle)]
                if _try_add(kind, cue.startMs, cue.endMs):
                    cycle_idx += 1
    else:
        # No captions yet: place rhythmic effects evenly across video duration
        step = max(2500, min_gap_ms + 1200)
        t = 600
        while t + 500 < total_dur:
            kind = cycle[cycle_idx % len(cycle)]
            if _try_add(kind, t):
                cycle_idx += 1
            t += step

    if added:
        project.sort_tracks()
    return added


# Meaningful Sinhala & English concept patterns -> icon_id.
# Every icon added by Auto Add Icons MUST semantically match an actually spoken word/phrase!
# Uses whole-word / prefix boundaries for English so "car" never matches "scared" or "card".
_SEMANTIC_ICON_RULES: List[Tuple[str, str]] = [
    # Events, Weddings, Invitations & Lifestyle
    ("invitation", r"\b(?:invit\w*|rsvp|ecard|e-card|card|cards|letter)\b|ආරාධනා"),
    ("wedding", r"\b(?:wedding\w*|marry\w*|marriage|bride|groom|engag\w*|honeymoon)\b|විවාහ|මංගල"),
    ("party", r"\b(?:celebrat\w*|party|parties|occasion\w*|festival\w*|birthday|event\w*|guest\w*)\b|උත්සව|සාදය|උපන්දින"),
    ("calendar", r"\b(?:plan|plans|planning|schedule\w*|calendar|date|dates|day|book|booking|appointment)\b|දින|සැලසුම්"),
    ("map", r"\b(?:map|maps|location\w*|direction\w*|venue|navigate|gps|place|address|route)\b|සිතියම|ස්ථාන"),
    ("luxury", r"\b(?:luxur\w*|premium|elegant\w*|royal|diamond\w*|exclusive|vip|gold|golden|classy)\b|සුඛෝපභෝගී|විශිෂ්ට"),
    ("gift", r"\b(?:gift\w*|present\w*|surprise\w*|reward\w*|prize\w*|bonus|giveaway)\b|තෑගි|තිළිණ"),
    ("camera", r"\b(?:photo\w*|picture\w*|gallery|camera|capture\w*|memor\w*|snapshot|shoot|film)\b|ඡායාරූප|මතක"),
    # Digital, Social & CTA
    ("message", r"\b(?:message\w*|dm|dms|inbox|chat|text\s+us|whatsapp|contact|reply|wishboard\w*)\b|පණිවිඩ|මැසේජ්"),
    ("phone", r"\b(?:digital|mobile|phone|app|online|website|screen|link\s+in\s+bio|tap|click)\b|ඩිජිටල්|ෆෝන්|ඔන්ලයින්"),
    ("bell", r"\b(?:follow\w*|notify|notification\w*|bell|remind\w*|remember|alert\s+me|stay\s+tuned)\b|ෆලෝ|මතක"),
    ("subscribe", r"\b(?:subscrib\w*|channel|youtube|watch|video\w*|episode|stream\w*|live)\b|වීඩියෝ|චැනල්"),
    ("thumbsup", r"\b(?:like|likes|liked|recommend\w*|approve\w*|agree|thumbs\s+up|great\s+job)\b|ලයික්|හොඳයි"),
    ("share", r"\b(?:share\w*|send\s+us|tell\s+your|spread|announce\w*|shoutout)\b|ෂෙයාර්|බෙදාගන්න"),
    ("check", r"\b(?:done|complete\w*|verified|tailor\w*|custom\w*|perfect\w*|ready|easy|simple|solved)\b|සම්පූර්ණ|හරි|පහසු"),
    ("idea", r"\b(?:idea\w*|tip|tips|trick\w*|secret\w*|hack\w*|learn\w*|guide|how\s+to|smart)\b|අදහස්|රහස්|උපදෙස්"),
    # Reactions & Emotions
    ("fire", r"\b(?:fire|lit|hot|insane|crazy|burn\w*|epic|beast|unstoppable)\b|ගිනි|සුපිරි|පට්ට|මාර"),
    ("heart", r"\b(?:love\w*|heart|beautiful|breathtaking|gorgeous|lovely|darling|thank\w*|grateful)\b|ආදරේ|ලස්සන|ස්තූතියි"),
    ("laugh", r"\b(?:laugh\w*|funny|hilarious|joke\w*|lol|haha|comedy|smile\w*|happy)\b|හිනා|විහිළු|සතුටු"),
    ("clap", r"\b(?:clap\w*|bravo|congrat\w*|well\s+done|proud|amazing\s+work|respect)\b|සුභ\s*පැතුම්|අත්පොළසන්"),
    ("sparkle", r"\b(?:special|unforgettable|magic\w*|stunning|amazing|wow|wonderful|dream\w*|shine)\b|විශේෂ|අපූරු|ආයුබෝවන්"),
    ("star", r"\b(?:star\w*|superstar|top\s+rated|favorite|favourite|best|highlight\w*|famous|jump\w*)\b|තරු|හොඳම|සුභ"),
    ("alert", r"\b(?:danger\w*|warning|careful|watch\s+out|stop|never|mistake\w*|important|urgent)\b|අවධානය|පරිස්සම්|වැදගත්"),
    # Gaming, Action, Vehicles & Money
    ("trophy", r"\b(?:win|wins|won|winner|winning|victory|champion\w*|clutch|trophy|first\s+place)\b|ජය|දින්නා"),
    ("crown", r"\b(?:king|queen|boss|legend\w*|pro|master|goat|number\s+one)\b|රජ|ප්‍රෝ"),
    ("bolt", r"\b(?:fast\w*|speed\w*|quick\w*|instant\w*|power\w*|energy|boost|turbo|boom)\b|වේගෙන්|බලය"),
    ("target", r"\b(?:target\w*|aim|headshot\w*|sniper|focus|goal\w*|mission|kill\w*|precision)\b|ඉලක්කය"),
    ("rocket", r"\b(?:rocket\w*|launch\w*|boost\w*|skyrocket|fly\w*|take\s+off|level\s+up|grow\w*)\b|රොකට්"),
    ("car", r"\b(?:car|cars|drive|driving|drift\w*|race|racing|supercar|vehicle|road)\b|කාර්|වාහන"),
    ("bike", r"\b(?:bike\w*|motorcycle\w*|scooter|ride|riding|wheelie|stunt\w*)\b|බයික්"),
    ("parachute", r"\b(?:parachute\w*|skydive|skydiving|glide|landing|drop\s+in)\b|පැරෂුට්"),
    ("money", r"\b(?:money|cash|price\w*|cost\w*|cheap|free|save|saving\w*|discount\w*|offer\w*|sale|profit|dollar\w*|rupee\w*)\b|සල්ලි|මිල|නොමිලේ|රුපියල්"),
]

_COMPILED_SEMANTIC_RULES: List[Tuple[str, re.Pattern[str]]] = [
    (icon_id, re.compile(pattern, re.IGNORECASE)) for icon_id, pattern in _SEMANTIC_ICON_RULES
]


def auto_add_icons(
    project: Project,
    keyword_map: Optional[Dict[str, str]] = None,
    min_gap_ms: int = 2000,
) -> List[EffectItem]:
    """Semantically match spoken Sinhala/English words to meaningful sticker icons.

    Strictly meaning-aware: ONLY places icons where the spoken words genuinely match a
    user keyword or semantic concept — never spams random unrelated icons.
    """
    if not project.cues:
        return []

    total_dur = max(project.sourceDurationMs, max((c.endMs for c in project.cues), default=0))
    added: List[EffectItem] = []
    icon_kinds = {"icon"}
    side_toggle = 0

    def _word_timestamp_for_match(cue, matched_text: str) -> int:
        if cue.alignmentValid and cue.words:
            needle = matched_text.strip().lower()
            for w in cue.words:
                wt = w.text.strip().lower()
                if needle and (needle in wt or wt in needle):
                    return w.startMs
        return cue.startMs

    # Gather all candidate matches sorted chronologically: (start_ms, priority, icon_ref, matched_word)
    # priority 0 = user custom keyword mapping, priority 1 = semantic concept rule
    candidates: List[Tuple[int, int, str, str]] = []

    if keyword_map:
        for sug in find_icon_suggestions(project, keyword_map):
            candidates.append((sug.suggested_start_ms, 0, sug.icon_ref, sug.keyword))

    for cue in sorted(project.cues, key=lambda c: (c.startMs, c.endMs)):
        text = (cue.text or "").strip()
        if not text:
            continue
        cue_matched_icons: set[str] = set()
        for icon_id, pat in _COMPILED_SEMANTIC_RULES:
            if icon_id in cue_matched_icons:
                continue
            m = pat.search(text)
            if m:
                word = m.group(0).strip()
                t_ms = _word_timestamp_for_match(cue, word)
                candidates.append((t_ms, 1, icon_id, word))
                cue_matched_icons.add(icon_id)

    # Sort by time, preferring user-defined mappings when simultaneous
    candidates.sort(key=lambda item: (item[0], item[1]))

    last_icon_id: Optional[str] = None
    for start_ms, _prio, icon_ref, matched_word in candidates:
        s = max(0, int(start_ms))
        e = min(total_dur if total_dur > 0 else s + 1600, s + 1500)
        if e - s < 350:
            e = s + 1200
        if _overlaps_any(s, e, project.effects, min_gap_ms=min_gap_ms, kinds=icon_kinds):
            continue
        # Avoid repeating the exact same sticker back-to-back if possible
        if icon_ref == last_icon_id and len(added) > 0 and (s - added[-1].startMs) < 5500:
            continue

        x_norm = 0.82 if (side_toggle % 2 == 0) else 0.18
        y_norm = 0.22
        side_toggle += 1
        last_icon_id = icon_ref

        fx = EffectItem(
            id=new_id("fx"),
            kind="icon",
            startMs=s,
            endMs=e,
            assetRef=icon_ref,
            settings={
                "xNorm": x_norm,
                "yNorm": y_norm,
                "scale": 0.18,
                "auto": True,
                "label": matched_word,
            },
        )
        project.effects.append(fx)
        added.append(fx)

    if added:
        project.sort_tracks()
    return added


def clear_auto_effects(project: Project, mode: str = "all") -> int:
    """Remove auto-generated items. mode: 'fx' (non-icon), 'icon' (icons only), or 'all'."""
    before = len(project.effects)
    kept: List[EffectItem] = []
    for fx in project.effects:
        is_auto = bool(fx.settings.get("auto", False))
        if not is_auto:
            kept.append(fx)
            continue
        if mode == "fx" and fx.kind == "icon":
            kept.append(fx)
        elif mode == "icon" and fx.kind != "icon":
            kept.append(fx)
    project.effects = kept
    return before - len(kept)
