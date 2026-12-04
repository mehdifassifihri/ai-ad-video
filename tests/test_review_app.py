"""Smoke test of the Streamlit review app (no browser, no LLM)."""

from pathlib import Path

import pytest

from adforge.memory.store import Rule, add_rule, latest_decisions
from tests.test_export import fake_run

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = Path(__file__).resolve().parents[1] / "review_app" / "app.py"


def test_app_lists_runs_and_approves(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runs = tmp_path / "runs"
    run = fake_run(runs)
    monkeypatch.setenv("ADFORGE_RUNS_DIR", str(runs))
    add_rule(Rule(scope="global", rule_text="Never use discounts", applies_to=["planner"]))

    at = AppTest.from_file(str(APP), default_timeout=60).run()
    assert not at.exception, at.exception
    assert any("Hook 2" in m.value for m in at.markdown)
    assert [b.label for b in at.button if b.key == "approve_2"] == ["Approve"]
    assert not any(b.key == "approve_1" for b in at.button)  # hook 1 not rendered: no buttons

    at.text_area(key="note_2").input("love this one")
    at.button(key="approve_2").click().run()
    assert not at.exception, at.exception
    assert any("Exported:" in s.value for s in at.success)
    assert latest_decisions(run.name)["hook_2"].note == "love this one"
    assert len(list((tmp_path / "exports").glob("*.mp4"))) == 1


def test_app_with_no_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADFORGE_RUNS_DIR", str(tmp_path / "nothing"))
    at = AppTest.from_file(str(APP), default_timeout=60).run()
    assert not at.exception
    assert any("No runs" in i.value for i in at.info)
