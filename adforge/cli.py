"""Command-line entry point: `python -m adforge.cli --help`."""

from __future__ import annotations

import os

import typer
from dotenv import load_dotenv

from adforge import __version__
from adforge.utils.ffmpeg import FFmpegError, find_binary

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


if __name__ == "__main__":
    app()
