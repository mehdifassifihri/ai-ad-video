"""`adforge run`: brief → plan → voice → clips + music → body edit → 5 hook variants."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from adforge.assets.music.base import MusicProvider
from adforge.assets.video.base import VideoProvider
from adforge.assets.voice.base import VoiceProvider
from adforge.editor.agent import EditError, run_edit_agent
from adforge.editor.assemble import snap
from adforge.editor.checks import EditContext
from adforge.editor.metrics import edit_report
from adforge.llm.base import LLMClient
from adforge.llm.structured import log_attempts, save_attempts
from adforge.models.brief import Brief
from adforge.models.library import Clip, ClipLibrary
from adforge.models.plan import dump_plan
from adforge.models.profile import load_profile
from adforge.models.timeline import dump_timeline, load_timeline
from adforge.models.transcript import Transcript, dump_transcript
from adforge.pipeline.hooks import build_variant, hook_segments, join_voiceover, rank_hook_clips
from adforge.planner.planner import PlanError, run_planner
from adforge.planner.report import plan_report
from adforge.render.pipeline import create_run_dir, link_or_copy, render_timeline
from adforge.utils.ffmpeg import append_run_log


def clip_source(clip: Clip) -> str:
    """Path of a clip as seen from body/ and variants/ (both one level below the run dir)."""
    return f"../assets/clips/{Path(clip.path).name}"


@dataclass
class Variant:
    index: int
    hook: str
    angle: str
    duration: float
    timeline: Path
    render: Path | None = None


@dataclass
class RunOutcome:
    run_dir: Path
    variants: list[Variant] = field(default_factory=list)
    report_lines: list[str] = field(default_factory=list)


def _copy_clips(run_dir: Path, library: ClipLibrary, clip_ids: set[str]) -> None:
    clips_dir = run_dir / "assets" / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    for clip_id in sorted(clip_ids):
        clip = library.get(clip_id)
        assert clip is not None
        dst = clips_dir / Path(clip.path).name
        if not dst.exists():
            link_or_copy(library.file(clip), dst)


def _voice(voice: VoiceProvider, text: str, name: str, run_dir: Path, log: Path) -> Transcript:
    transcript = voice.synthesize(text, run_dir / "assets" / "voice" / f"{name}.wav", log)
    dump_transcript(transcript, run_dir / "transcripts" / f"{name}.json")
    return transcript


def run_pipeline(
    brief: Brief,
    brief_name: str,
    runs_root: Path,
    llm: LLMClient,
    voice: VoiceProvider,
    video: VideoProvider,
    music: MusicProvider,
    render_variants: list[int] | None = None,
) -> RunOutcome:
    """Everything after this needs no API: the run folder re-renders on its own."""
    run_dir = create_run_dir(runs_root, brief_name)
    log = run_dir / "run.log"
    (run_dir / "brief.json").write_text(brief.model_dump_json(indent=2) + "\n", encoding="utf-8")
    append_run_log(log, f"run: llm={llm.name} voice={voice.name} video={video.name}")
    outcome = RunOutcome(run_dir)
    profile = load_profile(brief.format)

    # 1. plan
    try:
        planned = run_planner(llm, brief)
    except PlanError as exc:
        save_attempts(run_dir, exc.attempts, prefix="plan")
        log_attempts(log, exc.attempts, "plan")
        exc.run_dir = run_dir
        raise
    save_attempts(run_dir, planned.attempts, prefix="plan")
    log_attempts(log, planned.attempts, "plan")
    plan = planned.plan
    dump_plan(plan, run_dir / "plan.json")
    outcome.report_lines += [f"plan: {line}" for line in plan_report(plan, brief).lines()]

    # 2. voice: body once, each hook separately
    body_text = " ".join(plan.script)
    body_t = _voice(voice, body_text, "body", run_dir, log)
    hook_ts = [
        _voice(voice, hook.text, f"hook_{i}", run_dir, log)
        for i, hook in enumerate(plan.hooks, start=1)
    ]

    # 3. clips + music
    library = video.clips_for(plan)
    append_run_log(log, f"clips offered to the editor: {', '.join(c.id for c in library.clips)}")
    music_src = music.pick(brief.music_mood)
    music_dst = run_dir / "assets" / "music" / music_src.name
    music_dst.parent.mkdir(parents=True, exist_ok=True)
    link_or_copy(music_src, music_dst)

    # 4. body edit (edit agent)
    ctx = EditContext(
        transcript=body_t,
        library=library,
        profile=profile,
        vo_duration=body_t.duration,
        product_terms=brief.mention_terms,
    )
    try:
        edited = run_edit_agent(
            llm, ctx, voiceover="../assets/voice/body.wav", source_of=clip_source
        )
    except EditError as exc:
        save_attempts(run_dir, exc.attempts, prefix="edit")
        log_attempts(log, exc.attempts, "edit")
        exc.run_dir = run_dir
        raise
    save_attempts(run_dir, edited.attempts, prefix="edit")
    log_attempts(log, edited.attempts, "edit")
    body_dir = run_dir / "body"
    body_dir.mkdir()
    (body_dir / "edit_decision.json").write_text(
        edited.decision.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    dump_timeline(edited.timeline, body_dir / "timeline.json")
    outcome.report_lines += [f"body edit: {ln}" for ln in edit_report(edited.decision, ctx).lines()]
    used = {s.clip_id for s in edited.decision.shots}

    # 5. hook variants
    variants_dir = run_dir / "variants"
    variants_dir.mkdir()
    opening_clips = {s.clip_id for s in edited.decision.shots[:2]}  # no repeat near the join
    for i, (hook, hook_t) in enumerate(zip(plan.hooks, hook_ts, strict=True), start=1):
        hook_len = snap(hook_t.duration)
        ranked = rank_hook_clips(hook, library, avoid=opening_clips)
        segs = hook_segments(hook, hook_t, hook_len, ranked, profile, clip_source)
        used |= {c.id for c in ranked[: len(segs)]}
        join_voiceover(
            run_dir / "assets" / "voice" / f"hook_{i}.wav",
            run_dir / "assets" / "voice" / "body.wav",
            hook_len,
            run_dir / "assets" / "voice" / f"variant_{i}.wav",
            log,
        )
        timeline = build_variant(
            segs, hook_t, hook_len, edited.timeline,
            voiceover=f"../assets/voice/variant_{i}.wav",
            music=f"../assets/music/{music_src.name}",
            caption_style=profile.name,
        )  # fmt: skip
        path = variants_dir / f"hook_{i}.json"
        dump_timeline(timeline, path)
        append_run_log(
            log, f"variant {i}: hook {hook_len:.2f} s + body → {timeline.duration:.2f} s"
        )
        outcome.variants.append(Variant(i, hook.text, hook.angle, timeline.duration, path))
    _copy_clips(run_dir, library, used)
    (run_dir / "clips_offered.json").write_text(
        json.dumps([c.id for c in library.clips], indent=2) + "\n", encoding="utf-8"
    )

    # 6. render (no API from here on)
    for variant in outcome.variants:
        if render_variants is None or variant.index in render_variants:
            variant.render = render_variant(variant.timeline, log)
    return outcome


def render_variant(timeline_path: Path, log: Path | None) -> Path:
    timeline = load_timeline(timeline_path)
    out = timeline_path.with_suffix(".mp4")
    append_run_log(log, f"render: {timeline_path.name}")
    return render_timeline(timeline, timeline_path.parent, out, log)


def rerender_run(run_dir: Path, only: list[int] | None = None) -> list[Path]:
    """Re-render every variant from the run folder alone (no API calls)."""
    paths = sorted((run_dir / "variants").glob("hook_*.json"))
    if not paths:
        raise FileNotFoundError(f"no variants/hook_*.json in {run_dir}")
    log = run_dir / "run.log"
    append_run_log(log, "rerender: from the run folder, no API calls")
    return [
        render_variant(p, log) for p in paths if only is None or int(p.stem.split("_")[1]) in only
    ]
