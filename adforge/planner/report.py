"""Plan report: the numbers the M5 gate reads."""

from __future__ import annotations

from dataclasses import dataclass

from adforge.models.brief import Brief
from adforge.models.plan import Plan, spoken_seconds, word_count


@dataclass(frozen=True)
class HookLine:
    angle: str
    text: str
    words: int
    total_s: float  # hook + body, estimated


@dataclass(frozen=True)
class PlanReport:
    target_s: float
    body_words: int
    body_s: float
    hooks: list[HookLine]
    lines_covered: int
    lines_total: int
    shots: int

    def lines(self) -> list[str]:
        out = [f"body: {self.body_words} words ≈ {self.body_s:.1f} s"]
        for i, h in enumerate(self.hooks, start=1):
            out.append(
                f"hook {i} [{h.angle}] {h.words} words → total ≈ {h.total_s:.1f} s "
                f"(target {self.target_s:g} s)"
            )
        out.append(
            f"shots: {self.shots}, script lines covered {self.lines_covered}/{self.lines_total}"
        )
        return out


def plan_report(plan: Plan, brief: Brief) -> PlanReport:
    body = " ".join(plan.script)
    covered = {i for s in plan.shot_list for i in s.lines if 0 <= i < len(plan.script)}
    return PlanReport(
        target_s=brief.target_length_s,
        body_words=word_count(body),
        body_s=spoken_seconds(body),
        hooks=[
            HookLine(h.angle, h.text, word_count(h.text), spoken_seconds(f"{h.text} {body}"))
            for h in plan.hooks
        ],
        lines_covered=len(covered),
        lines_total=len(plan.script),
        shots=len(plan.shot_list),
    )
