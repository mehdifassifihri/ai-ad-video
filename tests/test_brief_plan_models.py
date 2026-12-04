import pytest
from pydantic import ValidationError

from adforge.models.brief import Brief
from adforge.models.plan import Plan, spoken_seconds, word_count
from tests.planner_helpers import brief, good_plan


def test_fixture_briefs_load() -> None:
    b = brief()
    assert b.format == "vo_broll" and b.target_length_s == 30


@pytest.mark.parametrize(
    ("change", "expected"),
    [({"format": "tiktok"}, "format"), ({"target_length_s": 75}, "less than or equal to 60")],
)
def test_bad_brief_is_rejected(change: dict, expected: str) -> None:
    data = {**brief().model_dump(), **change}
    with pytest.raises(ValidationError, match=expected):
        Brief.model_validate(data)


def test_word_count_and_speed() -> None:
    assert word_count("You'll love Stride One, no doubt!") == 6
    assert word_count("well-made shoes") == 2
    assert spoken_seconds("one two three four five") == pytest.approx(2.0)


def test_plan_needs_five_hooks() -> None:
    data = good_plan()
    data["hooks"] = data["hooks"][:4]
    with pytest.raises(ValidationError, match="at least 5"):
        Plan.model_validate(data)
