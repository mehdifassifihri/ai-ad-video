"""Audio track (M1: voiceover only, padded/trimmed to the timeline duration)."""

from __future__ import annotations

from pathlib import Path

SAMPLE_RATE = 48000


def audio_inputs(voiceover: Path | None, duration: float) -> list[str]:
    """FFmpeg input args for the audio bed: the voiceover, or silence when there is none."""
    if voiceover is not None:
        return ["-i", str(voiceover)]
    return ["-f", "lavfi", "-t", f"{duration:.6f}", "-i", f"anullsrc=r={SAMPLE_RATE}:cl=mono"]


def audio_filter(input_index: int, duration: float) -> tuple[str, str]:
    """Resample to 48 kHz and pad/trim to exactly `duration`; return (graph, out label)."""
    graph = (
        f"[{input_index}:a]aresample={SAMPLE_RATE},"
        f"apad=whole_dur={duration:.6f},atrim=end={duration:.6f},asetpts=N/SR/TB[aout]"
    )
    return graph, "[aout]"
