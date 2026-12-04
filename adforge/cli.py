"""Command-line entry point: `python -m adforge.cli --help`."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer
from dotenv import load_dotenv
from pydantic import ValidationError

from adforge import __version__
from adforge.models.library import DEFAULT_LIBRARY
from adforge.models.profile import ProfileError, load_profile
from adforge.models.timeline import Timeline, dump_timeline, load_timeline, timeline_json_schema
from adforge.models.transcript import dump_transcript, load_transcript
from adforge.render.captions import captions_from_transcript
from adforge.render.pipeline import map_paths, render_timeline_file
from adforge.render.video import SourceError, resolve_path
from adforge.utils.ffmpeg import FFmpegError, find_binary, has_filter, probe

if TYPE_CHECKING:
    from adforge.models.qa import QAReport
    from adforge.transcribe.base import Transcriber

app = typer.Typer(
    help="Agentic Ad Editor: brief → timeline JSON → rendered 9:16 ad.",
    no_args_is_help=True,
    add_completion=False,
)

ENV_KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID")
LIBASS_HINT = (
    "brew tap homebrew-ffmpeg/ffmpeg && brew uninstall --ignore-dependencies ffmpeg && "
    "brew install homebrew-ffmpeg/ffmpeg/ffmpeg"
)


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
    if ok:
        if has_filter("subtitles"):
            typer.echo("[ok]      subtitles filter (libass): captions can be burned in")
        else:
            ok = False
            typer.echo(
                f"[missing] subtitles filter (libass). Install with:\n          {LIBASS_HINT}"
            )
    for key in ENV_KEYS:
        status = "[set]    " if os.environ.get(key) else "[unset]  "
        typer.echo(f"{status} {key}")
    from adforge.render.overlay.remotion import PROJECT_DIR, remotion_ready

    if remotion_ready():
        typer.echo("[ok]      Remotion (captions_remotion/): kinetic_stack captions can render")
    else:
        node = "found" if shutil.which("node") else "missing (brew install node)"
        typer.echo(
            f"[missing] Remotion for kinetic_stack captions (optional): node {node}; then "
            f"`cd {PROJECT_DIR.name} && npm install`"
        )
    if not os.environ.get("ANTHROPIC_API_KEY"):
        ant = "found" if shutil.which("ant") else "not installed (brew install anthropics/tap/ant)"
        typer.echo(
            f"          Claude for `adforge edit`: set the key or run `ant auth login` (ant {ant})"
        )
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
    except (SourceError, ProfileError) as exc:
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
def transcribe(
    audio: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="Audio file.")],
    out: Annotated[Path | None, typer.Option("-o", "--out", help="Transcript JSON path.")] = None,
    model: Annotated[str, typer.Option(help="Whisper model size.")] = "small",
    language: Annotated[str | None, typer.Option(help="Force a language, e.g. en.")] = None,
) -> None:
    """Transcribe audio to word-level timings with faster-whisper (local, free)."""
    from adforge.transcribe.whisper import WhisperTranscriber

    out = out or audio.with_suffix(".transcript.json")
    transcript = WhisperTranscriber(model=model, language=language).transcribe(audio)
    dump_transcript(transcript, out)
    typer.echo(f"{out}")
    typer.echo(f"{len(transcript.words)} words, {transcript.duration:.2f} s, {transcript.language}")


def _relocate_paths(timeline: Timeline, src_dir: Path, dst_dir: Path) -> Timeline:
    """Rewrite relative asset paths so they still resolve after moving the timeline file."""
    data = timeline.model_dump(mode="json")
    map_paths(data, lambda p: os.path.relpath(resolve_path(p, src_dir), dst_dir))
    return Timeline.model_validate(data)


@app.command()
def caption(
    timeline: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="Timeline JSON.")],
    transcript: Annotated[
        Path, typer.Argument(exists=True, dir_okay=False, help="Transcript JSON.")
    ],
    style: Annotated[str, typer.Option(help="Style profile name.")] = "vo_broll",
    out: Annotated[Path | None, typer.Option("-o", "--out", help="Output timeline.")] = None,
) -> None:
    """Fill a timeline's captions track from a transcript (writes a new timeline file)."""
    try:
        load_profile(style)
        tl = load_timeline(timeline)
    except ProfileError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from None
    except ValidationError as exc:
        typer.echo(f"Invalid timeline: {timeline}", err=True)
        typer.echo("\n".join(format_validation_error(exc)), err=True)
        raise typer.Exit(code=2) from None
    out = out or timeline.with_name(f"{timeline.stem}_captioned.json")
    words = captions_from_transcript(load_transcript(transcript), tl.duration, style)
    tl.tracks.captions = words
    tl = _relocate_paths(tl, timeline.resolve().parent, out.resolve().parent)
    dump_timeline(tl, out)
    typer.echo(f"{out}")
    typer.echo(f"{len(words)} caption words, style '{style}'")


