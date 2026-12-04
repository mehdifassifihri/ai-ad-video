"""Request/response models of the web API (the front end's types are generated from these)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from adforge.memory.store import Rule
from adforge.models.brief import Brief
from adforge.models.qa import QAReport


class ExampleBrief(BaseModel):
    name: str
    brief: Brief


class Providers(BaseModel):
    llm: str
    llm_ready: bool
    voice: str
    voice_ready: bool


class Meta(BaseModel):
    formats: list[str]
    music_moods: list[str]
    caption_styles: list[str]
    providers: Providers
    examples: list[ExampleBrief]


class RunSummary(BaseModel):
    name: str
    product: str
    brand: str
    format: str
    created: str  # ISO date-time from the run folder name
    qa_status: str
    rendered: int
    approved: int


class Variant(BaseModel):
    index: int
    hook: str
    angle: str
    video_url: str | None
    poster_url: str | None
    duration: float | None
    qa: QAReport | None
    decision: Literal["approved", "rejected", ""] = ""


class RunDetail(BaseModel):
    name: str
    created: str
    brief: Brief
    qa_status: str
    rules_applied: list[Rule]
    variants: list[Variant]


class ReviewIn(BaseModel):
    note: str = ""
    force: bool = False  # approve even though QA says needs_attention


class ApproveOut(BaseModel):
    export: str  # file name in exports/
    folder: str


class ProposeIn(BaseModel):
    run: str
    variant: int | None = None
    note: str = Field(min_length=1)


class ProposeOut(BaseModel):
    rule: Rule
    before: dict[str, Any]


class JobIn(BaseModel):
    brief: Brief
    name: str = Field(default="", description="short name for the run folder; default: product")
    variants: list[int] | None = Field(
        default=None, description="render only these hooks (1-5); default: all"
    )


JobStatus = Literal["queued", "running", "done", "failed"]


class Job(BaseModel):
    id: str
    name: str
    status: JobStatus = "queued"
    stage: str = ""
    stages: list[str] = Field(default_factory=list)
    run: str | None = None
    error: str | None = None
    created: str
