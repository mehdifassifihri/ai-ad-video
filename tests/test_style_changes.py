import pytest

from adforge.memory.style import StyleChangeError, apply_style_changes, current_values
from adforge.models.profile import dump_profile, load_profile, load_profile_file

PROFILE = load_profile("vo_broll")


def test_bigger_font_applies_and_original_is_untouched() -> None:
    bigger = apply_style_changes(PROFILE, {"captions.font_size": 104})
    assert bigger.captions.font_size == 104 and PROFILE.captions.font_size == 86
    assert current_values(bigger)["captions.font_size"] == 104


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"captions.font_file": "Comic.ttf"}, "cannot change captions.font_file"),
        ({"captions.center_y": 1700}, "must stay within 250..1520"),
        ({"captions.highlight_color": "yellow"}, "#RRGGBB"),
        ({"edit.avg_shot_s": 9.0}, "min_shot_s <= avg_shot_s <= max_shot_s"),
    ],
)
def test_invalid_changes_are_refused(changes: dict, message: str) -> None:
    with pytest.raises(StyleChangeError, match=message.replace("(", r"\(")):
        apply_style_changes(PROFILE, changes)


def test_profile_file_round_trip(tmp_path) -> None:
    bigger = apply_style_changes(PROFILE, {"captions.font_size": 104})
    dump_profile(bigger, tmp_path / "profile.yaml")
    assert load_profile_file(tmp_path / "profile.yaml") == bigger
