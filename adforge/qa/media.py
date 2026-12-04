"""Spec checks on the file itself: loudness, true peak, duration, format."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from typing import Any

from adforge.models.qa import LUFS_TOLERANCE, MAX_TRUE_PEAK_DBTP, TARGET_LUFS, QAItem
from adforge.models.timeline import Timeline
from adforge.qa.loudness import measure_loudness

MAX_DURATION_S = 60.0
DURATION_TOLERANCE_S = 0.1
WIDTH, HEIGHT, FPS = 1080, 1920, 30
AUDIO_RATE = 48000


def check_loudness(video: Path, log_path: Path | None = None) -> list[QAItem]:
    report = measure_loudness(video, log_path)
    target = f"target {TARGET_LUFS:g} ±{LUFS_TOLERANCE:g}"
    return [
        QAItem(
            check="loudness",
            passed=report.loudness_ok,
            detail=f"{report.integrated_lufs:.1f} LUFS ({target})",
        ),
        QAItem(
            check="true_peak",
            passed=report.peak_ok,
            detail=f"{report.true_peak_dbtp:.1f} dBTP (max {MAX_TRUE_PEAK_DBTP:g})",
        ),
    ]


def _streams(info: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    return [s for s in info.get("streams", []) if s.get("codec_type") == kind]


def check_duration(info: dict[str, Any], timeline: Timeline | None) -> QAItem:
    duration = float(info["format"]["duration"])
    problems = []
    if duration > MAX_DURATION_S + DURATION_TOLERANCE_S:
        problems.append(f"{duration:.2f} s is over the {MAX_DURATION_S:g} s limit")
    if timeline is not None and abs(duration - timeline.duration) > DURATION_TOLERANCE_S:
        problems.append(f"{duration:.2f} s but the timeline says {timeline.duration:.2f} s")
    return QAItem(
        check="duration",
        passed=not problems,
        detail="; ".join(problems) or f"{duration:.2f} s",
        timestamp=MAX_DURATION_S if duration > MAX_DURATION_S + DURATION_TOLERANCE_S else None,
    )


def check_format(info: dict[str, Any]) -> QAItem:
    problems = []
    video = _streams(info, "video")
    audio = _streams(info, "audio")
    if not video:
        problems.append("no video stream")
    else:
        v = video[0]
        size = (v.get("width"), v.get("height"))
        if size != (WIDTH, HEIGHT):
            problems.append(f"{size[0]}×{size[1]} instead of {WIDTH}×{HEIGHT}")
        fps = Fraction(v.get("avg_frame_rate") or v.get("r_frame_rate") or "0/1")
        if fps != FPS:
            problems.append(f"{float(fps):.2f} fps instead of {FPS}")
        if v.get("codec_name") != "h264":
            problems.append(f"video codec {v.get('codec_name')} instead of h264")
    if not audio:
        problems.append("no audio stream")
    else:
        a = audio[0]
        if a.get("codec_name") != "aac":
            problems.append(f"audio codec {a.get('codec_name')} instead of aac")
        if int(a.get("sample_rate", 0)) != AUDIO_RATE:
            problems.append(f"audio at {a.get('sample_rate')} Hz instead of {AUDIO_RATE}")
    return QAItem(
        check="format",
        passed=not problems,
        detail="; ".join(problems) or f"{WIDTH}×{HEIGHT}, {FPS} fps, H.264 + AAC {AUDIO_RATE} Hz",
    )
