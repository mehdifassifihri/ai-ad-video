"""Runs started from the browser: one at a time, in a background thread, progress kept in memory."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from adforge.api.schemas import Job
from adforge.models.brief import Brief
from adforge.pipeline.run import Progress

# (brief, run name, runs dir, progress, hooks to render or None) → the run folder's name
JobRunner = Callable[[Brief, str, Path, Progress, list[int] | None], str]


def real_runner(
    brief: Brief, name: str, runs_dir: Path, progress: Progress, variants: list[int] | None
) -> str:
    from adforge.pipeline.factory import start_run

    return start_run(brief, name, runs_dir, variants, progress=progress).run_dir.name


class JobManager:
    def __init__(self, runs_dir: Path, runner: JobRunner = real_runner) -> None:
        self.runs_dir = runs_dir
        self.runner = runner
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="adforge-run")

    def submit(self, brief: Brief, name: str, variants: list[int] | None = None) -> Job:
        job = Job(
            id=uuid.uuid4().hex[:12],
            name=name,
            created=datetime.now().isoformat(timespec="seconds"),
        )
        with self._lock:
            self._jobs[job.id] = job
        self._pool.submit(self._run, job.id, brief, variants)
        return job.model_copy()

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return job.model_copy(deep=True) if job else None

    def all(self) -> list[Job]:
        with self._lock:
            return [j.model_copy(deep=True) for j in reversed(self._jobs.values())]

    def _update(self, job_id: str, **changes: object) -> None:
        with self._lock:
            job = self._jobs[job_id]
            for key, value in changes.items():
                setattr(job, key, value)

    def _progress(self, job_id: str) -> Progress:
        def report(stage: str) -> None:
            with self._lock:
                job = self._jobs[job_id]
                job.stage = stage
                job.stages.append(stage)

        return report

    def _run(self, job_id: str, brief: Brief, variants: list[int] | None) -> None:
        self._update(job_id, status="running", stage="starting")
        name = self._jobs[job_id].name
        try:
            run = self.runner(brief, name, self.runs_dir, self._progress(job_id), variants)
        except Exception as exc:  # reported to the browser; the run folder keeps the details
            self._update(job_id, status="failed", error=f"{type(exc).__name__}: {exc}")
            return
        self._update(job_id, status="done", run=run, stage="done")

    def wait_idle(self, timeout: float = 60.0) -> None:
        """Tests: block until every queued job has finished."""
        self._pool.submit(lambda: None).result(timeout=timeout)
