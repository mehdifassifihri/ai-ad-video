"""Planner: brief → Plan (script, 5 hooks, shot list), validated and checked, one retry."""

from __future__ import annotations

from dataclasses import dataclass, field

from adforge.llm.base import LLMClient
from adforge.llm.structured import Attempt, StructuredError, run_structured
from adforge.models.brief import Brief
from adforge.models.library import ClipLibrary, load_library
from adforge.models.plan import HOOK_COUNT, Plan
from adforge.models.profile import StyleProfile, load_profile
from adforge.planner.checks import HOOK_MAX_WORDS, check_plan, word_budget
from adforge.prompts import Prompt, load_prompt

PROMPT_NAME = "planner"
HOOK_WORDS_TYPICAL = (4, HOOK_MAX_WORDS)

FORMAT_DESCRIPTIONS = {
    "vo_broll": "a narrator's voiceover over fast-cut b-roll footage",
    "ai_ugc": "a creator talking to camera in first person, like a real customer review",
}


class PlanError(StructuredError):
    """The planner did not produce an acceptable plan after the retry."""

    what = "plan"


@dataclass
class PlanResult:
    plan: Plan
    prompt: Prompt
    attempts: list[Attempt] = field(default_factory=list)


def build_prompt(
    brief: Brief,
    library: ClipLibrary,
    corrections: list[str] | None = None,
    profile: StyleProfile | None = None,
) -> Prompt:
    profile = profile or load_profile(brief.format)
    lo, hi = word_budget(brief.target_length_s)
    tags = sorted({t for c in library.clips for t in c.tags})
    return load_prompt(
        PROMPT_NAME,
        hook_count=HOOK_COUNT,
        hook_max_words=HOOK_MAX_WORDS,
        hook_max_s=profile.edit.hook_max_s,
        product=brief.product,
        angle=brief.angle,
        format_name=brief.format,
        format_description=FORMAT_DESCRIPTIONS[brief.format],
        target_length_s=f"{brief.target_length_s:g}",
        total_min_words=lo,
        total_max_words=hi,
        body_min_words=lo - HOOK_WORDS_TYPICAL[0],
        body_max_words=hi - HOOK_WORDS_TYPICAL[1],
        cta=brief.cta,
        brand_notes=brief.brand_notes or "(none)",
        footage_tags=", ".join(tags),
        avg_shot_s=profile.edit.avg_shot_s,
        corrections="\n".join(f"- {c}" for c in corrections or []) or "(none yet)",
    )


def run_planner(
    llm: LLMClient,
    brief: Brief,
    library: ClipLibrary | None = None,
    corrections: list[str] | None = None,
    profile: StyleProfile | None = None,
) -> PlanResult:
    prompt = build_prompt(brief, library or load_library(), corrections, profile)
    plan, attempts = run_structured(llm, prompt, Plan, lambda p: check_plan(p, brief), PlanError)
    return PlanResult(plan, prompt, attempts)
