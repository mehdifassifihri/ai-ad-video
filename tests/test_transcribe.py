from pathlib import Path

import pytest

from adforge.models.transcript import Transcript, Word, dump_transcript, load_transcript
from adforge.transcribe.base import clean_words
from adforge.transcribe.fake import FakeTranscriber

FIXTURE_VO = Path(__file__).parent.parent / "fixtures" / "voice" / "sample_vo.wav"


def test_clean_words_strips_sorts_and_clamps() -> None:
    raw = [(" world", 0.5, 0.9), (" hello", -0.05, 0.52), ("  ", 1.0, 1.1), (" again", 0.8, 0.7)]
    words = clean_words(raw)
    assert [(w.word, w.start, w.end) for w in words] == [
        ("hello", 0.0, 0.52),
        ("world", 0.52, 0.9),  # start pushed past the previous word's end
        ("again", 0.9, 0.9),  # never starts before the previous end, never ends before start
    ]


def test_fake_transcriber_round_trip(tmp_path: Path) -> None:
    t = Transcript(duration=1.0, words=[Word(word="hi", start=0.1, end=0.4)])
    path = tmp_path / "t.json"
    dump_transcript(t, path)
    assert load_transcript(path) == t
    assert FakeTranscriber(path).transcribe(Path("ignored.wav")) == t


@pytest.mark.whisper
def test_real_whisper_on_fixture_vo() -> None:
    """Runs the real model (downloads ~460 MB once). Excluded by default: pytest -m whisper."""
    from adforge.transcribe.whisper import WhisperTranscriber

    t = WhisperTranscriber(model="small", language="en").transcribe(FIXTURE_VO)
    text = " ".join(w.word.lower() for w in t.words)
    assert "running" in text and "shoes" in text
    assert all(a.end <= b.start + 1e-6 for a, b in zip(t.words, t.words[1:], strict=False))


def test_clean_words_glues_subword_pieces() -> None:
    raw = [(" Feather", 3.8, 4.1), ("-like", 4.1, 4.32), (" don", 5.0, 5.2), ("'t", 5.2, 5.3)]
    assert [(w.word, w.start, w.end) for w in clean_words(raw)] == [
        ("Feather-like", 3.8, 4.32),
        ("don't", 5.0, 5.3),
    ]
