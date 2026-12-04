"""Fake transcriber for tests: returns a fixed transcript instead of running Whisper."""

from __future__ import annotations

from pathlib import Path

from adforge.models.transcript import Transcript, load_transcript


class FakeTranscriber:
    def __init__(self, transcript: Transcript | Path) -> None:
        self._transcript = (
            transcript if isinstance(transcript, Transcript) else load_transcript(transcript)
        )

    def transcribe(self, audio: Path) -> Transcript:
        return self._transcript.model_copy(deep=True)
