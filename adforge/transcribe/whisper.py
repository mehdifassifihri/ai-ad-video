"""faster-whisper transcriber (local, free; downloads the model once on first use)."""

from __future__ import annotations

from pathlib import Path

from adforge.models.transcript import Transcript
from adforge.transcribe.base import clean_words


class WhisperTranscriber:
    def __init__(
        self,
        model: str = "small",
        device: str = "cpu",
        compute_type: str = "int8",
        language: str | None = None,
    ) -> None:
        self.model_name = model
        self.device = device
        self.compute_type = compute_type
        self.language = language
        self._model = None  # loaded on first use, then reused (QA transcribes 5 ads per run)

    def transcribe(self, audio: Path) -> Transcript:
        if self._model is None:
            from faster_whisper import WhisperModel  # heavy import: only when actually used

            self._model = WhisperModel(
                self.model_name, device=self.device, compute_type=self.compute_type
            )
        segments, info = self._model.transcribe(
            str(audio), word_timestamps=True, language=self.language, beam_size=5
        )
        raw = [(w.word, w.start, w.end) for seg in segments for w in (seg.words or [])]
        return Transcript(language=info.language, duration=info.duration, words=clean_words(raw))
