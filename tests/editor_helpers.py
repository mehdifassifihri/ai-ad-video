"""A hand-made, valid edit for fixtures/voice/sample_vo.wav, used by the editor tests."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from adforge.editor.checks import EditContext
from adforge.models.library import load_library
from adforge.models.profile import load_profile
from adforge.models.transcript import load_transcript

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
SAMPLE_VO = FIXTURES / "voice" / "sample_vo.wav"
SAMPLE_TRANSCRIPT = FIXTURES / "transcripts" / "sample_vo.json"
SAMPLE_VO_DURATION = 12.926  # ffprobe of sample_vo.wav
PRODUCT_TERMS = ["Stride One", "shoes"]

# (start_word, clip_id, in_point, zoom_to)
_SHOTS = [
    (0, "track_tying_shoelaces_closeup", 0.0, 1.1),  # "Your old running shoes..."
    (8, "product_shoes_on_grass_with_bottle", 2.0, 1.0),  # "Meet the Stride One"
    (12, "treadmill_running_shoes_closeup", 1.0, 1.1),  # "Featherlight foam"
    (15, "forest_trail_runner_from_behind", 0.0, 1.0),  # "grip that holds"
    (19, "city_woman_running_sidewalk", 2.0, 1.1),  # "any road"
    (23, "studio_trx_lunge_woman", 3.0, 1.0),  # "fit that feels custom made"
    (28, "track_runner_toward_camera_low_angle", 9.0, 1.1),  # "Run longer"
    (30, "gym_lat_pulldown_woman", 2.0, 1.0),  # "recover faster"
    (32, "product_shoes_on_grass_with_bottle", 5.0, 1.1),  # "Tap the link"
]


def good_decision() -> dict[str, Any]:
    return {
        "shots": [
            {
                "start_word": w,
                "clip_id": clip,
                "in_point": in_point,
                "zoom_from": 1.0,
                "zoom_to": zoom,
                "transition": "cut",
                "why": f"shot on word {w}",
            }
            for w, clip, in_point, zoom in _SHOTS
        ]
    }


def decision_with(**changes: Any) -> dict[str, Any]:
    """good_decision() with shot fields replaced: decision_with(**{"2.clip_id": "x"})."""
    data = copy.deepcopy(good_decision())
    for key, value in changes.items():
        index, field = key.split(".")
        data["shots"][int(index)][field] = value
    return data


def as_json(data: dict[str, Any]) -> str:
    return json.dumps(data)


def sample_context(profile: str = "vo_broll") -> EditContext:
    return EditContext(
        transcript=load_transcript(SAMPLE_TRANSCRIPT),
        library=load_library(),
        profile=load_profile(profile),
        vo_duration=SAMPLE_VO_DURATION,
        product_terms=list(PRODUCT_TERMS),
    )


# kinetic_stack phrases for sample_vo (39 words):
# (start_word, [(text, role, align)], accent_word, effect)
_PHRASES = [
    (0, [("Your old", "small", "left"), ("running", "emphasis", "center"),
         ("shoes", "small", "right")], None, "strike"),
    (4, [("are", "small", "left"), ("holding", "emphasis", "center"),
         ("you back.", "small", "right")], None, "none"),
    (8, [("Meet the", "small", "left"), ("Stride", "emphasis", "center"),
         ("one.", "small", "right")], "Stride", "none"),
    (12, [("Featherlight", "emphasis", "center"), ("foam,", "small", "right")], None, "none"),
    (14, [("a grip that", "small", "left"), ("holds", "emphasis", "center")], None, "none"),
    (18, [("on any", "small", "left"), ("road,", "emphasis", "center")], None, "none"),
    (21, [("and a", "small", "left"), ("fit", "emphasis", "center"),
          ("that feels", "small", "right")], None, "none"),
    (26, [("custom", "emphasis", "center"), ("made.", "small", "right")], None, "none"),
    (28, [("Run", "small", "left"), ("longer,", "emphasis", "center")], None, "none"),
    (30, [("recover", "emphasis", "center"), ("faster.", "small", "right")], None, "none"),
    (32, [("Tap the", "small", "left"), ("link", "emphasis", "center")], None, "none"),
    (35, [("and get yours", "small", "left"), ("today.", "emphasis", "center")], None, "none"),
]  # fmt: skip


def good_phrases() -> list[dict[str, Any]]:
    return [
        {"start_word": w, "accent_word": accent, "effect": effect,
         "lines": [{"text": t, "role": r, "align": a} for t, r, a in lines]}
        for w, lines, accent, effect in _PHRASES
    ]  # fmt: skip


def kinetic_decision(**changes: Any) -> dict[str, Any]:
    """good_decision() + good_phrases(); changes like {"2.accent_word": "x"} edit a phrase."""
    data = good_decision()
    data["phrases"] = good_phrases()
    for key, value in changes.items():
        index, field = key.split(".")
        data["phrases"][int(index)][field] = value
    return data


def kinetic_context() -> EditContext:
    ctx = sample_context()
    captions = ctx.profile.captions.model_copy(update={"caption_style": "kinetic_stack"})
    ctx.profile = ctx.profile.model_copy(update={"captions": captions})
    return ctx
