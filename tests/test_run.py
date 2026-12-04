"""brief → 5 variants with fake LLM + fake voice; render one; re-render gives the same bytes."""

import hashlib
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from adforge.cli import app
from adforge.memory.store import Rule, add_rule, deactivate_rule
from adforge.models.profile import load_profile_file
from adforge.models.timeline import load_timeline
from adforge.models.transcript import Transcript, Word
from adforge.pipeline import factory
from adforge.utils.ffmpeg import probe
from tests.planner_helpers import BRIEF_PATH, good_plan

# body voice from FakeVoice: 59 words, 0.4 s apart → 23.8 s. One shot every 5 words (2 s).
_CLIPS = [
    "product_shoes_on_grass_with_bottle", "city_woman_running_sidewalk",
    "forest_trail_runner_from_behind", "product_shoes_on_grass_with_bottle",  # 'Stride' = word 16
    "city_woman_running_sidewalk", "treadmill_running_shoes_closeup",
    "forest_trail_runner_from_behind", "city_woman_running_sidewalk",
    "treadmill_running_shoes_closeup", "product_shoes_on_grass_with_bottle",
    "city_woman_running_sidewalk", "product_shoes_on_grass_with_bottle",
]  # fmt: skip


def body_edit() -> str:
    """A clip that comes back starts 2 s later each time, so no footage is shown twice."""
    shots = [
        {"start_word": 5 * i, "clip_id": clip, "in_point": 2.0 * _CLIPS[:i].count(clip),
         "zoom_from": 1.0, "zoom_to": 1.1 if i % 2 else 1.0, "transition": "cut",
         "why": f"shot {i}"}
        for i, clip in enumerate(_CLIPS)
    ]  # fmt: skip
    return json.dumps({"shots": shots})


class CaptionEcho:
    """Stands in for Whisper: 'hears' exactly the captions of the ad's timeline."""

    def transcribe(self, audio: Path) -> Transcript:
        tl = load_timeline(audio.with_suffix(".json"))
        words = [Word(word=c.word, start=c.start, end=c.end) for c in tl.tracks.captions]
        return Transcript(duration=tl.duration, words=words)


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
    monkeypatch.setattr(factory, "qa_transcriber", CaptionEcho)

    # rules saved by an earlier review: bigger captions (style) + a planner instruction
    add_rule(Rule(scope="format", scope_value="vo_broll", rule_text="Bigger captions",
                  applies_to=["style"], style_changes={"captions.font_size": 104}))  # fmt: skip
    add_rule(Rule(scope="brand", scope_value="Stride", rule_text="Mention the grip early",
                  applies_to=["planner"]))  # fmt: skip

    runner = CliRunner()
    result = runner.invoke(
        app, ["run", str(BRIEF_PATH), "--runs-dir", str(tmp_path / "runs"), "--variants", "1"]
    )
    assert result.exit_code == 0, result.output
    assert len(llm.requests) == 2  # one plan + one body edit, shared by all 5 variants
    assert len(voice.calls) == 6  # body + 5 hooks, each said once
    assert "product mentions on a product clip: 1/1" in result.output

    (run_dir,) = (tmp_path / "runs").iterdir()
    for name in ("brief.json", "plan.json", "body/timeline.json", "body/edit_decision.json",
                 "llm/plan_1.json", "llm/edit_1.json", "transcripts/body.json",
                 "assets/voice/variant_5.wav", "assets/music/placeholder_upbeat.m4a"):  # fmt: skip
        assert (run_dir / name).is_file(), name

    variants = sorted((run_dir / "variants").glob("hook_?.json"))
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
    assert load_profile_file(run_dir / "profile.yaml").captions.font_size == 104
    assert [r["rule_text"] for r in json.loads((run_dir / "rules_applied.json").read_text())] == [
        "Bigger captions", "Mention the grip early"
    ]  # fmt: skip
    assert "- Mention the grip early" in llm.requests[0]["messages"][0]["content"]
    assert "Mention the grip early" not in llm.requests[1]["messages"][0]["content"]  # editor
    style_line = next(
        ln
        for ln in (run_dir / "variants" / "hook_1.captions.ass").read_text().splitlines()
        if ln.startswith("Style: Caption,")
    )
    assert style_line.split(",")[2] == "104"

    report = json.loads((run_dir / "qa_report.json").read_text())
    assert list(report["variants"]) == ["hook_1"]
    assert report["status"] == "passed", report
    assert (run_dir / "variants" / "hook_1.qa.json").is_file()
    assert "QA: passed" in result.output

    deactivate_rule(1)  # later rule changes must not alter how this run re-renders
    again = runner.invoke(app, ["rerender", str(run_dir), "--variants", "1"])
    assert again.exit_code == 0, again.output
    assert _md5(first) == before
    assert "QA: passed" in again.output


