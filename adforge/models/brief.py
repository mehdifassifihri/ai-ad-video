"""The brief: what a brand asks for. Input to the planner."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Brief(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product: str = Field(min_length=1)
    product_reference_images: list[str] = Field(default_factory=list)
    angle: str = Field(min_length=1, description="the core message / reason to buy")
    format: Literal["vo_broll", "ai_ugc"] = "vo_broll"  # also the style profile name
    target_length_s: float = Field(ge=10, le=60)
    cta: str = Field(min_length=1, description="call to action, said at the end")
    brand: str = ""  # used to scope correction rules ("brand" rules)
    brand_notes: str = ""
    product_terms: list[str] = Field(
        default_factory=list, description="spoken words that count as product mentions"
    )
    music_mood: str = "upbeat"
    caption_style: Literal["hormozi", "kinetic_stack"] | None = Field(
        default=None, description="caption look; empty = the format's style profile default"
    )

    @property
    def mention_terms(self) -> list[str]:
        return self.product_terms or [self.product]


def load_brief(path: Path) -> Brief:
    """Read and validate a brief JSON file (raises pydantic.ValidationError)."""
    return Brief.model_validate_json(path.read_text(encoding="utf-8"))
