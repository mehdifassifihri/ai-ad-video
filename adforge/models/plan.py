"""The plan: script, hooks and shot list the planner writes from a brief."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

WORDS_PER_SECOND = 2.5  # spoken pace used to estimate length
HOOK_COUNT = 5
HookAngle = Literal["pain_question", "bold_claim", "curiosity", "social_proof", "pattern_break"]


class Hook(BaseModel):
    model_config = ConfigDict(extra="forbid")

    angle: HookAngle
    text: str = Field(min_length=1, description="spoken hook, at most 8 words")


class PlanShot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="s1, s2, ...")
    description: str = Field(description="what is on screen")
    duration_hint: float = Field(gt=0, le=10, description="seconds")
    lines: list[int] = Field(min_length=1, description="indices of the script lines it covers")
    tags: list[str] = Field(default_factory=list, description="footage tags to search for")


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    script: list[str] = Field(min_length=1, description="body, one spoken sentence per line")
    hooks: list[Hook] = Field(min_length=HOOK_COUNT, max_length=HOOK_COUNT)
    shot_list: list[PlanShot] = Field(min_length=1)


def word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*", text))


def spoken_seconds(text: str, wps: float = WORDS_PER_SECOND) -> float:
    return word_count(text) / wps


def dump_plan(plan: Plan, path: Path) -> None:
    path.write_text(plan.model_dump_json(indent=2) + "\n", encoding="utf-8")


def load_plan(path: Path) -> Plan:
    return Plan.model_validate_json(path.read_text(encoding="utf-8"))
