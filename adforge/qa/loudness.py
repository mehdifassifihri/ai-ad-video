"""Measure integrated loudness (LUFS) and true peak (dBTP) of any audio or video file."""

from __future__ import annotations

import math
import tempfile
from pathlib import Path

import numpy as np
import pyloudnorm
import soundfile
from scipy.signal import resample_poly

from adforge.models.qa import LoudnessReport
from adforge.utils.ffmpeg import run_ffmpeg

SAMPLE_RATE = 48000
OVERSAMPLE = 4  # BS.1770 true-peak estimate: 4x oversampled sample peak


def _decode(path: Path, out_wav: Path, log_path: Path | None) -> None:
    # Keep the file's own channel layout: a mono→stereo upmix lowers each channel by 3 dB,
    # which leaves LUFS unchanged but makes the true peak read 3 dB too low.
    run_ffmpeg(
        ["-i", str(path), "-vn", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_f32le", str(out_wav)],
        log_path,
    )


def true_peak_dbtp(samples: np.ndarray) -> float:
    """Peak of the 4x oversampled signal, in dB relative to full scale."""
    upsampled = resample_poly(samples, OVERSAMPLE, 1, axis=0)
    peak = float(np.max(np.abs(upsampled))) if upsampled.size else 0.0
    return 20 * math.log10(peak) if peak > 0 else -math.inf


def measure_samples(samples: np.ndarray, rate: int) -> LoudnessReport:
    lufs = pyloudnorm.Meter(rate).integrated_loudness(samples)
    return LoudnessReport(integrated_lufs=float(lufs), true_peak_dbtp=true_peak_dbtp(samples))


def measure_loudness(path: Path, log_path: Path | None = None) -> LoudnessReport:
    """Decode `path` (mp4, wav, ...) to 48 kHz, keeping its channels, and measure it."""
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "decoded.wav"
        _decode(path, wav, log_path)
        samples, rate = soundfile.read(wav, dtype="float64")
    return measure_samples(samples, rate)
