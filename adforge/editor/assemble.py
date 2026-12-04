"""EditDecision + transcript → Timeline. Pure and deterministic: no LLM, no files."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from adforge.editor.decision import CROSSFADE_S, EditDecision
from adforge.models.library import Clip, ClipLibrary
from adforge.models.profile import StyleProfile
from adforge.models.timeline import Timeline
from adforge.models.transcript import Transcript
from adforge.render.captions import captions_from_transcript

FPS = 30


def snap(t: float, fps: int = FPS) -> float:
    """Round a time to the nearest frame so cuts are frame-exact and segments tile exactly."""
    return round(round(t * fps) / fps, 6)


def timeline_duration(vo_duration: float, fps: int = FPS) -> float:
    return snap(vo_duration, fps)


def shot_times(
    decision: EditDecision, transcript: Transcript, duration: float, fps: int = FPS
) -> list[tuple[float, float]]:
    """(start, end) of every shot. Assumes start_word values are valid (see checks)."""
    starts = [
        0.0 if i == 0 else snap(transcript.words[s.start_word].start, fps)
        for i, s in enumerate(decision.shots)
    ]
    ends = [*starts[1:], duration]
    return list(zip(starts, ends, strict=True))


def default_source(clip: Clip) -> str:
    """Where a clip lives inside a run folder."""
    return f"assets/clips/{Path(clip.path).name}"


def assemble_timeline(
    decision: EditDecision,
    transcript: Transcript,
    library: ClipLibrary,
    profile: StyleProfile,
    voiceover: str,
    vo_duration: float,
    source_of: Callable[[Clip], str] = default_source,
) -> Timeline:
    """Build (and validate) the Timeline. Raises pydantic.ValidationError if it doesn't tile."""
    duration = timeline_duration(vo_duration)
    video = []
    for shot, (start, end) in zip(
        decision.shots, shot_times(decision, transcript, duration), strict=True
    ):
        clip = library.get(shot.clip_id)
        if clip is None:
            raise KeyError(shot.clip_id)
        fade = shot.transition == "crossfade"
        video.append(
            {
                "start": start,
                "end": end,
                "source": source_of(clip),
                "in_point": shot.in_point,
                "zoom_from": shot.zoom_from,
                "zoom_to": shot.zoom_to,
                "transition": {
                    "type": shot.transition,
                    "duration": CROSSFADE_S if fade else 0.0,
                },
            }
        )
    captions = captions_from_transcript(transcript, duration, profile.name)
    return Timeline.model_validate(
        {
            "duration": duration,
            "tracks": {
                "video": video,
                "captions": [c.model_dump() for c in captions],
                "audio": {"voiceover": voiceover},
            },
        }
    )
