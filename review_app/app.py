"""Review app: watch each run's ads, approve/reject them, and turn notes into rules.

Run: uv run streamlit run review_app/app.py
All logic lives in adforge.memory; this file only lays out the page.
"""

from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from adforge.memory.export import approve_variant, exports_dir, reject_variant
from adforge.memory.review import (
    RunView,
    VariantView,
    list_runs,
    load_run,
    profile_for,
    proposal_for_run,
)
from adforge.memory.store import Rule, add_rule, deactivate_rule, list_rules
from adforge.memory.style import StyleChangeError, apply_style_changes

RUNS_DIR = Path(os.environ.get("ADFORGE_RUNS_DIR", "runs"))
STATUS_ICON = {"passed": "✅", "fixed": "🛠️", "needs_attention": "⚠️"}
PER_ROW = 3

st.set_page_config(page_title="adforge review", layout="wide")


def qa_label(status: str) -> str:
    return f"{STATUS_ICON.get(status, '·')} {status}"


def show_qa(variant: VariantView) -> None:
    if variant.qa is None:
        st.caption("QA: not checked")
        return
    st.markdown(f"**QA:** {qa_label(variant.qa.status)}")
    for fix in variant.qa.fixes:
        st.caption(f"auto-fix: {fix}")
    with st.expander("QA checks"):
        st.dataframe(
            [
                {"check": i.check,
                 "result": "skip" if i.skipped else ("ok" if i.passed else "FAIL"),
                 "detail": i.detail}
                for i in variant.qa.items
            ],
            hide_index=True,
            use_container_width=True,
        )  # fmt: skip


def review_buttons(run: RunView, variant: VariantView) -> None:
    i = variant.index
    note = st.text_area("Note", key=f"note_{i}", placeholder="e.g. captions too small")
    risky = variant.qa is not None and variant.qa.status == "needs_attention"
    anyway = st.checkbox("Approve despite QA", key=f"anyway_{i}") if risky else True
    left, mid, right = st.columns(3)
    if left.button("Approve", key=f"approve_{i}", disabled=not anyway, type="primary"):
        out = approve_variant(run.path, i, note)
        st.success(f"Exported: {out.name}")
    if mid.button("Reject", key=f"reject_{i}"):
        reject_variant(run.path, i, note)
        st.info("Rejected")
    if right.button("Note → rule", key=f"rule_{i}", disabled=not note.strip()):
        from adforge.llm.factory import get_llm_client

        with st.spinner("Writing a rule from your note…"):
            try:
                proposal, before = proposal_for_run(get_llm_client(), note, run.path, i)
            except Exception as exc:  # shown to the reviewer, nothing saved
                st.error(f"Could not write a rule: {exc}")
                return
        st.session_state["proposal"] = {
            "rule": proposal.to_rule(source_run=run.path.name).model_dump(),
            "before": before,
            "run": str(run.path),
        }


def proposal_form() -> None:
    pending = st.session_state.get("proposal")
    if not pending:
        return
    rule = Rule.model_validate(pending["rule"])
    st.subheader("Proposed rule: check it, then save")
    text = st.text_input("Rule", value=rule.rule_text)
    scope = st.selectbox(
        "Scope",
        ["format", "brand", "global"],
        index=["format", "brand", "global"].index(rule.scope),
    )
    scope_value = st.text_input("Scope value", value=rule.scope_value, disabled=scope == "global")
    st.write("Applies to: " + ", ".join(rule.applies_to))
    for field, value in rule.style_changes.items():
        st.write(f"`{field}`: {pending['before'].get(field)} → **{value}**")
    save, discard = st.columns(2)
    if save.button("Save rule", type="primary"):
        value = "" if scope == "global" else scope_value
        final = rule.model_copy(update={"rule_text": text, "scope": scope, "scope_value": value})
        run = load_run(Path(pending["run"]))
        try:
            if final.style_changes:
                apply_style_changes(profile_for(run.path, run.brief), final.style_changes)
        except StyleChangeError as exc:
            st.error(str(exc))
            return
        saved = add_rule(final)
        st.session_state.pop("proposal")
        st.success(f"Saved rule #{saved.id}. The next matching run will use it.")
    if discard.button("Discard"):
        st.session_state.pop("proposal")
        st.rerun()


def review_tab() -> None:
    runs = list_runs(RUNS_DIR)
    if not runs:
        st.info(f"No runs in {RUNS_DIR}/ yet. Make one: `adforge run fixtures/briefs/<brief>.json`")
        return
    views = {p.name: load_run(p) for p in runs}
    name = st.sidebar.radio(
        "Runs",
        list(views),
        format_func=lambda n: (
            f"{n} · {qa_label(views[n].qa_status)} · {views[n].approved} approved"
        ),
    )
    run = views[name]
    st.header(run.brief.product)
    st.write(f"**Angle:** {run.brief.angle}")
    st.write(f"**CTA:** {run.brief.cta} · **Format:** {run.brief.format}")
    if run.rules_applied:
        with st.expander(f"{len(run.rules_applied)} rule(s) applied to this run"):
            for r in run.rules_applied:
                st.write(f"- #{r['id']} {r['rule_text']}")
    proposal_form()
    for start in range(0, len(run.variants), PER_ROW):
        for col, variant in zip(st.columns(PER_ROW), run.variants[start : start + PER_ROW],
                                strict=False):  # fmt: skip
            with col:
                st.markdown(f"#### Hook {variant.index} · {variant.angle.replace('_', ' ')}")
                st.write(f"“{variant.hook}”")
                if variant.video:
                    st.video(str(variant.video))
                else:
                    st.caption("not rendered")
                if variant.decision:
                    st.caption(f"last review: {variant.decision}")
                show_qa(variant)
                if variant.video:
                    review_buttons(run, variant)
    st.caption(f"Approved ads are copied to {exports_dir()}/")


def rules_tab() -> None:
    rules = list_rules()
    if not rules:
        st.info("No rules yet. Write a note under an ad and press “Note → rule”.")
    for rule in rules:
        left, right = st.columns([5, 1])
        left.write(rule.describe() + ("" if rule.active else "  *(off)*"))
        if rule.active and right.button("Turn off", key=f"off_{rule.id}"):
            deactivate_rule(rule.id)
            st.rerun()


review, rules = st.tabs(["Review", "Rules"])
with review:
    review_tab()
with rules:
    rules_tab()
