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

## Development

```
uv run ruff check . && uv run pytest
uv run python -m adforge.cli --help
```

Test media goes in `fixtures/` — see `fixtures/README.md`.
