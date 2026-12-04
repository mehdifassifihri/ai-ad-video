import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from adforge import __version__
from adforge.cli import app
from adforge.utils.ffmpeg import probe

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


def test_edit_end_to_end_with_fake_claude(tmp_path: Path, monkeypatch) -> None:
    import adforge.llm.factory as factory
    from adforge.llm.fake import FakeLLMClient
    from adforge.models.timeline import load_timeline
    from tests.editor_helpers import SAMPLE_TRANSCRIPT, SAMPLE_VO, as_json, good_decision

    fake = FakeLLMClient([as_json(good_decision())])
    monkeypatch.setattr(factory, "get_llm_client", lambda: fake)
    result = CliRunner().invoke(app, [
        "edit", str(SAMPLE_VO), "--transcript", str(SAMPLE_TRANSCRIPT),
        "--product", "Stride One", "--product", "shoes", "--runs-dir", str(tmp_path),
    ])  # fmt: skip
    assert result.exit_code == 0, result.output
    assert "product mentions on a product clip: 2/2" in result.output

    (run_dir,) = tmp_path.iterdir()
    for name in ("edit_decision.json", "timeline.json", "transcript.json", "render.mp4",
                 "llm/attempt_1.json", "assets/voiceover.wav", "run.log"):  # fmt: skip
        assert (run_dir / name).is_file(), name
    timeline = load_timeline(run_dir / "timeline.json")
    for seg in timeline.tracks.video:  # the run folder holds every clip it needs
        assert (run_dir / seg.source).is_file()

    info = probe(run_dir / "render.mp4")
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"]) == (1080, 1920)
    assert float(info["format"]["duration"]) == pytest.approx(12.93, abs=0.05)
    assert "edit prompt: edit_agent v3" in (run_dir / "run.log").read_text()


def test_edit_reports_rejected_edit(tmp_path: Path, monkeypatch) -> None:
    import adforge.llm.factory as factory
    from adforge.llm.fake import FakeLLMClient
    from tests.editor_helpers import SAMPLE_TRANSCRIPT, SAMPLE_VO

    monkeypatch.setattr(factory, "get_llm_client", lambda: FakeLLMClient(["{}", "{}"]))
    result = CliRunner().invoke(app, [
        "edit", str(SAMPLE_VO), "--transcript", str(SAMPLE_TRANSCRIPT),
        "--runs-dir", str(tmp_path), "--no-render",
    ])  # fmt: skip
    assert result.exit_code == 2
    assert "failed twice" in result.output and "shots" in result.output
    (run_dir,) = tmp_path.iterdir()
    assert (run_dir / "llm" / "attempt_2.json").is_file()


def test_plan_command_with_fake(tmp_path: Path, monkeypatch) -> None:
    import json

    import adforge.llm.factory as factory
    from adforge.llm.fake import FakeLLMClient
    from tests.planner_helpers import BRIEF_PATH, good_plan

    monkeypatch.setattr(factory, "get_llm_client", lambda: FakeLLMClient([json.dumps(good_plan())]))
    result = CliRunner().invoke(app, ["plan", str(BRIEF_PATH), "--runs-dir", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "[pattern_break] Stop running in bricks." in result.output
    assert "script lines covered 8/8" in result.output
    (run_dir,) = tmp_path.iterdir()
    for name in ("brief.json", "plan.json", "llm/attempt_1.json", "run.log"):
        assert (run_dir / name).is_file(), name


def test_plan_rejects_invalid_brief(tmp_path: Path) -> None:
    bad = tmp_path / "brief.json"
    bad.write_text('{"product": "x", "angle": "y", "target_length_s": 90, "cta": "buy"}')
    result = CliRunner().invoke(app, ["plan", str(bad), "--runs-dir", str(tmp_path / "runs")])
    assert result.exit_code == 2 and "target_length_s" in result.output
