# Agentic Ad Editor (`adforge`)

Turns a written brief into a finished 9:16 video ad (≤ 60 s) for ecommerce brands.
Claude writes a **timeline JSON**; FFmpeg renders it deterministically.

See `CLAUDE.md` for architecture and rules, `IMPLEMENTATION_PLAN.md` for milestones.

## Setup

Requires Python 3.11+, [uv](https://docs.astral.sh/uv/) and FFmpeg **with libass** (for captions).
Homebrew's default `ffmpeg` has no libass, so install the homebrew-ffmpeg build:

```
brew tap homebrew-ffmpeg/ffmpeg
brew uninstall --ignore-dependencies ffmpeg      # if the default one is installed
brew install homebrew-ffmpeg/ffmpeg/ffmpeg
```

```
uv sync                      # add --extra review for the Streamlit UI (M8)
cp .env.example .env         # fill in keys; only the CLI ever uses them
uv run python -m adforge.cli doctor
```

## Render a timeline

```
uv run python -m adforge.cli render fixtures/timelines/sample.json   # → runs/<id>/render.mp4
uv run python -m adforge.cli schema                                  # Timeline JSON schema
```

Each run folder (`runs/<id>/`) holds `timeline.json`, `assets/`, `render.mp4` and `run.log`,
and can be re-rendered on its own.

## Captions

```
# 1. word timings (faster-whisper, local; downloads the model once)
uv run python -m adforge.cli transcribe fixtures/voice/sample_vo.wav -o fixtures/transcripts/sample_vo.json
# 2. put the words into a timeline's captions track (style = profile in adforge/profiles/)
uv run python -m adforge.cli caption fixtures/timelines/sample.json fixtures/transcripts/sample_vo.json --style vo_broll
# 3. render as usual: captions are burned in, and captions.ass is kept in the run folder
uv run python -m adforge.cli render fixtures/timelines/sample_captioned.json
```

Every step writes a plain JSON file, so a misheard word can be fixed by hand before rendering.

## Audio mix

A timeline's `audio` track mixes the voiceover, music and sound effects:

```json
"audio": {
  "voiceover": "../voice/sample_vo.wav",
  "music": "../music/placeholder_upbeat.m4a",
  "music_volume_db": -8,      "music_ducking_db": -12,
  "sfx": [{"path": "../sfx/whoosh.wav", "at": 3.25, "volume_db": -4}]
}
```

The music dips by `music_ducking_db` wherever the voiceover speaks (found with `silencedetect`),
and the final mix is normalized to -14 LUFS / -1.5 dBTP with two-pass `loudnorm`.

```
uv run python -m adforge.cli render fixtures/timelines/sample_full.json
uv run python -m adforge.cli loudness runs/<id>/render.mp4     # -14 ±1 LUFS, <= -1 dBTP
```

## Development

```
uv run ruff check . && uv run pytest
uv run python -m adforge.cli --help
```

Test media goes in `fixtures/` — see `fixtures/README.md`.
