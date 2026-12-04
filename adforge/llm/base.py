"""The LLMClient interface every adapter implements."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


class LLMError(RuntimeError):
    """The model could not be reached, refused, or returned no usable answer."""


@dataclass(frozen=True)
class LLMResult:
    text: str  # the JSON answer as text; the caller validates it with pydantic
    model: str
    usage: dict[str, Any] = field(default_factory=dict)  # token counts, for run.log


class LLMClient(Protocol):
    name: str

    def generate(
        self, system: str, messages: list[dict[str, Any]], schema: dict[str, Any]
    ) -> LLMResult:
        """Return one JSON answer that matches `schema` (a pydantic JSON schema)."""
        ...
