"""Pick the LLM adapter (anthropic | openai | fake) from ADFORGE_LLM / _MODEL / _EFFORT."""

from __future__ import annotations

import os

from dotenv import load_dotenv

from adforge.llm.anthropic_client import DEFAULT_EFFORT, DEFAULT_MODEL, AnthropicClient
from adforge.llm.base import LLMClient, LLMError
from adforge.llm.fake import FakeLLMClient


def get_llm_client() -> LLMClient:
    load_dotenv()
    provider = os.environ.get("ADFORGE_LLM", "anthropic").strip().lower()
    if provider == "anthropic":
        return AnthropicClient(
            model=os.environ.get("ADFORGE_LLM_MODEL") or DEFAULT_MODEL,
            effort=os.environ.get("ADFORGE_LLM_EFFORT") or DEFAULT_EFFORT,
        )
    if provider == "openai":
        from adforge.llm.openai_client import OpenAIClient

        model = os.environ.get("ADFORGE_LLM_MODEL")
        if not model:
            raise LLMError("ADFORGE_LLM=openai needs ADFORGE_LLM_MODEL in .env (a GPT model id)")
        return OpenAIClient(model=model)
    if provider == "fake":
        return FakeLLMClient([])
    raise LLMError(f"unknown ADFORGE_LLM '{provider}' (use 'anthropic', 'openai' or 'fake')")
