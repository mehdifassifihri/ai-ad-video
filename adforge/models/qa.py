"""QA data contracts (the full QAReport arrives in M7)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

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