@app.command()
def loudness(
    media: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="Audio/video file.")],
) -> None:
    """Measure integrated loudness and true peak (target -14 ±1 LUFS, <= -1 dBTP)."""
    from adforge.qa.loudness import measure_loudness

    report = measure_loudness(media)
    verdict = "[ok]" if report.passed else "[fail]"
    typer.echo(
        f"{report.integrated_lufs:.1f} LUFS, true peak {report.true_peak_dbtp:.1f} dBTP  {verdict}"
    )
    for problem in report.problems():
        typer.echo(f"  {problem}")
    if not report.passed:
        raise typer.Exit(code=1)


@app.command()
def edit(
    source: Annotated[
        Path, typer.Argument(exists=True, help="A run folder, or a voiceover audio file.")
    ],
    transcript: Annotated[
        Path | None,
        typer.Option(exists=True, dir_okay=False, help="Use this transcript (skips Whisper)."),
    ] = None,
    profile: Annotated[str, typer.Option(help="Style profile name.")] = "vo_broll",
    product: Annotated[
        list[str] | None,
        typer.Option(help="Product term the agent must cover with a product clip (repeatable)."),
    ] = None,
    library: Annotated[
        Path, typer.Option(exists=True, dir_okay=False, help="Clip library index.")
    ] = DEFAULT_LIBRARY,
    runs_dir: Annotated[Path, typer.Option(help="Where new run folders are created.")] = Path(
        "runs"
    ),
    do_render: Annotated[bool, typer.Option("--render/--no-render", help="Render after.")] = True,
) -> None:
    """Edit agent: Claude picks the shots for a voiceover → timeline.json (+ render.mp4)."""
    from adforge.editor.agent import EditError
    from adforge.editor.run import RunSetupError, edit_run, prepare_run
    from adforge.llm import LLMError
    from adforge.llm.factory import get_llm_client
    from adforge.models.library import LibraryError

    try:
        load_profile(profile)
        llm = get_llm_client()
        run_dir = prepare_run(source, transcript, runs_dir)
        typer.echo(f"run: {run_dir}")
        outcome = edit_run(run_dir, llm, profile, product or [], library, do_render)
    except (ProfileError, RunSetupError, LibraryError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from None
    except EditError as exc:
        typer.echo(f"The edit agent failed twice; see {run_dir / 'llm'}", err=True)
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from None
    except LLMError as exc:
        typer.echo(f"LLM call failed: {exc}", err=True)
        raise typer.Exit(code=1) from None
    except FFmpegError as exc:
        typer.echo(f"FFmpeg failed: {exc}", err=True)
        raise typer.Exit(code=1) from None

    attempts = outcome.result.attempts
    typer.echo(f"edit: {len(attempts)} attempt(s), model {attempts[-1].model}")
    for n, shot in enumerate(outcome.result.decision.shots):
        word = outcome.result.timeline.tracks.video[n]
        typer.echo(f"  {word.start:6.2f}s  {shot.clip_id:<38} {shot.why}")
    for line in outcome.report.lines():
        typer.echo(line)
    typer.echo(f"{run_dir / 'timeline.json'}")
    if outcome.render:
        typer.echo(f"{outcome.render}")


@app.command()
def plan(
    brief: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="Brief JSON file.")],
    runs_dir: Annotated[Path, typer.Option(help="Where run folders are created.")] = Path("runs"),
) -> None:
    """Planner: brief → script, 5 hooks and a shot list (runs/<id>/plan.json)."""
    from adforge.llm import LLMError
    from adforge.llm.factory import get_llm_client
    from adforge.models.brief import load_brief
    from adforge.models.plan import word_count
    from adforge.planner.planner import PlanError
    from adforge.planner.run import plan_run

    try:
        parsed = load_brief(brief)
        outcome = plan_run(parsed, brief.stem, get_llm_client(), runs_dir)
    except ValidationError as exc:
        typer.echo(f"Invalid brief: {brief}", err=True)
        typer.echo("\n".join(format_validation_error(exc)), err=True)
        raise typer.Exit(code=2) from None
    except PlanError as exc:
        typer.echo(f"The planner failed twice; see {exc.run_dir or runs_dir}/llm", err=True)
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from None
    except LLMError as exc:
        typer.echo(f"LLM call failed: {exc}", err=True)
        raise typer.Exit(code=1) from None

    result = outcome.result
    typer.echo(f"run: {outcome.run_dir}")
    typer.echo(f"plan: {len(result.attempts)} attempt(s), model {result.attempts[-1].model}")
    typer.echo("\nHOOKS")
    for i, hook in enumerate(result.plan.hooks, start=1):
        typer.echo(f"  {i}. [{hook.angle}] {hook.text}  ({word_count(hook.text)} words)")
    typer.echo("\nSCRIPT")
    for i, line in enumerate(result.plan.script):
        typer.echo(f"  {i:>2}  {line}")
    typer.echo("\nSHOTS")
    for shot in result.plan.shot_list:
        lines = ",".join(str(i) for i in shot.lines)
        hint = f"{shot.duration_hint:4.1f}s"
        typer.echo(f"  {shot.id:<4} {hint}  lines {lines:<6} {shot.description}")
    typer.echo("\nREPORT")
    for line in outcome.report.lines():
        typer.echo(f"  {line}")
    typer.echo(f"\n{outcome.run_dir / 'plan.json'}")


