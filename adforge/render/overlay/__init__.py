"""Caption overlay renderers (kinetic_stack captions). Pick with ADFORGE_OVERLAY=remotion|fake."""

from __future__ import annotations

import os

from adforge.render.overlay.base import CaptionOverlayRenderer, OverlayError

OVERLAY_ENV = "ADFORGE_OVERLAY"


def get_overlay_renderer() -> CaptionOverlayRenderer:
    name = os.environ.get(OVERLAY_ENV, "remotion").strip().lower()
    if name == "remotion":
        from adforge.render.overlay.remotion import RemotionOverlay

        return RemotionOverlay()
    if name == "fake":
        from adforge.render.overlay.fake import FakeOverlay

        return FakeOverlay()
    raise OverlayError(f"{OVERLAY_ENV}={name!r}: use 'remotion' or 'fake'")
