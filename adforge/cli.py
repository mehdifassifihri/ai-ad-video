"""Command-line entry point: `python -m adforge.cli --help`."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv
from pydantic import ValidationError

from adforge import __version__
from adforge.models.timeline import timeline_json_schema
from adforge.render.pipeline import render_timeline_file
from adforge.render.video import SourceError
from adforge.utils.ffmpeg import FFmpegError, find_binary, probe

app = typer.Typer(
    help="Agentic Ad Editor: brief → timeline JSON → rendered 9:16 ad.",
    no_args_is_help=True,
    add_completion=False,
)

ENV_KEYS = ("ANTHROPIC_API_KEY", "ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID")


@app.command()
def version() -> None:
    """Print the adforge version."""
    typer.echo(__version__)


@app.command()
def doctor() -> None:
    """Check that ffmpeg/ffprobe are installed and which API keys are set (values never shown)."""
    load_dotenv()
    ok = True
    for name in ("ffmpeg", "ffprobe"):
        try:
            typer.echo(f"[ok]      {name}: {find_binary(name)}")
        except FFmpegError as exc:
            ok = False
            typer.echo(f"[missing] {exc}")
    for key in ENV_KEYS:
        status = "[set]    " if os.environ.get(key) else "[unset]  "
        typer.echo(f"{status} {key}")
    if not ok:
        raise typer.Exit(code=1)


def format_validation_error(exc: ValidationError) -> list[str]:
    """One readable line per error: `tracks.video.1.end: end (3.0) must be ...`."""
    lines = []
    for err in exc.errors():
        loc = ".".join(str(part) for part in err["loc"]) or "timeline"
        msg = err["msg"].removeprefix("Value error, ")
        lines.append(f"  {loc}: {msg}")
    return lines


@app.command()
def render(
    timeline: Annotated[
        Path, typer.Argument(exists=True, dir_okay=False, help="Timeline JSON file.")
    ],
    runs_dir: Annotated[Path, typer.Option(help="Where run folders are created.")] = Path("runs"),
    keep_work: Annotated[
        bool, typer.Option(help="Keep per-segment intermediates in work/.")
    ] = False,
) -> None:
    """Render a timeline JSON into runs/<id>/render.mp4."""
    try:
        out = render_timeline_file(timeline, runs_dir, keep_work)
    except ValidationError as exc:
        typer.echo(f"Invalid timeline: {timeline}", err=True)
        typer.echo("\n".join(format_validation_error(exc)), err=True)
        raise typer.Exit(code=2) from None
    except SourceError as exc:
        typer.echo(f"Source problem: {exc}", err=True)
        raise typer.Exit(code=2) from None
    except FFmpegError as exc:
        typer.echo(f"FFmpeg failed: {exc}", err=True)
        raise typer.Exit(code=1) from None
    info = probe(out)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    duration = float(info["format"]["duration"])
    typer.echo(f"{out}")
    size = f"{video['width']}x{video['height']}"
    typer.echo(f"{size} @ {video['r_frame_rate']} fps, {duration:.2f} s")


@app.command()
def schema() -> None:
    """Print the Timeline JSON schema."""
    typer.echo(json.dumps(timeline_json_schema(), indent=2))


if __name__ == "__main__":
    app()
