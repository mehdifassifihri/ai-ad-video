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
uv sync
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

### Kinetic stacked captions (`kinetic_stack`)

A second caption style, modelled on `fixtures/reference/*.png`: short phrases stacked over 2–3
lines, one emphasis word about 2.3× bigger, lowercase Inter Tight with a soft glow, an optional
lime accent word and an optional animated red strike-through. Words pop in at their spoken time.
Hormozi stays the default.

Setup (once; needs Node.js 20+):

```
cd captions_remotion && npm install
uv run python -m adforge.cli doctor          # "[ok] Remotion ..."
```

Use it per run (`--caption-style kinetic_stack`, or `"caption_style"` in the brief, or the
"Caption style" select on New ad), or as a format's default (`captions.caption_style` in
`adforge/profiles/*.yaml`; sizes and colors under `captions.kinetic`):

```
uv run python -m adforge.cli run fixtures/briefs/running_shoe.json --caption-style kinetic_stack
```

How it works: the edit agent groups the body's words into phrases and picks the emphasis word,
accent and strike (hooks are grouped by code). They go into the timeline as `tracks.phrases`.
Python lays every line out with the TTFs in `fixtures/fonts/` (written to
`<variant>.captions_props.json`). Remotion (`captions_remotion/`) draws only the captions as a
transparent ProRes 4444 overlay, and FFmpeg composites it on the cut video. QA checks the safe
zone, the smallest text size, ≥ 0.6 s per phrase and no overlapping phrases. Remotion loads Inter
Tight from Google Fonts, so a kinetic render needs internet. Preview the component with
`cd captions_remotion && npm run studio`.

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

## Edit agent (Claude picks the shots)

`adforge edit` gives Claude a voiceover's word timings, the clip library
(`fixtures/library/index.json`) and the style profile's pacing rules. Claude answers with a shot
list (each shot starts on a spoken word); the code checks it, builds `timeline.json` and renders.
A rejected edit is retried once with the list of problems.

Sign in to Claude once (either works):

```
brew install anthropics/tap/ant && ant auth login     # browser sign-in, no key to manage
# or put ANTHROPIC_API_KEY=... in .env
```

```
uv run python -m adforge.cli edit fixtures/voice/sample_vo.wav \
    --transcript fixtures/transcripts/sample_vo.json --product "Stride One" --product shoes
```

