from pathlib import Path

import pytest
import soundfile

from adforge.assets.voice.fake import FakeVoice
from adforge.editor.assemble import snap
from adforge.models.library import load_library
from adforge.models.plan import Hook
from adforge.models.profile import load_profile
from adforge.models.timeline import Timeline
from adforge.pipeline.hooks import (
    build_variant,
    free_in_point,
    hook_segments,
    join_voiceover,
    rank_hook_clips,
)
from adforge.utils.ffmpeg import probe

PROFILE = load_profile("vo_broll")


def _body() -> Timeline:
    return Timeline.model_validate({
        "duration": 4.0,
        "tracks": {
            "video": [{"start": 0, "end": 2, "source": "a.mp4"},
                      {"start": 2, "end": 4, "source": "b.mp4", "in_point": 1}],
            "captions": [{"word": "Meet", "start": 0.1, "end": 0.4},
                         {"word": "Stride", "start": 2.2, "end": 2.6}],
        },
    })  # fmt: skip


def test_hook_clip_matches_words_and_avoids_body_opener() -> None:
    library = load_library()
    hook = Hook(angle="curiosity", text="What happens on a forest trail?")
    assert rank_hook_clips(hook, library, avoid=set())[0].id == "forest_trail_runner_from_behind"
    ranked = rank_hook_clips(hook, library, avoid={"forest_trail_runner_from_behind"})
    assert ranked[0].id != "forest_trail_runner_from_behind"


def test_short_hook_one_shot_long_hook_two(tmp_path: Path) -> None:
    library = load_library()
    hook = Hook(angle="pattern_break", text="Stop running in bricks.")
    t = FakeVoice().synthesize(hook.text, tmp_path / "h.wav")
    ranked = rank_hook_clips(hook, library, set())
    one, _ = hook_segments(hook, t, snap(t.duration), ranked, PROFILE)
    assert len(one) == 1 and one[0]["zoom_to"] == 1.15

    long_hook = Hook(angle="bold_claim", text="These are honestly the lightest running shoes ever")
    lt = FakeVoice().synthesize(long_hook.text, tmp_path / "l.wav")  # 3.4 s > max 3.0
    two, ids = hook_segments(long_hook, lt, snap(lt.duration), ranked, PROFILE)
    assert len(two) == 2 and two[0]["source"] != two[1]["source"]
    assert two[1]["end"] == snap(lt.duration) and two[0]["end"] == two[1]["start"]
    assert ids == [ranked[0].id, ranked[1].id]
    clip = library.get(ranked[0].id)
    assert clip.usable[0] <= two[0]["in_point"] <= clip.usable[1] - two[0]["end"]


def test_variant_shifts_body_by_hook_length(tmp_path: Path) -> None:
    hook = Hook(angle="pattern_break", text="Stop running in bricks.")
    t = FakeVoice().synthesize(hook.text, tmp_path / "h.wav")
    hook_len = snap(t.duration)
    segs = [{"start": 0.0, "end": hook_len, "source": "h.mp4"}]
    v = build_variant(segs, t, hook_len, _body(), "vo.wav", "m.m4a", "vo_broll")
    assert v.duration == pytest.approx(hook_len + 4.0)
    assert [s.start for s in v.tracks.video] == pytest.approx([0, hook_len, hook_len + 2])
    assert v.tracks.video[2].in_point == 1
    words = [c.word for c in v.tracks.captions]
    assert words == ["Stop", "running", "in", "bricks.", "Meet", "Stride"]
    assert v.tracks.captions[4].start == pytest.approx(hook_len + 0.1)
    assert v.tracks.audio.music == "m.m4a"


def test_join_voiceover_lengths(tmp_path: Path) -> None:
    hook, body = tmp_path / "h.wav", tmp_path / "b.wav"
    FakeVoice().synthesize("a b c", hook)  # 1.4 s
    FakeVoice().synthesize("a b c d e", body)  # 2.2 s
    out = tmp_path / "v.wav"
    join_voiceover(hook, body, 1.5, out)
    assert float(probe(out)["format"]["duration"]) == pytest.approx(3.7, abs=0.01)
    assert soundfile.info(out).samplerate == 48000


def test_free_in_point_skips_footage_the_body_uses() -> None:
    clip = load_library().get("forest_trail_runner_from_behind")  # usable 0-5 s
    assert free_in_point(clip, 2.0, []) == 1.5  # middle
    assert free_in_point(clip, 2.0, [(0.4, 2.13)]) == 2.13  # right after the body's window
    assert free_in_point(clip, 2.0, [(0.0, 1.5), (3.2, 5.0)]) is None  # no 2 s gap left


def test_hook_takes_the_next_clip_when_its_first_choice_is_used_up(tmp_path: Path) -> None:
    library = load_library()
    hook = Hook(angle="curiosity", text="What happens on a forest trail?")
    t = FakeVoice().synthesize(hook.text, tmp_path / "h.wav")
    ranked = rank_hook_clips(hook, library, set())
    used = {"forest_trail_runner_from_behind": [(0.0, 5.0)]}
    segs, ids = hook_segments(hook, t, snap(t.duration), ranked, PROFILE, used=used)
    assert ids[0] != "forest_trail_runner_from_behind"
    clip = library.get(ids[0])
    assert used.get(clip.id) is None or segs[0]["in_point"] >= 5.0
