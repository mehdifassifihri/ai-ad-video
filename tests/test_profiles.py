import pytest
from pydantic import ValidationError

from adforge.models.profile import CaptionStyle, ProfileError, available_profiles, load_profile


def test_shipped_profiles_load() -> None:
    assert {"vo_broll", "ai_ugc"} <= set(available_profiles())
    vo = load_profile("vo_broll")
    assert vo.name == "vo_broll"
    assert vo.captions.uppercase is True
    assert vo.captions.font_path.is_file()
    assert load_profile("ai_ugc").captions.uppercase is False


def test_unknown_profile_is_readable() -> None:
    with pytest.raises(ProfileError, match="unknown style profile 'nope' .*vo_broll"):
        load_profile("nope")


def test_bad_color_is_rejected() -> None:
    with pytest.raises(ValidationError, match="#RRGGBB"):
        CaptionStyle(highlight_color="yellow")
