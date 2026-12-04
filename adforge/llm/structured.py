"""One LLM answer → validated pydantic object, with one retry on failure (CLAUDE.md rule 3).

Used by every agent (planner, editor). The retry is a fresh single-turn request that quotes the
failed answer and lists the problems, so no conversation history has to be replayed.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from adforge.llm.base import LLMClient
from adforge.prompts import Prompt
from adforge.utils.ffmpeg import append_run_log

T = TypeVar("T", bound=BaseModel)
MAX_ATTEMPTS = 2  # first try + one retry with the errors


@dataclass
class Attempt:
    messages: list[dict[str, Any]]
    response: str
    model: str
    usage: dict[str, Any]
    problems: list[str]


class StructuredError(RuntimeError):
    """The LLM did not produce an acceptable answer after the retry."""

    what = "answer"
    run_dir: Path | None = None  # set by the caller once the attempts are saved

    def __init__(self, problems: list[str], attempts: list[Attempt]) -> None:
        listed = "\n".join(f"- {p}" for p in problems)
        super().__init__(f"{self.what} rejected:\n{listed}")
        self.problems = problems
        self.attempts = attempts


def format_validation(exc: ValidationError) -> list[str]:
    return [
        f"{'.'.join(str(p) for p in err['loc']) or 'answer'}: "
        f"{err['msg'].removeprefix('Value error, ')}"
        for err in exc.errors()
    ]


def retry_message(user: str, previous: str, problems: list[str]) -> str:
    listed = "\n".join(f"- {p}" for p in problems)
    return (
        f"{user}\n\n## Your previous attempt\n```json\n{previous}\n```\n\n"
        f"It was rejected because:\n{listed}\n\n"
        "Fix every problem and answer with the complete corrected JSON."
    )


def run_structured(
    llm: LLMClient,
    prompt: Prompt,
    model_cls: type[T],
    check: Callable[[T], list[str]],
    error_cls: type[StructuredError] = StructuredError,
) -> tuple[T, list[Attempt]]:
    """Ask, validate with pydantic, run `check`; retry once with the problems; else raise."""
    schema = model_cls.model_json_schema()
    attempts: list[Attempt] = []
    messages: list[dict[str, Any]] = [{"role": "user", "content": prompt.user}]
    for _ in range(MAX_ATTEMPTS):
        result = llm.generate(prompt.system, messages, schema)
        obj: T | None = None
        try:
            obj = model_cls.model_validate_json(result.text)
            problems = check(obj)
        except ValidationError as exc:
            problems = format_validation(exc)
        attempts.append(Attempt(messages, result.text, result.model, result.usage, problems))
        if obj is not None and not problems:
            return obj, attempts
        messages = [{"role": "user", "content": retry_message(prompt.user, result.text, problems)}]
    raise error_cls(attempts[-1].problems, attempts)


def save_attempts(
    run_dir: Path, attempts: list[Attempt], prefix: str = "attempt", **extra: Any
) -> None:
    """Write llm/<prefix>_<n>.json (request, raw answer, model, tokens, problems)."""
    llm_dir = run_dir / "llm"
    llm_dir.mkdir(exist_ok=True)
    for n, attempt in enumerate(attempts, start=1):
        (llm_dir / f"{prefix}_{n}.json").write_text(
            json.dumps({**extra, **asdict(attempt)}, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )


def log_attempts(log: Path, attempts: list[Attempt], label: str) -> None:
    for n, a in enumerate(attempts, start=1):
        verdict = "ok" if not a.problems else f"{len(a.problems)} problem(s)"
        append_run_log(log, f"{label} attempt {n}: model={a.model} usage={a.usage} → {verdict}")
        for problem in a.problems:
            append_run_log(log, f"  - {problem}")
