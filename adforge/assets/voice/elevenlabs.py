"""ElevenLabs text-to-speech with per-character timestamps (no Whisper needed).

Reads ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID (and optional ELEVENLABS_MODEL) from .env.
Only the CLI uses this provider; tests use FakeVoice.
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

from adforge.assets.voice.base import VoiceError, to_wav
from adforge.models.transcript import Transcript, Word
from adforge.utils.ffmpeg import append_run_log, probe

DEFAULT_MODEL = "eleven_multilingual_v2"
OUTPUT_FORMAT = "mp3_44100_128"  # available on every ElevenLabs plan
SEED = 7  # asks ElevenLabs for repeatable output (best effort on their side)


def alignment_to_words(characters: list[str], starts: list[float], ends: list[float]) -> list[Word]:
    """Character timings → words (split on whitespace, punctuation stays on the word)."""
    words: list[Word] = []
    text, start, end = "", 0.0, 0.0
    for ch, s, e in zip(characters, starts, ends, strict=True):
        if ch.isspace():
            if text:
                words.append(Word(word=text, start=round(start, 3), end=round(end, 3)))
            text = ""
            continue
        if not text:
            start = s
        text += ch
        end = e
    if text:
        words.append(Word(word=text, start=round(start, 3), end=round(end, 3)))
    return words


class ElevenLabsVoice:
    name = "elevenlabs"

    def __init__(self, voice_id: str, model_id: str = DEFAULT_MODEL, client: Any = None) -> None:
        if not voice_id:
            raise VoiceError("ELEVENLABS_VOICE_ID is not set (add it to .env)")
        self.voice_id = voice_id
        self.model_id = model_id
        self._client = client

    def _sdk(self) -> Any:
        if self._client is None:
            from elevenlabs.client import ElevenLabs

            self._client = ElevenLabs()  # reads ELEVENLABS_API_KEY
        return self._client

    def synthesize(self, text: str, out_wav: Path, log_path: Path | None = None) -> Transcript:
        from elevenlabs.core.api_error import ApiError

        try:
            response = self._sdk().text_to_speech.convert_with_timestamps(
                self.voice_id,
                text=text,
                model_id=self.model_id,
                output_format=OUTPUT_FORMAT,
                seed=SEED,
            )
        except ApiError as exc:
            detail = exc.body if isinstance(exc.body, str) else str(exc.body)[:300]
            hint = " (check ELEVENLABS_API_KEY / ELEVENLABS_VOICE_ID)" if exc.status_code in (
                401, 403, 404) else ""  # fmt: skip
            raise VoiceError(f"ElevenLabs error {exc.status_code}: {detail}{hint}") from exc
        except OSError as exc:
            raise VoiceError(f"could not reach ElevenLabs: {exc}") from exc

        alignment = response.alignment or response.normalized_alignment
        if alignment is None:
            raise VoiceError("ElevenLabs returned no timing information")
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        mp3 = out_wav.with_suffix(".mp3")
        mp3.write_bytes(base64.b64decode(response.audio_base_64))
        to_wav(mp3, out_wav, log_path)
        mp3.unlink()
        append_run_log(
            log_path, f"voice: elevenlabs {self.model_id} {len(text)} chars → {out_wav.name}"
        )
        words = alignment_to_words(
            alignment.characters,
            alignment.character_start_times_seconds,
            alignment.character_end_times_seconds,
        )
        duration = float(probe(out_wav)["format"]["duration"])
        return Transcript(language="en", duration=duration, words=words)
