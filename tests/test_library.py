from pathlib import Path

import pytest

from adforge.models.library import LibraryError, load_library
from adforge.utils.ffmpeg import probe


def test_fixture_library_matches_the_clips() -> None:
    library = load_library()
    assert len(library.clips) == 12
    assert library.get("product_shoes_on_grass_with_bottle").product
    assert len(library.product_ids) >= 2
    for clip in library.clips:
        real = float(probe(library.file(clip))["format"]["duration"])
        assert clip.duration == pytest.approx(real, abs=0.1), clip.id


def test_prompt_view_hides_paths() -> None:
    view = load_library().for_prompt()
    assert all("path" not in c and c["description"] for c in view)


def test_missing_file_is_reported(tmp_path: Path) -> None:
    index = tmp_path / "index.json"
    index.write_text(
        '{"clips": [{"id": "ghost", "path": "ghost.mp4", "duration": 3, "usable": [0, 3],'
        ' "description": "nothing"}]}'
    )
    with pytest.raises(LibraryError, match="ghost"):
        load_library(index)


def test_usable_window_must_fit() -> None:
    from pydantic import ValidationError

    from adforge.models.library import Clip

    with pytest.raises(ValidationError, match="usable window"):
        Clip(id="x", path="x.mp4", duration=3, usable=(1, 5), description="d")
