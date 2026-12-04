import shutil
from pathlib import Path

import pytest

from adforge.models.profile import load_profile
from adforge.models.timeline import Canvas, Timeline, load_timeline
from adforge.models.transcript import Word
from adforge.qa.captions import KINETIC_CHECKS, caption_ink, caption_mismatches, safe_zone_item
from adforge.qa.media import check_duration, check_format, check_loudness
from adforge.qa.repeats import find_repeats, timeline_repeats
from adforge.qa.run import run_qa
from adforge.render.captions import build_ass, group_words
from adforge.utils.ffmpeg import probe, run_ffmpeg
from tests.qa_helpers import EchoTranscriber, pattern_clip, render_ad


def _caps(words: list[str]) -> list:
    tl = Timeline.model_validate({
        "duration": 5.0,
        "tracks": {"video": [{"start": 0, "end": 5, "source": "x.mp4"}],
                   "captions": [{"word": w, "start": i * 0.5, "end": i * 0.5 + 0.4}
                                for i, w in enumerate(words)]},
    })  # fmt: skip
    return tl.tracks.captions


def _heard(words: list[str]) -> list[Word]:
    return [Word(word=w, start=i * 0.5, end=i * 0.5 + 0.4) for i, w in enumerate(words)]


# --- captions vs what is heard ----------------------------------------------------------------


def test_wrong_caption_is_flagged_with_its_time() -> None:
    found = caption_mismatches(_heard(["Lace", "up", "Stride", "One"]),
                               _caps(["Lace", "up", "Strive", "One."]))  # fmt: skip
    assert len(found) == 1
    assert (found[0].caption, found[0].heard, found[0].at) == ("Strive", "Stride", 1.0)


def test_spacing_case_and_digits_are_not_mismatches() -> None:
    heard = _heard(["feather", "light", "foam", "stride", "1", "straight", "away"])
    caps = _caps(["Featherlight", "foam.", "Stride", "One.", "straightaway"])
    assert caption_mismatches(heard, caps) == []


def test_missing_and_extra_words_are_flagged() -> None:
    found = caption_mismatches(_heard(["get", "yours", "today"]), _caps(["get", "today"]))
    assert [(m.caption, m.heard) for m in found] == [("(nothing)", "yours")]


# --- safe zone (pixels drawn by libass) ---------------------------------------------------------


def _ink_for(tmp_path: Path, center_y: int):
    profile = load_profile("vo_broll")
    style = profile.captions.model_copy(update={"center_y": center_y})
    canvas = Canvas()
    words = _caps(["MEET", "STRIDE", "ONE"])
    (tmp_path / "fonts").mkdir(exist_ok=True)
    shutil.copy2(style.font_path, tmp_path / "fonts" / style.font_file)
    ass = tmp_path / "c.ass"
    ass.write_text(build_ass(group_words(words, style), style, canvas))
    return caption_ink(ass, tmp_path / "fonts", 2.0, canvas), canvas


def test_captions_too_low_are_flagged(tmp_path: Path) -> None:
    ink, canvas = _ink_for(tmp_path, 1700)
    item = safe_zone_item(ink, canvas)
    assert not item.passed and item.timestamp == 0.0
    assert "safe zone 250..1520" in item.detail


def test_profile_position_is_inside_the_safe_zone(tmp_path: Path) -> None:
    ink, canvas = _ink_for(tmp_path, load_profile("vo_broll").captions.center_y)
    item = safe_zone_item(ink, canvas)
    assert item.passed, item.detail
    top = min(f.top for f in ink)
    assert 1150 < top < 1250  # real glyph ink around center_y=1250, font 86 px


# --- duration / format / loudness ---------------------------------------------------------------


def test_65_second_video_is_flagged() -> None:
    info = {"format": {"duration": "65.0"}, "streams": []}
    item = check_duration(info, None)
    assert not item.passed and "over the 60 s limit" in item.detail


def test_duration_must_match_timeline() -> None:
    tl = Timeline.model_validate(
        {"duration": 20.0, "tracks": {"video": [{"start": 0, "end": 20, "source": "x.mp4"}]}}
    )
    assert not check_duration({"format": {"duration": "18.0"}}, tl).passed


