from pathlib import Path

import pytest

from adforge.utils.ffmpeg import FFmpegError, find_binary, probe, run_ffmpeg, run_ffprobe


@pytest.mark.parametrize("name", ["ffmpeg", "ffprobe"])
def test_binaries_are_found(name: str) -> None:
    assert Path(find_binary(name)).exists()


def test_binaries_run() -> None:
    assert "ffmpeg version" in run_ffmpeg(["-version"]).stdout
    assert "ffprobe version" in run_ffprobe(["-version"]).stdout


def test_missing_binary_raises() -> None:
    with pytest.raises(FFmpegError, match="not found"):
        find_binary("definitely-not-a-real-binary")


def test_nonzero_exit_raises_with_stderr(tmp_path: Path) -> None:
    with pytest.raises(FFmpegError) as excinfo:
        run_ffmpeg(["-i", str(tmp_path / "missing.mp4"), "-f", "null", "-"])
    assert excinfo.value.returncode != 0
    assert "missing.mp4" in excinfo.value.stderr


def test_command_is_logged(tmp_path: Path) -> None:
    log = tmp_path / "run.log"
    run_ffmpeg(["-version"], log_path=log)
    lines = log.read_text().splitlines()
    assert len(lines) == 1
    assert "ffmpeg" in lines[0] and "-version" in lines[0]


def test_probe_reads_vertical_clip(tmp_path: Path) -> None:
    clip = tmp_path / "clip.mp4"
    run_ffmpeg(
        [
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=1080x1920:rate=30:duration=1",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            str(clip),
        ]
    )
    info = probe(clip)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"]) == (1080, 1920)
    assert video["r_frame_rate"] == "30/1"
    assert float(info["format"]["duration"]) == pytest.approx(1.0, abs=0.1)
