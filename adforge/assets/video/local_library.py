"""Pick clips from the local library by matching each plan shot's tags and description."""

from __future__ import annotations

import re

from adforge.models.library import Clip, ClipLibrary
from adforge.models.plan import Plan, PlanShot

TOP_PER_SHOT = 2
MIN_CLIPS = 6  # give the edit agent at least this much choice
STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "in", "on", "to", "with", "as", "at", "by", "for",
    "from", "its", "it", "is", "her", "his", "their", "one", "into", "up",
}  # fmt: skip


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", text.lower()) if w not in STOPWORDS and len(w) > 2}


def score(shot: PlanShot, clip: Clip) -> float:
    """Higher = better match. Tags count most; description words add a little."""
    shot_tags = {t.lower() for t in shot.tags}
    clip_tags = {t.lower() for t in clip.tags}
    value = 2.0 * len(shot_tags & clip_tags)
    value += 0.5 * len(_words(shot.description) & (_words(clip.description) | clip_tags))
    if clip.product and ("product" in shot_tags or "hero" in shot_tags):
        value += 2.0
    return value


class LocalLibraryVideoProvider:
    name = "local_library"

    def __init__(self, library: ClipLibrary) -> None:
        self.library = library

    def clips_for(self, plan: Plan) -> ClipLibrary:
        chosen: set[str] = {c.id for c in self.library.clips if c.product}
        totals = {c.id: 0.0 for c in self.library.clips}
        for shot in plan.shot_list:
            ranked = sorted(self.library.clips, key=lambda c: (-score(shot, c), c.id))
            for clip in ranked[:TOP_PER_SHOT]:
                if score(shot, clip) > 0:
                    chosen.add(clip.id)
            for clip in self.library.clips:
                totals[clip.id] += score(shot, clip)
        for clip_id in sorted(totals, key=lambda i: (-totals[i], i)):
            if len(chosen) >= MIN_CLIPS:
                break
            chosen.add(clip_id)
        subset = [c for c in self.library.clips if c.id in chosen]  # keep library order
        result = ClipLibrary(clips=subset)
        result.root = self.library.root
        return result
