"""Video track: per-segment trim/scale/crop/zoom, then cuts and crossfades into one stream."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from adforge.models.timeline import Timeline, VideoSegment
from adforge.utils.ffmpeg import probe, run_ffmpeg

# Flags that keep encoder versions and timestamps out of the output (rule 4: deterministic).
BITEXACT_FLAGS = ["-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact"]
INTERMEDIATE_CRF = "16"


class SourceError(ValueError):
    """A segment's source file is missing or too short for what the timeline asks."""


@dataclass(frozen=True)
class SegmentPlan:
    """Frame-exact plan for one segment, derived from the timeline."""

    index: int
    segment: VideoSegment
    source: Path
    start_frame: int
    frames: int  # frames visible on the timeline
    tail_frames: int  # extra frames played under the next segment's crossfade

    @property
    def total_frames(self) -> int:
        return self.frames + self.tail_frames


def plan_segments(timeline: Timeline, base_dir: Path) -> list[SegmentPlan]:
    fps = timeline.canvas.fps
    segments = timeline.tracks.video
    plans = []
    for i, seg in enumerate(segments):
        start_frame = round(seg.start * fps)
        nxt = segments[i + 1] if i + 1 < len(segments) else None
        tail = round(nxt.transition.duration * fps) if nxt else 0
        plans.append(
            SegmentPlan(
                index=i,
                segment=seg,
                source=resolve_path(seg.source, base_dir),
                start_frame=start_frame,
                frames=round(seg.end * fps) - start_frame,
                tail_frames=tail,
            )
        )
    return plans


def resolve_path(path: str, base_dir: Path) -> Path:
    p = Path(path)
    return p if p.is_absolute() else (base_dir / p).resolve()


def check_sources(plans: list[SegmentPlan], fps: int, log_path: Path | None = None) -> None:
    """Fail fast if any source is missing or shorter than in_point + needed length."""
    for plan in plans:
        label = f"tracks.video[{plan.index}] ({plan.segment.source})"
        if not plan.source.is_file():
            raise SourceError(f"{label}: file not found at {plan.source}")
        available = float(probe(plan.source, log_path)["format"]["duration"])
        needed = plan.segment.in_point + plan.total_frames / fps
        if needed > available + 1e-3:
            raise SourceError(
                f"{label}: needs {needed:.2f} s (in_point {plan.segment.in_point:.2f} + "
                f"{plan.total_frames / fps:.2f} s) but the clip is only {available:.2f} s long"
            )


def _segment_filter(plan: SegmentPlan, width: int, height: int, fps: int) -> str:
    cover = (
        f"fps={fps},scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={width}:{height},setsar=1"
    )
    seg = plan.segment
    if not seg.has_zoom:
        return cover
    # zoompan on a 2x frame avoids the sub-pixel jitter it has at native size.
    ramp = max(plan.frames - 1, 1)
    zoom = f"{seg.zoom_from}+({seg.zoom_to}-{seg.zoom_from})*min(on/{ramp}\\,1)"
    return (
        f"{cover},scale={width * 2}:{height * 2}:flags=lanczos,"
        f"zoompan=z='{zoom}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:"
        f"s={width}x{height}:fps={fps}"
    )


def render_segment(
    plan: SegmentPlan, out: Path, timeline: Timeline, log_path: Path | None = None
) -> Path:
    """Trim, cover-crop and zoom one segment into a 1080x1920 intermediate."""
    c = timeline.canvas
    run_ffmpeg(
        [
            "-ss", f"{plan.segment.in_point:.6f}",
            "-i", str(plan.source),
            "-vf", _segment_filter(plan, c.width, c.height, c.fps),
            "-frames:v", str(plan.total_frames),
            "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", INTERMEDIATE_CRF,
            "-pix_fmt", "yuv420p", "-r", str(c.fps),
            *BITEXACT_FLAGS, "-map_metadata", "-1",
            str(out),
        ],
        log_path,
    )  # fmt: skip
    return out


def assemble_filter(plans: list[SegmentPlan], fps: int) -> tuple[str, str]:
    """Build the filter_complex chaining segment inputs [0:v]..[n:v]; return (graph, out label)."""
    # concat changes the timebase and xfade needs both inputs to match, so normalize everything.
    parts = [f"[{p.index}:v]fps={fps},format=yuv420p,settb=AVTB[s{p.index}]" for p in plans]
    if len(plans) == 1:
        return f"{parts[0]};[s0]null[vout]", "[vout]"
    current = "[s0]"
    for plan in plans[1:]:
        i = plan.index
        label = "[vout]" if i == len(plans) - 1 else f"[v{i}]"
        transition = plan.segment.transition
        if transition.type == "crossfade":
            fade = plans[i - 1].tail_frames / fps
            offset = plan.start_frame / fps
            parts.append(
                f"{current}[s{i}]xfade=transition=fade:duration={fade:.6f}:"
                f"offset={offset:.6f},settb=AVTB{label}"
            )
        else:
            parts.append(f"{current}[s{i}]concat=n=2:v=1:a=0,settb=AVTB{label}")
        current = label
    return ";".join(parts), "[vout]"