The run folder gets `edit_decision.json` (every shot with Claude's reason), `llm/attempt_*.json`
(raw answers + token usage), `timeline.json`, `assets/` (voiceover + used clips) and
`render.mp4`. Re-rendering it needs no API call. Model and effort come from `.env`
(`ADFORGE_LLM_MODEL`, default `claude-opus-5-5`; `ADFORGE_LLM_EFFORT`, default `medium`).
One edit costs roughly $0.05–0.15. Tests never call the API (they use a fake client).

## Planner (brief → script, hooks, shot list)

A brief (`fixtures/briefs/running_shoe.json`) names the product, angle, format, target length
and call to action. The planner writes the body script, 5 hooks (one per angle: pain question,
bold claim, curiosity, social proof, pattern break; ≤ 8 words each) and a shot list tagged with
footage tags from the clip library. Code checks the length (any hook + body within 75–100 % of
the target at 2.5 words/s), coverage of every script line, and the call to action, and retries
once with the problems.

```
uv run python -m adforge.cli plan fixtures/briefs/running_shoe.json   # → runs/<id>/plan.json
```

Uses the same LLM settings as `edit` (`ADFORGE_LLM`, `ADFORGE_LLM_MODEL` in `.env`).

## One command: brief → 5 ads

```
uv run python -m adforge.cli run fixtures/briefs/running_shoe.json   # → runs/<id>/variants/hook_1..5.mp4
uv run python -m adforge.cli rerender runs/<id>                      # rebuild from the folder, no API calls
```

Steps: plan (LLM) → voice for the body and each hook → clips picked by tag from the library and
music by mood → body edited once by the edit agent (LLM) → each hook gets a short edit and is
joined in front of the body → 5 renders. The run folder holds everything (plan, voices, word
timings, clips, music, timelines), so `rerender` needs no API.

Voice comes from `ADFORGE_VOICE` in `.env`: `elevenlabs` (needs `ELEVENLABS_API_KEY` and
`ELEVENLABS_VOICE_ID`; free accounts can only use the built-in "premade" voices), `say` (free,
macOS, robotic) or `fake` (tests). `--variants 1,3` renders only some hooks.

## QA gate

Every ad `adforge run` renders is checked automatically, and `adforge qa` checks any video:

```
uv run python -m adforge.cli qa runs/<id>/variants/hook_1.mp4 --timeline runs/<id>/variants/hook_1.json
```

| Check | What fails it |
|---|---|
| loudness / true_peak | outside −14 ±1 LUFS, or peak above −1 dBTP |
| duration / format | over 60 s, length ≠ timeline, not 1080×1920 30 fps H.264 + AAC 48 kHz |
| captions_match | Whisper (local) listens to the finished ad; any caption word that differs from what is heard |
| caption_safe_zone | libass draws the captions alone; any ink above y=250 or below y=1520 |
| repeated_footage | the same seconds of a clip shown twice (timeline), or the same frames from two files (perceptual hash) |

Without `--timeline` only the first two rows run. Too loud/quiet is fixed automatically (audio
re-normalized, picture untouched; `--fix` for `adforge qa`); a hook that repeats body footage gets
a new clip and is re-rendered once. Anything else is marked `needs_attention`. Results:
`variants/hook_N.qa.json` and `qa_report.json` in the run folder.

## Web app

Needs Node 20+ once, to build the front end:

```
cd web && npm install && npm run build && cd ..
uv run python -m adforge.cli serve          # → http://127.0.0.1:8000 (local only)
```

For front-end work, run `serve` and `cd web && npm run dev` (http://localhost:5173, hot reload).
After changing the API, `cd web && npm run gen:api` regenerates the TypeScript types.

Pages:
- **Runs**: every run, with QA status and the runs in progress.
- **New ad**: write a brief or load an example, confirm (it uses your credits), then watch the progress.
- **Run**: review the 5 ads.
- **Rules**: everything learned from your notes.

## Review and correction memory

In the app, open a run. Pick a run, watch its ads (with their QA results), and **Approve** or **Reject** each one.
Approved ads are copied to `exports/` with names like
`stride_stride-one-running-shoe_vo-broll_pain-question-h1_9x16_24s_20261204.mp4`.

Write a note under an ad ("captions too small") and press **Note → rule**: the LLM turns it
into one specific rule and shows it; nothing is saved until you press **Save rule**. A rule can
- guide the **planner** or the **edit agent** (its text is added to their prompts), and/or
- change the **style** profile directly (caption size, colours, words per caption, position,
  pacing numbers), validated like the profile itself, safe zone included.

Rules are scoped to a brand, a format or everything, live in `memory.sqlite`, and apply to the
next matching `adforge run`. Each run keeps `rules_applied.json` and its own `profile.yaml`, so
re-rendering an old run never changes when rules change later. Same from the terminal:

```
uv run python -m adforge.cli rules note "captions too small" --run runs/<id>
uv run python -m adforge.cli rules list            # rules off <id> to switch one off
uv run python -m adforge.cli approve runs/<id> 2   # export hook 2
```

## Development

```
uv run ruff check . && uv run pytest
cd web && npm run lint && npm run typecheck && npm test && npm run build
cd captions_remotion && npm run typecheck && npm run lint
uv run pytest -m remotion         # opt-in: one real Remotion overlay render
uv run python -m adforge.cli --help
```

Test media goes in `fixtures/` — see `fixtures/README.md`.
