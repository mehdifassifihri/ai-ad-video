"""Scripted LLM for tests: returns canned answers and records every request. No network."""

from __future__ import annotations

from typing import Any

from adforge.llm.base import LLMError, LLMResult


class FakeLLMClient:
    name = "fake"

    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.requests: list[dict[str, Any]] = []

    def generate(
        self, system: str, messages: list[dict[str, Any]], schema: dict[str, Any]
    ) -> LLMResult:
        self.requests.append(
            {"system": system, "messages": [dict(m) for m in messages], "schema": schema}
        )
        if not self._responses:
            raise LLMError("fake LLM ran out of scripted responses")
        return LLMResult(text=self._responses.pop(0), model="fake", usage={})
