"""M10: kinetic_stack captions: fonts, phrase schema, grouping, layout, edit checks, render, QA."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image, ImageFont
from pydantic import ValidationError

from adforge.editor.agent import build_prompt
from adforge.editor.assemble import assemble_timeline
from adforge.editor.checks import check_edit
from adforge.editor.decision import EditDecision
from adforge.models.brief import Brief
from adforge.models.profile import KINETIC_FONTS_DIR, KineticStyle, ProfileError, load_profile
from adforge.models.timeline import Timeline, load_timeline, phrase_words
from adforge.models.transcript import Transcript, Word
from adforge.pipeline.hooks import build_variant
from adforge.pipeline.run import with_caption_style
from adforge.qa.captions import check_kinetic, check_safe_zone, kinetic_checks
from adforge.render.kinetic import auto_phrases, layout, phrase_boxes, stack_lines
from adforge.render.overlay.fake import FakeOverlay
from adforge.render.overlay.remotion import RemotionOverlay, remotion_ready
from adforge.render.pipeline import render_timeline
from adforge.utils.ffmpeg import run_ffmpeg
from tests.editor_helpers import (
    SAMPLE_VO_DURATION,
    kinetic_context,
    kinetic_decision,
    sample_context,
)
from tests.qa_helpers import pattern_clip, voice

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
STYLE = load_profile("vo_broll").captions.kinetic


def kinetic_timeline(**phrase_changes: object) -> Timeline:
    """sample_full.json with automatic phrases (optionally edited: {"0.effect": "strike"})."""
    tl = load_timeline(FIXTURES / "timelines" / "sample_full.json")
    data = tl.model_dump()
    data["tracks"]["phrases"] = [p.model_dump() for p in auto_phrases(tl.tracks.captions, STYLE,
                                                                       tl.duration)]  # fmt: skip
    for key, value in phrase_changes.items():
        index, field = key.split(".")
        data["tracks"]["phrases"][int(index)][field] = value
    return Timeline.model_validate(data)


# --- fonts ------------------------------------------------------------------------------------


@pytest.mark.parametrize("weight", ["Bold", "ExtraBold"])
def test_inter_tight_fonts_are_in_fixtures(weight: str) -> None:
    path = KINETIC_FONTS_DIR / f"InterTight-{weight}.ttf"
    assert path.is_file(), f"missing {path}: see README (kinetic captions)"
    assert ImageFont.truetype(str(path), 64).getname() == ("Inter Tight", weight)
    assert (KINETIC_FONTS_DIR / "OFL.txt").is_file()


# --- schema -----------------------------------------------------------------------------------


def test_profiles_default_to_hormozi_and_brief_can_override() -> None:
    profile = load_profile("vo_broll")
    assert profile.captions.caption_style == "hormozi"
    assert profile.captions.kinetic.emphasis_size == round(64 * 2.3)
    brief = Brief(product="x", angle="y", target_length_s=30, cta="z")
    assert with_caption_style(profile, brief) is profile
    brief.caption_style = "kinetic_stack"
    assert with_caption_style(profile, brief).captions.caption_style == "kinetic_stack"
    assert profile.captions.caption_style == "hormozi"  # not mutated


def test_timeline_without_phrases_still_loads() -> None:
    tl = load_timeline(FIXTURES / "timelines" / "sample_full.json")
    assert tl.tracks.phrases == []


def test_phrases_must_cover_every_caption_word_once() -> None:
    tl = kinetic_timeline()
    data = tl.model_dump()
    data["tracks"]["phrases"][1]["lines"][0]["text"] = "were"  # 'are' → 'were'
    with pytest.raises(ValidationError, match="every caption word once.*'are' but phrases show"):
        Timeline.model_validate(data)
    data = tl.model_dump()
    del data["tracks"]["phrases"][-1]
    with pytest.raises(ValidationError, match="every caption word once"):
        Timeline.model_validate(data)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"lines": [{"text": "Your old", "role": "emphasis"},
                    {"text": "running shoes", "role": "emphasis"}]}, "at most one emphasis"),
        ({"accent_word": "Stride"}, "accent_word 'Stride' is not in the phrase"),
        ({"start": 0.5}, "after its first word"),
    ],
)  # fmt: skip
def test_phrase_validators(change: dict, message: str) -> None:
    data = kinetic_timeline().model_dump()
    data["tracks"]["phrases"][0].update(change)
    with pytest.raises(ValidationError, match=message):
        Timeline.model_validate(data)


def test_phrases_may_not_overlap() -> None:
    data = kinetic_timeline().model_dump()
    data["tracks"]["phrases"][0]["end"] = data["tracks"]["phrases"][1]["start"] + 0.2
    with pytest.raises(ValidationError, match="before the previous phrase ends"):
        Timeline.model_validate(data)


# --- grouping + layout ------------------------------------------------------------------------


def test_auto_phrases_group_and_stack() -> None:
    tl = kinetic_timeline()
    phrases = tl.tracks.phrases
    assert [line.text for line in phrases[0].lines] == ["Your old", "running", "shoes"]
    assert [(ln.role, ln.align) for ln in phrases[0].lines] == [
        ("small", "left"), ("emphasis", "center"), ("small", "right")
    ]  # fmt: skip
    for p, words in zip(phrases, phrase_words(phrases, tl.tracks.captions), strict=True):
        assert 1 <= len(words) <= 5
        assert not words[-1].word.endswith((".", ",")) or p.lines[-1].text.endswith(words[-1].word)
        assert sum(ln.role == "emphasis" for ln in p.lines) == 1
    for a, b in zip(phrases, phrases[1:], strict=False):
        assert a.end <= b.start
    assert stack_lines(["the", "best"])[-1].text == "best"  # stopwords are never the emphasis


def test_auto_phrases_merge_a_too_short_phrase() -> None:
    words = [Word(word="Go.", start=0.0, end=0.2), Word(word="Now", start=0.3, end=0.5),
             Word(word="today", start=0.6, end=1.4)]  # fmt: skip
    phrases = auto_phrases(words, STYLE, duration=2.0)
    assert len(phrases) == 1 and phrases[0].end == pytest.approx(1.7)


def test_layout_sizes_positions_and_reveal_frames() -> None:
    tl = kinetic_timeline()
    props = layout(tl, STYLE)
    words = [w for ws in phrase_words(tl.tracks.phrases, tl.tracks.captions) for w in ws]
    shown = [w for p in props.phrases for ln in p.lines for w in ln.words]
    assert len(shown) == len(words)
    for w, spoken in zip(shown, words, strict=True):
        assert abs(w.reveal / 30 - spoken.start) <= 1 / 30 + 1e-9  # ±1 frame of the speech
    for p in props.phrases:
        sizes = {ln.role: ln.size for ln in p.lines}
        if "small" in sizes and "emphasis" in sizes and sizes["emphasis"] == STYLE.emphasis_size:
            assert sizes["emphasis"] / sizes["small"] == pytest.approx(2.3, abs=0.02)
        for ln in p.lines:
            assert ln.x >= 70 and ln.x + ln.width <= 1080 - 70 + 0.01
        tops = [ln.top for ln in p.lines]
        assert tops == sorted(tops)
    for box in phrase_boxes(props, STYLE):
        assert box.top >= 250 and box.bottom <= 1520


def test_long_emphasis_shrinks_to_fit_and_offsets_follow_align() -> None:
    words = [Word(word="Extraordinarily", start=0.0, end=0.8),
             Word(word="comfortable", start=0.9, end=1.5)]  # fmt: skip
    tl = Timeline.model_validate({
        "duration": 2.0,
        "tracks": {"video": [{"start": 0, "end": 2.0, "source": "a.mp4"}],
                   "captions": [w.model_dump() for w in words],
                   "phrases": [{"phrase_id": 0, "start": 0.0, "end": 2.0, "lines": [
                       {"text": "Extraordinarily", "role": "emphasis", "align": "center"},
                       {"text": "comfortable", "role": "small", "align": "right"}]}]}})  # fmt: skip
    emphasis, small = layout(tl, STYLE).phrases[0].lines
    assert emphasis.size < STYLE.emphasis_size and emphasis.width <= STYLE.max_width_px + 0.5
    assert small.x == pytest.approx((1080 - small.width) / 2 + STYLE.offset_px, abs=0.01)


def test_layout_refuses_captions_outside_the_safe_zone() -> None:
    style = STYLE.model_copy(update={"center_y": 1480})
    with pytest.raises(ProfileError, match="must stay within 250..1520"):
        layout(kinetic_timeline(), style)


def test_strike_and_accent_reach_the_overlay() -> None:
    props = layout(kinetic_timeline(**{"0.effect": "strike", "2.accent_word": "Stride"}), STYLE)
    first = props.phrases[0]
    assert first.strike_line == 1 and first.lines[1].role == "emphasis"
    assert first.strike_frame == first.lines[1].words[0].reveal + 4
    accents = [w.text for ln in props.phrases[2].lines for w in ln.words if w.accent]
    assert accents == ["stride"]  # lowercase display, matched case-insensitively


# --- edit agent -------------------------------------------------------------------------------


def test_prompt_has_caption_section_only_for_kinetic() -> None:
    assert "kinetic_stack" not in build_prompt(sample_context()).system
    system = build_prompt(kinetic_context()).system
    assert "# Captions: kinetic_stack phrases" in system and "0.6 s" in system


def test_good_kinetic_edit_passes_and_assembles() -> None:
    ctx = kinetic_context()
    decision = EditDecision.model_validate(kinetic_decision())
    assert check_edit(decision, ctx) == []
    tl = assemble_timeline(decision, ctx.transcript, ctx.library, ctx.profile,
                           "vo.wav", SAMPLE_VO_DURATION)  # fmt: skip
    assert len(tl.tracks.phrases) == 12
    assert tl.tracks.phrases[0].effect == "strike"
    assert tl.tracks.phrases[1].lines[2].text == "you back."  # transcript punctuation kept
    assert tl.tracks.phrases[2].accent_word == "Stride"
    assert all(a.end <= b.start for a, b in zip(tl.tracks.phrases, tl.tracks.phrases[1:],
                                                 strict=False))  # fmt: skip
    hormozi = assemble_timeline(decision, ctx.transcript, ctx.library, sample_context().profile,
                                "vo.wav", SAMPLE_VO_DURATION)  # fmt: skip
    assert hormozi.tracks.phrases == []  # phrases are ignored for hormozi


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"1.lines": [{"text": "are holding", "role": "small"}]}, "exactly these words in order"),
        ({"0.lines": [{"text": "Your old", "role": "emphasis"},
                      {"text": "running shoes", "role": "emphasis"}]}, "more than one emphasis"),
        ({"2.accent_word": "fast"}, "accent_word 'fast' is not in the phrase"),
        ({"1.start_word": 0}, "must be greater than the previous"),
    ],
)  # fmt: skip
def test_kinetic_edit_problems(changes: dict, message: str) -> None:
    decision = EditDecision.model_validate(kinetic_decision(**changes))
    problems = check_edit(decision, kinetic_context())
    assert any(message in p for p in problems), problems


def test_kinetic_edit_needs_an_emphasis_and_no_flashing_last_word() -> None:
    ctx = kinetic_context()
    flat = [{"text": "Meet the Stride one."}]  # 4 words, no big word
    problems = check_edit(EditDecision.model_validate(kinetic_decision(**{"2.lines": flat})), ctx)
    assert any("has 4 words but no emphasis line" in p for p in problems), problems
    two = [{"text": "Run longer,"}]  # 2 words: an emphasis is optional
    assert check_edit(EditDecision.model_validate(kinetic_decision(**{"8.lines": two})), ctx) == []

    data = kinetic_decision()  # 'Tap the link and' ('and' at 11.54 s, next phrase at 11.70 s)
    link = {"text": "link", "role": "emphasis"}
    today = {"text": "today.", "role": "emphasis"}
    data["phrases"][10]["lines"] = [{"text": "Tap the"}, link, {"text": "and"}]
    data["phrases"][11] = {"start_word": 36, "lines": [{"text": "get yours"}, today]}
    problems = check_edit(EditDecision.model_validate(data), ctx)
    assert any("ends on 'and', spoken only 0.16 s before the next phrase" in p for p in problems)


def test_auto_phrases_move_a_flashing_last_word_forward() -> None:
    texts = [line.text for p in kinetic_timeline().tracks.phrases for line in p.lines]
    assert "and" not in texts[-4:]  # 'Tap the link and' → 'and get yours today.'
    assert texts[-2:] == ["and get yours", "today."]


def test_kinetic_edit_needs_phrases_and_long_enough_ones() -> None:
    ctx = kinetic_context()
    data = kinetic_decision()
    data["phrases"] = []
    assert check_edit(EditDecision.model_validate(data), ctx) == [
        "the caption style is kinetic_stack: write `phrases` covering every word"
    ]
    data = kinetic_decision()  # split 'Tap the / link' (10.90-11.54 s) into two short phrases
    data["phrases"][10]["lines"] = [{"text": "Tap", "role": "small"}]
    data["phrases"].insert(11, {"start_word": 33, "lines": [{"text": "the link"}]})
    problems = check_edit(EditDecision.model_validate(data), ctx)
    assert any("on screen only 0.20 s" in p for p in problems), problems
    data = kinetic_decision()  # six words in one phrase
    data["phrases"][10]["lines"] = [{"text": "Tap the link and get yours"}]
    data["phrases"][11] = {"start_word": 38, "lines": [{"text": "today.", "role": "emphasis"}]}
    problems = check_edit(EditDecision.model_validate(data), ctx)
    assert any("has 6 words" in p for p in problems), problems


def test_variant_gets_hook_phrases_then_shifted_body_phrases() -> None:
    ctx = kinetic_context()
    decision = EditDecision.model_validate(kinetic_decision())
    body = assemble_timeline(decision, ctx.transcript, ctx.library, ctx.profile,
                             "vo.wav", SAMPLE_VO_DURATION)  # fmt: skip
    hook_words = [("Stop", 0.0, 0.3), ("running", 0.35, 0.8), ("in", 0.85, 0.95),
                  ("bricks.", 1.0, 1.5)]  # fmt: skip
    hook_t = Transcript(
        duration=1.6, words=[Word(word=w, start=a, end=b) for w, a, b in hook_words]
    )
    seg = {"start": 0.0, "end": 1.6, "source": "a.mp4"}
    v = build_variant([seg], hook_t, 1.6, body, "vo.wav", None, "vo_broll", STYLE)
    assert [ln.text for ln in v.tracks.phrases[0].lines] == ["Stop", "running", "in bricks."]
    assert v.tracks.phrases[0].end <= 1.6
    assert v.tracks.phrases[1].start == pytest.approx(1.6)
    assert [p.phrase_id for p in v.tracks.phrases] == list(range(len(v.tracks.phrases)))
    plain = build_variant([seg], hook_t, 1.6, body, "vo.wav", None, "vo_broll")
    assert plain.tracks.phrases == []


# --- render + QA ------------------------------------------------------------------------------


def _kinetic_ad(tmp_path: Path) -> Timeline:
    pattern_clip(tmp_path / "a.mp4", source="color", seconds=4.0)  # black
    voice(tmp_path / "vo.wav")
    texts = ["Meet", "Stride", "One.", "Featherlight", "foam."]
    words = [Word(word=w, start=0.8 * i, end=0.8 * i + 0.6) for i, w in enumerate(texts)]
    caps = [{**w.model_dump(), "style": "vo_broll"} for w in words]
    phrases = [p.model_dump() for p in auto_phrases(words, STYLE, 4.0)]
    return Timeline.model_validate({
        "duration": 4.0,
        "tracks": {"video": [{"start": 0, "end": 4.0, "source": "a.mp4"}], "captions": caps,
                   "phrases": phrases, "audio": {"voiceover": "vo.wav"}}})  # fmt: skip


def _row_brightness(video: Path, frame: int, tmp_path: Path) -> list[int]:
    png = tmp_path / f"f{frame}.png"
    run_ffmpeg(["-i", str(video), "-vf", f"select=eq(n\\,{frame}),format=gray", "-fps_mode",
                "passthrough", "-frames:v", "1", str(png)])  # fmt: skip
    with Image.open(png) as img:
        gray = img.convert("L")
        return [gray.getpixel((540, y)) for y in range(gray.height)]


def test_kinetic_render_composites_the_overlay(tmp_path: Path) -> None:
    tl = _kinetic_ad(tmp_path)
    out = render_timeline(tl, tmp_path, tmp_path / "ad.mp4", overlay_renderer=FakeOverlay())
    props = json.loads((tmp_path / "ad.captions_props.json").read_text())
    assert not (tmp_path / "work").exists() and not list(tmp_path.glob("*.ass"))
    emphasis = next(ln for ln in props["phrases"][0]["lines"] if ln["role"] == "emphasis")
    rows = _row_brightness(out, 20, tmp_path)  # 0.67 s: phrase 0 on screen
    middle = round(emphasis["top"] + emphasis["height"] / 2)
    assert rows[middle] > 200  # the overlay's (fake) white box
    assert rows[200] < 60 and rows[1700] < 60  # the dark clip elsewhere
    after = _row_brightness(out, 80, tmp_path)  # 2.67 s: phrase 1 instead
    second = props["phrases"][1]["lines"]
    assert all(after[round(ln["top"] + ln["height"] / 2)] > 200 for ln in second)


def test_kinetic_qa_checks_pass_and_fail(tmp_path: Path) -> None:
    tl = kinetic_timeline()
    items = kinetic_checks(tl)
    assert [i.check for i in items] == [
        "caption_safe_zone", "caption_min_size", "phrase_duration", "phrase_overlap"
    ]  # fmt: skip
    assert all(i.passed for i in items), [i.detail for i in items]
    assert check_safe_zone(tl).check == "caption_safe_zone" and check_safe_zone(tl).passed

    profile = load_profile("vo_broll")
    tiny = KineticStyle(small_size=40, center_y=1460)
    profile.captions = profile.captions.model_copy(update={"kinetic": tiny})
    failed = {i.check: i for i in kinetic_checks(tl, profile) if not i.passed}
    assert set(failed) == {"caption_safe_zone", "caption_min_size"}
    assert "smallest text 40 px (minimum 56 px)" in failed["caption_min_size"].detail

    data = tl.model_dump()
    data["tracks"]["phrases"][0]["end"] = 0.3  # a 0.3 s flash
    short = {i.check: i for i in kinetic_checks(Timeline.model_validate(data))}
    assert not short["phrase_duration"].passed and short["phrase_duration"].timestamp == 0.0

    skipped = check_kinetic(load_timeline(FIXTURES / "timelines" / "sample_full.json"))
    assert all(i.skipped and i.detail == "hormozi caption style" for i in skipped)


def test_overlay_renderer_is_picked_by_env(monkeypatch: pytest.MonkeyPatch) -> None:
    from adforge.render.overlay import OverlayError, get_overlay_renderer

    monkeypatch.setenv("ADFORGE_OVERLAY", "fake")
    assert get_overlay_renderer().name == "fake"
    monkeypatch.setenv("ADFORGE_OVERLAY", "remotion")
    assert get_overlay_renderer().name == "remotion"
    monkeypatch.setenv("ADFORGE_OVERLAY", "magic")
    with pytest.raises(OverlayError, match="use 'remotion' or 'fake'"):
        get_overlay_renderer()


def test_remotion_command_never_uses_a_shell(tmp_path: Path) -> None:
    cmd = RemotionOverlay().command(tmp_path / "p.json", tmp_path / "o.mov")
    assert cmd[1:6] == ["remotion", "render", "src/index.ts", "Captions", str(tmp_path / "o.mov")]
    assert "--prores-profile=4444" in cmd and "--pixel-format=yuva444p10le" in cmd


def test_missing_remotion_is_a_clear_error(tmp_path: Path) -> None:
    from adforge.render.overlay import OverlayError

    props = layout(kinetic_timeline(), STYLE)
    with pytest.raises(OverlayError, match="npm install"):
        RemotionOverlay(project=tmp_path).render(props, tmp_path / "p.json", tmp_path / "o.mov")


@pytest.mark.remotion
@pytest.mark.skipif(not remotion_ready(), reason="captions_remotion/node_modules not installed")
def test_real_remotion_overlay_has_alpha(tmp_path: Path) -> None:
    """Opt-in (pytest -m remotion): a real 1 s overlay from Remotion, transparent around text."""
    words = [Word(word="Stride", start=0.1, end=0.5), Word(word="One.", start=0.5, end=0.9)]
    phrases = [p.model_dump() for p in auto_phrases(words, STYLE, 1.0)]
    tl = Timeline.model_validate({
        "duration": 1.0,
        "tracks": {"video": [{"start": 0, "end": 1.0, "source": "a.mp4"}],
                   "captions": [w.model_dump() for w in words], "phrases": phrases}})  # fmt: skip
    props = layout(tl, STYLE)
    props_path = tmp_path / "p.json"
    props_path.write_text(props.model_dump_json())
    out = RemotionOverlay().render(props, props_path, tmp_path / "o.mov")
    run_ffmpeg(["-i", str(out), "-vf", "select=eq(n\\,25),alphaextract", "-fps_mode",
                "passthrough", "-frames:v", "1", str(tmp_path / "a.png")])  # fmt: skip
    with Image.open(tmp_path / "a.png") as alpha:
        assert alpha.getpixel((10, 10)) == 0  # transparent corner
        line = props.phrases[0].lines[0]
        assert alpha.getextrema()[1] > 200  # opaque text somewhere
        assert line.top > 250
