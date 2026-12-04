"""Timeline contract: the "recipe" Claude writes and the renderer executes."""

from __future__ import annotations

import json
import re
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


def phrase_token(word: str) -> str:
    """Compare-friendly word: lowercase letters/digits only ("Don't," → "dont")."""
    return re.sub(r"[^a-z0-9]", "", word.lower())


def line_tokens(text: str) -> list[str]:
    return [t for t in (phrase_token(w) for w in text.split()) if t]


class PhraseLine(_Strict):
    text: str = Field(min_length=1)
    role: Literal["small", "emphasis"] = "small"
    align: Literal["left", "center", "right"] = "center"


class CaptionPhrase(_Strict):
    """A kinetic caption: 1-3 stacked lines; words still pop in at their own timings."""

    phrase_id: int = Field(ge=0)
    start: float = Field(ge=0.0)
    end: float
    lines: list[PhraseLine] = Field(min_length=1, max_length=3)
    accent_word: str | None = None  # drawn in the accent color (lime)
    effect: Literal["none", "strike"] = "none"  # strike: animated line through the emphasis

    @property
    def tokens(self) -> list[str]:
        return [t for line in self.lines for t in line_tokens(line.text)]

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.end <= self.start:
            raise ValueError(f"phrase {self.phrase_id}: end must be after start")
        if sum(line.role == "emphasis" for line in self.lines) > 1:
            raise ValueError(f"phrase {self.phrase_id}: at most one emphasis line")
        if self.accent_word is not None:
            accent = phrase_token(self.accent_word)
            if not accent or accent not in self.tokens:
                raise ValueError(
                    f"phrase {self.phrase_id}: accent_word '{self.accent_word}' is not in "
                    "the phrase"
                )
        return self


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
    phrases: list[CaptionPhrase] = Field(default_factory=list)  # set = kinetic_stack captions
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
        self._check_phrases()
        for i, cue in enumerate(self.tracks.audio.sfx):
            if cue.at >= self.duration:
                raise ValueError(
                    f"tracks.audio.sfx[{i}]: at {cue.at:.2f} s is past the end "
                    f"({self.duration:.2f} s)"
                )
        return self

    def _check_phrases(self) -> None:
        phrases, captions = self.tracks.phrases, self.tracks.captions
        if not phrases:
            return
        said = [phrase_token(c.word) for c in captions if phrase_token(c.word)]
        shown = [t for p in phrases for t in p.tokens]
        if said != shown:
            at = next(
                (i for i, (a, b) in enumerate(zip(said, shown, strict=False)) if a != b),
                min(len(said), len(shown)),
            )
            raise ValueError(
                "tracks.phrases must show every caption word once, in order: "
                f"word {at} is '{said[at] if at < len(said) else '(none)'}' but phrases show "
                f"'{shown[at] if at < len(shown) else '(none)'}'"
            )
        for i, (phrase, words) in enumerate(
            zip(phrases, phrase_words(phrases, captions), strict=True)
        ):
            if words and phrase.start > words[0].start + TIME_TOLERANCE_S:
                raise ValueError(
                    f"tracks.phrases[{i}]: starts at {phrase.start:.2f} after its first word "
                    f"({words[0].start:.2f})"
                )
            if i and phrase.start < phrases[i - 1].end - TIME_TOLERANCE_S:
                raise ValueError(
                    f"tracks.phrases[{i}]: starts at {phrase.start:.2f} before the previous "
                    f"phrase ends ({phrases[i - 1].end:.2f})"
                )


def phrase_words(
    phrases: list[CaptionPhrase], captions: list[CaptionWord]
) -> list[list[CaptionWord]]:
    """The caption words of each phrase, in order (assumes the timeline validated)."""
    spoken = [c for c in captions if phrase_token(c.word)]
    out, k = [], 0
    for phrase in phrases:
        n = len(phrase.tokens)
        out.append(spoken[k : k + n])
        k += n
    return out


def load_timeline(path: Path) -> Timeline:
    """Read and validate a timeline JSON file (raises pydantic.ValidationError)."""
    return Timeline.model_validate_json(path.read_text(encoding="utf-8"))


def timeline_json_schema() -> dict[str, Any]:
    return Timeline.model_json_schema()


def dump_timeline(timeline: Timeline, path: Path) -> None:
    path.write_text(json.dumps(timeline.model_dump(mode="json"), indent=2) + "\n", encoding="utf-8")
