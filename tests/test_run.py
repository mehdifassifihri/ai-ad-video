"""brief → 5 variants with fake LLM + fake voice; render one; re-render gives the same bytes."""

import hashlib
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from adforge.cli import app
from adforge.models.timeline import load_timeline
from adforge.utils.ffmpeg import probe
from tests.planner_helpers import BRIEF_PATH, good_plan

# body voice from FakeVoice: 59 words, 0.4 s apart → 23.8 s. One shot every 5 words (2 s).
_CLIPS = [
    "product_shoes_on_grass_with_bottle", "city_woman_running_sidewalk",
    "forest_trail_runner_from_behind", "product_shoes_on_grass_with_bottle",  # 'Stride' = word 16
    "city_woman_running_sidewalk", "treadmill_running_shoes_closeup",
    "forest_trail_runner_from_behind", "city_woman_running_sidewalk",
    "treadmill_running_shoes_closeup", "forest_trail_runner_from_behind",
    "city_woman_running_sidewalk", "product_shoes_on_grass_with_bottle",
]  # fmt: skip


def body_edit() -> str:
    shots = [
        {"start_word": 5 * i, "clip_id": clip, "in_point": 0.0, "zoom_from": 1.0,
         "zoom_to": 1.1 if i % 2 else 1.0, "transition": "cut", "why": f"shot {i}"}
        for i, clip in enumerate(_CLIPS)
    ]  # fmt: skip
    return json.dumps({"shots": shots})


def _md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def test_brief_to_variants_and_rerender(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import adforge.assets.voice.factory as voice_factory
    import adforge.llm.factory as llm_factory
    from adforge.assets.voice.fake import FakeVoice
    from adforge.llm.fake import FakeLLMClient

    llm = FakeLLMClient([json.dumps(good_plan()), body_edit()])
    voice = FakeVoice()
    monkeypatch.setattr(llm_factory, "get_llm_client", lambda: llm)
    monkeypatch.setattr(voice_factory, "get_voice_provider", lambda: voice)

    runner = CliRunner()
    result = runner.invoke(
        app, ["run", str(BRIEF_PATH), "--runs-dir", str(tmp_path), "--variants", "1"]
    )
    assert result.exit_code == 0, result.output
    assert len(llm.requests) == 2  # one plan + one body edit, shared by all 5 variants
    assert len(voice.calls) == 6  # body + 5 hooks, each said once
    assert "product mentions on a product clip: 1/1" in result.output

    (run_dir,) = tmp_path.iterdir()
    for name in ("brief.json", "plan.json", "body/timeline.json", "body/edit_decision.json",
                 "llm/plan_1.json", "llm/edit_1.json", "transcripts/body.json",
                 "assets/voice/variant_5.wav", "assets/music/placeholder_upbeat.m4a"):  # fmt: skip
        assert (run_dir / name).is_file(), name

    variants = sorted((run_dir / "variants").glob("hook_*.json"))
    assert [p.stem for p in variants] == [f"hook_{i}" for i in range(1, 6)]
    for path in variants:  # every file a variant needs lives inside the run folder
        tl = load_timeline(path)
        for seg in tl.tracks.video:
            assert (path.parent / seg.source).resolve().is_relative_to(run_dir.resolve())
            assert (path.parent / seg.source).is_file()
        assert (path.parent / tl.tracks.audio.voiceover).is_file()
        assert tl.tracks.captions[0].word == json.loads((run_dir / "plan.json").read_text())[
            "hooks"][int(path.stem[-1]) - 1]["text"].split()[0]  # fmt: skip

    first = run_dir / "variants" / "hook_1.mp4"
    assert first.is_file() and not (run_dir / "variants" / "hook_2.mp4").exists()
    tl = load_timeline(variants[0])
    assert float(probe(first)["format"]["duration"]) == pytest.approx(tl.duration, abs=0.05)
    before = _md5(first)

    # re-render from the folder alone: no LLM/voice available at all
    monkeypatch.setattr(llm_factory, "get_llm_client", lambda: pytest.fail("LLM called"))
    monkeypatch.setattr(voice_factory, "get_voice_provider", lambda: pytest.fail("voice called"))
    again = runner.invoke(app, ["rerender", str(run_dir), "--variants", "1"])
    assert again.exit_code == 0, again.output
    assert _md5(first) == before
