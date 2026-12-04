# CLAUDE.md — Agentic Ad Editor

## What this project is
An AI pipeline that turns a written **brief** into a finished **9:16 video ad (≤ 60 s)** for ecommerce brands, with no manual editing.

Flow: `brief → planner (script + hooks + shot list) → assets (voice, clips, music) → edit agent (timeline JSON) → renderer (FFmpeg) → QA gate → human review → correction memory`

**Core principle:** the AI never edits video directly. Claude writes a **timeline JSON** (the "recipe"); the renderer executes it deterministically. Every edit decision must be inspectable, re-renderable and correctable.

Read `IMPLEMENTATION_PLAN.md` before starting any task. Work on **one milestone at a time**, and do not start the next one until the current milestone's verification gate passes.

## Stack
- Python 3.11+ (use `uv` or `venv` + `pip`)
- FFmpeg / ffprobe (system binary, called via `subprocess`, never shell=True)
- `faster-whisper` for word-level timestamps
- `pydantic` v2 for every data contract (brief, plan, timeline, QA report)
- `anthropic` SDK for Claude (planner + edit agent)
- `elevenlabs` SDK for voiceover
- `pyloudnorm` + `soundfile` for loudness measurement
- `imagehash` + `Pillow` for repeated-clip detection
- `fastapi` + `uvicorn` for the local API, `sqlite3` for correction memory
- Web app (`web/`): Vite + React + TypeScript + Tailwind v4, react-query, Vitest, oxlint
- `pytest` for tests, `ruff` for lint/format
- Remotion (`captions_remotion/`) renders ONLY the kinetic_stack caption overlay (M10), behind `CaptionOverlayRenderer`; Python does the layout. Higgsfield is **out of scope for v1**.

## Folder structure
```
agentic-ad-editor/
├── CLAUDE.md
├── IMPLEMENTATION_PLAN.md
├── README.md
├── pyproject.toml
├── .env.example            # ANTHROPIC_API_KEY, ELEVENLABS_API_KEY, ELEVENLABS_VOICE_ID
├── adforge/
│   ├── models/             # pydantic contracts: brief.py, plan.py, timeline.py, qa.py
│   ├── planner/            # brief → plan (Claude)
│   ├── assets/
│   │   ├── voice/          # VoiceProvider interface + elevenlabs.py + fake.py
│   │   ├── video/          # VideoProvider interface + local_library.py (+ higgsfield.py later)
│   │   └── music/          # MusicProvider interface + local_library.py
│   ├── editor/             # edit agent: transcript + assets → timeline JSON (Claude)
│   ├── transcribe/         # whisper word timings
│   ├── render/             # timeline JSON → mp4 (FFmpeg): video.py, captions.py, audio.py
│   ├── qa/                 # checks → QAReport
│   ├── memory/             # corrections store (SQLite) + rules injection
│   ├── profiles/           # style profiles per format (YAML): vo_broll.yaml, ai_ugc.yaml
│   ├── prompts/            # all LLM prompts as versioned .md files — never inline in code
│   └── cli.py              # `adforge run brief.json`, `adforge render timeline.json`, ...
├── adforge/api/            # FastAPI app over the pipeline (127.0.0.1 only)
├── web/                    # React front end (Vite); types generated from the API schema
├── captions_remotion/      # Remotion (Node): kinetic_stack captions as a transparent overlay
├── fixtures/               # test clips, test VO, test music, sample briefs, sample timelines
│   └── fonts/              # Inter Tight Bold/ExtraBold TTFs (kinetic layout + QA, offline)
├── runs/                   # outputs, one folder per run (gitignored)
└── tests/
```

## Data contracts (source of truth = `adforge/models/`)
- **Brief**: product, product_reference_images, angle, format (`vo_broll` | `ai_ugc`), target_length_s, cta, brand_notes
- **Plan**: script (body), hooks (list of 5, each ≤ 3 s spoken), shot_list (list of {id, description, duration_hint})
- **Timeline**: canvas (1080×1920, 30 fps), duration, tracks:
  - `video`: [{start, end, source, in_point, zoom_from, zoom_to, transition}]
  - `captions`: [{word, start, end, style}] (word-level, from Whisper)
  - `phrases`: [{phrase_id, start, end, lines[{text, role, align}], accent_word, effect}] (kinetic_stack only; empty = Hormozi)
  - `audio`: voiceover path, music path, music_ducking_db, sfx [{path, at}]
  - `overlays`: [{text|image, start, end, position}]
- **QAReport**: list of {check, passed, severity, detail, timestamp}
- A timeline must always validate with pydantic **before** rendering. Invalid timeline = fail fast with a clear error.

## Run layout
Every run writes to `runs/<YYYYMMDD-HHMMSS>-<slug>/`:
`brief.json, plan.json, assets/, transcript.json, timeline.json, render.mp4, qa_report.json, run.log`
This folder must contain everything needed to re-render without calling any API.

## Rules
1. **Never call paid APIs in tests.** Use the `fake` providers and the files in `fixtures/`. Real API calls only from the CLI, and only when the user runs them.
2. **Every external tool sits behind an interface** (`VoiceProvider`, `VideoProvider`, `MusicProvider`, `LLMClient`). Swapping a model = new adapter + config change, never edits to the pipeline.
3. **Prompts live in `adforge/prompts/*.md`**, loaded at runtime. LLM outputs must be JSON validated by pydantic; on validation failure retry once with the error message, then fail.
4. **Rendering is deterministic**: same timeline + same assets = same video.
5. Output spec: 1080×1920, 30 fps, H.264 (`-preset veryfast` for drafts), AAC 48 kHz, ≤ 60 s, integrated loudness −14 LUFS ±1.
6. Captions stay inside the safe zone: not in the top 250 px or bottom 400 px of a 1920 px frame.
7. Keep functions small and typed. Log every FFmpeg command to `run.log`.
8. No secrets in code or commits. Read keys from `.env`.
9. After finishing a task: run `ruff check . && pytest` (and in `web/`: `npm run lint && npm run typecheck && npm test && npm run build`; in `captions_remotion/`: `npm run typecheck && npm run lint`), then report what changed and how to verify it by eye.
10. Once a milestone plan is approved, save it as `docs/plans/M<n>.md` and commit it with that milestone.

## Useful commands
```
pytest -q
ruff check . --fix && ruff format .
python -m adforge.cli render fixtures/timelines/sample.json      # milestone 1+
python -m adforge.cli run fixtures/briefs/running_shoe.json      # milestone 6+
python -m adforge.cli serve                                       # milestone 9: web app on :8000
python -m adforge.cli run fixtures/briefs/running_shoe.json --caption-style kinetic_stack   # M10
cd web && npm run dev                                            # dev UI on :5173 (proxies to :8000)
ffprobe -v error -show_entries format=duration -of csv=p=0 render.mp4
ffmpeg -i render.mp4 -af loudnorm=print_format=summary -f null -
```
