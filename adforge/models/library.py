"""Clip library: the b-roll the edit agent may choose from (fixtures/library/index.json)."""

from __future__ import annotations

from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

DEFAULT_LIBRARY = Path(__file__).resolve().parents[2] / "fixtures" / "library" / "index.json"


class LibraryError(ValueError):
    """The clip library is missing, malformed, or points at files that are not there."""


class Clip(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9_]+$")
    path: str  # relative to the index file
    duration: float = Field(gt=0)
    usable: tuple[float, float]  # the window that looks good, in source seconds
    product: bool = False
    tags: list[str] = Field(default_factory=list)
    description: str
    notes: str = ""

    @model_validator(mode="after")
    def _check_usable(self) -> Self:
        start, end = self.usable
        if not 0 <= start < end <= self.duration + 0.05:
            raise ValueError(
                f"clip '{self.id}': usable window {self.usable} must lie inside 0..{self.duration}"
            )
        return self


class ClipLibrary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clips: list[Clip]
    root: Path = Path(".")  # folder of the index file; set by load()

    @model_validator(mode="after")
    def _unique_ids(self) -> Self:
        ids = [c.id for c in self.clips]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate clip ids: {', '.join(dupes)}")
        return self

    def get(self, clip_id: str) -> Clip | None:
        return next((c for c in self.clips if c.id == clip_id), None)

    def file(self, clip: Clip) -> Path:
        return (self.root / clip.path).resolve()

    @property
    def product_ids(self) -> set[str]:
        return {c.id for c in self.clips if c.product}

    def for_prompt(self) -> list[dict]:
        """What the edit agent sees: no file paths, just what each clip shows."""
        return [c.model_dump(exclude={"path"}) for c in self.clips]


def load_library(path: Path = DEFAULT_LIBRARY) -> ClipLibrary:
    if not path.is_file():
        raise LibraryError(f"clip library not found: {path}")
    library = ClipLibrary.model_validate_json(path.read_text(encoding="utf-8"))
    library.root = path.resolve().parent
    missing = [c.id for c in library.clips if not library.file(c).is_file()]
    if missing:
        raise LibraryError(f"clip files missing for: {', '.join(missing)}")
    return library
