"""Caption checks: do the on-screen words match what is heard, and do they stay in the safe zone."""

from __future__ import annotations

import difflib
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from adforge.models.profile import StyleProfile
from adforge.models.qa import QAItem
from adforge.models.timeline import Canvas, CaptionWord, Timeline
from adforge.models.transcript import Word
from adforge.render.captions import SAFE_BOTTOM_PX, SAFE_TOP_PX, write_ass
from adforge.render.pipeline import caption_profile
from adforge.transcribe.base import Transcriber, spoken_token
from adforge.utils.ffmpeg import run_ffmpeg

SAMPLE_FPS = 2
INK_COLUMNS = 270  # frames are squeezed horizontally only, so row positions stay exact
INK_THRESHOLD = 6  # grey levels away from the background


@dataclass(frozen=True)
class Mismatch:
    at: float
    caption: str
    heard: str

    def describe(self) -> str:
        return f"{self.at:.2f} s: caption '{self.caption}' but heard '{self.heard}'"


def caption_mismatches(heard: list[Word], captions: list[CaptionWord]) -> list[Mismatch]:
    """Word-by-word diff; a stretch that only differs in spacing ("feather light") is fine."""
    h_tokens = [spoken_token(w.word) for w in heard]
    c_tokens = [spoken_token(c.word) for c in captions]
    matcher = difflib.SequenceMatcher(a=h_tokens, b=c_tokens, autojunk=False)
    found = []
    for tag, h0, h1, c0, c1 in matcher.get_opcodes():
        if tag == "equal" or "".join(h_tokens[h0:h1]) == "".join(c_tokens[c0:c1]):
            continue
        at = captions[c0].start if c0 < len(captions) else heard[h0].start
        found.append(
            Mismatch(
                at=round(at, 2),
                caption=" ".join(c.word for c in captions[c0:c1]) or "(nothing)",
                heard=" ".join(w.word for w in heard[h0:h1]) or "(nothing)",
            )
        )
    return found


def check_captions_match(video: Path, timeline: Timeline, transcriber: Transcriber) -> QAItem:
    captions = timeline.tracks.captions
    if not captions:
        return QAItem(check="captions_match", passed=True, skipped=True, detail="no captions")
    heard = transcriber.transcribe(video).words
    found = caption_mismatches(heard, captions)
    return QAItem(
        check="captions_match",
        passed=not found,
        detail="; ".join(m.describe() for m in found[:5])
        + (f" (+{len(found) - 5} more)" if len(found) > 5 else "")
        or f"all {len(captions)} caption words heard",
        timestamp=found[0].at if found else None,
    )


@dataclass(frozen=True)
class InkFrame:
    at: float
    top: int
    bottom: int


def caption_ink(ass: Path, fonts_dir: Path, duration: float, canvas: Canvas) -> list[InkFrame]:
    """Draw the captions alone (libass) on a grey canvas and find the rows that have ink."""
    w, h = INK_COLUMNS, canvas.height
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        shutil.copy2(ass, work / "c.ass")
        shutil.copytree(fonts_dir, work / "fonts")
        run_ffmpeg(
            ["-f", "lavfi",
             "-i", f"color=c=gray:s={canvas.width}x{h}:r={SAMPLE_FPS}:d={duration:.3f}",
             "-vf", f"subtitles=filename=c.ass:fontsdir=fonts,scale={w}:{h}:flags=area,format=gray",
             "-f", "rawvideo", "ink.raw"],
            cwd=work,
        )  # fmt: skip
        frames = np.fromfile(work / "ink.raw", dtype=np.uint8).reshape(-1, h, w)
    found = []
    for k, frame in enumerate(frames):
        background = int(np.median(frame))
        rows = np.flatnonzero((np.abs(frame.astype(int) - background) > INK_THRESHOLD).any(axis=1))
        if rows.size:
            found.append(InkFrame(at=k / SAMPLE_FPS, top=int(rows[0]), bottom=int(rows[-1])))
    return found


def safe_zone_item(ink: list[InkFrame], canvas: Canvas) -> QAItem:
    limit_top, limit_bottom = SAFE_TOP_PX, canvas.height - SAFE_BOTTOM_PX
    bad = [f for f in ink if f.top < limit_top or f.bottom > limit_bottom]
    if not ink:
        return QAItem(check="caption_safe_zone", passed=True, skipped=True, detail="no caption ink")
    top, bottom = min(f.top for f in ink), max(f.bottom for f in ink)
    span = f"captions drawn at y={top}..{bottom} px (safe zone {limit_top}..{limit_bottom})"
    return QAItem(
        check="caption_safe_zone",
        passed=not bad,
        detail=span + (f"; outside at {bad[0].at:.1f} s" if bad else ""),
        timestamp=bad[0].at if bad else None,
    )


def check_safe_zone(timeline: Timeline, profile: StyleProfile | None = None) -> QAItem:
    captions = timeline.tracks.captions
    if not captions:
        return QAItem(check="caption_safe_zone", passed=True, skipped=True, detail="no captions")
    profile = caption_profile(timeline, profile)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "fonts").mkdir()
        shutil.copy2(profile.captions.font_path, work / "fonts" / profile.captions.font_file)
        ass = write_ass(captions, profile.captions, timeline.canvas, work / "captions.ass")
        ink = caption_ink(ass, work / "fonts", timeline.duration, timeline.canvas)
    return safe_zone_item(ink, timeline.canvas)
