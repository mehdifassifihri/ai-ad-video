# IMPLEMENTATION_PLAN.md — Agentic Ad Editor v1

**Goal of v1:** a brief produces a finished 9:16 ad (≤ 60 s) for 2 formats — **VO + b-roll** and **AI UGC** — with word-level captions, a clean audio mix, and automatic QA, without manual editing.

**Build order:** back to front. Free and deterministic parts first (renderer), AI parts last.

**How to work each milestone:**
1. Open plan mode, read this file + CLAUDE.md, propose a plan for the milestone.
2. Build task by task. Run `ruff check . && pytest` after each task.
3. Pass the **verification gate** (automatic checks + watch the video yourself).
4. Commit: `git commit -m "M<n>: <summary>"`. Only then start the next milestone.

Status legend: `[ ]` todo · `[~]` in progress · `[x]` done

---

## M0 — Project setup
- [x] Create folder structure from CLAUDE.md, `pyproject.toml`, `.env.example`, `.gitignore` (runs/, .env, *.mp4 outside fixtures)
- [x] Add dependencies; add `ruff` + `pytest` config
- [x] `adforge/utils/ffmpeg.py`: wrapper that runs ffmpeg/ffprobe via subprocess, logs the command, raises on non-zero exit
- [~] `fixtures/`: 5–10 vertical stock clips (Pexels, 1080×1920), 1 royalty-free music track, 1 short test voiceover (record yourself or use any TTS once)
- [x] `adforge/cli.py` skeleton with `--help`

**Gate:** `python -m adforge.cli --help` works · `pytest` passes · a test confirms ffmpeg and ffprobe are found.

---

## M1 — Renderer: timeline JSON → video
- [x] Pydantic `Timeline` model (see CLAUDE.md contracts) + JSON schema export
- [x] `render/video.py`: for each video segment → trim (in_point), scale/crop to 1080×1920, optional zoom (`zoompan` or `scale`+`crop` over time), then concatenate
- [x] Simple transitions: hard cut (default) and short crossfade (`xfade`)
- [x] Attach voiceover as the only audio track for now
- [x] `fixtures/timelines/sample.json`: hand-written timeline using 4 fixture clips
- [x] CLI: `adforge render <timeline.json>` → `runs/<id>/render.mp4`

**Gate:** sample timeline renders · ffprobe shows 1080×1920, 30 fps, correct duration (±0.1 s) · an invalid timeline fails with a readable error · you watch it and cuts land where the JSON says.

---

## M2 — Word-level captions
- [x] `transcribe/whisper.py`: faster-whisper with `word_timestamps=True` → `transcript.json` [{word, start, end}]
- [x] `render/captions.py`: build an `.ass` subtitle file — groups of 1–3 words, current word highlighted, bold font, outline/shadow
- [x] Respect the safe zone (CLAUDE.md rule 6); caption style comes from the format's style profile
- [x] Burn captions with FFmpeg `subtitles=` filter

**Gate:** captions appear within ±100 ms of the spoken word (check 5 words by eye) · nothing in the top 250 px / bottom 400 px · unit test on caption grouping.

---

## M3 — Audio mix
- [x] `render/audio.py`: voiceover + music; music ducked under voice with `sidechaincompress` (or volume automation from transcript timings)
- [x] SFX at given timestamps (`adelay` + `amix`)
- [x] Final loudness to −14 LUFS with two-pass `loudnorm`
- [x] `qa/loudness.py`: measure integrated LUFS with pyloudnorm (reused in M7)

**Gate:** measured loudness −14 ±1 LUFS · voice clearly above music when speaking · no clipping (true peak ≤ −1 dBTP).

---

## M4 — Edit agent (Claude writes the timeline)
- [x] `LLMClient` interface + Anthropic implementation + fake implementation for tests
- [x] `profiles/vo_broll.yaml` and `profiles/ai_ugc.yaml`: pacing (avg shot length, min/max), zoom frequency, caption style, hook length, rules like "show product before 3 s"
- [x] Clip library `fixtures/library/index.json` (descriptions, tags, usable window, product flag) — moved up from M6
- [x] `prompts/edit_agent.md`: inputs = transcript with word timings, available clips with tags/descriptions, style profile, correction rules (empty for now). Output = Timeline JSON only
- [x] Match b-roll to spoken words (e.g. word "shoe" → product clip starts at that word)
- [x] Validate with pydantic; on failure retry once with the error; post-checks: no gaps, no overlaps, duration = VO duration, all sources exist
- [x] CLI: `adforge edit <run_dir>` → writes `timeline.json`, then render

**Gate:** 3 different test VOs → 3 valid timelines that render · cuts follow the profile's pacing (measure average shot length) · product clip appears when the product is mentioned.

---

## M5 — Planner (brief → script, hooks, shot list)
- [x] Pydantic `Brief` and `Plan` models; `fixtures/briefs/running_shoe.json`
- [x] `prompts/planner.md`: uses brief + style profile (+ knowledge-base examples later). Output: body script, 5 hooks (≤ 3 s spoken ≈ ≤ 8 words), shot list
- [x] Hooks use different angles: pain question, bold claim, curiosity, social proof, visual pattern-break
- [x] CLI: `adforge plan <brief.json>`

