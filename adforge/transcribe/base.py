"""Transcriber interface: audio file → word-level Transcript."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Protocol

from adforge.models.transcript import Transcript, Word

GLUE_PREFIXES = ("-", "'", "’")  # Whisper sub-word pieces that belong to the previous word


class Transcriber(Protocol):
    def transcribe(self, audio: Path) -> Transcript: ...


def clean_words(raw: Iterable[tuple[str, float, float]]) -> list[Word]:
    """Normalize raw (text, start, end) tuples: strip spaces, drop empties, keep times sane.

    Whisper prefixes words with a space and can emit tiny overlaps or out-of-order times;
    captions need a clean, sorted, non-overlapping list.
    """
    words: list[Word] = []
    for text, start, end in sorted(raw, key=lambda w: w[1]):
        text = text.strip()
        if not text:
            continue
        if words and text.startswith(GLUE_PREFIXES):  # "Feather" + "-like", "don" + "'t"
            prev = words[-1]
            words[-1] = Word(
                word=prev.word + text, start=prev.start, end=round(max(end, prev.end), 3)
            )
            continue
        start = max(start, 0.0, words[-1].end if words else 0.0)
        end = max(end, start)
        words.append(Word(word=text, start=round(start, 3), end=round(end, 3)))
    return words
