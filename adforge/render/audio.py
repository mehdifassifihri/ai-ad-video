"""Audio mix: voiceover + ducked music + SFX, then two-pass loudness normalization."""

from __future__ import annotations

import json
import re
from pathlib import Path

from adforge.models.timeline import Timeline
from adforge.render.video import resolve_path
from adforge.utils.ffmpeg import append_run_log, probe, run_ffmpeg

SAMPLE_RATE = 48000
TARGET_LUFS = -14.0
TARGET_TP = -1.5  # below the -1 dBTP spec: leaves room for AAC encoding overshoot
TARGET_LRA = 11.0
SILENCE_NOISE_DB = -35
SILENCE_MIN_S = 0.25
MERGE_GAP_S = 0.4  # gaps shorter than this between words don't un-duck the music
DUCK_RAMP_S = 0.15
MUSIC_FADE_IN_S = 0.5
MUSIC_FADE_OUT_S = 1.0

Region = tuple[float, float]

_SILENCE_START = re.compile(r"silence_start: (-?[\d.]+)")
_SILENCE_END = re.compile(r"silence_end: (-?[\d.]+)")


# --- speech detection --------------------------------------------------------------------


def parse_silences(stderr: str, total: float) -> list[Region]:
    """(start, end) silences from ffmpeg silencedetect output; an open silence ends at `total`."""
    silences: list[Region] = []
    start: float | None = None
    for line in stderr.splitlines():
        if m := _SILENCE_START.search(line):
            start = max(float(m.group(1)), 0.0)
        elif (m := _SILENCE_END.search(line)) and start is not None:
            silences.append((start, float(m.group(1))))
            start = None
    if start is not None:
        silences.append((start, total))
    return silences


def regions_from_silences(
    silences: list[Region], total: float, merge_gap: float = MERGE_GAP_S
) -> list[Region]:
    """Speech = everything that isn't silence, with short gaps merged."""
    speech: list[Region] = []
    cursor = 0.0
    for s_start, s_end in sorted(silences):
        if s_start > cursor:
            speech.append((cursor, s_start))
        cursor = max(cursor, s_end)
    if cursor < total:
        speech.append((cursor, total))
    merged: list[Region] = []
    for start, end in speech:
        if merged and start - merged[-1][1] < merge_gap:
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return [(round(a, 3), round(b, 3)) for a, b in merged if b - a > 0]


def speech_regions(voiceover: Path, duration: float, log_path: Path | None = None) -> list[Region]:
    """Where the voiceover is talking, clipped to the timeline duration."""
    vo_len = float(probe(voiceover, log_path)["format"]["duration"])
    result = run_ffmpeg(
        ["-i", str(voiceover),
         "-af", f"silencedetect=noise={SILENCE_NOISE_DB}dB:d={SILENCE_MIN_S}",
         "-f", "null", "-"],
        log_path,
    )  # fmt: skip
    regions = regions_from_silences(parse_silences(result.stderr, vo_len), vo_len)
    return [(a, min(b, duration)) for a, b in regions if a < duration]


# --- ducking curve -----------------------------------------------------------------------


def db_to_gain(db: float) -> float:
    return 10 ** (db / 20)


def duck_expression(
    regions: list[Region], base_db: float, duck_db: float, ramp: float = DUCK_RAMP_S
) -> str:
    """FFmpeg `volume` expression of t: base gain, dipping by duck_db over each speech region.

    Ramps down during [start - ramp, start] and back up during [end, end + ramp].
    Uses only max(), clip() and arithmetic, so it can also be evaluated in Python for tests.
    """
    base, ducked = db_to_gain(base_db), db_to_gain(base_db + duck_db)
    if not regions:
        return f"{base:.6f}"
    fractions = [
        f"clip((t-{a - ramp:.4f})/{ramp},0,1)*clip(({b + ramp:.4f}-t)/{ramp},0,1)"
        for a, b in regions
    ]
    depth = fractions[0]
    for frac in fractions[1:]:
        depth = f"max({depth},{frac})"
    return f"{base:.6f}+({ducked - base:.6f})*({depth})"


# --- mix ---------------------------------------------------------------------------------


def _fit(duration: float) -> str:
    """Resample to 48 kHz stereo float and pad/trim to exactly `duration`."""
    return (
        f"aresample={SAMPLE_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"apad=whole_dur={duration:.6f},atrim=end={duration:.6f},asetpts=N/SR/TB"
    )


