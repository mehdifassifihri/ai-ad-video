"""Test overlay renderer: FFmpeg fills each line's box (no Node, no fonts, deterministic)."""

from __future__ import annotations

from pathlib import Path

from adforge.render.kinetic import OverlayProps
from adforge.render.overlay.base import OVERLAY_PIX_FMT
from adforge.utils.ffmpeg import run_ffmpeg


class FakeOverlay:
    name = "fake"

    def render(
        self, props: OverlayProps, props_path: Path, out: Path, log_path: Path | None = None
    ) -> Path:
        boxes = [
            f"drawbox=x={round(ln.x)}:y={round(ln.top)}:w={max(1, round(ln.width))}"
            f":h={max(1, round(ln.height))}:color=white@1:t=fill:replace=1"
            f":enable='between(n,{p.from_frame},{p.to_frame - 1})'"
            for p in props.phrases
            for ln in p.lines
        ]
        duration = props.duration_frames / props.fps
        graph = ",".join([f"format={OVERLAY_PIX_FMT}", *boxes]) if boxes else "null"
        run_ffmpeg(
            ["-f", "lavfi",
             "-i", f"color=c=black@0.0:s={props.width}x{props.height}:r={props.fps}"
                   f":d={duration:.6f},format=rgba",
             "-vf", graph, "-frames:v", str(props.duration_frames),
             "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", OVERLAY_PIX_FMT,
             str(out)],
            log_path,
        )  # fmt: skip
        return out
