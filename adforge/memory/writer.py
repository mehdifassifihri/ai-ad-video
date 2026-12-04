"""Note → rule proposal (LLM). Nothing is saved here: the reviewer confirms first."""

from __future__ import annotations

import json

from pydantic import BaseModel, ConfigDict, Field

from adforge.llm.base import LLMClient
from adforge.llm.structured import Attempt, StructuredError, run_structured
from adforge.memory.store import Rule, Scope, Target
from adforge.memory.style import (
    ALLOWED_FIELDS,
    StyleChangeError,
    apply_style_changes,
    current_values,
)
from adforge.models.brief import Brief
from adforge.models.profile import StyleProfile
from adforge.prompts import Prompt, load_prompt

PROMPT_NAME = "rule_writer"
MAX_RULE_WORDS = 25


class StyleChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str
    value: int | float | bool | str


class RuleProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_text: str
    scope: Scope
    scope_value: str = ""
    applies_to: list[Target] = Field(min_length=1)
    style_changes: list[StyleChange] = Field(default_factory=list)

    def changes(self) -> dict[str, int | float | bool | str]:
        return {c.field: c.value for c in self.style_changes}

    def to_rule(self, source_run: str = "") -> Rule:
        return Rule(
            scope=self.scope,
            scope_value="" if self.scope == "global" else self.scope_value,
            rule_text=self.rule_text.strip(),
            applies_to=list(dict.fromkeys(self.applies_to)),
            style_changes=self.changes(),
            source_run=source_run,
        )


class RuleError(StructuredError):
    what = "rule"


def build_prompt(
    note: str,
    brief: Brief,
    profile: StyleProfile,
    hook: str = "",
    existing: list[Rule] | None = None,
) -> Prompt:
    values = current_values(profile)
    return load_prompt(
        PROMPT_NAME,
        allowed_fields="\n".join(f"  - {f}" for f in ALLOWED_FIELDS),
        note=note.strip(),
        product=brief.product,
        brand=brief.brand or "(not set)",
        format_name=brief.format,
        hook=hook or "(not given)",
        current_values="\n".join(f"- {k}: {json.dumps(v)}" for k, v in values.items()),
        existing_rules="\n".join(f"- {r.describe()}" for r in existing or []) or "(none)",
    )


def check_proposal(p: RuleProposal, brief: Brief, profile: StyleProfile) -> list[str]:
    problems = []
    words = len(p.rule_text.split())
    if not words or words > MAX_RULE_WORDS:
        problems.append(f"rule_text has {words} words; use 1-{MAX_RULE_WORDS}")
    expected = {"format": brief.format, "brand": brief.brand}.get(p.scope)
    if expected is not None and p.scope_value.strip().lower() != expected.strip().lower():
        problems.append(
            f"scope '{p.scope}' needs scope_value '{expected}' (got '{p.scope_value}')"
            if expected
            else "scope 'brand' needs a brand, but this brief has none: use format"
        )
    if p.style_changes and "style" not in p.applies_to:
        problems.append("style_changes are given, so applies_to must include 'style'")
    if "style" in p.applies_to and not p.style_changes:
        problems.append("applies_to includes 'style' but no style_changes are given")
    if p.style_changes:
        try:
            apply_style_changes(profile, p.changes())
        except StyleChangeError as exc:
            problems.append(f"style_changes: {exc}")
    return problems


def propose_rule(
    llm: LLMClient,
    note: str,
    brief: Brief,
    profile: StyleProfile,
    hook: str = "",
    existing: list[Rule] | None = None,
) -> tuple[RuleProposal, list[Attempt]]:
    prompt = build_prompt(note, brief, profile, hook, existing)
    return run_structured(
        llm, prompt, RuleProposal, lambda p: check_proposal(p, brief, profile), RuleError
    )
