"""Thin, logged wrappers around the ffmpeg / ffprobe binaries (never shell=True)."""

from __future__ import annotations

import json
import logging
import shlex
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_STDERR_TAIL_LINES = 20


class FFmpegError(RuntimeError):
    """Raised when ffmpeg/ffprobe is missing or exits non-zero."""

    def __init__(
        self,
        message: str,
        cmd: list[str] | None = None,
        returncode: int | None = None,
        stderr: str = "",
    ) -> None:
        self.cmd = cmd or []
        self.returncode = returncode
        self.stderr = stderr
        tail = "\n".join(stderr.strip().splitlines()[-_STDERR_TAIL_LINES:])
        super().__init__(f"{message}\n{tail}" if tail else message)


def find_binary(name: str) -> str:
    """Return the absolute path of `name` on PATH, or raise FFmpegError."""
    path = shutil.which(name)
    if path is None:
        raise FFmpegError(
            f"'{name}' not found on PATH. Install FFmpeg (e.g. `brew install ffmpeg`)."
        )
    return path


def append_run_log(log_path: Path | None, line: str) -> None:
    """Append a timestamped line to a run's run.log (no-op when log_path is None)."""
    if log_path is None:
        return
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now().isoformat(timespec='seconds')} {line}\n")


def _log_command(cmd: list[str], log_path: Path | None) -> None:
    line = shlex.join(cmd)
    logger.info("exec: %s", line)
    append_run_log(log_path, line)


def _run(cmd: list[str], log_path: Path | None) -> subprocess.CompletedProcess[str]:
    _log_command(cmd, log_path)
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise FFmpegError(
            f"{Path(cmd[0]).name} exited with code {result.returncode}: {shlex.join(cmd)}",
            cmd=cmd,
            returncode=result.returncode,
            stderr=result.stderr,
        )
    return result


def run_ffmpeg(args: list[str], log_path: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Run ffmpeg with `args` (overwrite enabled, banner hidden). Raises on failure."""
    return _run([find_binary("ffmpeg"), "-hide_banner", "-y", *args], log_path)


def run_ffprobe(args: list[str], log_path: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Run ffprobe with `args`. Raises on failure."""
    return _run([find_binary("ffprobe"), *args], log_path)


def probe(path: Path, log_path: Path | None = None) -> dict[str, Any]:
    """Return ffprobe's JSON description (format + streams) of a media file."""
    result = run_ffprobe(
        ["-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        log_path,
    )
    return json.loads(result.stdout)
