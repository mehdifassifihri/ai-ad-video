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
