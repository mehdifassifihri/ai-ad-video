import pytest

from adforge.editor.decision import edit_decision_schema
from adforge.llm import LLMError
from adforge.llm.anthropic_client import (
    FALLBACK_BETA,
    AnthropicClient,
    build_request,
    extract_text,
)
from adforge.llm.factory import get_llm_client
from adforge.llm.fake import FakeLLMClient


def test_build_request_shape() -> None:
    req = build_request(
        "claude-opus-5-5", "medium", "sys", [{"role": "user", "content": "hi"}],
        edit_decision_schema(),
    )  # fmt: skip
    assert req["model"] == "claude-opus-5-5"
    assert req["thinking"] == {"type": "adaptive"}
    assert req["output_config"]["effort"] == "medium"
    fmt = req["output_config"]["format"]
    assert fmt["type"] == "json_schema" and "shots" in fmt["schema"]["properties"]
    assert req["betas"] == [FALLBACK_BETA] and req["fallbacks"] == "default"
    for banned in ("temperature", "top_p", "top_k", "budget_tokens"):
        assert banned not in req


class _Block:
    def __init__(self, type_: str, text: str = "") -> None:
        self.type, self.text = type_, text


class _Usage:
    input_tokens, output_tokens = 120, 40


class _Response:
    def __init__(self, stop_reason: str, content: list[_Block]) -> None:
        self.stop_reason, self.content = stop_reason, content
        self.model, self.usage, self.stop_details = "claude-opus-5-5", _Usage(), None


class _StubSDK:
    """Stands in for anthropic.Anthropic(): no network."""

    def __init__(self, response: _Response) -> None:
        self.calls: list[dict] = []
        outer = self

        class _Messages:
            def create(self, **kwargs):
                outer.calls.append(kwargs)
                return response

        class _Beta:
            messages = _Messages()

        self.beta = _Beta()


def test_anthropic_client_with_stub_sdk() -> None:
    sdk = _StubSDK(_Response("end_turn", [_Block("thinking"), _Block("text", '{"shots": []}')]))
    result = AnthropicClient(client=sdk).generate(
        "sys", [{"role": "user", "content": "x"}], edit_decision_schema()
    )
    assert result.text == '{"shots": []}'
    assert result.usage["input_tokens"] == 120
    assert sdk.calls[0]["model"] == "claude-opus-5-5"


@pytest.mark.parametrize(
    ("stop_reason", "message"), [("refusal", "declined"), ("max_tokens", "cut off")]
)
def test_bad_stop_reasons_raise(stop_reason: str, message: str) -> None:
    with pytest.raises(LLMError, match=message):
        extract_text(_Response(stop_reason, [_Block("text", "{}")]))


def test_missing_credentials_give_sign_in_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", "/nonexistent-adforge-test")

    class _NoAuth:
        class beta:  # noqa: N801 - mimics the SDK attribute
            class messages:  # noqa: N801
                @staticmethod
                def create(**_):
                    raise TypeError("Could not resolve authentication method.")

    with pytest.raises(LLMError, match="ant auth login"):
        AnthropicClient(client=_NoAuth()).generate("s", [], edit_decision_schema())


def test_fake_records_requests_and_runs_out() -> None:
    fake = FakeLLMClient(["one"])
    assert fake.generate("sys", [{"role": "user", "content": "q"}], {}).text == "one"
    assert fake.requests[0]["system"] == "sys"
    with pytest.raises(LLMError, match="ran out"):
        fake.generate("sys", [], {})


def test_factory_reads_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADFORGE_LLM", "fake")
    assert get_llm_client().name == "fake"
    monkeypatch.setenv("ADFORGE_LLM", "anthropic")
    monkeypatch.setenv("ADFORGE_LLM_MODEL", "claude-sonnet-5-5")
    client = get_llm_client()
    assert client.name == "anthropic" and client.model == "claude-sonnet-5-5"
    monkeypatch.setenv("ADFORGE_LLM", "nope")
    with pytest.raises(LLMError, match="unknown ADFORGE_LLM"):
        get_llm_client()


def test_openai_request_and_stub_sdk(monkeypatch: pytest.MonkeyPatch) -> None:
    from adforge.llm.openai_client import OpenAIClient
    from adforge.llm.openai_client import build_request as openai_request

    req = openai_request("gpt-x", "sys", [{"role": "user", "content": "q"}], edit_decision_schema())
    fmt = req["text"]["format"]
    assert fmt["type"] == "json_schema" and fmt["name"] == "EditDecision"
    assert req["instructions"] == "sys" and req["model"] == "gpt-x"

    class _Resp:
        status, output_text, model = "completed", '{"shots": []}', "gpt-x"

        class usage:  # noqa: N801
            input_tokens, output_tokens = 10, 5

    class _SDK:
        class responses:  # noqa: N801
            @staticmethod
            def create(**_):
                return _Resp()

    result = OpenAIClient("gpt-x", client=_SDK()).generate("s", [], edit_decision_schema())
    assert result.text == '{"shots": []}' and result.usage["output_tokens"] == 5

    monkeypatch.setenv("ADFORGE_LLM", "openai")
    monkeypatch.delenv("ADFORGE_LLM_MODEL", raising=False)
    monkeypatch.setattr("adforge.llm.factory.load_dotenv", lambda: None)
    with pytest.raises(LLMError, match="needs ADFORGE_LLM_MODEL"):
        get_llm_client()
    monkeypatch.setenv("ADFORGE_LLM_MODEL", "gpt-x")
    assert get_llm_client().name == "openai"


def test_openai_incomplete_raises() -> None:
    from adforge.llm.openai_client import extract_text as openai_text

    class _Resp:
        status, output_text = "incomplete", ""

        class incomplete_details:  # noqa: N801
            reason = "max_output_tokens"

    with pytest.raises(LLMError, match="max_output_tokens"):
        openai_text(_Resp())
