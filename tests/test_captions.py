import re

import pytest

from adforge.models.profile import CaptionStyle, ProfileError, load_profile
from adforge.models.timeline import Canvas, CaptionWord
from adforge.models.transcript import Transcript, Word
from adforge.render.captions import (
    ass_color,
    ass_time,
    build_ass,
    captions_from_transcript,
    check_safe_zone,
    group_words,
    pillow_measure,
)

STYLE = CaptionStyle()
CHAR_PX = 40  # fake measure: 40 px per character, so max_width_px=920 → 23 chars


def measure(text: str) -> float:
    return len(text) * CHAR_PX


def words(*spec: tuple[str, float, float]) -> list[CaptionWord]:
    return [CaptionWord(word=w, start=s, end=e) for w, s, e in spec]


def steady(*texts: str, step: float = 0.3) -> list[CaptionWord]:
    """Words spoken back to back with no pauses."""
    return words(*((t, i * step, (i + 1) * step) for i, t in enumerate(texts)))


def texts(groups) -> list[list[str]]:
    return [[w.word for w in g.words] for g in groups]


# --- grouping (gate unit test) -------------------------------------------------------------


def test_groups_have_at_most_three_words() -> None:
    groups = group_words(steady("a", "b", "c", "d", "e", "f", "g"), STYLE, measure)
    assert texts(groups) == [["a", "b", "c"], ["d", "e", "f"], ["g"]]


def test_pause_starts_new_group() -> None:
    ws = words(("one", 0.0, 0.3), ("two", 0.3, 0.6), ("three", 1.2, 1.5))  # 0.6 s pause
    assert texts(group_words(ws, STYLE, measure)) == [["one", "two"], ["three"]]


def test_short_pause_keeps_group() -> None:
    ws = words(("one", 0.0, 0.3), ("two", 0.5, 0.8))  # 0.2 s < max_gap_s 0.35
    assert texts(group_words(ws, STYLE, measure)) == [["one", "two"]]


@pytest.mark.parametrize("punct", [".", "!", "?"])
def test_sentence_end_starts_new_group(punct: str) -> None:
    ws = steady(f"go{punct}", "now", "fast")
    assert texts(group_words(ws, STYLE, measure)) == [[f"go{punct}"], ["now", "fast"]]


def test_comma_does_not_split() -> None:
    assert texts(group_words(steady("light,", "fast", "strong"), STYLE, measure)) == [
        ["light,", "fast", "strong"]
    ]


def test_too_wide_line_starts_new_group() -> None:
    # "FEATHERLIGHT CUSHIONING" = 23 chars = 920 px fits; adding " FOAM" does not
    ws = steady("featherlight", "cushioning", "foam")
    assert texts(group_words(ws, STYLE, measure)) == [["featherlight", "cushioning"], ["foam"]]


def test_single_word_and_empty() -> None:
    assert texts(group_words(steady("hello"), STYLE, measure)) == [["hello"]]
    assert group_words([], STYLE, measure) == []


def test_real_font_measure_is_wider_for_uppercase() -> None:
    m = pillow_measure(STYLE)
    assert m("WWW") > m("iii") > 0


# --- ASS output ----------------------------------------------------------------------------


def _dialogues(ass: str) -> list[str]:
    return [line for line in ass.splitlines() if line.startswith("Dialogue:")]


def test_one_event_per_word_with_highlight() -> None:
    ws = steady("run", "longer", "today", "now")
    groups = group_words(ws, STYLE, measure)
    events = _dialogues(build_ass(groups, STYLE, Canvas()))
    assert len(events) == 4
    # second event highlights (yellow #FFE135) the second word, then restores white
    assert "RUN {\\c&H35E1FF&}LONGER{\\c&HFFFFFF&}" in events[1]
    assert "\\an5\\pos(540,1250)" in events[0]


def test_event_times_follow_words() -> None:
    ws = words(("one", 1.0, 1.4), ("two", 1.5, 1.9), ("three", 3.0, 3.4))
    events = _dialogues(build_ass(group_words(ws, STYLE, measure), STYLE, Canvas()))
    times = [re.match(r"Dialogue: 0,([^,]+),([^,]+),", e).groups() for e in events]
    # word 1 stays highlighted until word 2 starts; word 2 holds 0.3 s; new group at 3.0
    assert times == [
        ("0:00:01.00", "0:00:01.50"),
        ("0:00:01.50", "0:00:02.20"),
        ("0:00:03.00", "0:00:03.70"),
    ]


def test_hold_never_overlaps_next_group() -> None:
    ws = words(("stop.", 0.0, 0.5), ("go", 0.6, 0.9))  # new group (punctuation) at 0.6
    events = _dialogues(build_ass(group_words(ws, STYLE, measure), STYLE, Canvas()))
    assert events[0].startswith("Dialogue: 0,0:00:00.00,0:00:00.60,")


def test_uppercase_follows_style() -> None:
    lower = STYLE.model_copy(update={"uppercase": False})
    ass = build_ass(group_words(steady("Hello"), lower, measure), lower, Canvas())
    assert "Hello" in ass and "HELLO" not in ass


def test_ass_header_uses_canvas_and_font() -> None:
    ass = build_ass([], STYLE, Canvas())
    assert "PlayResX: 1080" in ass and "PlayResY: 1920" in ass
    assert "Style: Caption,Montserrat ExtraBold,86," in ass


def test_ass_time_and_color_formats() -> None:
    assert ass_time(0) == "0:00:00.00"
    assert ass_time(61.234) == "0:01:01.23"
    assert ass_color("#FFE135") == "&H0035E1FF"


def test_braces_are_escaped() -> None:
    ass = build_ass(group_words(steady("{bad}"), STYLE, measure), STYLE, Canvas())
    assert "(BAD)" in ass


# --- safe zone -----------------------------------------------------------------------------


@pytest.mark.parametrize("center_y", [200, 300, 1450, 1700])
def test_safe_zone_refuses_bad_positions(center_y: int) -> None:
    with pytest.raises(ProfileError, match="must stay within 250..1520"):
        check_safe_zone(STYLE.model_copy(update={"center_y": center_y}), Canvas(), "bad")


@pytest.mark.parametrize("name", ["vo_broll", "ai_ugc"])
def test_shipped_profiles_are_inside_safe_zone(name: str) -> None:
    check_safe_zone(load_profile(name).captions, Canvas(), name)


# --- transcript → caption track ------------------------------------------------------------


def test_captions_from_transcript_clips_to_duration() -> None:
    t = Transcript(
        duration=5,
        words=[Word(word="a", start=0, end=1), Word(word="b", start=2.5, end=3.5),
               Word(word="c", start=3.2, end=4)],
    )  # fmt: skip
    caps = captions_from_transcript(t, duration=3.0, style_name="ai_ugc")
    assert [(c.word, c.end, c.style) for c in caps] == [("a", 1, "ai_ugc"), ("b", 3.0, "ai_ugc")]
