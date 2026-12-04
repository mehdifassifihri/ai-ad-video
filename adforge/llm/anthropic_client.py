"""Claude via the official Anthropic SDK.

Credentials resolve the SDK's usual way: ANTHROPIC_API_KEY (e.g. from .env) or an
`ant auth login` profile. Only the CLI uses this client; tests use FakeLLMClient.
"""

from __future__ import annotations

from typing import Any

import anthropic

from adforge.llm.base import LLMError, LLMResult

DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "medium"
MAX_TOKENS = 16000
FALLBACK_BETA = "server-side-fallback-2026-07-01"

SIGN_IN_HINT = (
    "No Claude credentials found. Run `ant auth login` (install: brew install anthropics/tap/ant) "
    "or put ANTHROPIC_API_KEY=... in .env"
)


def build_request(
    model: str,
    effort: str,
    system: str,
    messages: list[dict[str, Any]],
    schema: dict[str, Any],
) -> dict[str, Any]:
    """Keyword arguments for `client.beta.messages.create` (pure, so it is unit-tested)."""
    return {
        "model": model,
        "max_tokens": MAX_TOKENS,
        "system": system,
        "messages": messages,
        "thinking": {"type": "adaptive"},
        "output_config": {
            "effort": effort,
            "format": {"type": "json_schema", "schema": anthropic.transform_schema(schema)},
        },
        # if a safety classifier declines, the API retries on a fallback model in the same call
        "betas": [FALLBACK_BETA],
        "fallbacks": "default",
    }


def extract_text(response: Any) -> str:
    if response.stop_reason == "refusal":
        details = getattr(response, "stop_details", None)
        category = getattr(details, "category", None) if details else None
        raise LLMError(f"the model declined the request (category: {category or 'unknown'})")
    if response.stop_reason == "max_tokens":
        raise LLMError(f"the answer was cut off at max_tokens={MAX_TOKENS}")
    text = "".join(b.text for b in response.content if b.type == "text")
    if not text.strip():
        raise LLMError(f"the model returned no text (stop_reason={response.stop_reason})")
    return text


class AnthropicClient:
    name = "anthropic"

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        effort: str = DEFAULT_EFFORT,
        client: Any | None = None,
    ) -> None:
        self.model = model
        self.effort = effort
        self._client = client

    def _sdk(self) -> Any:
        if self._client is None:
            self._client = anthropic.Anthropic()
        return self._client

    def generate(
        self, system: str, messages: list[dict[str, Any]], schema: dict[str, Any]
    ) -> LLMResult:
        kwargs = build_request(self.model, self.effort, system, messages, schema)
        try:
            response = self._sdk().beta.messages.create(**kwargs)
        except TypeError as exc:  # the SDK's "Could not resolve authentication method"
            if "authentication" not in str(exc):
                raise
            raise LLMError(SIGN_IN_HINT) from exc
        except anthropic.AuthenticationError as exc:
            raise LLMError(f"Claude rejected the credentials. {SIGN_IN_HINT}") from exc
        except anthropic.PermissionDeniedError as exc:
            raise LLMError(f"permission denied: {exc.message}") from exc
        except anthropic.NotFoundError as exc:
            raise LLMError(f"model '{self.model}' not found: {exc.message}") from exc
        except anthropic.RateLimitError as exc:
            raise LLMError("rate limited by the Claude API, even after retries") from exc
        except anthropic.BadRequestError as exc:
            raise LLMError(f"bad request: {exc.message}") from exc
        except anthropic.APIStatusError as exc:
            raise LLMError(f"Claude API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError("could not reach the Claude API (network?)") from exc

        usage = response.usage
        return LLMResult(
            text=extract_text(response),
            model=response.model,
            usage={
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "request_id": getattr(response, "_request_id", None),
            },
        )
