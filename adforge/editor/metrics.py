"""Edit report: the numbers the M4 gate reads (pacing vs profile, product coverage)."""

from __future__ import annotations

from dataclasses import dataclass

from adforge.editor.assemble import shot_times, timeline_duration
from adforge.editor.checks import EditContext, product_mentions, shot_at_word
from adforge.editor.decision import EditDecision


@dataclass(frozen=True)
class EditReport:
    shots: int
    duration: float
    avg_shot_s: float
    min_shot_s: float
    max_shot_s: float
    target_avg_s: float
    zoom_share: float
    product_mentions: int
    product_mentions_covered: int
    first_product_s: float | None

    def lines(self) -> list[str]:
        first = f"{self.first_product_s:.2f} s" if self.first_product_s is not None else "never"
        return [
            f"shots: {self.shots} over {self.duration:.2f} s",
            f"shot length: avg {self.avg_shot_s:.2f} s (profile {self.target_avg_s} s), "
            f"min {self.min_shot_s:.2f}, max {self.max_shot_s:.2f}",
            f"zoomed shots: {self.zoom_share:.0%}",
            f"first product shot at: {first}",
            f"product mentions on a product clip: "
            f"{self.product_mentions_covered}/{self.product_mentions}",
        ]


def edit_report(decision: EditDecision, ctx: EditContext) -> EditReport:
    duration = timeline_duration(ctx.vo_duration)
    times = shot_times(decision, ctx.transcript, duration)
    lengths = [end - start for start, end in times]
    product_ids = ctx.library.product_ids
    mentions = product_mentions(ctx.transcript, ctx.product_terms)
    covered = sum(
        decision.shots[shot_at_word(decision, w)].clip_id in product_ids for w in mentions
    )
    first_product = next(
        (t[0] for s, t in zip(decision.shots, times, strict=True) if s.clip_id in product_ids),
        None,
    )
    zoomed = sum(abs(s.zoom_to - s.zoom_from) > 1e-6 for s in decision.shots)
    return EditReport(
        shots=len(lengths),
        duration=duration,
        avg_shot_s=sum(lengths) / len(lengths),
        min_shot_s=min(lengths),
        max_shot_s=max(lengths),
        target_avg_s=ctx.profile.edit.avg_shot_s,
        zoom_share=zoomed / len(lengths),
        product_mentions=len(mentions),
        product_mentions_covered=covered,
        first_product_s=first_product,
    )
