"""Edit agent: one LLM call → validated EditDecision → Timeline, with one retry on failure."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from adforge.editor.assemble import assemble_timeline, default_source, timeline_duration
from adforge.editor.checks import EditContext, check_edit
from adforge.editor.decision import EditDecision, edit_decision_schema
from adforge.llm.base import LLMClient
from adforge.models.library import Clip
from adforge.models.timeline import Timeline
from adforge.prompts import Prompt, load_prompt

PROMPT_NAME = "edit_agent"
MAX_ATTEMPTS = 2  # first try + one retry with the errors (CLAUDE.md rule 3)


class EditError(RuntimeError):
    """The edit agent did not produce an acceptable edit after the retry."""

    def __init__(self, problems: list[str], attempts: list[Attempt]) -> None:
        super().__init__("edit rejected:\n" + "\n".join(f"- {p}" for p in problems))
        self.problems = problems
        self.attempts = attempts


@dataclass
class Attempt:
    messages: list[dict[str, Any]]
    response: str
    model: str
    usage: dict[str, Any]
    problems: list[str]


@dataclass
class EditResult:
    decision: EditDecision
    timeline: Timeline
    prompt: Prompt
    attempts: list[Attempt] = field(default_factory=list)


def _format_validation(exc: ValidationError) -> list[str]:
    return [
        f"{'.'.join(str(p) for p in err['loc']) or 'answer'}: {err['msg']}" for err in exc.errors()
    ]


def build_prompt(ctx: EditContext, corrections: list[str] | None = None) -> Prompt:
    style = ctx.profile.edit
    transcript = "\n".join(
        f"{i} | {w.start:.2f}-{w.end:.2f} | {w.word}" for i, w in enumerate(ctx.transcript.words)
    )
    return load_prompt(
        PROMPT_NAME,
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


def evaluate(
    text: str, ctx: EditContext, voiceover: str, source_of: Callable[[Clip], str]
) -> tuple[EditDecision | None, Timeline | None, list[str]]:
    """Parse, validate, check and assemble one answer. Returns problems instead of raising."""
    try:
        decision = EditDecision.model_validate_json(text)
    except ValidationError as exc:
        return None, None, _format_validation(exc)
    problems = check_edit(decision, ctx)
    if problems:
        return decision, None, problems
    try:
        timeline = assemble_timeline(
            decision, ctx.transcript, ctx.library, ctx.profile, voiceover, ctx.vo_duration,
            source_of,
        )  # fmt: skip
    except ValidationError as exc:
        return decision, None, _format_validation(exc)
    return decision, timeline, []


def _retry_message(user: str, previous: str, problems: list[str]) -> str:
    listed = "\n".join(f"- {p}" for p in problems)
    return (
        f"{user}\n\n## Your previous attempt\n```json\n{previous}\n```\n\n"
        f"It was rejected because:\n{listed}\n\n"
        "Fix every problem and answer with the complete corrected shot list."
    )


def run_edit_agent(
    llm: LLMClient,
    ctx: EditContext,
    voiceover: str = "assets/voiceover.wav",
    source_of: Callable[[Clip], str] = default_source,
    corrections: list[str] | None = None,
) -> EditResult:
    prompt = build_prompt(ctx, corrections)
    schema = edit_decision_schema()
    attempts: list[Attempt] = []
    # the retry is a fresh single-turn request that quotes the failed answer, so no
    # conversation history (or thinking blocks) has to be replayed
    messages = [{"role": "user", "content": prompt.user}]
    for _ in range(MAX_ATTEMPTS):
        result = llm.generate(prompt.system, messages, schema)
        decision, timeline, problems = evaluate(result.text, ctx, voiceover, source_of)
        attempts.append(Attempt(messages, result.text, result.model, result.usage, problems))
        if timeline is not None and decision is not None:
            return EditResult(decision, timeline, prompt, attempts)
        messages = [{"role": "user", "content": _retry_message(prompt.user, result.text, problems)}]
    raise EditError(attempts[-1].problems, attempts)
