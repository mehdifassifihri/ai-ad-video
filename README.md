# Agentic Ad Editor (`adforge`)

Turns a written brief into a finished 9:16 video ad (≤ 60 s) for ecommerce brands.
Claude writes a **timeline JSON**; FFmpeg renders it deterministically.

See `CLAUDE.md` for architecture and rules, `IMPLEMENTATION_PLAN.md` for milestones.

## Setup

Requires Python 3.11+, [uv](https://docs.astral.sh/uv/) and FFmpeg (`brew install ffmpeg`).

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

## Development

```
uv run ruff check . && uv run pytest
uv run python -m adforge.cli --help
```

Test media goes in `fixtures/` — see `fixtures/README.md`.