**Gate:** plan validates · every hook ≤ 8 words · body + hook fits target length (estimate at ~2.5 words/s) · shot list covers the whole script.

---

## M6 — Assets + end-to-end run ⭐ (demo-ready)
- [x] `VoiceProvider` → ElevenLabs implementation (body and each hook generated separately) + fake provider
- [x] `VideoProvider` → local library implementation over `fixtures/library/index.json` (built in M4); pick clips per shot by tag match (simple scoring; embeddings later)
- [x] `MusicProvider` → local library by mood tag
- [x] **Hook engine:** render the body once; render each hook as its own short segment; concat hook + body → 5 variants
- [x] CLI: `adforge run <brief.json>` → full pipeline → `runs/<id>/variants/hook_1..5.mp4`
- [x] Leave a `higgsfield.py` stub implementing `VideoProvider` (raises NotImplementedError) to show where gen-video plugs in

**Gate:** one command turns `running_shoe.json` into 5 finished ads with no manual step · re-running render from `runs/<id>/` needs no API calls · **record the demo video here.**

---

## M7 — QA gate
- [x] `qa/` checks, each returning a QAReport item:
  - loudness −14 ±1 LUFS, true peak ≤ −1 dBTP
  - duration ≤ 60 s, resolution 1080×1920
  - captions vs transcript: word-by-word diff, flag any mismatch
  - captions inside safe zone
  - repeated clips: perceptual hash of sampled frames, flag near-duplicates used twice
  - (stretch, deferred) vision check: sample 1 frame/s, ask Claude vision "is this the product in the reference image? any distorted hands or garbled text?"
- [x] Failing critical check → auto-fix where possible (re-normalize audio, re-pick clip) and re-render once; otherwise mark run as `needs_attention`
- [x] `qa_report.json` saved per run

**Gate:** create one broken video per check (too loud, 65 s, duplicate clip, wrong caption) → each one is flagged · a clean video passes all checks.

---

## M8 — Review UI + correction memory
- [x] `memory/store.py`: SQLite table `rules(id, scope[brand|format|global], scope_value, rule_text, created_at, source_run)`
- [x] Streamlit app: list runs → play variants → show QA report → Approve / Reject + free-text note
- [x] On note: Claude turns the note into a short, specific rule + scope; user confirms before saving
- [x] Planner and edit agent load matching rules into their prompts
- [x] Approved variants copied to `exports/` with Meta/AppLovin-ready filenames

**Gate:** add note "captions too small" → rule saved → next run uses bigger captions without code changes.

---

## M9 — React front end + local API
- [x] FastAPI app (`adforge serve`): runs, review, rules, jobs with live progress, media with Range
- [x] React + Vite + TS + Tailwind: Runs, New ad, Run (variant cards), Rules, rule dialog
- [x] Streamlit removed

**Gate:** start a run from the browser → watch progress → approve → note → rule → see it on Rules.

---

## M10 — Kinetic stacked captions (second caption style)
Reference frames: `fixtures/reference/*.png`. Fonts: `fixtures/fonts/` (Inter Tight Bold / ExtraBold).
Selected per style profile: `caption_style: hormozi | kinetic_stack` (Hormozi stays the default and keeps working).

Style: phrases of 3–5 words over 2–3 lines · one emphasis word ~2.3× larger · tight negative line spacing, lines offset left/right · lowercase bold, tight tracking · white text with soft glow · optional lime accent word · optional animated red strike-through · centered mid-frame inside the safe zone · per-word reveal synced to Whisper timings with a quick scale/blur pop-in.

- [ ] Extend the Timeline caption schema: `phrases[{phrase_id, start, end, lines[{text, role: small|emphasis, align: left|center|right}], accent_word, effect: none|strike}]`, word timings kept per word
- [ ] Update `prompts/edit_agent.md`: Claude chooses phrase grouping, line breaks, the emphasis word, accent and strike-through (e.g. for "old way vs new way" moments); validate with pydantic (one emphasis line max per phrase, every spoken word covered once)
- [ ] `captions_remotion/` (Node + Remotion): `<Phrase>` component reading the timeline JSON; renders ONLY the captions as a transparent overlay (ProRes 4444, 1080×1920, 30 fps)
- [ ] Renderer: when `kinetic_stack`, render the overlay and composite it with FFmpeg `overlay` on top of the base video (cuts, audio and the rest of the pipeline unchanged)
- [ ] QA: captions inside the safe zone, small text ≥ minimum readable size, each phrase on screen ≥ 0.6 s, no overlap between consecutive phrases
- [ ] Front end: caption style selector on "New ad"

**Gate:** render `fixtures/briefs/running_shoe.json` with `kinetic_stack` → frames match the reference style (stacked lines, emphasis size, glow) · words appear within ±100 ms of speech · QA passes · the same brief with `hormozi` still renders as before.

---

## Later (phase 3+, not v1)
- Higgsfield / other gen-video adapters; Remotion renderer for advanced motion graphics
- Knowledge base: analyze winning ads (Whisper + scene detection + vision) → structured examples for the planner
- Beat-synced cuts for song ads (beat detection with `librosa`)
- More formats, one at a time, each with its own style profile
- Embedding search for the b-roll vault
- Job queue + team UI for submitting briefs
