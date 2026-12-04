"""`adforge edit`: prepare a run folder, ask the edit agent, write everything, render."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from adforge.editor.agent import Attempt, EditError, EditResult, run_edit_agent
from adforge.editor.assemble import default_source
from adforge.editor.checks import EditContext
from adforge.editor.metrics import EditReport, edit_report
from adforge.llm.base import LLMClient
from adforge.models.library import DEFAULT_LIBRARY, load_library
from adforge.models.profile import load_profile
from adforge.models.timeline import dump_timeline
from adforge.models.transcript import dump_transcript, load_transcript
from adforge.render.pipeline import create_run_dir, link_or_copy, render_timeline
from adforge.utils.ffmpeg import append_run_log, probe

AUDIO_SUFFIXES = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"}


class RunSetupError(ValueError):
    """The run folder is missing its voiceover or transcript."""


@dataclass
class EditOutcome:
    run_dir: Path
    result: EditResult
    report: EditReport
    render: Path | None


def find_voiceover(run_dir: Path) -> Path:
    matches = sorted(
        p for p in (run_dir / "assets").glob("voiceover.*") if p.suffix.lower() in AUDIO_SUFFIXES
    )
    if not matches:
        raise RunSetupError(f"no assets/voiceover.<wav|mp3|...> in {run_dir}")
    return matches[0]


def prepare_run(source: Path, transcript: Path | None, runs_root: Path) -> Path:
    """A run folder with assets/voiceover.* and transcript.json, from a VO file or a run dir."""
    if source.is_dir():
        run_dir = source
        find_voiceover(run_dir)
    else:
        if source.suffix.lower() not in AUDIO_SUFFIXES:
            raise RunSetupError(f"expected a run folder or an audio file, got {source}")
        run_dir = create_run_dir(runs_root, source.stem)
        (run_dir / "assets").mkdir()
        link_or_copy(source.resolve(), run_dir / "assets" / f"voiceover{source.suffix.lower()}")

    target = run_dir / "transcript.json"
    if transcript is not None:
        dump_transcript(load_transcript(transcript), target)  # validates while copying
    elif not target.is_file():
        from adforge.transcribe.whisper import WhisperTranscriber

        append_run_log(run_dir / "run.log", "transcribe: faster-whisper (local)")
        dump_transcript(WhisperTranscriber().transcribe(find_voiceover(run_dir)), target)
    return run_dir


def _write_attempts(run_dir: Path, attempts: list[Attempt], product_terms: list[str]) -> None:
    llm_dir = run_dir / "llm"
    llm_dir.mkdir(exist_ok=True)
    for n, attempt in enumerate(attempts, start=1):
        data = {"product_terms": product_terms, **asdict(attempt)}
        (llm_dir / f"attempt_{n}.json").write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )


def _log_attempts(log: Path, attempts: list[Attempt]) -> None:
    for n, a in enumerate(attempts, start=1):
        verdict = "ok" if not a.problems else f"{len(a.problems)} problem(s)"
        append_run_log(log, f"edit attempt {n}: model={a.model} usage={a.usage} → {verdict}")
        for problem in a.problems:
            append_run_log(log, f"  - {problem}")


def edit_run(
    run_dir: Path,
    llm: LLMClient,
    profile_name: str = "vo_broll",
    product_terms: list[str] | None = None,
    library_path: Path = DEFAULT_LIBRARY,
    render: bool = True,
) -> EditOutcome:
    log = run_dir / "run.log"
    product_terms = product_terms or []
    voiceover = find_voiceover(run_dir)
    library = load_library(library_path)
    ctx = EditContext(
        transcript=load_transcript(run_dir / "transcript.json"),
        library=library,
        profile=load_profile(profile_name),
        vo_duration=float(probe(voiceover, log)["format"]["duration"]),
        product_terms=product_terms,
    )
    append_run_log(
        log, f"edit: llm={llm.name} profile={profile_name} products={product_terms or '-'}"
    )
    try:
        result = run_edit_agent(llm, ctx, voiceover=f"assets/{voiceover.name}")
    except EditError as exc:
        _write_attempts(run_dir, exc.attempts, product_terms)
        _log_attempts(log, exc.attempts)
        raise
    _write_attempts(run_dir, result.attempts, product_terms)
    _log_attempts(log, result.attempts)
    append_run_log(log, f"edit prompt: {result.prompt.name} v{result.prompt.version}")

    clips_dir = run_dir / "assets" / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    for clip_id in sorted({s.clip_id for s in result.decision.shots}):
        clip = library.get(clip_id)
        assert clip is not None  # checked by the agent
        dst = run_dir / default_source(clip)
        if not dst.exists():
            link_or_copy(library.file(clip), dst)

    (run_dir / "edit_decision.json").write_text(
        result.decision.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    dump_timeline(result.timeline, run_dir / "timeline.json")
    report = edit_report(result.decision, ctx)
    for line in report.lines():
        append_run_log(log, f"edit report: {line}")

    out = None
    if render:
        out = render_timeline(result.timeline, run_dir, run_dir / "render.mp4", log)
    return EditOutcome(run_dir, result, report, out)
