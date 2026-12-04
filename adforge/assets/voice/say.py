"""macOS `say` + local Whisper: free voice for trying the pipeline (robotic; macOS only)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from adforge.assets.voice.base import VoiceError, align_to_script, to_wav
from adforge.models.transcript import Transcript
from adforge.utils.ffmpeg import append_run_log


class SayVoice:
    name = "say"

    def __init__(self, rate: int = 175) -> None:
        if shutil.which("say") is None:
            raise VoiceError("ADFORGE_VOICE=say needs macOS `say`")
        self.rate = rate

    def synthesize(self, text: str, out_wav: Path, log_path: Path | None = None) -> Transcript:
        from adforge.transcribe.whisper import WhisperTranscriber

        out_wav.parent.mkdir(parents=True, exist_ok=True)
        aiff = out_wav.with_suffix(".aiff")
        subprocess.run(["say", "-r", str(self.rate), "-o", str(aiff), text], check=True)
        to_wav(aiff, out_wav, log_path)
        aiff.unlink()
        append_run_log(log_path, f"voice: say → {out_wav.name}; transcribe with whisper")
        heard = WhisperTranscriber(language="en").transcribe(out_wav)
        return align_to_script(heard, text)
