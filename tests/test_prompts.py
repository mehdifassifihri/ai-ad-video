import re

import pytest

from adforge.editor.agent import build_prompt
from adforge.prompts import PromptError, load_prompt
from tests.editor_helpers import sample_context


def test_edit_prompt_renders_every_input() -> None:
    prompt = build_prompt(sample_context(), corrections=["Never open on a gym shot"])
    assert prompt.version == "1"
    assert not re.search(r"\$[a-z_]+", prompt.system + prompt.user)  # nothing left unfilled
    assert "10 | 2.76-" in prompt.user and "Stride" in prompt.user  # indexed transcript
    assert "product_shoes_on_grass_with_bottle" in prompt.user
    assert '"Stride One"' in prompt.user
    assert "Never open on a gym shot" in prompt.user
    assert "between 0.8 s and 3.0 s" in prompt.system  # pacing from the profile


def test_missing_placeholder_is_an_error() -> None:
    with pytest.raises(PromptError, match=r"\$avg_shot_s"):
        load_prompt("edit_agent")


def test_unknown_prompt() -> None:
    with pytest.raises(PromptError, match="not found"):
        load_prompt("nope")


def test_planner_prompt_renders() -> None:
    from adforge.models.library import load_library
    from adforge.planner.planner import build_prompt
    from tests.planner_helpers import brief

    prompt = build_prompt(brief(), load_library())
    assert not re.search(r"\$[a-z_]+", prompt.system + prompt.user)
    assert "between 57 and 75 words" in prompt.system
    assert "Tap the link and get yours today" in prompt.system + prompt.user
    assert "treadmill" in prompt.system  # footage tags from the library
