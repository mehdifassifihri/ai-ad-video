"""QA data contracts: loudness measurement, one QAItem per check, QAReport per video."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

TARGET_LUFS = -14.0
LUFS_TOLERANCE = 1.0
MAX_TRUE_PEAK_DBTP = -1.0


class LoudnessReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    integrated_lufs: float
    true_peak_dbtp: float

    @property
    def loudness_ok(self) -> bool:
        return abs(self.integrated_lufs - TARGET_LUFS) <= LUFS_TOLERANCE

    @property
    def peak_ok(self) -> bool:
        return self.true_peak_dbtp <= MAX_TRUE_PEAK_DBTP

    @property
    def passed(self) -> bool:
        return self.loudness_ok and self.peak_ok

    def problems(self) -> list[str]:
        issues = []
        if not self.loudness_ok:
            issues.append(
                f"loudness {self.integrated_lufs:.1f} LUFS is outside "
                f"{TARGET_LUFS:g} ±{LUFS_TOLERANCE:g}"
            )
        if not self.peak_ok:
            issues.append(
                f"true peak {self.true_peak_dbtp:.1f} dBTP is above {MAX_TRUE_PEAK_DBTP:g} dBTP"
            )
        return issues


CheckName = Literal[
    "loudness", "true_peak", "duration", "format",
    "captions_match", "caption_safe_zone", "repeated_footage",
    "caption_min_size", "phrase_duration", "phrase_overlap",
]  # fmt: skip
Status = Literal["passed", "fixed", "needs_attention"]
STATUS_ORDER: dict[str, int] = {"passed": 0, "fixed": 1, "needs_attention": 2}


class QAItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    check: CheckName
    passed: bool
    severity: Literal["critical", "warning"] = "critical"
    detail: str = ""
    timestamp: float | None = None  # seconds into the video, when the problem has a place
    skipped: bool = False  # the check could not run (e.g. no timeline given)


class QAReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    video: str
    items: list[QAItem] = Field(default_factory=list)
    status: Status = "passed"
    fixes: list[str] = Field(default_factory=list)

    @property
    def critical_failures(self) -> list[QAItem]:
        return [i for i in self.items if not i.passed and i.severity == "critical"]

    @property
    def passed(self) -> bool:
        return not self.critical_failures

    def failed_checks(self) -> list[str]:
        return sorted({i.check for i in self.items if not i.passed})


class RunQAReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Status = "passed"
    variants: dict[str, QAReport] = Field(default_factory=dict)

    def add(self, name: str, report: QAReport) -> None:
        self.variants[name] = report
        self.status = max((r.status for r in self.variants.values()), key=lambda s: STATUS_ORDER[s])


def dump_report(report: BaseModel, path: Path) -> None:
    path.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
