"""Word-level captions: group words, build an .ass subtitle file, keep it in the safe zone."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

from adforge.models.profile import CaptionStyle, ProfileError
from adforge.models.timeline import Canvas, CaptionWord
from adforge.models.transcript import Transcript

SAFE_TOP_PX = 250
SAFE_BOTTOM_PX = 400
MAX_LINES = 2  # libass may wrap one over-wide group onto a second line
SENTENCE_END = (".", "!", "?")
MIN_EVENT_S = 0.05

Measure = Callable[[str], float]


@dataclass(frozen=True)
class Group:
    words: tuple[CaptionWord, ...]

    @property
    def start(self) -> float:
        return self.words[0].start

    @property
    def end(self) -> float:
        return self.words[-1].end


def display_text(word: str, style: CaptionStyle) -> str:
    return word.upper() if style.uppercase else word


@lru_cache(maxsize=8)
def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def pillow_measure(style: CaptionStyle) -> Measure:
    """Pixel width of a line of caption text in the profile's font."""
    font = _font(str(style.font_path), style.font_size)
    return lambda text: font.getlength(text)


def group_words(
    words: Sequence[CaptionWord], style: CaptionStyle, measure: Measure | None = None
) -> list[Group]:
    """Split words into caption groups of 1..max_words that fit on one line.

    A new group starts when the current one is full, the line would get wider than
    max_width_px, the previous word ends a sentence, or the speaker pauses > max_gap_s.
    """
    measure = measure or pillow_measure(style)
    groups: list[Group] = []
    current: list[CaptionWord] = []
    for word in words:
        if current:
            prev = current[-1]
            line = " ".join(display_text(w.word, style) for w in [*current, word])
            if (
                len(current) >= style.max_words
                or word.start - prev.end > style.max_gap_s
                or prev.word.endswith(SENTENCE_END)
                or measure(line) > style.max_width_px
            ):
                groups.append(Group(tuple(current)))
                current = []
        current.append(word)
    if current:
        groups.append(Group(tuple(current)))
    return groups


def check_safe_zone(style: CaptionStyle, canvas: Canvas, profile_name: str = "") -> None:
    """Refuse a style whose caption block could leave the 250 px top / 400 px bottom safe zone."""
    block = (
        MAX_LINES * style.font_size * style.line_spacing + 2 * style.outline_px + style.shadow_px
    )
    top, bottom = style.center_y - block / 2, style.center_y + block / 2
    limit_top, limit_bottom = SAFE_TOP_PX, canvas.height - SAFE_BOTTOM_PX
    if top < limit_top or bottom > limit_bottom:
        name = f"profile '{profile_name}'" if profile_name else "caption style"
        raise ProfileError(
            f"{name}: captions span y={top:.0f}..{bottom:.0f} px but must stay within "
            f"{limit_top}..{limit_bottom} px "
            f"(center_y={style.center_y}, font_size={style.font_size})"
        )


def ass_color(hex_rgb: str, alpha: int = 0) -> str:
    """#RRGGBB → ASS &HAABBGGRR."""
    r, g, b = hex_rgb[1:3], hex_rgb[3:5], hex_rgb[5:7]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def ass_inline_color(hex_rgb: str) -> str:
    """#RRGGBB → &HBBGGRR& for override tags like {\\c...} (no alpha byte)."""
    return f"&H{hex_rgb[5:7]}{hex_rgb[3:5]}{hex_rgb[1:3]}&".upper()


def ass_time(seconds: float) -> str:
    cs = round(max(seconds, 0.0) * 100)
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _escape(text: str) -> str:
    return text.replace("\\", "").replace("{", "(").replace("}", ")")


def _event_text(group: Group, active: int, style: CaptionStyle, canvas: Canvas) -> str:
    hi, base = ass_inline_color(style.highlight_color), ass_inline_color(style.primary_color)
    parts = []
    for i, w in enumerate(group.words):
        text = _escape(display_text(w.word, style))
        parts.append(f"{{\\c{hi}}}{text}{{\\c{base}}}" if i == active else text)
    return f"{{\\an5\\pos({canvas.width // 2},{style.center_y})}}" + " ".join(parts)


def caption_events(
    groups: Sequence[Group], style: CaptionStyle
) -> list[tuple[float, float, int, int]]:
    """(start, end, group index, active word index) for each spoken word."""
    events = []
    for g_idx, group in enumerate(groups):
        next_start = groups[g_idx + 1].start if g_idx + 1 < len(groups) else None
        for w_idx, word in enumerate(group.words):
            if w_idx + 1 < len(group.words):
                end = group.words[w_idx + 1].start
            else:
                end = word.end + style.hold_s
                if next_start is not None:
                    end = min(end, next_start)
            events.append((word.start, max(end, word.start + MIN_EVENT_S), g_idx, w_idx))
    return events


def build_ass(groups: Sequence[Group], style: CaptionStyle, canvas: Canvas) -> str:
    margin = (canvas.width - style.max_width_px) // 2
    header = "\n".join([
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {canvas.width}",
        f"PlayResY: {canvas.height}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "YCbCr Matrix: TV.709",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Caption,{style.font_name},{style.font_size},{ass_color(style.primary_color)},"
        f"{ass_color(style.primary_color)},{ass_color(style.outline_color)},"
        f"{ass_color(style.outline_color, alpha=0x80)},0,0,0,0,100,100,0,0,1,"
        f"{style.outline_px:g},{style.shadow_px:g},5,{margin},{margin},0,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ])  # fmt: skip
    lines = [
        f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Caption,,0,0,0,,"
        f"{_event_text(groups[g], w, style, canvas)}"
        for start, end, g, w in caption_events(groups, style)
    ]
    return header + "\n" + "\n".join(lines) + "\n"


def write_ass(words: Sequence[CaptionWord], style: CaptionStyle, canvas: Canvas, out: Path) -> Path:
    out.write_text(build_ass(group_words(words, style), style, canvas), encoding="utf-8")
    return out


def captions_from_transcript(
    transcript: Transcript, duration: float, style_name: str
) -> list[CaptionWord]:
    """Transcript words → caption track, dropping/clipping anything past the timeline's end."""
    return [
        CaptionWord(word=w.word, start=w.start, end=min(w.end, duration), style=style_name)
        for w in transcript.words
        if w.start < duration
    ]
