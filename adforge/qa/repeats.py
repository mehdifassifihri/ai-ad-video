"""Repeated footage: the same seconds of a clip shown twice in one ad.

Two kinds of evidence:
- timeline: the same source file with source windows overlapping by >= MIN_OVERLAP_S;
- pixels: perceptual hashes of frames sampled from segments of *different* source files are
  near-equal (the same footage arriving as two files). Same-file pairs are judged by their
  windows only: a static shot looks alike at every moment, so pixels can't tell reuse apart.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

import imagehash
import numpy as np
from PIL import Image

from adforge.models.qa import QAItem
from adforge.models.timeline import Timeline, VideoSegment
from adforge.utils.ffmpeg import run_ffmpeg

MIN_OVERLAP_S = 0.5
SAMPLE_POINTS = (0.25, 0.5, 0.75)  # where in each segment frames are taken
HASH_MAX_DISTANCE = 10  # of 64 bits; real ads: different clips >= 22, same footage 10-12
MIN_FRAME_STD = 8.0  # flat frames (solid colour, black) carry no evidence


@dataclass(frozen=True)
class Repeat:
    first: int  # segment indexes
    second: int
    evidence: str


def source_window(seg: VideoSegment) -> tuple[float, float]:
    return seg.in_point, seg.in_point + seg.length


def source_keys(timeline: Timeline, base_dir: Path | None) -> list[str]:
    return [
        str((base_dir / s.source).resolve()) if base_dir else s.source
        for s in timeline.tracks.video
    ]


def timeline_repeats(timeline: Timeline, base_dir: Path | None = None) -> list[Repeat]:
    segs = timeline.tracks.video
    keys = source_keys(timeline, base_dir)
    found = []
    for i, a in enumerate(segs):
        for j in range(i + 1, len(segs)):
            b = segs[j]
            if keys[i] != keys[j]:
                continue
            (a0, a1), (b0, b1) = source_window(a), source_window(b)
            overlap = min(a1, b1) - max(a0, b0)
            if overlap >= MIN_OVERLAP_S:
                found.append(Repeat(i, j, f"same clip seconds {max(a0, b0):.1f}-"
                                          f"{min(a1, b1):.1f} used twice"))  # fmt: skip
    return found


def _sample_times(timeline: Timeline) -> list[list[float]]:
    return [[s.start + p * s.length for p in SAMPLE_POINTS] for s in timeline.tracks.video]


def segment_hashes(video: Path, timeline: Timeline) -> list[list[imagehash.ImageHash]]:
    """phash of the sampled frames of each segment (flat frames left out)."""
    fps = timeline.canvas.fps
    times = _sample_times(timeline)
    frames = sorted({round(t * fps) for seg in times for t in seg})
    select = "+".join(f"eq(n\\,{n})" for n in frames)
    with tempfile.TemporaryDirectory() as tmp:
        run_ffmpeg(
            ["-i", str(video), "-vf", f"select={select},scale=270:480", "-fps_mode", "passthrough",
             "-an", str(Path(tmp) / "f_%04d.png")],
        )  # fmt: skip
        by_frame = {}
        for n, png in zip(frames, sorted(Path(tmp).glob("f_*.png")), strict=False):
            with Image.open(png) as img:
                grey = img.convert("L")
                if float(np.asarray(grey).std()) >= MIN_FRAME_STD:
                    by_frame[n] = imagehash.phash(grey)
    return [[by_frame[round(t * fps)] for t in seg if round(t * fps) in by_frame] for seg in times]


def hash_repeats(
    hashes: list[list[imagehash.ImageHash]], keys: list[str]
) -> list[tuple[int, int, int]]:
    """(i, j, distance) for segments of different files whose closest frames look the same."""
    found = []
    for i, a in enumerate(hashes):
        for j in range(i + 1, len(hashes)):
            if not a or not hashes[j] or keys[i] == keys[j]:
                continue
            distance = min(x - y for x in a for y in hashes[j])
            if distance <= HASH_MAX_DISTANCE:
                found.append((i, j, int(distance)))
    return found


def find_repeats(video: Path, timeline: Timeline, base_dir: Path | None = None) -> list[Repeat]:
    repeats = timeline_repeats(timeline, base_dir)
    seen = {(r.first, r.second) for r in repeats}
    for i, j, distance in hash_repeats(
        segment_hashes(video, timeline), source_keys(timeline, base_dir)
    ):
        if (i, j) not in seen:
            repeats.append(Repeat(i, j, f"frames look the same (hash distance {distance})"))
    return sorted(repeats, key=lambda r: (r.first, r.second))


def repeats_item(repeats: list[Repeat], timeline: Timeline) -> QAItem:
    segs = timeline.tracks.video
    detail = "; ".join(
        f"{segs[r.first].start:.2f} s and {segs[r.second].start:.2f} s: {r.evidence}"
        for r in repeats
    )
    return QAItem(
        check="repeated_footage",
        passed=not repeats,
        detail=detail or f"{len(segs)} segments, no footage repeated",
        timestamp=segs[repeats[0].second].start if repeats else None,
    )
