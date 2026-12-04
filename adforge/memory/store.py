"""Correction memory: rules learned from human reviews, and the reviews themselves (SQLite)."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from adforge.models.brief import Brief

DEFAULT_DB = Path(__file__).resolve().parents[2] / "memory.sqlite"

Scope = Literal["brand", "format", "global"]
Target = Literal["planner", "editor", "style"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scope TEXT NOT NULL CHECK (scope IN ('brand', 'format', 'global')),
    scope_value TEXT NOT NULL DEFAULT '',
    rule_text TEXT NOT NULL,
    applies_to TEXT NOT NULL DEFAULT '[]',
    style_changes TEXT NOT NULL DEFAULT '{}',
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    source_run TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run TEXT NOT NULL,
    variant TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('approved', 'rejected')),
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
"""


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = None
    scope: Scope
    scope_value: str = ""
    rule_text: str
    applies_to: list[Target] = Field(default_factory=list)
    style_changes: dict[str, Any] = Field(default_factory=dict)
    active: bool = True
    created_at: str = ""
    source_run: str = ""

    def matches(self, brief: Brief) -> bool:
        if not self.active:
            return False
        if self.scope == "global":
            return True
        wanted = self.scope_value.strip().lower()
        actual = brief.format if self.scope == "format" else brief.brand
        return bool(wanted) and wanted == actual.strip().lower()

    def describe(self) -> str:
        where = self.scope if self.scope == "global" else f"{self.scope}={self.scope_value}"
        changes = ", ".join(f"{k}={v}" for k, v in self.style_changes.items())
        return f"#{self.id} [{where} → {', '.join(self.applies_to)}] {self.rule_text}" + (
            f" ({changes})" if changes else ""
        )


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = None
    run: str
    variant: str
    decision: Literal["approved", "rejected"]
    note: str = ""
    created_at: str = ""


def db_path() -> Path:
    return Path(os.environ.get("ADFORGE_MEMORY_DB") or DEFAULT_DB)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@contextmanager
def connect(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(path or db_path())
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def _rule(row: sqlite3.Row) -> Rule:
    data = dict(row)
    data["applies_to"] = json.loads(data["applies_to"])
    data["style_changes"] = json.loads(data["style_changes"])
    data["active"] = bool(data["active"])
    return Rule.model_validate(data)


def add_rule(rule: Rule, path: Path | None = None) -> Rule:
    created = rule.created_at or _now()
    with connect(path) as conn:
        cur = conn.execute(
            "INSERT INTO rules (scope, scope_value, rule_text, applies_to, style_changes, active,"
            " created_at, source_run) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (rule.scope, rule.scope_value, rule.rule_text, json.dumps(rule.applies_to),
             json.dumps(rule.style_changes), int(rule.active), created, rule.source_run),
        )  # fmt: skip
    return rule.model_copy(update={"id": cur.lastrowid, "created_at": created})


def list_rules(path: Path | None = None, active_only: bool = False) -> list[Rule]:
    query = "SELECT * FROM rules" + (" WHERE active = 1" if active_only else "") + " ORDER BY id"
    with connect(path) as conn:
        return [_rule(r) for r in conn.execute(query)]


def deactivate_rule(rule_id: int, path: Path | None = None) -> bool:
    with connect(path) as conn:
        return conn.execute("UPDATE rules SET active = 0 WHERE id = ?", (rule_id,)).rowcount > 0


def matching_rules(brief: Brief, path: Path | None = None) -> list[Rule]:
    """Active rules for this brief, oldest first (later rules win on style changes)."""
    return [r for r in list_rules(path, active_only=True) if r.matches(brief)]


def add_review(review: Review, path: Path | None = None) -> Review:
    created = review.created_at or _now()
    with connect(path) as conn:
        cur = conn.execute(
            "INSERT INTO reviews (run, variant, decision, note, created_at) VALUES (?, ?, ?, ?, ?)",
            (review.run, review.variant, review.decision, review.note, created),
        )
    return review.model_copy(update={"id": cur.lastrowid, "created_at": created})


def reviews_for(run: str, path: Path | None = None) -> list[Review]:
    with connect(path) as conn:
        rows = conn.execute("SELECT * FROM reviews WHERE run = ? ORDER BY id", (run,))
        return [Review.model_validate(dict(r)) for r in rows]


def latest_decisions(run: str, path: Path | None = None) -> dict[str, Review]:
    """The most recent review of each variant of a run."""
    return {r.variant: r for r in reviews_for(run, path)}