def test_wrong_size_and_codecs_are_flagged(tmp_path: Path) -> None:
    out = tmp_path / "small.mp4"
    run_ffmpeg(["-f", "lavfi", "-i", "testsrc2=size=720x1280:rate=25:duration=1",
                "-f", "lavfi", "-i", "sine=sample_rate=44100:duration=1",
                "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(out)])  # fmt: skip
    item = check_format(probe(out))
    assert not item.passed
    for part in ("720×1280", "25.00 fps", "44100 Hz"):
        assert part in item.detail


def test_too_loud_is_flagged(tmp_path: Path) -> None:
    loud = tmp_path / "loud.wav"
    run_ffmpeg(["-f", "lavfi", "-i", "aevalsrc='0.99*sin(2*PI*1000*t)':s=48000:d=3", str(loud)])
    loudness, peak = check_loudness(loud)
    assert not loudness.passed and not peak.passed


# --- repeated footage --------------------------------------------------------------------------


def test_same_clip_window_twice_is_flagged_from_the_timeline() -> None:
    tl = Timeline.model_validate({"duration": 6, "tracks": {"video": [
        {"start": 0, "end": 2, "source": "a.mp4", "in_point": 1.0},
        {"start": 2, "end": 4, "source": "b.mp4"},
        {"start": 4, "end": 6, "source": "a.mp4", "in_point": 2.0},  # 2-3 s shown again
        ]}})  # fmt: skip
    (repeat,) = timeline_repeats(tl)
    assert (repeat.first, repeat.second) == (0, 2) and "2.0-3.0" in repeat.evidence
    tl.tracks.video[2].in_point = 3.5  # different footage of the same clip: fine
    assert timeline_repeats(tl) == []


def test_same_footage_from_two_files_is_flagged_from_pixels(tmp_path: Path) -> None:
    pattern_clip(tmp_path / "a.mp4")
    shutil.copy2(tmp_path / "a.mp4", tmp_path / "a_copy.mp4")
    pattern_clip(tmp_path / "m.mp4", source="mandelbrot")
    video = render_ad(tmp_path, [
        {"start": 0, "end": 1.4, "source": "a.mp4"},
        {"start": 1.4, "end": 2.6, "source": "m.mp4"},
        {"start": 2.6, "end": 4.0, "source": "a_copy.mp4"},
    ], captions=False)  # fmt: skip
    repeats = find_repeats(video, load_timeline(tmp_path / "ad.json"), tmp_path)
    assert [(r.first, r.second) for r in repeats] == [(0, 2)]
    assert "frames look the same" in repeats[0].evidence


# --- a clean ad passes everything ----------------------------------------------------------------


def test_clean_ad_passes_every_check(tmp_path: Path) -> None:
    pattern_clip(tmp_path / "a.mp4")
    pattern_clip(tmp_path / "m.mp4", source="mandelbrot")
    video = render_ad(tmp_path, [
        {"start": 0, "end": 2.0, "source": "a.mp4"},
        {"start": 2.0, "end": 4.0, "source": "m.mp4"},
    ])  # fmt: skip
    report = run_qa(video, load_timeline(tmp_path / "ad.json"), tmp_path, EchoTranscriber())
    assert report.passed and report.status == "passed", report.model_dump_json(indent=2)
    assert {i.check for i in report.items} == {
        "loudness", "true_peak", "duration", "format",
        "captions_match", "caption_safe_zone", "repeated_footage",
        "caption_min_size", "phrase_duration", "phrase_overlap",
    }  # fmt: skip
    skipped = {i.check: i.detail for i in report.items if i.skipped}
    assert skipped == dict.fromkeys(KINETIC_CHECKS, "hormozi caption style")


def test_video_only_runs_file_checks(tmp_path: Path) -> None:
    pattern_clip(tmp_path / "a.mp4")
    video = render_ad(tmp_path, [{"start": 0, "end": 4.0, "source": "a.mp4"}], captions=False)
    report = run_qa(video)
    assert report.passed
    assert sorted(i.check for i in report.items if i.skipped) == [
        "caption_min_size", "caption_safe_zone", "captions_match", "phrase_duration",
        "phrase_overlap", "repeated_footage",
    ]  # fmt: skip


@pytest.mark.parametrize("wrong", ["Strive"])
def test_wrong_caption_fails_the_report(tmp_path: Path, wrong: str) -> None:
    pattern_clip(tmp_path / "a.mp4")
    video = render_ad(tmp_path, [{"start": 0, "end": 4.0, "source": "a.mp4"}])
    heard = ["Meet", wrong, "One.", "Featherlight", "foam."]
    report = run_qa(video, load_timeline(tmp_path / "ad.json"), tmp_path, EchoTranscriber(heard))
    assert report.status == "needs_attention" and report.failed_checks() == ["captions_match"]
