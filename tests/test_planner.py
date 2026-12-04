import pytest

from adforge.llm.fake import FakeLLMClient
from adforge.models.plan import Plan
from adforge.planner.checks import check_plan, word_budget
from adforge.planner.planner import PlanError, run_planner
from adforge.planner.report import plan_report
from tests.planner_helpers import brief, good_plan


def _problems(data: dict) -> list[str]:
    return check_plan(Plan.model_validate(data), brief())


def test_good_plan_passes() -> None:
    assert _problems(good_plan()) == []


def test_word_budget() -> None:
    assert word_budget(30) == (57, 75)
    assert word_budget(20) == (38, 50)


def _with(edit) -> dict:
    data = good_plan()
    edit(data)
    return data


def _long_line(d: dict) -> None:
    d["script"].insert(6, "Built for early mornings, long weekends and every race you have " * 2)


CASES = {
    "hook too long": (
        lambda d: d["hooks"][0].update(text="Why do your legs feel so heavy after every run?"),
        "hook 0 (pain_question) has 10 words, max 8",
    ),
    "duplicate angle": (
        lambda d: d["hooks"][1].update(angle="pain_question"),
        "repeated: pain_question",
    ),
    "hook repeats first line": (
        lambda d: d["script"].__setitem__(0, "Stop running in bricks."),
        "hook 4 repeats the script's first line",
    ),
    "too long": (_long_line, "cut about"),
    "too short": (
        lambda d: d.update(script=[d["script"][2], d["script"][7]], shot_list=[
            {**d["shot_list"][2], "lines": [0]}, {**d["shot_list"][7], "lines": [1]}]),
        "add about",
    ),
    "uncovered line": (lambda d: d["shot_list"].pop(2), "script lines [2] are not covered"),
    "out of order": (
        lambda d: d["shot_list"].insert(0, d["shot_list"].pop(1)),
        "must follow the script order",
    ),
    "bad line index": (
        lambda d: d["shot_list"][3].update(lines=[99]),
        "line index [99] does not exist",
    ),
    "hints off": (
        lambda d: [s.update(duration_hint=1.0) for s in d["shot_list"]],
        "duration_hints add up to 8.0 s",
    ),
    "missing cta": (
        lambda d: d["script"].__setitem__(7, "See you out there."),
        "must be the call to action",
    ),
    "duplicate shot id": (
        lambda d: d["shot_list"][1].update(id="s1"),
        "shot ids must be unique",
    ),
}  # fmt: skip


@pytest.mark.parametrize("case", list(CASES))
def test_each_rule_is_checked(case: str) -> None:
    edit, expected = CASES[case]
    problems = _problems(_with(edit))
    assert any(expected in p for p in problems), problems


def test_cta_may_be_paraphrased() -> None:
    data = good_plan()
    data["script"][7] = "Tap the link to get yours today."
    assert _problems(data) == []


def test_report_numbers() -> None:
    report = plan_report(Plan.model_validate(good_plan()), brief())
    assert report.body_words == 59 and report.body_s == pytest.approx(23.6)
    assert [h.words for h in report.hooks] == [7, 7, 8, 6, 4]
    assert report.lines_covered == report.lines_total == 8
    assert "script lines covered 8/8" in report.lines()[-1]


def test_planner_first_try() -> None:
    import json

    fake = FakeLLMClient([json.dumps(good_plan())])
    result = run_planner(fake, brief())
    assert len(fake.requests) == 1 and result.plan.hooks[4].text == "Stop running in bricks."
    assert fake.requests[0]["schema"]["title"] == "Plan"
    assert "Stride One running shoe" in fake.requests[0]["messages"][0]["content"]


def test_planner_retry_then_fail() -> None:
    import json

    bad = json.dumps(_with(lambda d: d["hooks"][1].update(angle="pain_question")))
    fake = FakeLLMClient([bad, json.dumps(good_plan())])
    assert len(run_planner(fake, brief()).attempts) == 2
    assert "repeated: pain_question" in fake.requests[1]["messages"][0]["content"]

    with pytest.raises(PlanError, match="plan rejected"):
        run_planner(FakeLLMClient([bad, bad]), brief())
