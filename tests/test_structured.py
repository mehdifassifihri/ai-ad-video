import pytest
from pydantic import BaseModel

from adforge.llm.fake import FakeLLMClient
from adforge.llm.structured import StructuredError, run_structured
from adforge.prompts import Prompt

PROMPT = Prompt(name="t", version="1", system="sys", user="give me n")


class Answer(BaseModel):
    n: int


def _check(a: Answer) -> list[str]:
    return [] if a.n > 0 else [f"n must be positive, got {a.n}"]


def test_accepts_first_good_answer() -> None:
    obj, attempts = run_structured(FakeLLMClient(['{"n": 3}']), PROMPT, Answer, _check)
    assert obj.n == 3 and len(attempts) == 1 and attempts[0].problems == []


def test_retry_quotes_answer_and_problems() -> None:
    fake = FakeLLMClient(['{"n": -1}', '{"n": 2}'])
    obj, attempts = run_structured(fake, PROMPT, Answer, _check)
    retry = fake.requests[1]["messages"][0]["content"]
    assert obj.n == 2 and retry.startswith("give me n")
    assert '{"n": -1}' in retry and "n must be positive, got -1" in retry


def test_validation_errors_are_problems_too() -> None:
    with pytest.raises(StructuredError) as exc:
        run_structured(FakeLLMClient(['{"n": "x"}', "nope"]), PROMPT, Answer, _check)
    assert len(exc.value.attempts) == 2
    assert "n: Input should be a valid integer" in exc.value.attempts[0].problems[0]
