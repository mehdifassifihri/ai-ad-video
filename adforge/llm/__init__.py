"""LLM clients behind one interface (CLAUDE.md rule 2): Anthropic for real runs, fake for tests."""

from adforge.llm.base import LLMClient, LLMError, LLMResult

__all__ = ["LLMClient", "LLMError", "LLMResult"]
