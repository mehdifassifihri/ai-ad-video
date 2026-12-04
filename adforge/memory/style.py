"""Style changes a rule may make to a style profile: few fields, always re-validated."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from adforge.models.profile import ProfileError, StyleProfile
from adforge.models.timeline import Canvas
from adforge.render.captions import check_safe_zone

ALLOWED_FIELDS = (
    "captions.font_size",
    "captions.uppercase",
    "captions.primary_color",
    "captions.highlight_color",
    "captions.max_words",
    "captions.center_y",
    "edit.avg_shot_s",
    "edit.zoom_share",
    "edit.zoom_max",
    "edit.crossfade_share",
)


class StyleChangeError(ValueError):
    """A rule's style change is not allowed or would break the profile."""


def current_values(profile: StyleProfile) -> dict[str, Any]:
    data = profile.model_dump()
    return {f: data[f.split(".")[0]][f.split(".")[1]] for f in ALLOWED_FIELDS}


def apply_style_changes(profile: StyleProfile, changes: dict[str, Any]) -> StyleProfile:
    """Profile with `changes` applied; raises StyleChangeError if any is unknown or invalid."""
    unknown = sorted(set(changes) - set(ALLOWED_FIELDS))
    if unknown:
        raise StyleChangeError(
            f"cannot change {', '.join(unknown)} (allowed: {', '.join(ALLOWED_FIELDS)})"
        )
    data = profile.model_dump()
    for field, value in changes.items():
        section, key = field.split(".")
        data[section][key] = value
    try:
        changed = StyleProfile.model_validate(data)
    except ValidationError as exc:
        details = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()
        )
        raise StyleChangeError(details) from None
    try:
        check_safe_zone(changed.captions, Canvas(), changed.name)
    except ProfileError as exc:
        raise StyleChangeError(str(exc)) from None
    return changed


def merge_changes(rule_changes: list[dict[str, Any]]) -> dict[str, Any]:
    """Several rules' changes in order: a later rule overrides an earlier one."""
    merged: dict[str, Any] = {}
    for changes in rule_changes:
        merged.update(changes)
    return merged
