import hashlib
from pathlib import Path

import pytest
from PIL import Image

from adforge.models.timeline import load_timeline
from adforge.render.pipeline import render_timeline, render_timeline_file
from adforge.render.video import SourceError
from adforge.utils.ffmpeg import FFmpegError, has_filter, probe, run_ffmpeg
from tests.conftest import frame_rgb


def _seg(start: float, end: float, source: Path, **extra) -> dict:
    return {"start": start, "end": end, "source": source.name, **extra}


def _streams(path: Path) -> tuple[dict, dict, float]:
    info = probe(path)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    audio = next(s for s in info["streams"] if s["codec_type"] == "audio")
    return video, audio, float(info["format"]["duration"])


def _is(rgb: tuple[int, int, int], channel: int) -> bool:
    """True if `channel` (0=R, 1=G, 2=B) clearly dominates the color."""
    return rgb[channel] > 150 and all(rgb[c] < 80 for c in range(3) if c != channel)


@pytest.fixture
def rgb_clips(make_clip):
    return make_clip("red", "red"), make_clip("blue", "blue"), make_clip("green", "lime")


def test_output_spec_and_cut_timing(rgb_clips, make_tone, write_timeline, tmp_path) -> None:
    red, blue, green = rgb_clips
    vo = make_tone(2.0)  # shorter than the timeline: must be padded
    tl = write_timeline(
        {
            "duration": 4.0,
            "tracks": {
                "video": [_seg(0, 1.5, red), _seg(1.5, 3.0, blue), _seg(3.0, 4.0, green)],
                "audio": {"voiceover": vo.name},
            },
        }
    )
    out = render_timeline_file(tl, tmp_path / "runs")

    video, audio, duration = _streams(out)
    assert (video["width"], video["height"], video["r_frame_rate"]) == (1080, 1920, "30/1")
    assert video["codec_name"] == "h264"
    assert (audio["codec_name"], audio["sample_rate"]) == ("aac", "48000")
    assert duration == pytest.approx(4.0, abs=0.1)

    # cuts at 1.5 s (frame 45) and 3.0 s (frame 90)
    assert _is(frame_rgb(out, 43, tmp_path), 0)
    assert _is(frame_rgb(out, 46, tmp_path), 2)
    assert _is(frame_rgb(out, 88, tmp_path), 2)
    assert _is(frame_rgb(out, 91, tmp_path), 1)


def test_crossfade_blends_and_keeps_duration(rgb_clips, write_timeline, tmp_path) -> None:
    red, blue, _ = rgb_clips
    tl = write_timeline(
        {
            "duration": 3.0,
            "tracks": {
                "video": [
                    _seg(0, 1.5, red),
                    _seg(1.5, 3.0, blue, transition={"type": "crossfade", "duration": 0.6}),
                ]
            },
        }
    )
    out = render_timeline_file(tl, tmp_path / "runs")
    assert _streams(out)[2] == pytest.approx(3.0, abs=0.1)

    assert _is(frame_rgb(out, 40, tmp_path), 0)  # before the fade
    r, _, b = frame_rgb(out, 54, tmp_path)  # mid-fade: 1.5 s + 0.3 s
    assert 70 < r < 190 and 70 < b < 190
    assert _is(frame_rgb(out, 75, tmp_path), 2)  # after the fade


def test_non_vertical_source_is_cover_cropped(make_clip, write_timeline, tmp_path) -> None:
    clip = make_clip("wide", "red", duration=2.0, size="1440x1920")
    tl = write_timeline({"duration": 1.0, "tracks": {"video": [_seg(0, 1.0, clip)]}})
    video, _, _ = _streams(render_timeline_file(tl, tmp_path / "runs"))
    assert (video["width"], video["height"]) == (1080, 1920)


def test_zoom_changes_the_picture(make_clip, write_timeline, tmp_path) -> None:
    clip = make_clip("pattern", pattern=True, duration=2.0)

    def render(zoom_to: float) -> Path:
        data = {"duration": 1.0, "tracks": {"video": [_seg(0, 1.0, clip, zoom_to=zoom_to)]}}
        return render_timeline_file(write_timeline(data, f"z{zoom_to}.json"), tmp_path / "runs")

    plain, zoomed = render(1.0), render(1.5)
    assert frame_rgb(plain, 29, tmp_path) != frame_rgb(zoomed, 29, tmp_path)
    assert _streams(zoomed)[0]["width"] == 1080


