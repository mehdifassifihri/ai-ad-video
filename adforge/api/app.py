"""Local web API for the React app: runs, review, rules and starting new runs.

Serve with `adforge serve` (127.0.0.1 only). Paid APIs are called only by POST /api/jobs (a run)
and POST /api/rules/propose (one LLM call); everything else reads and writes local files.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from adforge.api.jobs import JobManager, JobRunner, real_runner
from adforge.api.schemas import (
    ApproveOut,
    ExampleBrief,
    Job,
    JobIn,
    Meta,
    ProposeIn,
    ProposeOut,
    Providers,
    ReviewIn,
    RunDetail,
    RunSummary,
    Variant,
)
from adforge.assets.music.local_library import LocalMusicProvider
from adforge.memory import store
from adforge.memory.export import approve_variant, exports_dir, reject_variant, slug
from adforge.memory.review import RunView, list_runs, load_run, proposal_for_run
from adforge.memory.style import StyleChangeError, apply_style_changes
from adforge.models.brief import Brief
from adforge.models.profile import CAPTION_STYLES, available_profiles, load_profile
from adforge.utils.ffmpeg import run_ffmpeg

ROOT = Path(__file__).resolve().parents[2]
WEB_DIST = ROOT / "web" / "dist"
EXAMPLES_DIR = ROOT / "fixtures" / "briefs"
RUN_NAME = re.compile(r"^[\w.-]+$")
FORMATS = ["vo_broll", "ai_ugc"]


def created_at(run_name: str) -> str:
    try:
        return datetime.strptime(run_name[:15], "%Y%m%d-%H%M%S").isoformat()
    except ValueError:
        return ""


def providers() -> Providers:
    """Which providers .env selects and whether their keys are set (never the values)."""
    load_dotenv()
    llm = os.environ.get("ADFORGE_LLM", "anthropic").strip().lower()
    llm_ready = {
        "openai": bool(os.environ.get("OPENAI_API_KEY")),
        "anthropic": True,  # may use `ant auth login` instead of a key: checked on first call
        "fake": True,
    }.get(llm, False)
    voice = os.environ.get("ADFORGE_VOICE", "elevenlabs").strip().lower()
    voice_ready = (
        bool(os.environ.get("ELEVENLABS_API_KEY") and os.environ.get("ELEVENLABS_VOICE_ID"))
        if voice == "elevenlabs"
        else voice in ("say", "fake")
    )
    return Providers(llm=llm, llm_ready=llm_ready, voice=voice, voice_ready=voice_ready)


def validate_rule(rule: store.Rule) -> None:
    """A style rule must be valid on every profile it can apply to."""
    if not rule.style_changes:
        return
    names = [rule.scope_value] if rule.scope == "format" else available_profiles()
    for name in names:
        try:
            apply_style_changes(load_profile(name), rule.style_changes)
        except StyleChangeError as exc:
            raise HTTPException(400, f"profile '{name}': {exc}") from None


def create_app(
    runs_dir: Path = Path("runs"),
    job_runner: JobRunner = real_runner,
    web_dist: Path = WEB_DIST,
) -> FastAPI:
    runs_dir = runs_dir.resolve()
    runs_dir.mkdir(parents=True, exist_ok=True)
    jobs = JobManager(runs_dir, job_runner)
    app = FastAPI(title="adforge", version="0.1.0")
    app.state.jobs = jobs

    def run_dir(name: str) -> Path:
        path = (runs_dir / name).resolve()
        if not RUN_NAME.match(name) or path.parent != runs_dir or not (path / "variants").is_dir():
            raise HTTPException(404, f"no run named '{name}'")
        return path

    def variants_of(view: RunView) -> list[Variant]:
        out = []
        for v in view.variants:
            timeline = view.path / "variants" / f"hook_{v.index}.json"
            duration = json.loads(timeline.read_text())["duration"] if timeline.is_file() else None
            url = f"/media/runs/{view.path.name}/variants/hook_{v.index}.mp4" if v.video else None
            poster = (
                f"/api/runs/{view.path.name}/variants/{v.index}/poster.jpg" if v.video else None
            )
            out.append(Variant(index=v.index, hook=v.hook, angle=v.angle, video_url=url,
                               poster_url=poster, duration=duration, qa=v.qa,
                               decision=v.decision))  # fmt: skip
        return out

    @app.get("/api/meta")
    def meta() -> Meta:
        examples = [
            ExampleBrief(name=p.stem, brief=Brief.model_validate_json(p.read_text()))
            for p in sorted(EXAMPLES_DIR.glob("*.json"))
        ]
        moods = sorted({m for t in LocalMusicProvider().index.tracks for m in t.moods})
        return Meta(
            formats=FORMATS, music_moods=moods, caption_styles=list(CAPTION_STYLES),
            providers=providers(), examples=examples,
        )  # fmt: skip

    @app.get("/api/runs")
    def runs() -> list[RunSummary]:
        out = []
        for path in list_runs(runs_dir):
            try:
                view = load_run(path)
            except (OSError, ValueError):
                continue  # a run that failed half-way: no plan yet
            out.append(RunSummary(
                name=path.name, product=view.brief.product, brand=view.brief.brand,
                format=view.brief.format, created=created_at(path.name),
                qa_status=view.qa_status, approved=view.approved,
                rendered=sum(v.video is not None for v in view.variants),
            ))  # fmt: skip
        return out

    @app.get("/api/runs/{name}")
    def run(name: str) -> RunDetail:
        view = load_run(run_dir(name))
        return RunDetail(
            name=name, created=created_at(name), brief=view.brief, qa_status=view.qa_status,
            rules_applied=[store.Rule.model_validate(r) for r in view.rules_applied],
            variants=variants_of(view),
        )  # fmt: skip

    @app.post("/api/runs/{name}/variants/{index}/approve")
    def approve(name: str, index: int, body: ReviewIn) -> ApproveOut:
        path = run_dir(name)
        variant = next((v for v in load_run(path).variants if v.index == index), None)
        if variant is None or variant.video is None:
            raise HTTPException(404, f"hook {index} of {name} is not rendered")
        if variant.qa is not None and variant.qa.status == "needs_attention" and not body.force:
            raise HTTPException(409, "QA says this ad needs attention; approve anyway?")
        out = approve_variant(path, index, body.note)
        return ApproveOut(export=out.name, folder=str(exports_dir()))

    @app.post("/api/runs/{name}/variants/{index}/reject")
    def reject(name: str, index: int, body: ReviewIn) -> dict[str, str]:
        reject_variant(run_dir(name), index, body.note)
        return {"status": "rejected"}

    @app.get("/api/runs/{name}/variants/{index}/poster.jpg", include_in_schema=False)
    def poster(name: str, index: int) -> FileResponse:
        """A still from 1 s in (made once with ffmpeg, kept next to the video)."""
        video = run_dir(name) / "variants" / f"hook_{index}.mp4"
        if not video.is_file():
            raise HTTPException(404, f"hook {index} of {name} is not rendered")
        still = video.with_suffix(".poster.jpg")
        if not still.is_file() or still.stat().st_mtime < video.stat().st_mtime:
            run_ffmpeg(["-ss", "1.0", "-i", str(video), "-frames:v", "1", "-vf", "scale=540:-2",
                        "-q:v", "4", str(still)])  # fmt: skip
        return FileResponse(still, media_type="image/jpeg")

    @app.get("/api/rules")
    def rules() -> list[store.Rule]:
        return store.list_rules()

    @app.post("/api/rules/propose")
    def propose(body: ProposeIn) -> ProposeOut:
        from adforge.llm import LLMError
        from adforge.llm import factory as llm_factory
        from adforge.memory.writer import RuleError

        path = run_dir(body.run)
        try:
            proposal, before = proposal_for_run(
                llm_factory.get_llm_client(), body.note, path, body.variant
            )
        except RuleError as exc:
            raise HTTPException(422, f"could not turn the note into a valid rule: {exc}") from None
        except LLMError as exc:
            raise HTTPException(502, f"LLM call failed: {exc}") from None
        return ProposeOut(rule=proposal.to_rule(source_run=body.run), before=before)

    @app.post("/api/rules")
    def save_rule(rule: store.Rule) -> store.Rule:
        if rule.scope != "global" and not rule.scope_value.strip():
            raise HTTPException(400, f"a '{rule.scope}' rule needs a scope value")
        if rule.scope == "format" and rule.scope_value not in available_profiles():
            raise HTTPException(400, f"unknown format '{rule.scope_value}'")
        validate_rule(rule)
        return store.add_rule(rule.model_copy(update={"id": None, "active": True}))

    @app.post("/api/rules/{rule_id}/off")
    def rule_off(rule_id: int) -> dict[str, str]:
        if not store.deactivate_rule(rule_id):
            raise HTTPException(404, f"no rule #{rule_id}")
        return {"status": "off"}

    @app.post("/api/jobs")
    def start_job(body: JobIn) -> Job:
        if body.variants and not set(body.variants) <= {1, 2, 3, 4, 5}:
            raise HTTPException(422, "variants must be hook numbers 1-5")
        return jobs.submit(body.brief, slug(body.name or body.brief.product)[:40], body.variants)

    @app.get("/api/jobs")
    def list_jobs() -> list[Job]:
        return jobs.all()

    @app.get("/api/jobs/{job_id}")
    def job(job_id: str) -> Job:
        found = jobs.get(job_id)
        if found is None:
            raise HTTPException(404, f"no job '{job_id}'")
        return found

    app.mount("/media/runs", StaticFiles(directory=runs_dir), name="runs")

    if (web_dist / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=web_dist / "assets"), name="web-assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            if path.startswith(("api/", "media/")):
                raise HTTPException(404)
            file = (web_dist / path).resolve()
            if path and file.is_file() and file.is_relative_to(web_dist.resolve()):
                return FileResponse(file)
            return FileResponse(web_dist / "index.html")  # client-side routes

    return app
