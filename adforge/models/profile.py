"""Style profiles per ad format, loaded from adforge/profiles/<name>.yaml."""

from __future__ import annotations

import re
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

PROFILES_DIR = Path(__file__).resolve().parent.parent / "profiles"
FONTS_DIR = Path(__file__).resolve().parent.parent / "fonts"

_HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")


class ProfileError(ValueError):
    """A style profile is missing or breaks a rule (e.g. the caption safe zone)."""


class CaptionStyle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    font_file: str = "Montserrat-ExtraBold.ttf"  # relative to adforge/fonts/
    font_name: str = "Montserrat ExtraBold"  # family name libass looks up in fontsdir
    font_size: int = Field(default=86, ge=24, le=200)
    uppercase: bool = True
    primary_color: str = "#FFFFFF"
    highlight_color: str = "#FFE135"
    outline_color: str = "#000000"
    outline_px: float = Field(default=6.0, ge=0.0, le=20.0)
    shadow_px: float = Field(default=2.0, ge=0.0, le=20.0)
    line_spacing: float = Field(default=1.2, ge=1.0, le=2.0)
    max_words: int = Field(default=3, ge=1, le=3)
    max_width_px: int = Field(default=920, ge=200, le=1080)  # one caption line, measured
    max_gap_s: float = Field(default=0.35, ge=0.0, le=2.0)
    hold_s: float = Field(default=0.3, ge=0.0, le=1.0)
    center_y: int = Field(default=1250, ge=0, le=1920)

    @field_validator("primary_color", "highlight_color", "outline_color")
    @classmethod
    def _check_color(cls, value: str) -> str:
        if not _HEX_COLOR.match(value):
            raise ValueError(f"colors must look like #RRGGBB, got {value!r}")
        return value.upper()

    @property
    def font_path(self) -> Path:
        return FONTS_DIR / self.font_file


class StyleProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    captions: CaptionStyle = Field(default_factory=CaptionStyle)


def available_profiles() -> list[str]:
    return sorted(p.stem for p in PROFILES_DIR.glob("*.yaml"))


def load_profile(name: str) -> StyleProfile:
    path = PROFILES_DIR / f"{name}.yaml"
    if not path.is_file():
        known = ", ".join(available_profiles()) or "none"
        raise ProfileError(f"unknown style profile '{name}' (available: {known})")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return StyleProfile.model_validate({"name": name, **data})
