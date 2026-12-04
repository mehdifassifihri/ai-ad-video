"""`adforge plan`: brief → new run folder with brief.json, plan.json, llm/ and run.log."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from adforge.llm.base import LLMClient
from adforge.llm.structured import log_attempts, save_attempts
from adforge.models.brief import Brief
from adforge.models.plan import dump_plan
from adforge.planner.planner import PlanError, PlanResult, run_planner
from adforge.planner.report import PlanReport, plan_report
from adforge.render.pipeline import create_run_dir
from adforge.utils.ffmpeg import append_run_log


@dataclass
class PlanOutcome:
    run_dir: Path
    result: PlanResult
    report: PlanReport


def plan_run(brief: Brief, brief_name: str, llm: LLMClient, runs_root: Path) -> PlanOutcome:
    run_dir = create_run_dir(runs_root, brief_name)
    log = run_dir / "run.log"
    (run_dir / "brief.json").write_text(brief.model_dump_json(indent=2) + "\n", encoding="utf-8")
    target = f"{brief.target_length_s:g} s"
    append_run_log(log, f"plan: llm={llm.name} format={brief.format} target={target}")
    try:
        result = run_planner(llm, brief)
    except PlanError as exc:
        save_attempts(run_dir, exc.attempts)
        log_attempts(log, exc.attempts, "plan")
        exc.run_dir = run_dir
        raise
    save_attempts(run_dir, result.attempts)
    log_attempts(log, result.attempts, "plan")
    append_run_log(log, f"plan prompt: {result.prompt.name} v{result.prompt.version}")
    dump_plan(result.plan, run_dir / "plan.json")
    report = plan_report(result.plan, brief)
    for line in report.lines():
        append_run_log(log, f"plan report: {line}")
    return PlanOutcome(run_dir, result, report)
