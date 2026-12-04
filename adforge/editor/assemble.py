"""EditDecision + transcript → Timeline. Pure and deterministic: no LLM, no files."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from adforge.editor.decision import CROSSFADE_S, EditDecision, PhrasePlan
from adforge.models.library import Clip, ClipLibrary
from adforge.models.profile import KineticStyle, StyleProfile
from adforge.models.timeline import CaptionPhrase, PhraseLine, Timeline, line_tokens, phrase_token
from adforge.models.transcript import Transcript, Word
from adforge.render.captions import captions_from_transcript
from adforge.render.kinetic import phrase_end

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
    phrases = []
    if profile.captions.caption_style == "kinetic_stack":
        phrases = build_phrases(decision.phrases, transcript, duration, profile.captions.kinetic)
    return Timeline.model_validate(
        {
            "duration": duration,
            "tracks": {
                "video": video,
                "captions": [c.model_dump() for c in captions],
                "phrases": [p.model_dump() for p in phrases],
                "audio": {"voiceover": voiceover},
            },
        }
    )


def _phrase_lines(plan: PhrasePlan, words: list[Word]) -> list[PhraseLine]:
    """The plan's line breaks, filled with the transcript's own spelling and punctuation."""
    lines, k = [], 0
    for i, line in enumerate(plan.lines):
        n = len(line_tokens(line.text))
        taken: list[str] = []
        while k < len(words) and (n > 0 or not phrase_token(words[k].word)):
            if phrase_token(words[k].word):
                n -= 1
            taken.append(words[k].word)
            k += 1
        if i == len(plan.lines) - 1:  # anything left (e.g. a stray dash) joins the last line
            taken += [w.word for w in words[k:]]
        if taken:
            lines.append(PhraseLine(text=" ".join(taken), role=line.role, align=line.align))
    return lines


def build_phrases(
    plans: list[PhrasePlan], transcript: Transcript, duration: float, style: KineticStyle
) -> list[CaptionPhrase]:
    """Checked PhrasePlans → timeline phrases (on screen from the first word, see phrase_end)."""
    words = [w for w in transcript.words if w.start < duration]
    starts = [p.start_word for p in plans]
    phrases = []
    for i, (plan, a, b) in enumerate(zip(plans, starts, [*starts[1:], len(words)], strict=True)):
        span = words[a:b]
        start = round(span[0].start, 6)
        next_start = words[b].start if b < len(words) else None
        phrases.append(
            CaptionPhrase(
                phrase_id=i,
                start=start,
                end=phrase_end(
                    span[-1].end, start, next_start, duration, style.hold_s, style.min_phrase_s
                ),
                lines=_phrase_lines(plan, span),
                accent_word=plan.accent_word,
                effect=plan.effect,
            )
        )
    return phrases
