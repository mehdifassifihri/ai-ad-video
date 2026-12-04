"""Timeline file → self-contained run folder → render.mp4."""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from adforge.models.profile import ProfileError, load_profile
from adforge.models.timeline import Timeline, dump_timeline, load_timeline
from adforge.render.audio import SAMPLE_RATE, audio_filter, audio_inputs
from adforge.render.captions import check_safe_zone, write_ass
from adforge.render.video import (
    BITEXACT_FLAGS,
    SourceError,
    assemble_filter,
    check_sources,
    plan_segments,
    render_segment,
    resolve_path,
)
from adforge.utils.ffmpeg import append_run_log, run_ffmpeg

FINAL_CRF = "20"


def create_run_dir(runs_root: Path, slug: str) -> Path:
    """Create runs/<YYYYMMDD-HHMMSS>-<slug>/ (suffixing -2, -3... if it already exists)."""
    safe = re.sub(r"[^a-z0-9]+", "-", slug.lower()).strip("-") or "run"
    base = f"{datetime.now():%Y%m%d-%H%M%S}-{safe}"
    candidate, n = runs_root / base, 2
    while candidate.exists():
        candidate, n = runs_root / f"{base}-{n}", n + 1
    candidate.mkdir(parents=True)
    return candidate


def map_paths(data: dict[str, Any], fn: Callable[[str], str]) -> None:
    """Apply `fn` to every file path field of a dumped timeline, in place."""
    tracks = data["tracks"]
    for seg in tracks["video"]:
        seg["source"] = fn(seg["source"])
    audio = tracks["audio"]
    for key in ("voiceover", "music"):
        if audio[key] is not None:
            audio[key] = fn(audio[key])
    for cue in audio["sfx"]:
        cue["path"] = fn(cue["path"])
    for overlay in tracks["overlays"]:
        if overlay["image"] is not None:
            overlay["image"] = fn(overlay["image"])


def _link_or_copy(src: Path, dst: Path) -> None:
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def bundle_assets(timeline: Timeline, src_dir: Path, run_dir: Path) -> Timeline:
    """Copy every referenced file into run_dir/assets and return the timeline pointing there."""
    assets_dir = run_dir / "assets"
    assets_dir.mkdir(exist_ok=True)
    names: dict[Path, str] = {}

    def to_asset(path: str) -> str:
        src = resolve_path(path, src_dir)
        if src not in names:
            if not src.is_file():
                raise SourceError(f"referenced file not found: {path} (resolved to {src})")
            name = src.name
            if name in names.values():
                name = f"{len(names):02d}_{name}"
            _link_or_copy(src, assets_dir / name)
            names[src] = name
        return f"assets/{names[src]}"

    data = timeline.model_dump(mode="json")
    map_paths(data, to_asset)
    bundled = Timeline.model_validate(data)
    dump_timeline(bundled, run_dir / "timeline.json")
    return bundled


def render_timeline(
    timeline: Timeline,
    base_dir: Path,
    out: Path,
    log_path: Path | None = None,
    keep_work: bool = False,
) -> Path:
    """Render a validated timeline whose relative paths resolve against `base_dir`."""
    out = out.resolve()  # the final encode runs with cwd=out.parent
    fps = timeline.canvas.fps
    plans = plan_segments(timeline, base_dir)
    check_sources(plans, fps, log_path)
    _note_unrendered_tracks(timeline, log_path)

    work = out.parent / "work"
    work.mkdir(parents=True, exist_ok=True)
    seg_files = [
        render_segment(p, work / f"seg_{p.index:02d}.mp4", timeline, log_path) for p in plans
    ]

    voiceover = timeline.tracks.audio.voiceover
    vo_path = resolve_path(voiceover, base_dir) if voiceover else None
    video_graph, vout = assemble_filter(plans, fps)
    if timeline.tracks.captions:
        video_graph += ";" + _prepare_captions(timeline, out.parent, vout, log_path)
        vout = "[vcap]"
    audio_graph, aout = audio_filter(len(seg_files), timeline.duration)

    args: list[str] = []
    for f in seg_files:
        args += ["-i", str(f)]
    args += audio_inputs(vo_path, timeline.duration)
    args += [
        "-filter_complex", f"{video_graph};{audio_graph}",
        "-map", vout, "-map", aout,
        "-frames:v", str(round(timeline.duration * fps)),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", FINAL_CRF,
        "-pix_fmt", "yuv420p", "-r", str(fps),
        "-c:a", "aac", "-b:a", "192k", "-ar", str(SAMPLE_RATE),
        "-t", f"{timeline.duration:.6f}",
        "-movflags", "+faststart",
        *BITEXACT_FLAGS, "-map_metadata", "-1",
        str(out),
    ]  # fmt: skip
    run_ffmpeg(args, log_path, cwd=out.parent)

    if not keep_work:
        shutil.rmtree(work)
    return out


def _prepare_captions(timeline: Timeline, out_dir: Path, vin: str, log_path: Path | None) -> str:
    """Write captions.ass + fonts/ next to the output; return the subtitles filter step."""
    styles = {w.style for w in timeline.tracks.captions}
    if len(styles) > 1:
        raise ProfileError(f"captions use several styles {sorted(styles)}; use one per timeline")
    profile = load_profile(styles.pop())
    style = profile.captions
    check_safe_zone(style, timeline.canvas, profile.name)
    fonts = out_dir / "fonts"
    fonts.mkdir(exist_ok=True)
    if not (fonts / style.font_file).exists():
        shutil.copy2(style.font_path, fonts / style.font_file)
    write_ass(timeline.tracks.captions, style, timeline.canvas, out_dir / "captions.ass")
    append_run_log(log_path, f"captions: {len(timeline.tracks.captions)} words, '{profile.name}'")
    return f"{vin}subtitles=filename=captions.ass:fontsdir=fonts[vcap]"


def _note_unrendered_tracks(timeline: Timeline, log_path: Path | None) -> None:
    tracks = timeline.tracks
    pending = {
        "music (M3)": tracks.audio.music is not None,
        "sfx (M3)": bool(tracks.audio.sfx),
        "overlays": bool(tracks.overlays),
    }
    for name, present in pending.items():
        if present:
            append_run_log(log_path, f"note: {name} present in timeline but not rendered yet")


def render_timeline_file(
    timeline_path: Path, runs_root: Path = Path("runs"), keep_work: bool = False
) -> Path:
    """Validate a timeline file, bundle it into a new run folder and render render.mp4 there."""
    timeline = load_timeline(timeline_path)
    src_dir = timeline_path.resolve().parent
    check_sources(plan_segments(timeline, src_dir), timeline.canvas.fps)  # fail before mkdir
    run_dir = create_run_dir(runs_root, timeline_path.stem)
    log_path = run_dir / "run.log"
    append_run_log(log_path, f"render: {timeline_path.resolve()}")
    bundled = bundle_assets(timeline, src_dir, run_dir)
    return render_timeline(bundled, run_dir, run_dir / "render.mp4", log_path, keep_work)
