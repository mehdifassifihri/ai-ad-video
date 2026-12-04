"""Pick music by mood tag from fixtures/music/index.json."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_MUSIC_INDEX = Path(__file__).resolve().parents[3] / "fixtures" / "music" / "index.json"


class Track(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    path: str  # relative to the index file
    moods: list[str] = Field(default_factory=list)
    notes: str = ""


class MusicIndex(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tracks: list[Track] = Field(min_length=1)


class LocalMusicProvider:
    name = "local_library"

    def __init__(self, index_path: Path = DEFAULT_MUSIC_INDEX) -> None:
        self.root = index_path.resolve().parent
        self.index = MusicIndex.model_validate_json(index_path.read_text(encoding="utf-8"))

    def pick(self, mood: str) -> Path:
        wanted = mood.strip().lower()
        track = next(
            (t for t in self.index.tracks if wanted in (m.lower() for m in t.moods)),
            self.index.tracks[0],  # unknown mood: first track
        )
        return (self.root / track.path).resolve()
