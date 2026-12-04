"""Generate placeholder music + SFX for fixtures (run once; outputs are committed).

    uv run python fixtures/generate_placeholder_audio.py

Replace fixtures/music/placeholder_upbeat.m4a with a real royalty-free track any time:
timelines only reference the path.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import numpy as np
import soundfile
from scipy.signal import butter, sosfilt

from adforge.utils.ffmpeg import run_ffmpeg

SR = 48000
BPM = 120
BEAT = 60 / BPM
HERE = Path(__file__).resolve().parent
RNG = np.random.default_rng(7)  # fixed seed: same files every run

# Am – F – C – G, one bar (4 beats = 2 s) each
CHORDS = [
    (220.00, 261.63, 329.63),
    (174.61, 220.00, 261.63),
    (196.00, 261.63, 329.63),
    (196.00, 246.94, 293.66),
]


def _t(seconds: float) -> np.ndarray:
    return np.arange(int(seconds * SR)) / SR


def _pad(freqs: tuple[float, ...], seconds: float) -> np.ndarray:
    t = _t(seconds)
    tone = sum(
        np.sin(2 * np.pi * f * h * t) / h for f in freqs for h in (1, 2, 3)
    )  # soft saw-ish timbre
    env = np.minimum(1, t / 0.08) * np.minimum(1, (seconds - t) / 0.15)
    return tone * env / (len(freqs) * 2)


def _kick() -> np.ndarray:
    t = _t(0.35)
    freq = 50 + 90 * np.exp(-t * 35)
    return np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 9)


def _hat() -> np.ndarray:
    t = _t(0.06)
    sos = butter(4, 7000, "highpass", fs=SR, output="sos")
    return sosfilt(sos, RNG.standard_normal(t.size)) * np.exp(-t * 70) * 0.35


def _bass(freq: float, seconds: float) -> np.ndarray:
    t = _t(seconds)
    return np.sin(2 * np.pi * freq * t) * np.exp(-t * 3) * np.minimum(1, t / 0.01)


def _place(track: np.ndarray, sound: np.ndarray, at: float, gain: float = 1.0) -> None:
    start = int(at * SR)
    end = min(start + sound.size, track.size)
    track[start:end] += sound[: end - start] * gain


def make_music(seconds: float = 60.0) -> np.ndarray:
    left = np.zeros(int(seconds * SR))
    right = np.zeros_like(left)
    bar = 4 * BEAT
    kick, hat = _kick(), _hat()
    for b in range(int(seconds / bar)):
        chord = CHORDS[b % len(CHORDS)]
        pad = _pad(chord, bar)
        _place(left, pad, b * bar, 0.5)
        _place(right, pad, b * bar, 0.5)
        for beat in range(4):
            at = b * bar + beat * BEAT
            for ch in (left, right):
                _place(ch, kick, at, 0.9)
                _place(ch, _bass(chord[0] / 2, BEAT / 2), at + BEAT / 2, 0.45)
            _place(left, hat, at + BEAT / 2, 0.8)  # off-beat hats, slightly left
            _place(right, hat, at + BEAT / 2, 0.5)
    stereo = np.stack([left, right], axis=1)
    fade = np.minimum(1, np.minimum(_t(seconds) / 0.05, (seconds - _t(seconds)) / 0.05))
    stereo *= fade[:, None]
    return stereo / np.max(np.abs(stereo)) * 0.7  # peak about -3 dBFS


def make_whoosh(seconds: float = 0.5) -> np.ndarray:
    t = _t(seconds)
    noise = RNG.standard_normal(t.size)
    low = sosfilt(butter(2, 800, "lowpass", fs=SR, output="sos"), noise)
    high = sosfilt(butter(2, [1500, 5000], "bandpass", fs=SR, output="sos"), noise)
    sweep = t / seconds  # brighter as it rises
    env = np.sin(np.pi * t / seconds) ** 2
    mono = (low * (1 - sweep) + high * sweep) * env
    return np.stack([mono, mono], axis=1) / np.max(np.abs(mono)) * 0.6


def make_pop(seconds: float = 0.15) -> np.ndarray:
    t = _t(seconds)
    freq = 300 + 600 * np.exp(-t * 40)
    mono = np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 30) * np.minimum(1, t / 0.002)
    return np.stack([mono, mono], axis=1) * 0.6


def main() -> None:
    (HERE / "music").mkdir(exist_ok=True)
    (HERE / "sfx").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "music.wav"
        soundfile.write(wav, make_music(), SR, subtype="PCM_16")
        out = HERE / "music" / "placeholder_upbeat.m4a"
        run_ffmpeg(["-i", str(wav), "-c:a", "aac", "-b:a", "160k", "-map_metadata", "-1",
                    "-fflags", "+bitexact", "-flags:a", "+bitexact", str(out)])  # fmt: skip
        print(out)
    for name, audio in (("whoosh", make_whoosh()), ("pop", make_pop())):
        path = HERE / "sfx" / f"{name}.wav"
        soundfile.write(path, audio, SR, subtype="PCM_16")
        print(path)


if __name__ == "__main__":
    main()
