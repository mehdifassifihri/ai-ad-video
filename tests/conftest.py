"""Shared helpers: synthetic clips and timelines built in tmp_path (no fixture media needed)."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from adforge.utils.ffmpeg import run_ffmpeg


@pytest.fixture(autouse=True)
def _isolated_memory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never read or write the real memory.sqlite or exports/."""
    monkeypatch.setenv("ADFORGE_MEMORY_DB", str(tmp_path / "memory.sqlite"))
    monkeypatch.setenv("ADFORGE_EXPORTS_DIR", str(tmp_path / "exports"))


@pytest.fixture
def make_clip(tmp_path: Path) -> Callable[..., Path]:
    """Create a solid-color (or test-pattern) H.264 clip and return its path."""

    def _make(
        name: str,
        color: str = "red",
        duration: float = 3.0,
        size: str = "1080x1920",
        pattern: bool = False,
    ) -> Path:
        out = tmp_path / f"{name}.mp4"
        src = f"testsrc2=size={size}:rate=30" if pattern else f"color=c={color}:size={size}:rate=30"
        run_ffmpeg(
            [
                "-f",
                "lavfi",
                "-i",
                f"{src}:duration={duration}",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                str(out),
            ]
        )
        return out

    return _make


@pytest.fixture
def make_tone(tmp_path: Path) -> Callable[[float], Path]:
    def _make(duration: float) -> Path:
        out = tmp_path / "vo.wav"
        tone = f"sine=frequency=440:sample_rate=44100:duration={duration}"
        run_ffmpeg(["-f", "lavfi", "-i", tone, str(out)])
        return out

    return _make


@pytest.fixture
def write_timeline(tmp_path: Path) -> Callable[[dict[str, Any]], Path]:
    def _write(data: dict[str, Any], name: str = "timeline.json") -> Path:
        path = tmp_path / name
        path.write_text(json.dumps(data))
        return path

    return _write


def frame_rgb(video: Path, frame: int, tmp_path: Path) -> tuple[int, int, int]:
    """Average RGB color of one frame of `video`."""
    png = tmp_path / f"frame_{frame}.png"
    run_ffmpeg(
        [
            "-i",
            str(video),
            "-vf",
            f"select=eq(n\\,{frame}),scale=8:8",
            "-fps_mode",
            "passthrough",
            "-frames:v",
            "1",
            str(png),
        ]
    )
    with Image.open(png) as img:
        return img.convert("RGB").resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
