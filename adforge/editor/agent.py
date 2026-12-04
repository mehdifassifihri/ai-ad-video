"""Edit agent: LLM → validated EditDecision → Timeline (retry handled by run_structured)."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field

from pydantic import ValidationError

from adforge.editor.assemble import assemble_timeline, default_source, timeline_duration
from adforge.editor.checks import EditContext, check_edit, wants_phrases
from adforge.editor.decision import EditDecision
from adforge.llm.base import LLMClient
from adforge.llm.structured import Attempt, StructuredError, format_validation, run_structured
from adforge.models.library import Clip
from adforge.models.timeline import Timeline
from adforge.prompts import Prompt, load_fragment, load_prompt

PROMPT_NAME = "edit_agent"
CAPTIONS_PROMPT = "edit_agent_kinetic"

__all__ = ["Attempt", "EditError", "EditResult", "build_prompt", "run_edit_agent"]


class EditError(StructuredError):
    """The edit agent did not produce an acceptable edit after the retry."""

    what = "edit"


@dataclass
class EditResult:
    decision: EditDecision
    timeline: Timeline
    prompt: Prompt
    attempts: list[Attempt] = field(default_factory=list)


def build_prompt(ctx: EditContext, corrections: list[str] | None = None) -> Prompt:
    style = ctx.profile.edit
    transcript = "\n".join(
        f"{i} | {w.start:.2f}-{w.end:.2f} | {w.word}" for i, w in enumerate(ctx.transcript.words)
    )
    caption_section = ""
    if wants_phrases(ctx.profile):
        caption_section = load_fragment(
            CAPTIONS_PROMPT,
            min_phrase_s=ctx.profile.captions.kinetic.min_phrase_s,
            min_last_word_s=ctx.profile.captions.kinetic.min_last_word_s,
        )
    return load_prompt(
        PROMPT_NAME,
        caption_section=caption_section,
        profile_name=ctx.profile.name,
        avg_shot_s=style.avg_shot_s,
        min_shot_s=style.min_shot_s,
        max_shot_s=style.max_shot_s,
        zoom_share=f"{style.zoom_share:.0%}",
        zoom_max=style.zoom_max,
        crossfade_share=f"{style.crossfade_share:.0%}",
        product_by_s=style.product_by_s,
        hook_max_s=style.hook_max_s,
        style_rules="\n".join(f"- {r}" for r in style.rules),
        word_count=len(ctx.transcript.words),
        vo_duration=f"{timeline_duration(ctx.vo_duration):.2f}",
        transcript=transcript,
        clips=json.dumps(ctx.library.for_prompt(), indent=2),
        product_terms=", ".join(f'"{t}"' for t in ctx.product_terms) or "(none given)",
        corrections="\n".join(f"- {c}" for c in corrections or []) or "(none yet)",
    )


def run_edit_agent(
    llm: LLMClient,
    ctx: EditContext,
    voiceover: str = "assets/voiceover.wav",
    source_of: Callable[[Clip], str] = default_source,
    corrections: list[str] | None = None,
) -> EditResult:
    prompt = build_prompt(ctx, corrections)
    built: dict[int, Timeline] = {}

    def check(decision: EditDecision) -> list[str]:
        problems = check_edit(decision, ctx)
        if problems:
            return problems
        try:
            built[id(decision)] = assemble_timeline(
                decision, ctx.transcript, ctx.library, ctx.profile, voiceover, ctx.vo_duration,
                source_of,
            )  # fmt: skip
        except ValidationError as exc:
            return format_validation(exc)
        return []

    decision, attempts = run_structured(llm, prompt, EditDecision, check, EditError)
    return EditResult(decision, built[id(decision)], prompt, attempts)
