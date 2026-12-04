"""Pick the voice provider from ADFORGE_VOICE (elevenlabs | say | fake)."""

from __future__ import annotations

import os

from dotenv import load_dotenv

from adforge.assets.voice.base import VoiceError, VoiceProvider


def get_voice_provider() -> VoiceProvider:
    load_dotenv()
    name = os.environ.get("ADFORGE_VOICE", "elevenlabs").strip().lower()
    if name == "elevenlabs":
        from adforge.assets.voice.elevenlabs import DEFAULT_MODEL, ElevenLabsVoice

        if not os.environ.get("ELEVENLABS_API_KEY"):
            raise VoiceError("ELEVENLABS_API_KEY is not set (add it to .env)")
        return ElevenLabsVoice(
            voice_id=os.environ.get("ELEVENLABS_VOICE_ID", ""),
            model_id=os.environ.get("ELEVENLABS_MODEL") or DEFAULT_MODEL,
        )
    if name == "say":
        from adforge.assets.voice.say import SayVoice

        return SayVoice()
    if name == "fake":
        from adforge.assets.voice.fake import FakeVoice

        return FakeVoice()
    raise VoiceError(f"unknown ADFORGE_VOICE '{name}' (use elevenlabs, say or fake)")
