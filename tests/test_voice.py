import base64
from pathlib import Path

import pytest
import soundfile

from adforge.assets.voice.base import VoiceError, align_to_script
from adforge.assets.voice.elevenlabs import ElevenLabsVoice, alignment_to_words
from adforge.assets.voice.factory import get_voice_provider
from adforge.assets.voice.fake import FakeVoice
from adforge.models.transcript import Transcript, Word
from adforge.utils.ffmpeg import run_ffmpeg


def _chars(text: str, step: float = 0.05):
    chars = list(text)
    starts = [round(i * step, 3) for i in range(len(chars))]
    ends = [round(s + step, 3) for s in starts]
    return chars, starts, ends


def test_alignment_to_words() -> None:
    words = alignment_to_words(*_chars("Meet  Stride One."))
    assert [w.word for w in words] == ["Meet", "Stride", "One."]
    assert words[1].start == pytest.approx(0.30) and words[1].end == pytest.approx(0.60)
    assert words[2].end == pytest.approx(0.85)


def test_align_to_script_uses_script_words() -> None:
    heard = Transcript(duration=3, words=[
        Word(word="Lace", start=0.0, end=0.3), Word(word="up", start=0.3, end=0.5),
        Word(word="stride", start=0.5, end=0.8), Word(word="1", start=0.8, end=1.0),
        Word(word="Feather", start=1.2, end=1.5), Word(word="light", start=1.5, end=1.8),
        Word(word="foam.", start=1.8, end=2.2)])  # fmt: skip
    out = align_to_script(heard, "Lace up Stride One. Featherlight foam.").words
    assert [w.word for w in out] == ["Lace", "up", "Stride", "One.", "Featherlight", "foam."]
    assert (out[3].start, out[3].end) == (0.8, 1.0)  # "1" heard as a digit, matched to "One."
    assert (out[4].start, out[4].end) == (1.2, 1.8)  # two heard words merged into one


def test_fake_voice_length(tmp_path: Path) -> None:
    out = tmp_path / "v.wav"
    t = FakeVoice().synthesize("one two three four five", out)
    audio, sr = soundfile.read(out)
    assert sr == 48000 and len(audio) / sr == pytest.approx(t.duration, abs=0.01)
    assert t.duration == pytest.approx(2.2) and len(t.words) == 5


def test_factory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("adforge.assets.voice.factory.load_dotenv", lambda: None)
    monkeypatch.setenv("ADFORGE_VOICE", "fake")
    assert get_voice_provider().name == "fake"
    monkeypatch.setenv("ADFORGE_VOICE", "elevenlabs")
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    with pytest.raises(VoiceError, match="ELEVENLABS_API_KEY"):
        get_voice_provider()
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-not-a-key")
    monkeypatch.delenv("ELEVENLABS_VOICE_ID", raising=False)
    with pytest.raises(VoiceError, match="ELEVENLABS_VOICE_ID"):
        get_voice_provider()
    monkeypatch.setenv("ADFORGE_VOICE", "robot")
    with pytest.raises(VoiceError, match="unknown ADFORGE_VOICE"):
        get_voice_provider()


def test_elevenlabs_with_stub_client(tmp_path: Path) -> None:
    mp3 = tmp_path / "src.mp3"
    run_ffmpeg(["-f", "lavfi", "-i", "sine=f=300:d=1.0:sample_rate=44100", str(mp3)])
    chars, starts, ends = _chars("Hi there")

    class _Alignment:
        characters = chars
        character_start_times_seconds = starts
        character_end_times_seconds = ends

    class _Response:
        audio_base_64 = base64.b64encode(mp3.read_bytes()).decode()
        alignment = _Alignment()
        normalized_alignment = None

    calls = []

    class _TTS:
        def convert_with_timestamps(self, voice_id, **kwargs):
            calls.append((voice_id, kwargs))
            return _Response()

    class _Client:
        text_to_speech = _TTS()

    out = tmp_path / "voice" / "hook.wav"
    t = ElevenLabsVoice("voice123", client=_Client()).synthesize("Hi there", out)
    assert [w.word for w in t.words] == ["Hi", "there"]
    assert t.duration == pytest.approx(1.0, abs=0.05)
    assert soundfile.info(out).samplerate == 48000 and not out.with_suffix(".mp3").exists()
    assert calls[0][0] == "voice123" and calls[0][1]["output_format"] == "mp3_44100_128"
