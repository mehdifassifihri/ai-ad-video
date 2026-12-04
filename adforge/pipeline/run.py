"""`adforge run`: brief → plan → voice → clips + music → body edit → 5 hook variants."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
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
from adforge.memory.store import Rule
from adforge.memory.style import apply_style_changes, merge_changes
from adforge.models.brief import Brief
from adforge.models.library import Clip, ClipLibrary
from adforge.models.plan import dump_plan
from adforge.models.profile import StyleProfile, dump_profile, load_profile, load_profile_file
from adforge.models.qa import QAReport, RunQAReport, dump_report
from adforge.models.timeline import Timeline, dump_timeline, load_timeline
from adforge.models.transcript import Transcript, dump_transcript
from adforge.pipeline.hooks import (
    Windows,
    build_variant,
    hook_segments,
    join_voiceover,
    rank_hook_clips,
)
from adforge.planner.planner import PlanError, run_planner
from adforge.planner.report import plan_report
from adforge.qa.fix import Rebuild, qa_with_fixes
from adforge.qa.repeats import find_repeats, source_window
from adforge.render.pipeline import create_run_dir, link_or_copy, render_timeline
from adforge.transcribe.base import Transcriber
from adforge.utils.ffmpeg import append_run_log

Progress = Callable[[str], None]  # receives short stage messages ("render hook 2/5")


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
    qa: QAReport | None = None


@dataclass
class RunOutcome:
    run_dir: Path
    variants: list[Variant] = field(default_factory=list)
    report_lines: list[str] = field(default_factory=list)
    qa: RunQAReport = field(default_factory=RunQAReport)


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
    transcriber: Transcriber | None = None,
    rules: list[Rule] | None = None,
    progress: Progress | None = None,
) -> RunOutcome:
    """Everything after this needs no API: the run folder re-renders on its own."""
    run_dir = create_run_dir(runs_root, brief_name)
    log = run_dir / "run.log"
    (run_dir / "brief.json").write_text(brief.model_dump_json(indent=2) + "\n", encoding="utf-8")
    append_run_log(log, f"run: llm={llm.name} voice={voice.name} video={video.name}")
    outcome = RunOutcome(run_dir)
    rules = rules or []
    base = with_caption_style(load_profile(brief.format), brief)
    profile = apply_rules(rules, base, run_dir, log)
    planner_rules = [r.rule_text for r in rules if "planner" in r.applies_to]
    editor_rules = [r.rule_text for r in rules if "editor" in r.applies_to]

    def stage(message: str) -> None:
        append_run_log(log, f"stage: {message}")
        if progress is not None:
            progress(message)

    # 1. plan
    stage("plan: writing the script, 5 hooks and the shot list")
    try:
        planned = run_planner(llm, brief, corrections=planner_rules, profile=profile)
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
    stage(f"voice: body + {len(plan.hooks)} hooks ({voice.name})")
    body_text = " ".join(plan.script)
    body_t = _voice(voice, body_text, "body", run_dir, log)
    hook_ts = [
        _voice(voice, hook.text, f"hook_{i}", run_dir, log)
        for i, hook in enumerate(plan.hooks, start=1)
    ]

    # 3. clips + music
    stage("clips + music: picking footage and a track")
    library = video.clips_for(plan)
    append_run_log(log, f"clips offered to the editor: {', '.join(c.id for c in library.clips)}")
    music_src = music.pick(brief.music_mood)
    music_dst = run_dir / "assets" / "music" / music_src.name
    music_dst.parent.mkdir(parents=True, exist_ok=True)
    link_or_copy(music_src, music_dst)

    # 4. body edit (edit agent)
    stage("edit: cutting the body")
    ctx = EditContext(
        transcript=body_t,
        library=library,
        profile=profile,
        vo_duration=body_t.duration,
        product_terms=brief.mention_terms,
    )
    try:
        edited = run_edit_agent(
            llm, ctx, voiceover="../assets/voice/body.wav", source_of=clip_source,
            corrections=editor_rules,
        )  # fmt: skip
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
    body_windows: Windows = {}
    for shot, seg in zip(edited.decision.shots, edited.timeline.tracks.video, strict=True):
        body_windows.setdefault(shot.clip_id, []).append(source_window(seg))

    # 5. hook variants
    stage("variants: joining each hook to the body")
    variants_dir = run_dir / "variants"
    variants_dir.mkdir()
    opening_clips = {s.clip_id for s in edited.decision.shots[:2]}  # no repeat near the join

    def make_variant(i: int, avoid: frozenset[str] = frozenset()) -> tuple[Timeline, list[str]]:
        hook, hook_t = plan.hooks[i - 1], hook_ts[i - 1]
        hook_len = snap(hook_t.duration)
        ranked = rank_hook_clips(hook, library, avoid=opening_clips | avoid)
        segs, clip_ids = hook_segments(
            hook, hook_t, hook_len, ranked, profile, clip_source, used=body_windows
        )
        timeline = build_variant(
            segs, hook_t, hook_len, edited.timeline,
            voiceover=f"../assets/voice/variant_{i}.wav",
            music=f"../assets/music/{music_src.name}",
            caption_style=profile.name,
            kinetic=profile.captions.kinetic if edited.timeline.tracks.phrases else None,
        )  # fmt: skip
        dump_timeline(timeline, variants_dir / f"hook_{i}.json")
        _copy_clips(run_dir, library, set(clip_ids))
        append_run_log(
            log, f"variant {i}: hook {hook_len:.2f} s ({', '.join(clip_ids)}) + body "
            f"→ {timeline.duration:.2f} s"
        )  # fmt: skip
        return timeline, clip_ids

    hook_clips: dict[int, list[str]] = {}
    for i, hook in enumerate(plan.hooks, start=1):
        join_voiceover(
            run_dir / "assets" / "voice" / f"hook_{i}.wav",
            run_dir / "assets" / "voice" / "body.wav",
            snap(hook_ts[i - 1].duration),
            run_dir / "assets" / "voice" / f"variant_{i}.wav",
            log,
        )
        timeline, hook_clips[i] = make_variant(i)
        path = variants_dir / f"hook_{i}.json"
        outcome.variants.append(Variant(i, hook.text, hook.angle, timeline.duration, path))
    _copy_clips(run_dir, library, used)
    (run_dir / "clips_offered.json").write_text(
        json.dumps([c.id for c in library.clips], indent=2) + "\n", encoding="utf-8"
    )

    # 6. render + QA (no paid API from here on)
    def repick(i: int) -> Rebuild:
        def rebuild(report: QAReport) -> Timeline | None:
            path = variants_dir / f"hook_{i}.json"
            current = load_timeline(path)
            n_hook = len(hook_clips[i])
            bad = {
                hook_clips[i][k]
                for r in find_repeats(path.with_suffix(".mp4"), current, variants_dir)
                for k in (r.first, r.second)
                if k < n_hook
            }
            if not bad:
                return None  # the repeat is inside the body: not something to re-pick here
            timeline, clips = make_variant(i, avoid=frozenset(bad))
            if clips == hook_clips[i]:
                return None
            hook_clips[i] = clips
            render_variant(path, log, profile)
            return timeline

        return rebuild

    todo = [v for v in outcome.variants if render_variants is None or v.index in render_variants]
    for n, variant in enumerate(todo, start=1):
        stage(f"render: hook {variant.index} ({n}/{len(todo)})")
        variant.render = render_variant(variant.timeline, log, profile)
        stage(f"qa: hook {variant.index} ({n}/{len(todo)})")
        variant.qa = qa_variant(variant.timeline, transcriber, log, repick(variant.index), profile)
        outcome.qa.add(variant.timeline.stem, variant.qa)
        dump_report(outcome.qa, run_dir / "qa_report.json")
    stage("done")
    return outcome


def qa_variant(
    timeline_path: Path,
    transcriber: Transcriber | None,
    log: Path | None,
    rebuild: Rebuild | None = None,
    profile: StyleProfile | None = None,
) -> QAReport:
    report = qa_with_fixes(
        timeline_path.with_suffix(".mp4"), load_timeline(timeline_path), timeline_path.parent,
        transcriber, log, rebuild, profile,
    )  # fmt: skip
    dump_report(report, timeline_path.with_suffix(".qa.json"))
    return report


def render_variant(
    timeline_path: Path, log: Path | None, profile: StyleProfile | None = None
) -> Path:
    timeline = load_timeline(timeline_path)
    out = timeline_path.with_suffix(".mp4")
    append_run_log(log, f"render: {timeline_path.name}")
    return render_timeline(timeline, timeline_path.parent, out, log, profile=profile)


def with_caption_style(profile: StyleProfile, brief: Brief) -> StyleProfile:
    """The brief's caption_style, if it sets one, overrides the profile's default."""
    if brief.caption_style is None or brief.caption_style == profile.captions.caption_style:
        return profile
    captions = profile.captions.model_copy(update={"caption_style": brief.caption_style})
    return profile.model_copy(update={"captions": captions})


def apply_rules(rules: list[Rule], base: StyleProfile, run_dir: Path, log: Path) -> StyleProfile:
    """Style changes from the rules → the run's profile.yaml; every rule → rules_applied.json."""
    changes = merge_changes([r.style_changes for r in rules if "style" in r.applies_to])
    profile = apply_style_changes(base, changes) if changes else base
    dump_profile(profile, run_dir / "profile.yaml")
    (run_dir / "rules_applied.json").write_text(
        json.dumps([r.model_dump(mode="json") for r in rules], indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    for rule in rules:
        append_run_log(log, f"rule applied: {rule.describe()}")
    if changes:
        append_run_log(log, f"style changes: {changes}")
    return profile


def run_profile(run_dir: Path) -> StyleProfile | None:
    """The profile a run was made with (None for runs from before M8: built-in profiles)."""
    path = run_dir / "profile.yaml"
    return load_profile_file(path) if path.is_file() else None


def rerender_run(
    run_dir: Path, only: list[int] | None = None, transcriber: Transcriber | None = None
) -> tuple[list[Path], RunQAReport]:
    """Re-render (and re-check) every variant from the run folder alone (no API calls)."""
    paths = sorted(
        p for p in (run_dir / "variants").glob("hook_*.json") if re.fullmatch(r"hook_\d+", p.stem)
    )
    if not paths:
        raise FileNotFoundError(f"no variants/hook_*.json in {run_dir}")
    log = run_dir / "run.log"
    append_run_log(log, "rerender: from the run folder, no API calls")
    profile = run_profile(run_dir)
    qa = RunQAReport()
    outs = []
    for path in paths:
        if only is not None and int(path.stem.split("_")[1]) not in only:
            continue
        outs.append(render_variant(path, log, profile))
        qa.add(path.stem, qa_variant(path, transcriber, log, profile=profile))
    dump_report(qa, run_dir / "qa_report.json")
    return outs, qa
