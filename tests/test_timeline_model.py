from typing import Any

import pytest
from pydantic import ValidationError

from adforge.models.timeline import Timeline, timeline_json_schema


def _timeline(*segments: dict[str, Any], duration: float = 6.0, **extra: Any) -> dict[str, Any]:
    return {"duration": duration, "tracks": {"video": list(segments)}, **extra}


def _seg(start: float, end: float, **extra: Any) -> dict[str, Any]:
    return {"start": start, "end": end, "source": "clip.mp4", **extra}


def _error(data: dict[str, Any]) -> str:
    with pytest.raises(ValidationError) as excinfo:
        Timeline.model_validate(data)
    return str(excinfo.value)


def test_valid_timeline_with_defaults() -> None:
    tl = Timeline.model_validate(
        _timeline(_seg(0, 3), _seg(3, 6, transition={"type": "crossfade", "duration": 0.5}))
    )
    assert (tl.canvas.width, tl.canvas.height, tl.canvas.fps) == (1080, 1920, 30)
    assert tl.tracks.video[1].transition.type == "crossfade"
    assert tl.tracks.audio.voiceover is None


def test_gap_is_rejected() -> None:
    assert "gap of 0.50 s" in _error(_timeline(_seg(0, 3), _seg(3.5, 6)))


def test_overlap_is_rejected() -> None:
    assert "overlap of 1.00 s" in _error(_timeline(_seg(0, 4), _seg(3, 6)))


def test_must_start_at_zero() -> None:
    assert "must start at 0" in _error(_timeline(_seg(1, 6)))


def test_must_end_at_duration() -> None:
    assert "timeline duration is 6.00" in _error(_timeline(_seg(0, 5)))


def test_end_before_start() -> None:
    assert "must be greater than start" in _error(_timeline(_seg(0, 6), _seg(6, 5)))


def test_duration_over_60s() -> None:
    assert "less than or equal to 60" in _error(_timeline(_seg(0, 61), duration=61))


def test_wrong_canvas() -> None:
    assert "1080" in _error(_timeline(_seg(0, 6), canvas={"width": 1920, "height": 1080}))


def test_zoom_out_of_range() -> None:
    assert "zoom_to" in _error(_timeline(_seg(0, 6, zoom_to=3.0)))


def test_crossfade_longer_than_segment() -> None:
    data = _timeline(_seg(0, 5.8), _seg(5.8, 6, transition={"type": "crossfade", "duration": 0.5}))
    assert "must be shorter than the segment" in _error(data)


def test_first_segment_cannot_crossfade() -> None:
    data = _timeline(_seg(0, 6, transition={"type": "crossfade", "duration": 0.5}))
    assert "first segment cannot have a crossfade" in _error(data)


def test_unknown_field_is_rejected() -> None:
    assert "extra" in _error(_timeline(_seg(0, 6, speed=2)))


def test_json_schema_exports() -> None:
    schema = timeline_json_schema()
    assert schema["title"] == "Timeline"
    assert "VideoSegment" in schema["$defs"]


def test_sfx_past_the_end_is_rejected() -> None:
    data = _timeline(_seg(0, 6), duration=6.0)
    data["tracks"]["audio"] = {"sfx": [{"path": "pop.wav", "at": 6.5}]}
    assert "sfx[0]: at 6.50 s is past the end" in _error(data)