def build_mix(
    timeline: Timeline, base_dir: Path, out_wav: Path, log_path: Path | None = None
) -> Path | None:
    """Mix VO + ducked music + SFX into a 48 kHz stereo WAV. Returns None if there's no audio."""
    audio, d = timeline.tracks.audio, timeline.duration
    inputs: list[str] = []
    chains: list[str] = []
    labels: list[str] = []

    def add_input(args: list[str], chain: str) -> None:
        idx = len(labels)
        inputs.extend(args)
        label = f"[a{idx}]"
        chains.append(f"[{idx}:a]{chain}{label}")
        labels.append(label)

    regions: list[Region] = []
    if audio.voiceover:
        vo = resolve_path(audio.voiceover, base_dir)
        regions = speech_regions(vo, d, log_path)
        append_run_log(log_path, f"speech regions: {regions}")
        add_input(["-i", str(vo)], _fit(d))
    if audio.music:
        music = resolve_path(audio.music, base_dir)
        volume = duck_expression(regions, audio.music_volume_db, audio.music_ducking_db)
        fade_out_start = max(d - MUSIC_FADE_OUT_S, 0.0)
        add_input(
            ["-stream_loop", "-1", "-ss", f"{audio.music_in_point:.6f}", "-i", str(music)],
            f"{_fit(d)},volume='{volume}':eval=frame,"
            f"afade=t=in:d={MUSIC_FADE_IN_S},"
            f"afade=t=out:st={fade_out_start:.6f}:d={MUSIC_FADE_OUT_S}",
        )
    for cue in audio.sfx:
        delay_ms = round(cue.at * 1000)
        add_input(
            ["-i", str(resolve_path(cue.path, base_dir))],
            f"aresample={SAMPLE_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"volume={cue.volume_db}dB,adelay={delay_ms}:all=1,{_fit(d)}",
        )
    if not labels:
        return None

    mix = "".join(labels) + (
        f"amix=inputs={len(labels)}:normalize=0:duration=longest" if len(labels) > 1 else "anull"
    )
    graph = ";".join([*chains, f"{mix},atrim=end={d:.6f}[mix]"])
    run_ffmpeg(
        [*inputs, "-filter_complex", graph, "-map", "[mix]",
         "-c:a", "pcm_f32le", "-ar", str(SAMPLE_RATE), str(out_wav)],
        log_path,
    )  # fmt: skip
    return out_wav


# --- loudness ----------------------------------------------------------------------------


def _loudnorm_args(extra: str = "") -> str:
    return f"loudnorm=I={TARGET_LUFS}:TP={TARGET_TP}:LRA={TARGET_LRA}{extra}"


def measure_loudnorm(wav: Path, log_path: Path | None = None) -> dict[str, str]:
    """Pass 1 of loudnorm: the JSON stats ffmpeg prints for `wav`."""
    result = run_ffmpeg(
        ["-i", str(wav), "-af", _loudnorm_args(":print_format=json"), "-f", "null", "-"],
        log_path,
    )
    block = result.stderr[result.stderr.rindex("{") : result.stderr.rindex("}") + 1]
    return json.loads(block)


def normalize_loudness(in_wav: Path, out_wav: Path, log_path: Path | None = None) -> Path:
    """Two-pass loudnorm to -14 LUFS / -1.5 dBTP. Silent input is copied unchanged."""
    stats = measure_loudnorm(in_wav, log_path)
    append_run_log(
        log_path,
        f"loudness before: {stats['input_i']} LUFS, true peak {stats['input_tp']} dBTP",
    )
    if stats["input_i"] in ("-inf", "inf"):
        run_ffmpeg(["-i", str(in_wav), "-c:a", "pcm_f32le", str(out_wav)], log_path)
        return out_wav
    measured = (
        f":measured_I={stats['input_i']}:measured_TP={stats['input_tp']}"
        f":measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}"
        f":offset={stats['target_offset']}:linear=true"
    )
    run_ffmpeg(
        ["-i", str(in_wav), "-af", f"{_loudnorm_args(measured)},aresample={SAMPLE_RATE}",
         "-c:a", "pcm_f32le", "-ar", str(SAMPLE_RATE), str(out_wav)],
        log_path,
    )  # fmt: skip
    return out_wav


def render_audio(
    timeline: Timeline, base_dir: Path, work: Path, log_path: Path | None = None
) -> Path:
    """Full audio track for the timeline: mix → normalize → work/audio.wav (silence if empty)."""
    out = work / "audio.wav"
    mix = build_mix(timeline, base_dir, work / "mix.wav", log_path)
    if mix is None:
        run_ffmpeg(
            ["-f", "lavfi", "-t", f"{timeline.duration:.6f}",
             "-i", f"anullsrc=r={SAMPLE_RATE}:cl=stereo", "-c:a", "pcm_f32le", str(out)],
            log_path,
        )  # fmt: skip
        return out
    return normalize_loudness(mix, out, log_path)
