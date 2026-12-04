"""VideoProvider interface: a plan's shot list → the clips the edit agent may use."""

from __future__ import annotations

from typing import Protocol

from adforge.models.library import ClipLibrary
from adforge.models.plan import Plan


class VideoProvider(Protocol):
    name: str

    def clips_for(self, plan: Plan) -> ClipLibrary:
        """Return a clip library covering the plan's shots (selected or generated)."""
        ...
