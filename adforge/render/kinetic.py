"""kinetic_stack captions: phrase grouping and the exact layout the Remotion overlay draws.

Python owns every position and size (measured with the Inter Tight TTFs in fixtures/fonts/), so
QA can check the result offline and Remotion only animates what it is given.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal, Protocol

from PIL import ImageFont
from pydantic import BaseModel, ConfigDict, Field

from adforge.models.profile import KineticStyle, ProfileError
from adforge.models.timeline import (
    CaptionPhrase,
    PhraseLine,
    Timeline,
    phrase_token,
    phrase_words,
)
from adforge.render.captions import SAFE_BOTTOM_PX, SAFE_TOP_PX, SENTENCE_END

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "so", "to", "of", "in", "on", "at", "for", "with",
    "is", "are", "was", "were", "be", "it", "its", "it's", "you", "your", "you're", "i", "we",
    "my", "our", "this", "that", "they", "them", "just", "not", "do", "does", "can", "will",
}  # fmt: skip
MAX_PHRASE_WORDS = 5
CLAUSE_END = (*SENTENCE_END, ",", ";", ":")
STRIKE_DELAY_FRAMES = 4  # the strike starts drawing a moment after its word appears


class Timed(Protocol):
    word: str
    start: float
    end: float


def display_word(word: str, style: KineticStyle) -> str:
    return word.lower() if style.lowercase else word


# --- grouping (hooks, and any timeline without LLM-written phrases) -------------------------


def phrase_end(
    last_word_end: float, start: float, next_start: float | None, duration: float, hold_s: float,
    min_phrase_s: float,
) -> float:  # fmt: skip
    """On screen until a beat after its last word (at least min_phrase_s), never past the next."""
    end = max(last_word_end + hold_s, start + min_phrase_s)
    limit = duration if next_start is None else min(next_start, duration)
    return round(min(end, limit), 6)


def group_phrase_words(words: Sequence[Timed], style: KineticStyle) -> list[list[Timed]]:
    """Split spoken words into phrases of 1..max_words (break after punctuation and pauses).

    A phrase that would be on screen less than min_phrase_s is merged into the next one when the
    pair still fits in MAX_PHRASE_WORDS. A last word spoken less than min_last_word_s before the
    next phrase starts moves into that phrase (so it doesn't flash by).
    """
    groups: list[list[Timed]] = []
    current: list[Timed] = []
    for word in words:
        if current:
            prev = current[-1]
            if (
                len(current) >= style.max_words
                or word.start - prev.end > style.max_gap_s
                or prev.word.endswith(CLAUSE_END)
            ):
                groups.append(current)
                current = []
        current.append(word)
    if current:
        groups.append(current)
    merged: list[list[Timed]] = []
    i = 0
    while i < len(groups):
        group = groups[i]
        while (
            i + 1 < len(groups)
            and groups[i + 1][0].start - group[0].start < style.min_phrase_s
            and len(group) + len(groups[i + 1]) <= MAX_PHRASE_WORDS
        ):
            group = group + groups[i + 1]
            i += 1
        merged.append(group)
        i += 1
    for a, b in zip(merged, merged[1:], strict=False):
        while (
            len(a) > 1
            and len(b) < MAX_PHRASE_WORDS
            and b[0].start - a[-1].start < style.min_last_word_s
            and a[-1].start - a[0].start >= style.min_phrase_s  # a stays long enough
        ):
            b.insert(0, a.pop())
    return merged


def emphasis_index(words: Sequence[str]) -> int:
    """The word that carries the phrase: the longest non-stopword (the last one on a tie)."""
    scores = [
        (len(phrase_token(w)) if phrase_token(w) not in STOPWORDS else 0, i)
        for i, w in enumerate(words)
    ]
    return max(scores)[1]


def stack_lines(words: Sequence[str]) -> list[PhraseLine]:
    """Words before the emphasis (small, left) / emphasis (big, center) / after (small, right)."""
    k = emphasis_index(words)
    before, after = " ".join(words[:k]), " ".join(words[k + 1 :])
    lines = []
    if before:
        lines.append(PhraseLine(text=before, role="small", align="left"))
    lines.append(PhraseLine(text=words[k], role="emphasis", align="center"))
    if after:
        lines.append(PhraseLine(text=after, role="small", align="right"))
    return lines


def auto_phrases(
    words: Sequence[Timed], style: KineticStyle, duration: float, first_id: int = 0
) -> list[CaptionPhrase]:
    """Deterministic kinetic phrases for words no LLM grouped (e.g. a hook)."""
    spoken = [w for w in words if phrase_token(w.word) and w.start < duration]
    groups = group_phrase_words(spoken, style)
    phrases = []
    for i, group in enumerate(groups):
        start = round(group[0].start, 6)
        next_start = groups[i + 1][0].start if i + 1 < len(groups) else None
        phrases.append(
            CaptionPhrase(
                phrase_id=first_id + i,
                start=start,
                end=phrase_end(
                    group[-1].end, start, next_start, duration, style.hold_s, style.min_phrase_s
                ),
                lines=stack_lines([w.word for w in group]),
            )
        )
    return phrases


# --- layout -----------------------------------------------------------------------------------


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OverlayWord(_Strict):
    text: str
    x: float  # px from the line's left edge
    reveal: int  # frame the word pops in
    accent: bool = False


class OverlayLine(_Strict):
    role: Literal["small", "emphasis"]
    size: int  # font size, px
    weight: int
    x: float  # left edge, px
    top: float  # top of the line box, px
    height: float  # line box height, px (size × line_height)
    width: float  # measured text width, px
    words: list[OverlayWord]


class OverlayPhrase(_Strict):
    id: int
    from_frame: int
    to_frame: int  # exclusive
    lines: list[OverlayLine]
    strike_line: int | None = None  # index into lines
    strike_frame: int | None = None


class OverlayProps(_Strict):
    """Everything the Remotion `Captions` composition needs; it does no layout of its own."""

    width: int
    height: int
    fps: int
    duration_frames: int = Field(gt=0)
    font_family: str
    tracking_em: float
    text_color: str
    glow_color: str
    glow_px: int
    accent_color: str
    strike_color: str
    phrases: list[OverlayPhrase]


@lru_cache(maxsize=32)
def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def text_width(text: str, size: int, path: Path, tracking_em: float) -> float:
    """Advance width as the browser draws it: glyphs + letter-spacing after every character."""
    return _font(str(path), size).getlength(text) + tracking_em * size * len(text)


def _fit_size(text: str, size: int, path: Path, style: KineticStyle) -> int:
    width = text_width(text, size, path, style.tracking_em)
    if width <= style.max_width_px:
        return size
    return max(1, int(size * style.max_width_px / width))


def _frame(t: float, fps: int) -> int:
    return round(t * fps)


def layout_phrase(
    phrase: CaptionPhrase, starts: Sequence[float], style: KineticStyle, canvas_w: int, fps: int
) -> OverlayPhrase:
    """`starts`: start time of each of the phrase's words (in line order)."""
    from_frame = _frame(phrase.start, fps)
    to_frame = max(_frame(phrase.end, fps), from_frame + 1)
    accent = phrase_token(phrase.accent_word) if phrase.accent_word else None
    margin = (canvas_w - style.max_width_px) / 2
    lines: list[OverlayLine] = []
    k = 0
    for line in phrase.lines:
        words = [display_word(w, style) for w in line.text.split()]
        text = " ".join(words)
        path = style.font_path(line.role)
        base = style.emphasis_size if line.role == "emphasis" else style.small_size
        size = _fit_size(text, base, path, style)
        width = text_width(text, size, path, style.tracking_em)
        center = (canvas_w - width) / 2
        shift = {"left": -style.offset_px, "center": 0, "right": style.offset_px}[line.align]
        x = min(max(center + shift, margin), canvas_w - margin - width)
        placed, prefix = [], ""
        for w in words:
            at = text_width(prefix, size, path, style.tracking_em) if prefix else 0.0
            reveal = from_frame
            if phrase_token(w):
                reveal = max(from_frame, min(_frame(starts[k], fps), to_frame - 1))
                k += 1
            placed.append(
                OverlayWord(text=w, x=round(at, 2), reveal=reveal, accent=phrase_token(w) == accent)
            )
            prefix += w + " "
        weight = style.emphasis_weight if line.role == "emphasis" else style.small_weight
        lines.append(
            OverlayLine(
                role=line.role, size=size, weight=weight, x=round(x, 2), top=0.0,
                height=round(size * style.line_height, 2), width=round(width, 2), words=placed,
            )
        )  # fmt: skip
    block = sum(ln.height for ln in lines)
    top = style.center_y - block / 2
    for ln in lines:
        ln.top = round(top, 2)
        top += ln.height
    strike_line = strike_frame = None
    if phrase.effect == "strike":
        roles = [ln.role for ln in lines]
        strike_line = roles.index("emphasis") if "emphasis" in roles else 0
        first = min(w.reveal for w in lines[strike_line].words)
        strike_frame = min(first + STRIKE_DELAY_FRAMES, to_frame - 1)
    return OverlayPhrase(
        id=phrase.phrase_id, from_frame=from_frame, to_frame=to_frame, lines=lines,
        strike_line=strike_line, strike_frame=strike_frame,
    )  # fmt: skip


def layout(timeline: Timeline, style: KineticStyle, check: bool = True) -> OverlayProps:
    """The overlay recipe for a timeline with phrases.

    Raises ProfileError if a phrase leaves the safe zone (unless `check` is False, for QA).
    """
    canvas = timeline.canvas
    groups = phrase_words(timeline.tracks.phrases, timeline.tracks.captions)
    phrases = [
        layout_phrase(p, [w.start for w in words], style, canvas.width, canvas.fps)
        for p, words in zip(timeline.tracks.phrases, groups, strict=True)
    ]
    props = OverlayProps(
        width=canvas.width, height=canvas.height, fps=canvas.fps,
        duration_frames=round(timeline.duration * canvas.fps), font_family=style.font_family,
        tracking_em=style.tracking_em, text_color=style.text_color, glow_color=style.glow_color,
        glow_px=style.glow_px, accent_color=style.accent_color, strike_color=style.strike_color,
        phrases=phrases,
    )  # fmt: skip
    for box in phrase_boxes(props, style) if check else []:
        if box.top < SAFE_TOP_PX or box.bottom > canvas.height - SAFE_BOTTOM_PX:
            raise ProfileError(
                f"kinetic caption phrase {box.phrase_id} spans y={box.top:.0f}..{box.bottom:.0f} "
                f"px but must stay within {SAFE_TOP_PX}..{canvas.height - SAFE_BOTTOM_PX} px "
                f"(kinetic.center_y={style.center_y})"
            )
    return props


@dataclass(frozen=True)
class InkBox:
    phrase_id: int
    start_frame: int
    end_frame: int
    left: float
    top: float
    right: float
    bottom: float
    min_size: int


def _ink_rows(line: OverlayLine, style: KineticStyle) -> tuple[float, float]:
    """Rows the glyphs reach: the font's ascent/descent centered on the line box (CSS rules)."""
    ascent, descent = _font(str(style.font_path(line.role)), line.size).getmetrics()
    middle = line.top + line.height / 2
    return middle - (ascent + descent) / 2, middle + (ascent + descent) / 2


def phrase_boxes(props: OverlayProps, style: KineticStyle) -> list[InkBox]:
    """Where each phrase can put ink (glyph extents; the glow is soft and not counted)."""
    boxes = []
    for phrase in props.phrases:
        rows = [_ink_rows(ln, style) for ln in phrase.lines]
        boxes.append(
            InkBox(
                phrase_id=phrase.id, start_frame=phrase.from_frame, end_frame=phrase.to_frame,
                left=min(ln.x for ln in phrase.lines),
                top=min(r[0] for r in rows), right=max(ln.x + ln.width for ln in phrase.lines),
                bottom=max(r[1] for r in rows), min_size=min(ln.size for ln in phrase.lines),
            )
        )  # fmt: skip
    return boxes


def write_props(props: OverlayProps, path: Path) -> Path:
    path.write_text(json.dumps(props.model_dump(mode="json"), indent=1) + "\n", encoding="utf-8")
    return path


def props_file(out: Path) -> str:
    """captions_props.json for render.mp4; <name>.captions_props.json otherwise."""
    return "captions_props.json" if out.stem == "render" else f"{out.stem}.captions_props.json"
