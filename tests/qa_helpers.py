"""Small real renders for QA tests (no paid APIs; 'Whisper' is faked)."""

from __future__ import annotations

from pathlib import Path

from adforge.models.timeline import Timeline, load_timeline
from adforge.models.transcript import Transcript, Word
from adforge.render.pipeline import render_timeline
from adforge.utils.ffmpeg import run_ffmpeg

CAPTION_WORDS = ["Meet", "Stride", "One.", "Featherlight", "foam."]


class EchoTranscriber:
    """'Hears' a given word list, or exactly the captions of <video>.json."""

    def __init__(self, words: list[str] | None = None) -> None:
        self.words = words

    def transcribe(self, audio: Path) -> Transcript:
        tl = load_timeline(audio.with_suffix(".json"))
        caps = tl.tracks.captions
        texts = self.words or [c.word for c in caps]
        step = tl.duration / max(len(texts), 1)
        words = [Word(word=w, start=round(i * step, 3), end=round((i + 0.8) * step, 3))
                 for i, w in enumerate(texts)]  # fmt: skip
        return Transcript(duration=tl.duration, words=words)


def pattern_clip(path: Path, source: str = "testsrc2", seconds: float = 4.0) -> Path:
    src = f"{source}=size=1080x1920:rate=30"
    run_ffmpeg(["-f", "lavfi", "-i", src, "-t", str(seconds), "-c:v", "libx264",
                "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path)])  # fmt: skip
    return path


def voice(path: Path, seconds: float = 4.0) -> Path:
    run_ffmpeg(["-f", "lavfi", "-i", f"sine=frequency=220:sample_rate=48000:duration={seconds}",
                str(path)])  # fmt: skip
    return path


def render_ad(folder: Path, segments: list[dict], name: str = "ad", captions: bool = True) -> Path:
    """Render a 4 s ad from `segments` (relative to `folder`); its timeline is <name>.json."""
    voice(folder / "vo.wav")
    step = 4.0 / len(CAPTION_WORDS)
    caps = [
        {"word": w, "start": round(i * step, 3), "end": round((i + 0.8) * step, 3)}
        for i, w in enumerate(CAPTION_WORDS)
    ] if captions else []  # fmt: skip
    timeline = Timeline.model_validate(
        {"duration": 4.0,
         "tracks": {"video": segments, "captions": caps, "audio": {"voiceover": "vo.wav"}}}
    )  # fmt: skip
    (folder / f"{name}.json").write_text(timeline.model_dump_json(indent=2))
    return render_timeline(timeline, folder, folder / f"{name}.mp4")
