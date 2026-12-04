"""A hand-made, valid plan for fixtures/briefs/running_shoe.json (30 s, vo_broll)."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from adforge.models.brief import Brief, load_brief

BRIEF_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "briefs" / "running_shoe.json"

_PLAN: dict[str, Any] = {
    "script": [
        "Your old running shoes are heavier than you think.",
        "Every mile, they pull you back.",
        "Meet Stride One.",
        "Featherlight foam that gives back every step.",
        "A grip that holds on any road, wet or dry.",
        "And a fit that feels custom made from the first run.",
        "Run longer, recover faster, feel lighter.",
        "Tap the link and get yours today.",
    ],  # 59 words ≈ 23.6 s
    "hooks": [
        {"angle": "pain_question", "text": "Why do your legs feel so heavy?"},
        {"angle": "bold_claim", "text": "These are the lightest shoes you'll own."},
        {"angle": "curiosity", "text": "Runners are quietly swapping their shoes for this."},
        {"angle": "social_proof", "text": "Ten thousand runners switched this year."},
        {"angle": "pattern_break", "text": "Stop running in bricks."},
    ],
    "shot_list": [
        {"id": "s1", "description": "old shoe being laced", "duration_hint": 3.6, "lines": [0],
         "tags": ["lacing", "shoes"]},
        {"id": "s2", "description": "runner on a long road", "duration_hint": 2.4, "lines": [1],
         "tags": ["running", "street"]},
        {"id": "s3", "description": "hero product shot", "duration_hint": 1.2, "lines": [2],
         "tags": ["product", "hero"]},
        {"id": "s4", "description": "shoe close-up in motion", "duration_hint": 2.8,
         "lines": [3], "tags": ["closeup", "treadmill"]},
        {"id": "s5", "description": "trail runner", "duration_hint": 4.0, "lines": [4],
         "tags": ["trail", "forest"]},
        {"id": "s6", "description": "lacing up, snug fit", "duration_hint": 4.4, "lines": [5],
         "tags": ["lacing", "getting ready"]},
        {"id": "s7", "description": "runner approaching fast", "duration_hint": 2.4,
         "lines": [6], "tags": ["running", "speed"]},
        {"id": "s8", "description": "hero product shot for the CTA", "duration_hint": 2.8,
         "lines": [7], "tags": ["product", "hero"]},
    ],
}  # fmt: skip


def good_plan() -> dict[str, Any]:
    return copy.deepcopy(_PLAN)


def brief() -> Brief:
    return load_brief(BRIEF_PATH)
