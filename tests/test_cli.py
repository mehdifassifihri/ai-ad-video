import subprocess
import sys

from typer.testing import CliRunner

from adforge import __version__
from adforge.cli import app

runner = CliRunner()


def test_help_lists_commands() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "doctor" in result.output and "version" in result.output


def test_version() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_doctor_finds_ffmpeg() -> None:
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0
    assert "[ok]      ffmpeg" in result.output


def test_module_entry_point() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "adforge.cli", "--help"], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0
    assert "Usage" in result.stdout


def test_render_invalid_timeline_exits_2(tmp_path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text(
        '{"duration": 6, "tracks": {"video": ['
        '{"start": 0, "end": 3, "source": "a.mp4"}, {"start": 3.5, "end": 6, "source": "b.mp4"}]}}'
    )
    result = runner.invoke(app, ["render", str(bad), "--runs-dir", str(tmp_path / "runs")])
    assert result.exit_code == 2
    assert "Invalid timeline" in result.output
    assert "tracks.video[1]: starts at 3.50 but previous segment ends at 3.00" in result.output
    assert "Traceback" not in result.output


def test_render_missing_source_exits_2(tmp_path) -> None:
    tl = tmp_path / "tl.json"
    tl.write_text(
        '{"duration": 1, "tracks": {"video": [{"start": 0, "end": 1, "source": "x.mp4"}]}}'
    )
    result = runner.invoke(app, ["render", str(tl), "--runs-dir", str(tmp_path / "runs")])
    assert result.exit_code == 2
    assert "file not found" in result.output


def test_schema_prints_json() -> None:
    result = runner.invoke(app, ["schema"])
    assert result.exit_code == 0
    assert '"title": "Timeline"' in result.output
