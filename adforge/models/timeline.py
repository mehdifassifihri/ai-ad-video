"""Timeline contract: the "recipe" Claude writes and the renderer executes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_DURATION_S = 60.0
TIME_TOLERANCE_S = 1 / 60  # half a frame at 30 fps


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Canvas(_Strict):
    width: Literal[1080] = 1080
    height: Literal[1920] = 1920
    fps: Literal[30] = 30


class Transition(_Strict):
    """Transition *into* the segment that owns it."""

    type: Literal["cut", "crossfade"] = "cut"
    duration: float = Field(default=0.0, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _check_duration(self) -> Self:
        if self.type == "cut" and self.duration != 0:
            raise ValueError("a cut must have duration 0")
        if self.type == "crossfade" and self.duration <= 0:
            raise ValueError("a crossfade needs a duration > 0")
        return self


class VideoSegment(_Strict):
    start: float = Field(ge=0.0)
    end: float
    source: str
    in_point: float = Field(default=0.0, ge=0.0)
    zoom_from: float = Field(default=1.0, ge=1.0, le=2.0)
    zoom_to: float = Field(default=1.0, ge=1.0, le=2.0)
    transition: Transition = Field(default_factory=Transition)

    @property
    def length(self) -> float:
        return self.end - self.start

    @property
    def has_zoom(self) -> bool:
        return self.zoom_from != 1.0 or self.zoom_to != 1.0

    @model_validator(mode="after")
    def _check_times(self) -> Self:
        if self.end <= self.start:
            raise ValueError(f"end ({self.end}) must be greater than start ({self.start})")
        if self.transition.duration >= self.length:
            raise ValueError(
                f"transition duration ({self.transition.duration}) must be shorter than "
                f"the segment ({self.length:.2f} s)"
            )
        return self


class CaptionWord(_Strict):
    word: str
    start: float = Field(ge=0.0)
    end: float
    style: str = "vo_broll"  # name of the style profile


class SfxCue(_Strict):
    path: str
    at: float = Field(ge=0.0)
    volume_db: float = Field(default=0.0, ge=-40.0, le=12.0)


class AudioTrack(_Strict):
    voiceover: str | None = None
    music: str | None = None
    music_volume_db: float = Field(default=-8.0, ge=-40.0, le=6.0)  # level before ducking
    music_ducking_db: float = Field(default=-12.0, ge=-40.0, le=0.0)  # extra drop under speech
    music_in_point: float = Field(default=0.0, ge=0.0)
    sfx: list[SfxCue] = Field(default_factory=list)


class Overlay(_Strict):
    text: str | None = None
    image: str | None = None
    start: float = Field(ge=0.0)
    end: float
    position: Literal["top", "center", "bottom"] = "center"

    @model_validator(mode="after")
    def _check_content(self) -> Self:
        if (self.text is None) == (self.image is None):
            raise ValueError("an overlay needs exactly one of 'text' or 'image'")
        return self


class Tracks(_Strict):
    video: list[VideoSegment] = Field(min_length=1)
    captions: list[CaptionWord] = Field(default_factory=list)
    audio: AudioTrack = Field(default_factory=AudioTrack)
    overlays: list[Overlay] = Field(default_factory=list)


class Timeline(_Strict):
    canvas: Canvas = Field(default_factory=Canvas)
    duration: float = Field(gt=0.0, le=MAX_DURATION_S)
    tracks: Tracks

    @model_validator(mode="after")
    def _check_video_tiles_duration(self) -> Self:
        segments = self.tracks.video
        if abs(segments[0].start) > TIME_TOLERANCE_S:
            raise ValueError(f"tracks.video[0]: must start at 0, starts at {segments[0].start:.2f}")
        for i in range(1, len(segments)):
            prev_end, start = segments[i - 1].end, segments[i].start
            delta = start - prev_end
            if abs(delta) > TIME_TOLERANCE_S:
                kind = "gap" if delta > 0 else "overlap"
                raise ValueError(
                    f"tracks.video[{i}]: starts at {start:.2f} but previous segment ends at "
                    f"{prev_end:.2f} ({kind} of {abs(delta):.2f} s)"
                )
        last_end = segments[-1].end
        if abs(last_end - self.duration) > TIME_TOLERANCE_S:
            raise ValueError(
                f"tracks.video[{len(segments) - 1}]: ends at {last_end:.2f} but timeline "
                f"duration is {self.duration:.2f}"
            )
        if segments[0].transition.type != "cut":
            raise ValueError("tracks.video[0]: the first segment cannot have a crossfade")
        for i, cue in enumerate(self.tracks.audio.sfx):
            if cue.at >= self.duration:
                raise ValueError(
                    f"tracks.audio.sfx[{i}]: at {cue.at:.2f} s is past the end "
                    f"({self.duration:.2f} s)"
                )
        return self


def load_timeline(path: Path) -> Timeline:
    """Read and validate a timeline JSON file (raises pydantic.ValidationError)."""
    return Timeline.model_validate_json(path.read_text(encoding="utf-8"))


def timeline_json_schema() -> dict[str, Any]:
    return Timeline.model_json_schema()


def dump_timeline(timeline: Timeline, path: Path) -> None:
    path.write_text(json.dumps(timeline.model_dump(mode="json"), indent=2) + "\n", encoding="utf-8")
