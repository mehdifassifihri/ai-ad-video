"""MusicProvider interface: a mood → a music track."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol


class MusicProvider(Protocol):
    name: str

    def pick(self, mood: str) -> Path:
        """Return the path of a track matching `mood`."""
        ...
