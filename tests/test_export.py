import json
import shutil
from datetime import date
from pathlib import Path

from adforge.memory.export import approve_variant, export_name, reject_variant
from adforge.memory.store import latest_decisions
from tests.planner_helpers import BRIEF_PATH, brief, good_plan
from tests.qa_helpers import pattern_clip


def test_export_name_is_platform_safe() -> None:
    name = export_name(brief(), "pain_question", 1, 23.77, date(2026, 12, 4))
    assert name == "stride_stride-one-running-shoe_vo-broll_pain-question-h1_9x16_24s_20261204.mp4"


def fake_run(root: Path) -> Path:
    run = root / "20261204-120000-running-shoe"
    (run / "variants").mkdir(parents=True)
    shutil.copy2(BRIEF_PATH, run / "brief.json")
    (run / "plan.json").write_text(json.dumps(good_plan()))
    pattern_clip(run / "variants" / "hook_2.mp4", seconds=2.0)
    return run


def test_approve_copies_and_records(tmp_path: Path) -> None:
    run = fake_run(tmp_path)
    out = approve_variant(run, 2, note="great hook", day=date(2026, 12, 4))
    assert out.parent == tmp_path / "exports" and out.is_file()
    assert "_bold-claim-h2_9x16_2s_20261204.mp4" in out.name
    reject_variant(run, 2, note="changed my mind")
    assert latest_decisions(run.name)["hook_2"].decision == "rejected"
