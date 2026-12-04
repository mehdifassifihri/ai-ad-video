"""Hook engine: a short deterministic edit for each hook, joined in front of the edited body."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from adforge.editor.assemble import default_source, snap
from adforge.models.library import Clip, ClipLibrary
from adforge.models.plan import Hook
from adforge.models.profile import KineticStyle, StyleProfile
from adforge.models.timeline import Timeline
from adforge.models.transcript import Transcript
from adforge.render.kinetic import auto_phrases
from adforge.utils.ffmpeg import run_ffmpeg

ARRESTING_TAGS = {"speed", "energy", "intense", "low angle", "hero", "approach"}
HOOK_ZOOM = 1.12
PATTERN_BREAK_ZOOM = 1.15
STOPWORDS = {
    "the", "and", "you", "your", "are", "for", "this", "that", "what", "why", "with", "from",
    "who", "has", "have", "its", "it's", "was", "were", "they", "them", "their",
}  # fmt: skip


def _words(text: str) -> set[str]:
    found = re.findall(r"[a-z]+", text.lower())
    return {w.rstrip("s") for w in found if w not in STOPWORDS and len(w) > 2}


def hook_clip_score(hook: Hook, clip: Clip) -> tuple[float, float]:
    """(meaning match, arresting-ness): compared in that order."""
    clip_words = _words(clip.description) | {t.rstrip("s") for t in clip.tags}
    meaning = len(_words(hook.text) & clip_words)
    arresting = len(ARRESTING_TAGS & {t.lower() for t in clip.tags})
    return float(meaning), float(arresting)


def rank_hook_clips(hook: Hook, library: ClipLibrary, avoid: set[str]) -> list[Clip]:
    candidates = [c for c in library.clips if c.id not in avoid] or list(library.clips)
    return sorted(candidates, key=lambda c: (*(-v for v in hook_clip_score(hook, c)), c.id))


def middle_in_point(clip: Clip, length: float) -> float:
    lo, hi = clip.usable
    centered = lo + (hi - lo - length) / 2
    return round(max(lo, min(centered, hi - length)), 3)


Windows = dict[str, list[tuple[float, float]]]  # clip id → source seconds already on screen


def free_in_point(clip: Clip, length: float, used: list[tuple[float, float]]) -> float | None:
    """In_point closest to the middle of the usable window whose footage isn't already used."""
    lo, hi = clip.usable
    middle = (lo + hi) / 2
    edges = [lo]
    for a, b in sorted(used):
        edges += [a, b]
    edges.append(hi)
    best: float | None = None
    for g0, g1 in zip(edges[::2], edges[1::2], strict=True):
        g0, g1 = max(g0, lo), min(g1, hi)
        if g1 - g0 < length - 1e-6:
            continue
        p = max(g0, min(middle - length / 2, g1 - length))
        if best is None or abs(p + length / 2 - middle) < abs(best + length / 2 - middle):
            best = p
    return None if best is None else round(best, 3)


def hook_segments(
    hook: Hook,
    transcript: Transcript,
    duration: float,
    ranked: list[Clip],
    profile: StyleProfile,
    source_of: Callable[[Clip], str] = default_source,
    used: Windows | None = None,
) -> tuple[list[dict], list[str]]:
    """1 shot, or 2 (at the word nearest the middle) if the hook is longer than max_shot_s.

    Each shot takes the best-ranked clip that still has footage the body doesn't show (`used`).
    Returns the segments and the clip id of each.
    """
    used = used or {}
    zoom = min(
        PATTERN_BREAK_ZOOM if hook.angle == "pattern_break" else HOOK_ZOOM, profile.edit.zoom_max
    )
    cuts = [0.0, duration]
    if duration > profile.edit.max_shot_s and len(transcript.words) > 1 and len(ranked) > 1:
        middle = min(
            (snap(w.start) for w in transcript.words[1:]), key=lambda t: abs(t - duration / 2)
        )
        cuts = [0.0, middle, duration]
    segments = []
    taken: set[str] = set()
    order: list[str] = []
    for i, (start, end) in enumerate(zip(cuts, cuts[1:], strict=False)):
        clip, in_point = ranked[i], None
        for candidate in ranked:
            if candidate.id in taken:
                continue
            in_point = free_in_point(candidate, end - start, used.get(candidate.id, []))
            if in_point is not None:
                clip = candidate
                break
        if in_point is None:  # nothing fresh left: QA will flag the repeat
            in_point = middle_in_point(clip, end - start)
        taken.add(clip.id)
        order.append(clip.id)
        segments.append(
            {
                "start": start,
                "end": end,
                "source": source_of(clip),
                "in_point": in_point,
                "zoom_from": 1.0,
                "zoom_to": zoom,
            }
        )
    return segments, order


def join_voiceover(
    hook_wav: Path, body_wav: Path, hook_len: float, out: Path, log_path: Path | None = None
) -> None:
    """Hook audio trimmed/padded to exactly `hook_len`, then the body (deterministic)."""
    graph = (
        f"[0:a]atrim=0:{hook_len:.6f},apad=whole_dur={hook_len:.6f}[h];"
        "[h][1:a]concat=n=2:v=0:a=1[out]"
    )
    run_ffmpeg(
        ["-i", str(hook_wav), "-i", str(body_wav), "-filter_complex", graph, "-map", "[out]",
         "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", "-map_metadata", "-1",
         "-fflags", "+bitexact", "-flags:a", "+bitexact", str(out)],
        log_path,
    )  # fmt: skip


def build_variant(
    hook_segs: list[dict],
    hook_transcript: Transcript,
    hook_len: float,
    body: Timeline,
    voiceover: str,
    music: str | None,
    caption_style: str,
    kinetic: KineticStyle | None = None,
) -> Timeline:
    """Hook shots + body shifted by `hook_len` → one validated Timeline.

    `kinetic`: kinetic_stack captions: the hook gets automatic phrases, the body keeps its own.
    """

    def shift(t: float) -> float:
        return round(t + hook_len, 6)

    video = [*hook_segs]
    for seg in body.tracks.video:
        data = seg.model_dump(mode="json")
        data["start"], data["end"] = shift(seg.start), shift(seg.end)
        video.append(data)
    captions = [
        {"word": w.word, "start": w.start, "end": min(w.end, hook_len), "style": caption_style}
        for w in hook_transcript.words
        if w.start < hook_len
    ]
    for c in body.tracks.captions:
        captions.append(
            {"word": c.word, "start": shift(c.start), "end": shift(c.end), "style": c.style}
        )
    phrases: list[dict] = []
    if kinetic is not None and body.tracks.phrases:
        hook_words = [w for w in hook_transcript.words if w.start < hook_len]
        phrases = [p.model_dump() for p in auto_phrases(hook_words, kinetic, hook_len)]
        for p in body.tracks.phrases:
            data = p.model_dump()
            data["phrase_id"] = len(phrases)
            data["start"], data["end"] = shift(p.start), shift(p.end)
            phrases.append(data)
    return Timeline.model_validate(
        {
            "duration": shift(body.duration),
            "tracks": {
                "video": video,
                "captions": captions,
                "phrases": phrases,
                "audio": {"voiceover": voiceover, "music": music},
            },
        }
    )
