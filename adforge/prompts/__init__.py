"""Versioned LLM prompts, loaded at runtime from adforge/prompts/<name>.md (CLAUDE.md rule 3).

File layout:
    version: <n>
    <system prompt>
    <!-- user -->
    <user message template>

Placeholders use string.Template syntax ($name) so JSON braces need no escaping.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from string import Template

PROMPTS_DIR = Path(__file__).resolve().parent
USER_MARKER = "<!-- user -->"


class PromptError(ValueError):
    """A prompt file is missing, malformed, or a placeholder was not filled."""


@dataclass(frozen=True)
class Prompt:
    name: str
    version: str
    system: str
    user: str


def _fill(text: str, values: dict[str, object], name: str) -> str:
    template = Template(text)
    missing = sorted(set(template.get_identifiers()) - values.keys())
    if missing:
        raise PromptError(f"prompt '{name}': no value for {', '.join('$' + m for m in missing)}")
    return template.substitute({k: str(v) for k, v in values.items()})


def load_prompt(name: str, **values: object) -> Prompt:
    path = PROMPTS_DIR / f"{name}.md"
    if not path.is_file():
        raise PromptError(f"prompt not found: {path}")
    raw = path.read_text(encoding="utf-8")
    match = re.match(r"version:\s*(\S+)\s*\n", raw)
    if not match:
        raise PromptError(f"prompt '{name}' must start with a 'version: <n>' line")
    body = raw[match.end() :]
    if USER_MARKER not in body:
        raise PromptError(f"prompt '{name}' needs a '{USER_MARKER}' line before the user part")
    system, user = body.split(USER_MARKER, 1)
    return Prompt(
        name=name,
        version=match.group(1),
        system=_fill(system, values, name).strip(),
        user=_fill(user, values, name).strip(),
    )


def load_fragment(name: str, **values: object) -> str:
    """A prompt section with no user part (e.g. edit_agent_kinetic.md), placeholders filled."""
    path = PROMPTS_DIR / f"{name}.md"
    if not path.is_file():
        raise PromptError(f"prompt not found: {path}")
    raw = path.read_text(encoding="utf-8")
    match = re.match(r"version:\s*(\S+)\s*\n", raw)
    if not match:
        raise PromptError(f"prompt '{name}' must start with a 'version: <n>' line")
    return _fill(raw[match.end() :], values, name).strip()
