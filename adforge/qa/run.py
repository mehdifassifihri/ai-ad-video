"""Run every QA check on one rendered ad → QAReport."""

from __future__ import annotations

from pathlib import Path

from adforge.models.profile import StyleProfile
from adforge.models.qa import QAItem, QAReport
from adforge.models.timeline import Timeline
from adforge.qa.captions import KINETIC_CHECKS, check_captions_match, check_kinetic, check_safe_zone
from adforge.qa.media import check_duration, check_format, check_loudness
from adforge.qa.repeats import find_repeats, repeats_item
from adforge.transcribe.base import Transcriber
from adforge.utils.ffmpeg import append_run_log, probe

TIMELINE_CHECKS = ("captions_match", "caption_safe_zone", "repeated_footage", *KINETIC_CHECKS)


def run_qa(
    video: Path,
    timeline: Timeline | None = None,
    base_dir: Path | None = None,
    transcriber: Transcriber | None = None,
    log_path: Path | None = None,
    profile: StyleProfile | None = None,
) -> QAReport:
    """`base_dir` resolves the timeline's relative sources (default: the video's folder).

    `profile`: the run's rules-applied profile (captions are checked as they were drawn).
    """
    base_dir = base_dir or video.parent
    info = probe(video, log_path)
    items = [*check_loudness(video, log_path), check_duration(info, timeline), check_format(info)]
    if timeline is None:
        items += [
            QAItem(check=c, passed=True, skipped=True, detail="no timeline given")
            for c in TIMELINE_CHECKS
        ]
    else:
        if transcriber is None:
            items.append(QAItem(check="captions_match", passed=True, skipped=True,
                                detail="no transcriber"))  # fmt: skip
        else:
            items.append(check_captions_match(video, timeline, transcriber))
        items.append(check_safe_zone(timeline, profile))
        items += check_kinetic(timeline, profile)
        items.append(repeats_item(find_repeats(video, timeline, base_dir), timeline))
    report = QAReport(video=video.name, items=items)
    report.status = "passed" if report.passed else "needs_attention"
    failed = ", ".join(report.failed_checks()) or "none"
    append_run_log(log_path, f"qa {video.name}: {report.status} (failed: {failed})")
    return report
