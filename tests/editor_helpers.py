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
