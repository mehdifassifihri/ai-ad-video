"""CaptionOverlayRenderer: kinetic captions recipe (OverlayProps JSON) → transparent video."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from adforge.render.kinetic import OverlayProps

OVERLAY_PIX_FMT = "yuva444p10le"  # ProRes 4444 with alpha


class OverlayError(RuntimeError):
    """The caption overlay could not be rendered (e.g. Remotion is not installed)."""


class CaptionOverlayRenderer(Protocol):
    name: str

    def render(
        self, props: OverlayProps, props_path: Path, out: Path, log_path: Path | None = None
    ) -> Path:
        """Write a 1080×1920 ProRes 4444 (alpha) .mov of the captions only to `out`."""
        ...
