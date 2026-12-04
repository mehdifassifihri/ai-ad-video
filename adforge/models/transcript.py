"""Word-level transcript produced by a Transcriber (Whisper or fake)."""

from __future__ import annotations

from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Word(BaseModel):
    model_config = ConfigDict(extra="forbid")

    word: str = Field(min_length=1)
    start: float = Field(ge=0.0)
    end: float

    @model_validator(mode="after")
    def _check_times(self) -> Self:
        if self.end < self.start:
            raise ValueError(f"word '{self.word}': end ({self.end}) is before start ({self.start})")
        return self


class Transcript(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language: str = "en"
    duration: float = Field(ge=0.0)
    words: list[Word] = Field(default_factory=list)


def load_transcript(path: Path) -> Transcript:
    return Transcript.model_validate_json(path.read_text(encoding="utf-8"))


def dump_transcript(transcript: Transcript, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(transcript.model_dump_json(indent=2) + "\n", encoding="utf-8")
