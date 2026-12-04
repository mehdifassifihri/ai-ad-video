from pathlib import Path

import numpy as np
import pytest
import soundfile
from typer.testing import CliRunner

from adforge.cli import app
from adforge.qa.loudness import measure_loudness, measure_samples
from adforge.render.pipeline import render_timeline_file
from adforge.utils.ffmpeg import run_ffmpeg

SR = 48000


def _sine(db: float, seconds: float = 5.0, freq: float = 1000.0) -> np.ndarray:
    t = np.arange(int(seconds * SR)) / SR
    return 10 ** (db / 20) * np.sin(2 * np.pi * freq * t)


def test_meter_reference_sine() -> None:
    # BS.1770: a 1 kHz sine at -20 dBFS peak in one channel reads about -23 LUFS
    report = measure_samples(_sine(-20), SR)
    assert report.integrated_lufs == pytest.approx(-23.0, abs=0.3)
    assert report.true_peak_dbtp == pytest.approx(-20.0, abs=0.1)


def test_meter_reads_files_and_keeps_mono(tmp_path: Path) -> None:
    wav = tmp_path / "mono.wav"
    soundfile.write(wav, _sine(-6), SR)
    report = measure_loudness(wav)
    assert report.true_peak_dbtp == pytest.approx(-6.0, abs=0.1)  # no 3 dB upmix loss


@pytest.mark.parametrize("db", [-1.0, -30.0], ids=["too-loud", "too-quiet"])
def test_render_normalizes_to_spec(db: float, make_clip, write_timeline, tmp_path: Path) -> None:
    clip = make_clip("v", duration=3.0)
    music = tmp_path / "music.wav"
    noise = np.random.default_rng(0).standard_normal((3 * SR, 2)) * 0.3
    soundfile.write(music, (noise / np.abs(noise).max()) * 10 ** (db / 20), SR)
    tl = write_timeline({
        "duration": 3.0,
        "tracks": {
            "video": [{"start": 0, "end": 3.0, "source": clip.name}],
            "audio": {"music": music.name, "music_volume_db": 0},
        },
    })  # fmt: skip
    report = measure_loudness(render_timeline_file(tl, tmp_path / "runs"))
    assert report.integrated_lufs == pytest.approx(-14.0, abs=1.0)
    assert report.true_peak_dbtp <= -1.0


def test_loudness_cli_exit_codes(tmp_path: Path) -> None:
    runner = CliRunner()
    good, loud = tmp_path / "good.wav", tmp_path / "loud.wav"
    soundfile.write(good, _sine(-11) * 0.999, SR)  # about -14 LUFS, peak -11 dBTP
    run_ffmpeg(["-f", "lavfi", "-i", f"aevalsrc='0.99*sin(2*PI*1000*t)':s={SR}:d=3", str(loud)])

    ok = runner.invoke(app, ["loudness", str(good)])
    assert ok.exit_code == 0, ok.output
    assert "[ok]" in ok.output

    bad = runner.invoke(app, ["loudness", str(loud)])
    assert bad.exit_code == 1
    assert "[fail]" in bad.output and "true peak" in bad.output
