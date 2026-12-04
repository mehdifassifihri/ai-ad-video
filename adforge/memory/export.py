"""Approved variants → exports/ with names ad platforms (Meta, AppLovin) handle cleanly."""

from __future__ import annotations

import json
import os
import re
import shutil
import unicodedata
from datetime import date
from pathlib import Path

from adforge.memory.store import Review, add_review
from adforge.models.brief import Brief
from adforge.utils.ffmpeg import probe

DEFAULT_EXPORTS = Path(__file__).resolve().parents[2] / "exports"


def exports_dir() -> Path:
    return Path(os.environ.get("ADFORGE_EXPORTS_DIR") or DEFAULT_EXPORTS)


def slug(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-") or "x"


def export_name(brief: Brief, angle: str, index: int, duration: float, day: date) -> str:
    """<brand>_<product>_<format>_<angle>-h<N>_9x16_<dur>s_<yyyymmdd>.mp4"""
    parts = [
        slug(brief.brand or brief.product.split()[0]),
        slug(brief.product),
        slug(brief.format),
        f"{slug(angle)}-h{index}",
        "9x16",
        f"{round(duration)}s",
        day.strftime("%Y%m%d"),
    ]
    return "_".join(parts) + ".mp4"


def variant_angle(run_dir: Path, index: int) -> str:
    plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
    return plan["hooks"][index - 1]["angle"]


def approve_variant(
    run_dir: Path,
    index: int,
    note: str = "",
    out_dir: Path | None = None,
    db: Path | None = None,
    day: date | None = None,
) -> Path:
    """Record the approval and copy variants/hook_<index>.mp4 into exports/."""
    video = run_dir / "variants" / f"hook_{index}.mp4"
    if not video.is_file():
        raise FileNotFoundError(f"{video} does not exist (render it first)")
    brief = Brief.model_validate_json((run_dir / "brief.json").read_text(encoding="utf-8"))
    duration = float(probe(video)["format"]["duration"])
    name = export_name(brief, variant_angle(run_dir, index), index, duration, day or date.today())
    out_dir = out_dir or exports_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / name
    shutil.copy2(video, out)
    add_review(
        Review(run=run_dir.name, variant=f"hook_{index}", decision="approved", note=note), db
    )
    return out


def reject_variant(run_dir: Path, index: int, note: str = "", db: Path | None = None) -> None:
    add_review(
        Review(run=run_dir.name, variant=f"hook_{index}", decision="rejected", note=note), db
    )
