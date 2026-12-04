import pytest

from adforge.assets.music.local_library import LocalMusicProvider
from adforge.assets.video.higgsfield import HiggsfieldVideoProvider
from adforge.assets.video.local_library import LocalLibraryVideoProvider, score
from adforge.models.library import load_library
from adforge.models.plan import Plan, PlanShot
from tests.planner_helpers import good_plan


def test_hero_shot_ranks_the_product_clip_first() -> None:
    library = load_library()
    shot = PlanShot(id="s1", description="hero product shot of the shoes on grass",
                    duration_hint=2, lines=[0], tags=["product", "hero"])  # fmt: skip
    best = max(library.clips, key=lambda c: score(shot, c))
    assert best.id == "product_shoes_on_grass_with_bottle"


def test_subset_has_products_and_matches() -> None:
    library = load_library()
    subset = LocalLibraryVideoProvider(library).clips_for(Plan.model_validate(good_plan()))
    ids = {c.id for c in subset.clips}
    assert library.product_ids <= ids
    assert "forest_trail_runner_from_behind" in ids  # the plan asks for trail/forest
    assert len(ids) >= 6 and subset.root == library.root


def test_music_by_mood() -> None:
    music = LocalMusicProvider()
    assert music.pick("Energetic").name == "placeholder_upbeat.m4a"
    assert music.pick("melancholy").is_file()  # unknown mood falls back to the first track


def test_higgsfield_is_a_stub() -> None:
    with pytest.raises(NotImplementedError):
        HiggsfieldVideoProvider().clips_for(Plan.model_validate(good_plan()))
