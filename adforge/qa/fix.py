"""Auto-fix what can be fixed safely, re-render once, check again; otherwise needs_attention."""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

from adforge.models.profile import StyleProfile
from adforge.models.qa import QAReport
from adforge.models.timeline import Timeline
from adforge.qa.run import run_qa
from adforge.render.audio import normalize_loudness
from adforge.render.video import BITEXACT_FLAGS
from adforge.transcribe.base import Transcriber
from adforge.utils.ffmpeg import append_run_log, run_ffmpeg

AUDIO_CHECKS = {"loudness", "true_peak"}

# Given the failed report, re-render the video in place and return the new timeline (or None).
Rebuild = Callable[[QAReport], Timeline | None]


def renormalize_audio(video: Path, log_path: Path | None = None) -> None:
    """Two-pass loudnorm of the video's own audio; the video stream is copied untouched."""
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        raw, fixed, out = work / "raw.wav", work / "fixed.wav", work / f"out{video.suffix}"
        run_ffmpeg(["-i", str(video), "-vn", "-ar", "48000", "-c:a", "pcm_f32le", str(raw)],
                   log_path)  # fmt: skip
        normalize_loudness(raw, fixed, log_path)
        run_ffmpeg(
            ["-i", str(video), "-i", str(fixed), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
             "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart",
             *BITEXACT_FLAGS, "-map_metadata", "-1", str(out)],
            log_path,
        )  # fmt: skip
        shutil.move(out, video)


def qa_with_fixes(
    video: Path,
    timeline: Timeline | None = None,
    base_dir: Path | None = None,
    transcriber: Transcriber | None = None,
    log_path: Path | None = None,
    rebuild: Rebuild | None = None,
    profile: StyleProfile | None = None,
) -> QAReport:
    report = run_qa(video, timeline, base_dir, transcriber, log_path, profile)
    if report.passed:
        return report
    failed = {i.check for i in report.critical_failures}
    fixes: list[str] = []
    if "repeated_footage" in failed and rebuild is not None:
        new_timeline = rebuild(report)
        if new_timeline is not None:
            timeline = new_timeline
            fixes.append("re-picked the hook clip that repeated body footage and re-rendered")
    if failed & AUDIO_CHECKS:
        renormalize_audio(video, log_path)
        fixes.append("re-normalized the audio to -14 LUFS (video stream untouched)")
    if not fixes:
        return report
    append_run_log(log_path, f"qa fix {video.name}: {'; '.join(fixes)}")
    again = run_qa(video, timeline, base_dir, transcriber, log_path, profile)
    again.fixes = fixes
    again.status = "fixed" if again.passed else "needs_attention"
    return again
