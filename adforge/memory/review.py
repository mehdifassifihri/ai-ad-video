"""Review helpers shared by the Streamlit app and the CLI (no UI code here)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from adforge.llm.base import LLMClient
from adforge.memory.store import latest_decisions, matching_rules
from adforge.memory.style import current_values
from adforge.memory.writer import RuleProposal, propose_rule
from adforge.models.brief import Brief
from adforge.models.profile import StyleProfile, load_profile
from adforge.models.qa import QAReport
from adforge.pipeline.run import run_profile


@dataclass
class VariantView:
    index: int
    hook: str
    angle: str
    video: Path | None
    qa: QAReport | None
    decision: str = ""  # approved / rejected / "" (not reviewed)


@dataclass
class RunView:
    path: Path
    brief: Brief
    qa_status: str
    variants: list[VariantView] = field(default_factory=list)
    rules_applied: list[dict[str, Any]] = field(default_factory=list)

    @property
    def approved(self) -> int:
        return sum(v.decision == "approved" for v in self.variants)


def list_runs(runs_dir: Path) -> list[Path]:
    """Runs made by `adforge run` (they have variants/), newest first."""
    if not runs_dir.is_dir():
        return []
    return sorted((p for p in runs_dir.iterdir() if (p / "variants").is_dir()), reverse=True)


def load_run(run_dir: Path, db: Path | None = None) -> RunView:
    brief = Brief.model_validate_json((run_dir / "brief.json").read_text(encoding="utf-8"))
    plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
    qa_path = run_dir / "qa_report.json"
    qa = json.loads(qa_path.read_text(encoding="utf-8")) if qa_path.is_file() else {}
    rules_path = run_dir / "rules_applied.json"
    decisions = latest_decisions(run_dir.name, db)
    view = RunView(
        path=run_dir,
        brief=brief,
        qa_status=qa.get("status", "not checked"),
        rules_applied=json.loads(rules_path.read_text()) if rules_path.is_file() else [],
    )
    for i, hook in enumerate(plan["hooks"], start=1):
        name = f"hook_{i}"
        video = run_dir / "variants" / f"{name}.mp4"
        report = qa.get("variants", {}).get(name)
        view.variants.append(
            VariantView(
                index=i,
                hook=hook["text"],
                angle=hook["angle"],
                video=video if video.is_file() else None,
                qa=QAReport.model_validate(report) if report else None,
                decision=decisions[name].decision if name in decisions else "",
            )
        )
    return view


def profile_for(run_dir: Path, brief: Brief) -> StyleProfile:
    return run_profile(run_dir) or load_profile(brief.format)


def proposal_for_run(
    llm: LLMClient, note: str, run_dir: Path, variant: int | None = None, db: Path | None = None
) -> tuple[RuleProposal, dict[str, Any]]:
    """The LLM's rule for `note`, plus the profile values it would change from."""
    view = load_run(run_dir, db)
    hook = view.variants[variant - 1].hook if variant else ""
    profile = profile_for(run_dir, view.brief)
    existing = matching_rules(view.brief, db)
    proposal, _ = propose_rule(llm, note, view.brief, profile, hook, existing)
    return proposal, current_values(profile)
