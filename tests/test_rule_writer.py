import json

import pytest

from adforge.llm.fake import FakeLLMClient
from adforge.memory.writer import RuleError, build_prompt, propose_rule
from adforge.models.profile import load_profile
from tests.planner_helpers import brief

PROFILE = load_profile("vo_broll")


def _proposal(**changes) -> str:
    data = {
        "rule_text": "Captions use a larger font, about 20 % bigger.",
        "scope": "format",
        "scope_value": "vo_broll",
        "applies_to": ["style"],
        "style_changes": [{"field": "captions.font_size", "value": 104}],
    }
    data.update(changes)
    return json.dumps(data)


def test_prompt_shows_note_values_and_allowed_fields() -> None:
    prompt = build_prompt("captions too small", brief(), PROFILE, hook="Heavy shoes?")
    assert prompt.name == "rule_writer" and prompt.version == "1"
    assert "captions too small" in prompt.user and "- captions.font_size: 86" in prompt.user
    assert "  - captions.center_y" in prompt.system


def test_captions_too_small_becomes_a_style_rule() -> None:
    llm = FakeLLMClient([_proposal()])
    proposal, attempts = propose_rule(llm, "captions too small", brief(), PROFILE)
    rule = proposal.to_rule(source_run="r1")
    assert rule.style_changes == {"captions.font_size": 104} and rule.applies_to == ["style"]
    assert (rule.scope, rule.scope_value, rule.source_run) == ("format", "vo_broll", "r1")
    assert len(attempts) == 1


def test_bad_field_is_retried_with_the_problem() -> None:
    bad = _proposal(style_changes=[{"field": "captions.font_file", "value": "Big.ttf"}])
    llm = FakeLLMClient([bad, _proposal()])
    proposal, attempts = propose_rule(llm, "captions too small", brief(), PROFILE)
    assert proposal.changes() == {"captions.font_size": 104}
    assert "cannot change captions.font_file" in attempts[0].problems[0]
    assert "cannot change captions.font_file" in llm.requests[1]["messages"][0]["content"]


def test_wrong_scope_value_and_unsafe_change_fail_after_retry() -> None:
    unsafe = _proposal(scope_value="ai_ugc",
                       style_changes=[{"field": "captions.center_y", "value": 1800}])  # fmt: skip
    with pytest.raises(RuleError) as info:
        propose_rule(FakeLLMClient([unsafe, unsafe]), "move captions down", brief(), PROFILE)
    problems = " ".join(info.value.problems)
    assert "needs scope_value 'vo_broll'" in problems and "250..1520" in problems
