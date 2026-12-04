"""OpenAI via the official `openai` SDK (Responses API), as an alternative LLMClient.

Reads OPENAI_API_KEY from the environment / .env. The model must be named explicitly
(ADFORGE_LLM_MODEL). Only the CLI uses this client; tests use FakeLLMClient.
"""

from __future__ import annotations

from typing import Any

import openai

from adforge.llm.base import LLMError, LLMResult

MAX_OUTPUT_TOKENS = 16000
KEY_HINT = "No OpenAI key found. Put OPENAI_API_KEY=... in .env (never in code or chat)."


def build_request(
    model: str, system: str, messages: list[dict[str, Any]], schema: dict[str, Any]
) -> dict[str, Any]:
    """Keyword arguments for `client.responses.create` (pure, so it is unit-tested)."""
    return {
        "model": model,
        "instructions": system,
        "input": messages,
        "max_output_tokens": MAX_OUTPUT_TOKENS,
        # non-strict: our pydantic models use defaults/ranges that strict mode does not allow;
        # the answer is validated by pydantic + post-checks anyway, with one retry
        "text": {
            "format": {
                "type": "json_schema",
                "name": schema.get("title", "answer"),
                "schema": schema,
                "strict": False,
            }
        },
    }


def extract_text(response: Any) -> str:
    if response.status == "incomplete":
        details = getattr(response, "incomplete_details", None)
        reason = getattr(details, "reason", None) if details else None
        raise LLMError(f"the answer was incomplete ({reason or 'unknown reason'})")
    text = response.output_text
    if not text.strip():
        raise LLMError(f"the model returned no text (status={response.status})")
    return text


class OpenAIClient:
    name = "openai"

    def __init__(self, model: str, client: Any | None = None) -> None:
        self.model = model
        self._client = client

    def _sdk(self) -> Any:
        if self._client is None:
            try:
                self._client = openai.OpenAI()
            except openai.OpenAIError as exc:  # raised when no key is configured
                raise LLMError(KEY_HINT) from exc
        return self._client

    def generate(
        self, system: str, messages: list[dict[str, Any]], schema: dict[str, Any]
    ) -> LLMResult:
        kwargs = build_request(self.model, system, messages, schema)
        try:
            response = self._sdk().responses.create(**kwargs)
        except openai.AuthenticationError as exc:
            raise LLMError(f"OpenAI rejected the key. {KEY_HINT}") from exc
        except openai.NotFoundError as exc:
            raise LLMError(f"model '{self.model}' not found: {exc.message}") from exc
        except openai.RateLimitError as exc:
            raise LLMError("rate limited (or out of credits) on the OpenAI API") from exc
        except openai.BadRequestError as exc:
            raise LLMError(f"bad request: {exc.message}") from exc
        except openai.APIStatusError as exc:
            raise LLMError(f"OpenAI API error {exc.status_code}: {exc.message}") from exc
        except openai.APIConnectionError as exc:
            raise LLMError("could not reach the OpenAI API (network?)") from exc

        usage = response.usage
        return LLMResult(
            text=extract_text(response),
            model=response.model,
            usage={
                "input_tokens": getattr(usage, "input_tokens", None),
                "output_tokens": getattr(usage, "output_tokens", None),
                "request_id": getattr(response, "_request_id", None),
            },
        )
