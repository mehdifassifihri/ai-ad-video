"""Wire the real providers for a run (shared by the CLI and the web API)."""

from __future__ import annotations

from pathlib import Path

from adforge.assets.music.local_library import LocalMusicProvider
from adforge.assets.video.local_library import LocalLibraryVideoProvider
from adforge.assets.voice import factory as voice_factory
from adforge.llm import factory as llm_factory
from adforge.memory.store import matching_rules
from adforge.models.brief import Brief
from adforge.models.library import DEFAULT_LIBRARY, load_library
from adforge.pipeline.run import Progress, RunOutcome, run_pipeline
from adforge.transcribe.base import Transcriber


def qa_transcriber() -> Transcriber:
    from adforge.transcribe.whisper import WhisperTranscriber  # heavy: load only when used

    return WhisperTranscriber(language="en")


def start_run(
    brief: Brief,
    brief_name: str,
    runs_dir: Path,
    render_variants: list[int] | None = None,
    library: Path = DEFAULT_LIBRARY,
    progress: Progress | None = None,
) -> RunOutcome:
    """A full `adforge run`: LLM, voice, clips, music and QA from .env; rules from memory."""
    return run_pipeline(
        brief, brief_name, runs_dir,
        llm=llm_factory.get_llm_client(),
        voice=voice_factory.get_voice_provider(),
        video=LocalLibraryVideoProvider(load_library(library)),
        music=LocalMusicProvider(),
        render_variants=render_variants,
        transcriber=qa_transcriber(),
        rules=matching_rules(brief),
        progress=progress,
    )  # fmt: skip