def _qa_transcriber() -> Transcriber:
    from adforge.pipeline import factory

    return factory.qa_transcriber()


def _qa_summary(report: QAReport) -> str:
    failed = ", ".join(report.failed_checks())
    fixes = f"; fixed: {'; '.join(report.fixes)}" if report.fixes else ""
    return f"{report.status}" + (f" (failed: {failed})" if failed else "") + fixes


@app.command()
def qa(
    video: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="Rendered ad.")],
    timeline: Annotated[
        Path | None,
        typer.Option(
            exists=True, dir_okay=False, help="Its timeline (enables caption/repeat checks)."
        ),
    ] = None,
    fix: Annotated[bool, typer.Option(help="Auto-fix loudness in place, then re-check.")] = False,
    out: Annotated[Path | None, typer.Option(help="Write the QA report JSON here.")] = None,
) -> None:
    """Check a rendered ad: loudness, duration, format, captions, safe zone, repeated footage."""
    from adforge.models.qa import dump_report
    from adforge.qa.fix import qa_with_fixes
    from adforge.qa.run import run_qa

    tl = load_timeline(timeline) if timeline else None
    base = timeline.resolve().parent if timeline else None
    transcriber = _qa_transcriber() if tl and tl.tracks.captions else None
    try:
        if fix:
            report = qa_with_fixes(video, tl, base, transcriber)
        else:
            report = run_qa(video, tl, base, transcriber)
    except FFmpegError as exc:
        typer.echo(f"FFmpeg failed: {exc}", err=True)
        raise typer.Exit(code=1) from None
    for item in report.items:
        mark = "skip" if item.skipped else ("ok" if item.passed else "FAIL")
        typer.echo(f"  [{mark:>4}] {item.check:<18} {item.detail}")
    if out:
        dump_report(report, out)
    typer.echo(f"QA: {_qa_summary(report)}")
    if not report.passed:
        raise typer.Exit(code=1)


def _parse_variants(value: str | None) -> list[int] | None:
    if not value:
        return None
    try:
        return sorted({int(v) for v in value.split(",") if v.strip()})
    except ValueError:
        raise typer.BadParameter("use hook numbers like 1,3") from None


