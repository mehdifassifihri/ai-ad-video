import pytest

from adforge.editor.agent import EditError, run_edit_agent
from adforge.editor.assemble import assemble_timeline, snap
from adforge.editor.checks import check_edit, product_mentions
from adforge.editor.decision import EditDecision
from adforge.editor.metrics import edit_report
from adforge.llm.fake import FakeLLMClient
from tests.editor_helpers import as_json, decision_with, good_decision, sample_context


def _problems(data: dict) -> list[str]:
    return check_edit(EditDecision.model_validate(data), sample_context())


# --- assembly ------------------------------------------------------------------------------


def test_cuts_land_on_word_starts_and_end_at_vo() -> None:
    ctx = sample_context()
    decision = EditDecision.model_validate(good_decision())
    tl = assemble_timeline(
        decision, ctx.transcript, ctx.library, ctx.profile, "assets/voiceover.wav", 12.926
    )
    words = ctx.transcript.words
    starts = [seg.start for seg in tl.tracks.video]
    assert starts[0] == 0.0
    assert starts[1:] == [snap(words[s.start_word].start) for s in decision.shots[1:]]
    assert tl.duration == pytest.approx(12.926, abs=1 / 60)
    assert tl.tracks.video[1].source == "assets/clips/product_shoes_on_grass_with_bottle.mp4"
    assert tl.tracks.video[0].zoom_to == 1.1
    assert [c.word for c in tl.tracks.captions] == [w.word for w in words]
    assert tl.tracks.audio.voiceover == "assets/voiceover.wav"


def test_product_mentions_match_multiword_and_plural() -> None:
    ctx = sample_context()
    assert product_mentions(ctx.transcript, ["Stride One", "shoe"]) == [3, 10]


# --- checks: one per rule ------------------------------------------------------------------


def test_good_decision_passes() -> None:
    assert _problems(good_decision()) == []


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"0.start_word": 1}, "shot 0 must have start_word 0"),
        ({"3.start_word": 12}, "must be greater than the previous"),
        ({"8.start_word": 99}, "does not exist"),
        ({"4.clip_id": "dancing_cat"}, "unknown clip_id 'dancing_cat'"),
        ({"3.start_word": 13}, "shorter than the minimum 0.8 s"),
        ({"2.in_point": 10.5}, "only usable up to 11.2 s"),
        ({"6.in_point": 1.0}, "before track_runner_toward_camera_low_angle's usable start"),
        ({"5.zoom_to": 1.4}, "zoom_to 1.4 exceeds 1.15"),
        ({"2.clip_id": "product_shoes_on_grass_with_bottle"}, "repeats the previous shot's clip"),
        ({"5.transition": "crossfade"}, "allows hard cuts only"),
        ({"0.clip_id": "city_woman_running_sidewalk"}, "word 3 'shoes'"),
    ],
)
def test_each_rule_is_checked(changes: dict, expected: str) -> None:
    problems = _problems(decision_with(**changes))
    assert any(expected in p for p in problems), problems


def test_too_long_shot() -> None:
    data = good_decision()
    del data["shots"][4]  # forest shot now runs 5.13 → 7.00
    del data["shots"][3]  # treadmill now runs 3.80 → 6.00... and longer
    assert any("longer than the maximum 3.0 s" in p for p in _problems(data))


def test_average_pacing_is_enforced() -> None:
    data = good_decision()
    data["shots"] = [data["shots"][0], data["shots"][1]]  # 2 shots for 12.9 s
    assert any("average shot length" in p and "use more shots" in p for p in _problems(data))


def test_product_must_appear_early() -> None:
    data = decision_with(
        **{"0.clip_id": "gym_lat_pulldown_woman", "1.clip_id": "city_woman_running_sidewalk"}
    )
    ctx = sample_context()
    ctx.product_terms = []
    problems = check_edit(EditDecision.model_validate(data), ctx)
    assert any("no product clip is on screen before 3.0 s" in p for p in problems)


# --- agent loop ----------------------------------------------------------------------------


def test_first_answer_accepted() -> None:
    fake = FakeLLMClient([as_json(good_decision())])
    result = run_edit_agent(fake, sample_context())
    assert len(fake.requests) == 1 and len(result.attempts) == 1
    assert len(result.timeline.tracks.video) == 9
    assert fake.requests[0]["schema"]["title"] == "EditDecision"


def test_retry_carries_the_errors() -> None:
    bad = as_json(decision_with(**{"4.clip_id": "dancing_cat"}))
    fake = FakeLLMClient([bad, as_json(good_decision())])
    result = run_edit_agent(fake, sample_context())
    assert len(fake.requests) == 2
    retry = fake.requests[1]["messages"][0]["content"]
    assert "unknown clip_id 'dancing_cat'" in retry and bad in retry
    assert result.attempts[0].problems and not result.attempts[1].problems


def test_invalid_json_is_retried() -> None:
    fake = FakeLLMClient(["not json at all", as_json(good_decision())])
    assert len(run_edit_agent(fake, sample_context()).attempts) == 2
    assert "Invalid JSON" in fake.requests[1]["messages"][0]["content"]


def test_two_failures_raise() -> None:
    bad = as_json(decision_with(**{"0.start_word": 3}))
    with pytest.raises(EditError, match="shot 0 must have start_word 0") as exc:
        run_edit_agent(FakeLLMClient([bad, bad]), sample_context())
    assert len(exc.value.attempts) == 2


# --- report --------------------------------------------------------------------------------


def test_edit_report_numbers() -> None:
    report = edit_report(EditDecision.model_validate(good_decision()), sample_context())
    assert report.shots == 9
    assert report.avg_shot_s == pytest.approx(report.duration / 9)
    assert report.product_mentions == 2 and report.product_mentions_covered == 2
    assert report.first_product_s == 0.0
    assert report.zoom_share == pytest.approx(5 / 9)
    assert "product mentions on a product clip: 2/2" in report.lines()


def test_reusing_the_same_footage_is_rejected() -> None:
    first = good_decision()["shots"][0]
    data = decision_with(**{"2.clip_id": first["clip_id"], "2.in_point": first["in_point"]})
    problems = check_edit(EditDecision.model_validate(data), sample_context())
    assert any("again (already in shot 0)" in p for p in problems), problems