def kinetic_body_edit() -> str:
    """body_edit() + phrases of 4 words (1.6 s each) over the fake body voice."""
    tokens = " ".join(good_plan()["script"]).split()
    edit = json.loads(body_edit())
    edit["phrases"] = []
    for i in range(0, len(tokens), 4):
        chunk = tokens[i : i + 4]
        lines = [{"text": " ".join(chunk[:-1]), "align": "left"}] if len(chunk) > 1 else []
        edit["phrases"].append(
            {"start_word": i, "lines": [*lines, {"text": chunk[-1], "role": "emphasis"}]}
        )
    edit["phrases"][1]["effect"] = "strike"
    return json.dumps(edit)


def test_kinetic_stack_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import adforge.assets.voice.factory as voice_factory
    import adforge.llm.factory as llm_factory
    from adforge.assets.voice.fake import FakeVoice
    from adforge.llm.fake import FakeLLMClient

    llm = FakeLLMClient([json.dumps(good_plan()), kinetic_body_edit()])
    monkeypatch.setattr(llm_factory, "get_llm_client", lambda: llm)
    monkeypatch.setattr(voice_factory, "get_voice_provider", FakeVoice)
    monkeypatch.setattr(factory, "qa_transcriber", CaptionEcho)
    monkeypatch.setenv("ADFORGE_OVERLAY", "fake")  # no Node in tests

    runner = CliRunner()
    args = ["run", str(BRIEF_PATH), "--runs-dir", str(tmp_path / "runs"), "--variants", "1"]
    result = runner.invoke(app, [*args, "--caption-style", "kinetic_stack"])
    assert result.exit_code == 0, result.output
    assert "# Captions: kinetic_stack phrases" in llm.requests[1]["system"]
    (run_dir,) = (tmp_path / "runs").iterdir()
    assert load_profile_file(run_dir / "profile.yaml").captions.caption_style == "kinetic_stack"
    tl = load_timeline(run_dir / "variants" / "hook_1.json")
    body = load_timeline(run_dir / "body" / "timeline.json")
    assert len(tl.tracks.phrases) > len(body.tracks.phrases) > 10  # hook phrases come first
    assert any(p.effect == "strike" for p in tl.tracks.phrases)
    assert (run_dir / "variants" / "hook_1.captions_props.json").is_file()
    assert not (run_dir / "variants" / "hook_1.captions.ass").exists()
    report = json.loads((run_dir / "variants" / "hook_1.qa.json").read_text())
    checks = {i["check"]: i for i in report["items"]}
    for name in ("caption_safe_zone", "caption_min_size", "phrase_duration", "phrase_overlap"):
        assert checks[name]["passed"] and not checks[name]["skipped"], checks[name]
    assert report["status"] == "passed", report

    before = _md5(run_dir / "variants" / "hook_1.mp4")
    again = runner.invoke(app, ["rerender", str(run_dir), "--variants", "1"])
    assert again.exit_code == 0, again.output
    assert _md5(run_dir / "variants" / "hook_1.mp4") == before
