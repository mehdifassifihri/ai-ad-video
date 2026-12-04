"""Post-checks on a plan. Each problem is a sentence the planner can act on in its retry."""

from __future__ import annotations

import math
import re

from adforge.models.brief import Brief
from adforge.models.plan import WORDS_PER_SECOND, Plan, spoken_seconds, word_count

HOOK_MAX_WORDS = 8
MIN_LENGTH_SHARE = 0.75  # hook + body must fill at least 75 % of the target length
HINT_TOLERANCE = 0.25  # shot duration hints may differ ±25 % from the body's spoken time
CTA_KEYWORD_SHARE = 0.6
STOPWORDS = {
    "a", "an", "the", "and", "or", "to", "of", "in", "on", "is", "it", "my", "your", "our",
    "for", "at", "with", "now", "be",
}  # fmt: skip


def _norm(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9']+", text.lower()))


def word_budget(target_s: float) -> tuple[int, int]:
    """(min, max) words for hook + body together."""
    return math.ceil(target_s * MIN_LENGTH_SHARE * WORDS_PER_SECOND), math.floor(
        target_s * WORDS_PER_SECOND
    )


def cta_keywords(cta: str) -> list[str]:
    return [w for w in _norm(cta).split() if w not in STOPWORDS]


def _check_hooks(plan: Plan) -> list[str]:
    problems = []
    angles = [h.angle for h in plan.hooks]
    dupes = sorted({a for a in angles if angles.count(a) > 1})
    if dupes:
        problems.append(
            f"each hook needs a different angle; repeated: {', '.join(dupes)} "
            "(use pain_question, bold_claim, curiosity, social_proof, pattern_break once each)"
        )
    first_line = _norm(plan.script[0])
    for i, hook in enumerate(plan.hooks):
        n = word_count(hook.text)
        if n > HOOK_MAX_WORDS:
            problems.append(
                f"hook {i} ({hook.angle}) has {n} words, max {HOOK_MAX_WORDS}: '{hook.text}'"
            )
        if _norm(hook.text) == first_line:
            problems.append(f"hook {i} repeats the script's first line; the body must not")
    return problems


def _check_length(plan: Plan, brief: Brief) -> list[str]:
    problems = []
    lo, hi = word_budget(brief.target_length_s)
    body = " ".join(plan.script)
    for i, hook in enumerate(plan.hooks):
        words = word_count(f"{hook.text} {body}")
        seconds = words / WORDS_PER_SECOND
        if words > hi:
            problems.append(
                f"hook {i} + body is {words} words (≈{seconds:.1f} s), over the "
                f"{brief.target_length_s:g} s target: cut about {words - hi} words"
            )
        elif words < lo:
            problems.append(
                f"hook {i} + body is {words} words (≈{seconds:.1f} s), too short for "
                f"{brief.target_length_s:g} s: add about {lo - words} words"
            )
    return problems


def _check_shots(plan: Plan) -> list[str]:
    problems = []
    n_lines = len(plan.script)
    ids = [s.id for s in plan.shot_list]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        problems.append(f"shot ids must be unique; repeated: {', '.join(dupes)}")
    covered: set[int] = set()
    previous_first = -1
    for shot in plan.shot_list:
        bad = [i for i in shot.lines if not 0 <= i < n_lines]
        if bad:
            problems.append(
                f"shot {shot.id}: line index {bad} does not exist (script lines 0..{n_lines - 1})"
            )
            continue
        first = min(shot.lines)
        if first < previous_first:
            problems.append(f"shot {shot.id}: shots must follow the script order")
        previous_first = first
        covered.update(shot.lines)
    missing = [i for i in range(n_lines) if i not in covered]
    if missing:
        problems.append(f"script lines {missing} are not covered by any shot")
    body_s = spoken_seconds(" ".join(plan.script))
    hints = sum(s.duration_hint for s in plan.shot_list)
    if abs(hints - body_s) > HINT_TOLERANCE * body_s:
        problems.append(
            f"shot duration_hints add up to {hints:.1f} s but the script takes about "
            f"{body_s:.1f} s to say: make them add up to roughly {body_s:.0f} s"
        )
    return problems


def _check_script(plan: Plan, brief: Brief) -> list[str]:
    problems = []
    empty = [i for i, line in enumerate(plan.script) if not line.strip()]
    if empty:
        problems.append(f"script lines {empty} are empty")
    keys = cta_keywords(brief.cta)
    last = set(_norm(plan.script[-1]).split())
    found = [k for k in keys if k in last]
    if keys and len(found) < math.ceil(CTA_KEYWORD_SHARE * len(keys)):
        problems.append(
            f"the last script line must be the call to action '{brief.cta}' "
            f"(got '{plan.script[-1]}')"
        )
    return problems


def check_plan(plan: Plan, brief: Brief) -> list[str]:
    """Every gate rule, checked. Empty list = the plan is acceptable."""
    return (
        _check_hooks(plan)
        + _check_length(plan, brief)
        + _check_shots(plan)
        + _check_script(plan, brief)
    )