def test_render_is_deterministic(rgb_clips, write_timeline, tmp_path) -> None:
    red, blue, _ = rgb_clips
    tl = write_timeline(
        {
            "duration": 2.0,
            "tracks": {
                "video": [
                    _seg(0, 1.0, red, zoom_to=1.2),
                    _seg(1.0, 2.0, blue, transition={"type": "crossfade", "duration": 0.3}),
                ]
            },
        }
    )
    a = render_timeline_file(tl, tmp_path / "runs")
    b = render_timeline_file(tl, tmp_path / "runs")
    assert a != b
    assert hashlib.md5(a.read_bytes()).digest() == hashlib.md5(b.read_bytes()).digest()


def test_run_folder_is_self_contained(rgb_clips, make_tone, write_timeline, tmp_path) -> None:
    red, blue, _ = rgb_clips
    vo = make_tone(2.0)
    tl = write_timeline(
        {
            "duration": 2.0,
            "tracks": {
                "video": [_seg(0, 1.0, red), _seg(1.0, 2.0, blue)],
                "audio": {"voiceover": vo.name},
            },
        }
    )
    out = render_timeline_file(tl, tmp_path / "runs")
    run_dir = out.parent
    expected = {"assets", "timeline.json", "render.mp4", "run.log"}
    assert {p.name for p in run_dir.iterdir()} == expected
    assert "ffmpeg" in (run_dir / "run.log").read_text()

    bundled = load_timeline(run_dir / "timeline.json")
    assert bundled.tracks.video[0].source == "assets/red.mp4"
    assert bundled.tracks.audio.voiceover == "assets/vo.wav"

    # delete the originals: the run folder alone must re-render
    for f in (red, blue, vo):
        f.unlink()
    again = render_timeline(bundled, run_dir, run_dir / "rerender.mp4")
    assert _streams(again)[2] == pytest.approx(2.0, abs=0.1)


def test_missing_source_is_readable(write_timeline, tmp_path) -> None:
    tl = write_timeline(
        {"duration": 1.0, "tracks": {"video": [{"start": 0, "end": 1.0, "source": "nope.mp4"}]}}
    )
    with pytest.raises(SourceError, match=r"tracks.video\[0\] \(nope.mp4\): file not found"):
        render_timeline_file(tl, tmp_path / "runs")
    assert not (tmp_path / "runs").exists()


def test_source_too_short_is_readable(make_clip, write_timeline, tmp_path) -> None:
    clip = make_clip("short", duration=1.0)
    tl = write_timeline({"duration": 1.0, "tracks": {"video": [_seg(0, 1.0, clip, in_point=0.5)]}})
    with pytest.raises(SourceError, match="needs 1.50 s .* only 1.00 s long"):
        render_timeline_file(tl, tmp_path / "runs")


def _has_libass() -> bool:
    try:
        return has_filter("subtitles")
    except FFmpegError:
        return False


needs_libass = pytest.mark.skipif(
    not _has_libass(), reason="ffmpeg built without libass (no subtitles filter)"
)


@needs_libass
def test_captions_burn_inside_safe_zone(make_clip, write_timeline, tmp_path) -> None:
    black = make_clip("black", "black", duration=3.0)
    caption_words = [
        {"word": w, "start": s, "end": s + 0.4}
        for w, s in [("WWWW", 0.2), ("MMMM", 0.6), ("WIDEST", 1.0), ("WORDS", 1.6), ("HERE", 2.0)]
    ]
    tl = write_timeline({
        "duration": 3.0,
        "tracks": {"video": [_seg(0, 3.0, black)], "captions": caption_words},
    })  # fmt: skip
    out = render_timeline_file(tl, tmp_path / "runs")
    run_dir = out.parent
    assert (run_dir / "captions.ass").is_file()
    assert (run_dir / "fonts" / "Montserrat-ExtraBold.ttf").is_file()

    for frame in (10, 25, 40, 55, 65):  # every caption group is visible in one of these
        rows = _row_brightness(out, frame, tmp_path)
        assert max(rows[:250]) < 8, f"frame {frame}: caption pixels in the top 250 px"
        assert max(rows[1920 - 400 :]) < 8, f"frame {frame}: caption pixels in the bottom 400 px"
        assert max(rows[250:1520]) > 60, f"frame {frame}: no caption visible"


def _row_brightness(video: Path, frame: int, tmp_path: Path) -> list[int]:
    """Brightest pixel value in each of the 1920 rows of one frame (grayscale)."""
    png = tmp_path / f"rows_{frame}.png"
    run_ffmpeg(
        ["-i", str(video), "-vf", f"select=eq(n\\,{frame}),format=gray",
         "-fps_mode", "passthrough", "-frames:v", "1", str(png)]
    )  # fmt: skip
    with Image.open(png) as img:
        w, h = img.size
        px = img.load()
        return [max(px[x, y] for x in range(0, w, 4)) for y in range(h)]
