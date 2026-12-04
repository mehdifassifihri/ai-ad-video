"""The edit agent's answer: shots that start on transcript words (code builds the Timeline)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CROSSFADE_S = 0.3


class Shot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_word: int = Field(ge=0, description="index of the transcript word where this shot begins")
    clip_id: str = Field(description="id of a clip from the library")
    in_point: float = Field(ge=0.0, description="seconds into the clip where playback starts")
    zoom_from: float = Field(default=1.0, ge=1.0, le=2.0)
    zoom_to: float = Field(default=1.0, ge=1.0, le=2.0)
    transition: Literal["cut", "crossfade"] = "cut"
    why: str = Field(description="one short sentence explaining the choice")


class EditDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shots: list[Shot] = Field(min_length=1, max_length=60)


def edit_decision_schema() -> dict:
    return EditDecision.model_json_schema()
