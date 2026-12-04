"""VoiceProvider interface: text → speech WAV (48 kHz mono) + word timings."""

from __future__ import annotations

import difflib
import re
from pathlib import Path
from typing import Protocol

from adforge.models.transcript import Transcript, Word
from adforge.utils.ffmpeg import run_ffmpeg

SAMPLE_RATE = 48000


class VoiceError(RuntimeError):
    """Speech could not be generated (missing credentials, API error, ...)."""


class VoiceProvider(Protocol):
    name: str

    def synthesize(self, text: str, out_wav: Path, log_path: Path | None = None) -> Transcript:
        """Write `text` as speech to `out_wav` and return its word timings."""
        ...


def to_wav(src: Path, out_wav: Path, log_path: Path | None = None) -> None:
    """Any audio → 48 kHz mono 16-bit WAV, bit-exact (same input → same bytes)."""
    run_ffmpeg(
        ["-i", str(src), "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le",
         "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:a", "+bitexact", str(out_wav)],
        log_path,
    )  # fmt: skip


_NUMBER_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
_NUMBERS = {str(i): w for i, w in enumerate(_NUMBER_WORDS)}


def _token(word: str) -> str:
    bare = re.sub(r"[^a-z0-9]", "", word.lower())
    return _NUMBERS.get(bare, bare)


def align_to_script(transcript: Transcript, text: str) -> Transcript:
    """Give recognized timings the script's exact words ("stride 1" → "Stride One.").

    Words are matched in order (difflib); where the recognizer split or merged words, the
    script words share that stretch of time evenly.
    """
    script = text.split()
    heard = transcript.words
    if not heard or not script:
        return transcript
    matcher = difflib.SequenceMatcher(
        a=[_token(w.word) for w in heard], b=[_token(w) for w in script], autojunk=False
    )
    words: list[Word] = []
    for tag, h0, h1, s0, s1 in matcher.get_opcodes():
        if tag == "equal":
            words += [
                Word(word=script[s0 + k], start=heard[h0 + k].start, end=heard[h0 + k].end)
                for k in range(h1 - h0)
            ]
        elif s1 > s0:  # replace / insert: spread the script words over the heard stretch
            if h1 > h0:
                start, end = heard[h0].start, heard[h1 - 1].end
            else:  # nothing heard: squeeze into the gap before the next heard word
                start = words[-1].end if words else 0.0
                end = heard[h0].start if h0 < len(heard) else transcript.duration
            step = max(end - start, 0.0) / (s1 - s0)
            words += [
                Word(word=script[s0 + k], start=round(start + k * step, 3),
                     end=round(start + (k + 1) * step, 3))
                for k in range(s1 - s0)
            ]  # fmt: skip
    return transcript.model_copy(update={"words": words})
