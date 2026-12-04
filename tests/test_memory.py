import pytest

from adforge.memory.store import (
    Review,
    Rule,
    add_review,
    add_rule,
    deactivate_rule,
    latest_decisions,
    list_rules,
    matching_rules,
)
from tests.planner_helpers import brief


def test_add_list_and_switch_off() -> None:
    saved = add_rule(Rule(scope="global", rule_text="Never use discounts", applies_to=["planner"]))
    assert saved.id == 1 and saved.created_at
    assert [r.rule_text for r in list_rules()] == ["Never use discounts"]
    assert deactivate_rule(1) and not deactivate_rule(99)
    assert list_rules(active_only=True) == [] and len(list_rules()) == 1


def test_scope_matching() -> None:
    b = brief()  # vo_broll, brand Stride
    add_rule(Rule(scope="global", rule_text="g", applies_to=["planner"]))
    add_rule(Rule(scope="format", scope_value="vo_broll", rule_text="f", applies_to=["editor"]))
    add_rule(Rule(scope="format", scope_value="ai_ugc", rule_text="other format",
                  applies_to=["editor"]))  # fmt: skip
    add_rule(Rule(scope="brand", scope_value="STRIDE", rule_text="b", applies_to=["planner"]))
    add_rule(Rule(scope="brand", scope_value="Nike", rule_text="other brand",
                  applies_to=["planner"]))  # fmt: skip
    off = add_rule(Rule(scope="global", rule_text="off", applies_to=["planner"]))
    deactivate_rule(off.id)
    assert [r.rule_text for r in matching_rules(b)] == ["g", "f", "b"]


def test_style_changes_round_trip() -> None:
    add_rule(Rule(scope="format", scope_value="vo_broll", rule_text="Bigger captions",
                  applies_to=["style"], style_changes={"captions.font_size": 104}))  # fmt: skip
    (rule,) = list_rules()
    assert rule.style_changes == {"captions.font_size": 104}
    assert "captions.font_size=104" in rule.describe()


def test_reviews_keep_the_latest_decision() -> None:
    add_review(Review(run="r1", variant="hook_1", decision="rejected", note="too slow"))
    add_review(Review(run="r1", variant="hook_1", decision="approved"))
    add_review(Review(run="r2", variant="hook_1", decision="rejected"))
    latest = latest_decisions("r1")
    assert list(latest) == ["hook_1"] and latest["hook_1"].decision == "approved"


def test_bad_scope_is_refused() -> None:
    with pytest.raises(ValueError):
        Rule(scope="team", rule_text="x")  # type: ignore[arg-type]
