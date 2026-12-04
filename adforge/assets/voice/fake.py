"""Fake voice for tests: a quiet tone as long as the text would take to say. No network."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile

from adforge.assets.voice.base import SAMPLE_RATE
from adforge.models.plan import WORDS_PER_SECOND
from adforge.models.transcript import Transcript, Word


class FakeVoice:
    name = "fake"

    def __init__(self) -> None:
        self.calls: list[str] = []

    def synthesize(self, text: str, out_wav: Path, log_path: Path | None = None) -> Transcript:
        self.calls.append(text)
        tokens = text.split()
        step = 1 / WORDS_PER_SECOND
        duration = round(len(tokens) * step + 0.2, 3)
        t = np.arange(int(duration * SAMPLE_RATE)) / SAMPLE_RATE
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        soundfile.write(out_wav, 0.1 * np.sin(2 * np.pi * 220 * t), SAMPLE_RATE, subtype="PCM_16")
        words = [
            Word(word=w, start=round(i * step, 3), end=round(i * step + step * 0.8, 3))
            for i, w in enumerate(tokens)
        ]
        return Transcript(language="en", duration=duration, words=words)
