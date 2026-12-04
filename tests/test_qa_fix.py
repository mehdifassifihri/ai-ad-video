import hashlib
from pathlib import Path

from adforge.models.timeline import load_timeline
from adforge.qa.fix import qa_with_fixes
from adforge.utils.ffmpeg import run_ffmpeg
from tests.qa_helpers import EchoTranscriber, pattern_clip, render_ad


def _video_md5(video: Path, tmp_path: Path) -> str:
    out = tmp_path / "v.h264"
    run_ffmpeg(["-i", str(video), "-map", "0:v", "-c", "copy", "-f", "h264", str(out)])
    return hashlib.md5(out.read_bytes()).hexdigest()


def test_too_loud_render_is_renormalized(tmp_path: Path) -> None:
    pattern_clip(tmp_path / "a.mp4")
    clean = render_ad(tmp_path, [{"start": 0, "end": 4.0, "source": "a.mp4"}], name="clean")
    loud = tmp_path / "ad.mp4"
    run_ffmpeg(["-i", str(clean), "-c:v", "copy", "-af", "volume=10dB", "-c:a", "aac",
                "-ar", "48000", str(loud)])  # fmt: skip
    (tmp_path / "ad.json").write_text((tmp_path / "clean.json").read_text())
    before = _video_md5(loud, tmp_path)

    report = qa_with_fixes(loud, load_timeline(tmp_path / "ad.json"), tmp_path, EchoTranscriber())
    assert report.status == "fixed", report.model_dump_json(indent=2)
    assert "re-normalized" in report.fixes[0]
    assert _video_md5(loud, tmp_path) == before  # picture untouched


def test_unfixable_problem_needs_attention(tmp_path: Path) -> None:
    pattern_clip(tmp_path / "a.mp4")
    video = render_ad(tmp_path, [{"start": 0, "end": 4.0, "source": "a.mp4"}])
    heard = ["Meet", "Strive", "One.", "Featherlight", "foam."]
    report = qa_with_fixes(video, load_timeline(tmp_path / "ad.json"), tmp_path,
                           EchoTranscriber(heard))  # fmt: skip
    assert report.status == "needs_attention" and report.fixes == []