@app.command()
def run(
    brief: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="Brief JSON file.")],
    runs_dir: Annotated[Path, typer.Option(help="Where run folders are created.")] = Path("runs"),
    variants: Annotated[
        str | None, typer.Option(help="Only render these hooks, e.g. 1,3 (default: all 5).")
    ] = None,
    library: Annotated[
        Path, typer.Option(exists=True, dir_okay=False, help="Clip library index.")
    ] = DEFAULT_LIBRARY,
    caption_style: Annotated[
        str | None, typer.Option(help="hormozi | kinetic_stack (overrides the brief/profile).")
    ] = None,
) -> None:
    """Brief → plan → voice → clips + music → edit → 5 finished ads (runs/<id>/variants/)."""
    from adforge.assets.voice.base import VoiceError
    from adforge.llm import LLMError
    from adforge.llm.structured import StructuredError
    from adforge.memory.style import StyleChangeError
    from adforge.models.brief import Brief, load_brief
    from adforge.models.library import LibraryError
    from adforge.pipeline import factory
    from adforge.render.overlay import OverlayError

    only = _parse_variants(variants)
    try:
        parsed = load_brief(brief)
        if caption_style is not None:
            parsed = Brief.model_validate({**parsed.model_dump(), "caption_style": caption_style})
        outcome = factory.start_run(
            parsed, brief.stem, runs_dir, only, library,
            progress=lambda stage: typer.echo(f"… {stage}", err=True),
        )  # fmt: skip
    except ValidationError as exc:
        typer.echo(f"Invalid brief: {brief}", err=True)
        typer.echo("\n".join(format_validation_error(exc)), err=True)
        raise typer.Exit(code=2) from None
    except (ProfileError, LibraryError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from None
    except StyleChangeError as exc:
        typer.echo(f"A saved rule's style change is invalid: {exc}", err=True)
        typer.echo(
            "See `adforge rules list` and turn it off with `adforge rules off <id>`.", err=True
        )
        raise typer.Exit(code=2) from None
    except StructuredError as exc:
        typer.echo(f"Failed after one retry; see {exc.run_dir or runs_dir}/llm", err=True)
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from None
    except (LLMError, VoiceError) as exc:
        typer.echo(f"Provider call failed: {exc}", err=True)
        raise typer.Exit(code=1) from None
    except FFmpegError as exc:
        typer.echo(f"FFmpeg failed: {exc}", err=True)
        raise typer.Exit(code=1) from None
    except OverlayError as exc:
        typer.echo(f"Caption overlay failed: {exc}", err=True)
        raise typer.Exit(code=1) from None

    typer.echo(f"run: {outcome.run_dir}")
    for line in outcome.report_lines:
        typer.echo(f"  {line}")
    typer.echo("\nVARIANTS")
    for v in outcome.variants:
        out = v.render or "(not rendered)"
        typer.echo(f"  hook {v.index} [{v.angle}] {v.duration:5.2f} s  {v.hook}")
        typer.echo(f"         {out}")
        if v.qa is not None:
            typer.echo(f"         QA: {_qa_summary(v.qa)}")
    if outcome.variants and any(v.qa for v in outcome.variants):
        typer.echo(f"\nQA: {outcome.qa.status}  ({outcome.run_dir / 'qa_report.json'})")


@app.command()
def rerender(
    run_dir: Annotated[Path, typer.Argument(exists=True, file_okay=False, help="Run folder.")],
    variants: Annotated[str | None, typer.Option(help="Only these hooks, e.g. 1,3.")] = None,
) -> None:
    """Re-render a run's variants from its folder alone (no API calls)."""
    from adforge.pipeline.run import rerender_run
    from adforge.render.overlay import OverlayError

    try:
        outs, qa = rerender_run(run_dir, _parse_variants(variants), _qa_transcriber())
    except FileNotFoundError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from None
    except (ValidationError, SourceError) as exc:
        typer.echo(f"Cannot re-render: {exc}", err=True)
        raise typer.Exit(code=2) from None
    except FFmpegError as exc:
        typer.echo(f"FFmpeg failed: {exc}", err=True)
        raise typer.Exit(code=1) from None
    except OverlayError as exc:
        typer.echo(f"Caption overlay failed: {exc}", err=True)
        raise typer.Exit(code=1) from None
    for out in outs:
        typer.echo(f"{out}\n  QA: {_qa_summary(qa.variants[out.stem])}")
    typer.echo(f"QA: {qa.status}  ({run_dir / 'qa_report.json'})")


rules_app = typer.Typer(help="Correction rules learned from reviews (memory.sqlite).")
app.add_typer(rules_app, name="rules")


@rules_app.command("list")
def rules_list(
    all_rules: Annotated[bool, typer.Option("--all", help="Include switched-off rules.")] = False,
) -> None:
    """Show the saved rules."""
    from adforge.memory.store import list_rules

    rules = list_rules(active_only=not all_rules)
    if not rules:
        typer.echo("no rules yet")
    for rule in rules:
        typer.echo(rule.describe() + ("" if rule.active else "  (off)"))


@rules_app.command("off")
def rules_off(rule_id: Annotated[int, typer.Argument(help="Rule number.")]) -> None:
    """Switch a rule off (it stays in the history)."""
    from adforge.memory.store import deactivate_rule

    if not deactivate_rule(rule_id):
        typer.echo(f"no rule #{rule_id}", err=True)
        raise typer.Exit(code=2)
    typer.echo(f"rule #{rule_id} is off")


@rules_app.command("note")
def rules_note(
    note: Annotated[str, typer.Argument(help='What to change, e.g. "captions too small".')],
    run: Annotated[Path, typer.Option(exists=True, file_okay=False, help="Run the note is about.")],
    variant: Annotated[int | None, typer.Option(help="Hook number the note is about.")] = None,
    yes: Annotated[bool, typer.Option("--yes", help="Save without asking.")] = False,
) -> None:
    """Turn a review note into a rule (LLM), show it, and save it once you confirm."""
    from adforge.llm import LLMError
    from adforge.llm.factory import get_llm_client
    from adforge.memory.review import proposal_for_run
    from adforge.memory.store import add_rule
    from adforge.memory.writer import RuleError

    try:
        proposal, before = proposal_for_run(get_llm_client(), note, run, variant)
    except RuleError as exc:
        typer.echo(f"Could not turn the note into a valid rule: {exc}", err=True)
        raise typer.Exit(code=2) from None
    except LLMError as exc:
        typer.echo(f"LLM call failed: {exc}", err=True)
        raise typer.Exit(code=1) from None
    rule = proposal.to_rule(source_run=run.name)
    typer.echo(f"Proposed rule: {rule.rule_text}")
    where = rule.scope if rule.scope == "global" else f"{rule.scope} = {rule.scope_value}"
    typer.echo(f"  applies to: {', '.join(rule.applies_to)}   scope: {where}")
    for field, value in rule.style_changes.items():
        typer.echo(f"  {field}: {before.get(field)} → {value}")
    if not yes and not typer.confirm("Save this rule?", default=False):
        typer.echo("not saved")
        return
    saved = add_rule(rule)
    typer.echo(f"saved rule #{saved.id}; the next matching run will use it")


@app.command()
def approve(
    run_dir: Annotated[Path, typer.Argument(exists=True, file_okay=False, help="Run folder.")],
    variant: Annotated[int, typer.Argument(help="Hook number to approve.")],
    note: Annotated[str, typer.Option(help="Optional review note.")] = "",
) -> None:
    """Approve a variant: record it and copy it to exports/ with an ad-platform filename."""
    from adforge.memory.export import approve_variant

    try:
        out = approve_variant(run_dir, variant, note)
    except FileNotFoundError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from None
    typer.echo(f"approved → {out}")


@app.command()
def serve(
    port: Annotated[int, typer.Option(help="Port on 127.0.0.1.")] = 8000,
    runs_dir: Annotated[Path, typer.Option(help="Run folders to serve.")] = Path("runs"),
) -> None:
    """Start the local web API (and the web app once `npm run build` has been run in web/)."""
    import uvicorn

    from adforge.api.app import WEB_DIST, create_app

    if not (WEB_DIST / "index.html").is_file():
        typer.echo("web app not built: API only (use `npm run dev` in web/ for the UI)", err=True)
    typer.echo(f"adforge on http://127.0.0.1:{port}")
    uvicorn.run(create_app(runs_dir), host="127.0.0.1", port=port, log_level="warning")


@app.command("api-schema")
def api_schema(
    out: Annotated[Path, typer.Option(help="Where to write the OpenAPI JSON.")] = Path(
        "web/openapi.json"
    ),
) -> None:
    """Write the web API's OpenAPI schema (the web app generates its TypeScript types from it)."""
    import tempfile

    from adforge.api.app import create_app

    with tempfile.TemporaryDirectory() as tmp:
        spec = create_app(Path(tmp)).openapi()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    typer.echo(str(out))


@app.command()
def schema() -> None:
    """Print the Timeline JSON schema."""
    typer.echo(json.dumps(timeline_json_schema(), indent=2))


if __name__ == "__main__":
    app()
