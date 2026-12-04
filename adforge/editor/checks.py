"""Post-checks on an edit. Each problem is a sentence the edit agent can act on in its retry."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from adforge.editor.assemble import shot_times, timeline_duration
from adforge.editor.decision import CROSSFADE_S, EditDecision
from adforge.models.library import ClipLibrary
from adforge.models.profile import StyleProfile
from adforge.models.timeline import line_tokens, phrase_token
from adforge.models.transcript import Transcript

MAX_PHRASE_WORDS = 5
MIN_WORDS_FOR_EMPHASIS = 3  # phrases this long need one big word
REUSE_OVERLAP_S = 0.5  # same as the QA repeated_footage check
LENGTH_TOLERANCE_S = 0.02
LAST_SHOT_EXTRA_S = 1.0
AVG_TOLERANCE = 0.30  # average shot length may be ±30 % from the profile target
WINDOW_TOLERANCE_S = 0.05


def _norm(token: str) -> str:
    word = re.sub(r"[^a-z0-9]", "", token.lower())
    return word[:-1] if len(word) > 3 and word.endswith("s") else word  # shoe ≈ shoes


def product_mentions(transcript: Transcript, terms: list[str]) -> list[int]:
    """Indices of transcript words where a product term starts (multi-word terms supported)."""
    words = [_norm(w.word) for w in transcript.words]
    hits: set[int] = set()
    for term in terms:
        tokens = [_norm(t) for t in term.split() if _norm(t)]
        if not tokens:
            continue
        for i in range(len(words) - len(tokens) + 1):
            if words[i : i + len(tokens)] == tokens:
                hits.add(i)
    return sorted(hits)


def shot_at_word(decision: EditDecision, word_index: int) -> int:
    """Index of the shot on screen when word `word_index` starts."""
    return max(i for i, s in enumerate(decision.shots) if s.start_word <= word_index)


@dataclass
class EditContext:
    transcript: Transcript
    library: ClipLibrary
    profile: StyleProfile
    vo_duration: float
    product_terms: list[str] = field(default_factory=list)


def _structure_problems(decision: EditDecision, ctx: EditContext) -> list[str]:
    problems: list[str] = []
    n_words = len(ctx.transcript.words)
    shots = decision.shots
    if shots[0].start_word != 0:
        problems.append(f"shot 0 must have start_word 0, got {shots[0].start_word}")
    if shots[0].transition != "cut":
        problems.append("shot 0 must use transition 'cut'")
    for i, shot in enumerate(shots):
        if shot.start_word >= n_words:
            problems.append(
                f"shot {i}: start_word {shot.start_word} does not exist "
                f"(the transcript has words 0..{n_words - 1})"
            )
        if i and shot.start_word <= shots[i - 1].start_word:
            problems.append(
                f"shot {i}: start_word {shot.start_word} must be greater than the previous "
                f"shot's ({shots[i - 1].start_word})"
            )
        if ctx.library.get(shot.clip_id) is None:
            problems.append(f"shot {i}: unknown clip_id '{shot.clip_id}'")
    return problems


def wants_phrases(profile: StyleProfile) -> bool:
    return profile.captions.caption_style == "kinetic_stack"


def phrase_spans(decision: EditDecision, n_words: int) -> list[tuple[int, int]]:
    """[first, last) transcript word indices of each phrase (assumes valid start_words)."""
    starts = [p.start_word for p in decision.phrases]
    return list(zip(starts, [*starts[1:], n_words], strict=True))


def check_phrases(decision: EditDecision, ctx: EditContext) -> list[str]:
    """kinetic_stack caption phrases: every word once, in order, readable on screen."""
    if not wants_phrases(ctx.profile):
        return []
    phrases, words = decision.phrases, ctx.transcript.words
    if not phrases:
        return ["the caption style is kinetic_stack: write `phrases` covering every word"]
    if phrases[0].start_word != 0:
        return [f"phrase 0 must have start_word 0, got {phrases[0].start_word}"]
    problems = []
    for i in range(1, len(phrases)):
        if not phrases[i - 1].start_word < phrases[i].start_word < len(words):
            problems.append(
                f"phrase {i}: start_word {phrases[i].start_word} must be greater than the "
                f"previous phrase's and below {len(words)}"
            )
    if problems:
        return problems
    style = ctx.profile.captions.kinetic
    duration = timeline_duration(ctx.vo_duration)
    for i, (phrase, (a, b)) in enumerate(
        zip(phrases, phrase_spans(decision, len(words)), strict=True)
    ):
        said = [t for t in (phrase_token(w.word) for w in words[a:b]) if t]
        shown = [t for line in phrase.lines for t in line_tokens(line.text)]
        spoken = " ".join(w.word for w in words[a:b])
        where = f"phrase {i} (words {a}-{b - 1}: '{spoken}')"
        if said != shown:
            shown_text = " / ".join(line.text for line in phrase.lines)
            problems.append(
                f"{where}: its lines must contain exactly these words in order, but show "
                f"'{shown_text}'"
            )
        if len(said) > MAX_PHRASE_WORDS:
            problems.append(f"{where} has {len(said)} words: use at most {MAX_PHRASE_WORDS}")
        emphasis = sum(line.role == "emphasis" for line in phrase.lines)
        if emphasis > 1:
            problems.append(f"{where} has more than one emphasis line")
        if emphasis == 0 and len(said) >= MIN_WORDS_FOR_EMPHASIS:
            problems.append(
                f"{where} has {len(said)} words but no emphasis line: put its key word alone on "
                "a line with role 'emphasis'"
            )
        if phrase.accent_word is not None and phrase_token(phrase.accent_word) not in said:
            problems.append(f"{where}: accent_word '{phrase.accent_word}' is not in the phrase")
        end = words[b].start if b < len(words) else duration
        if b < len(words) and b - a > 1 and end - words[b - 1].start < style.min_last_word_s:
            problems.append(
                f"{where} ends on '{words[b - 1].word}', spoken only "
                f"{end - words[b - 1].start:.2f} s before the next phrase: it would flash by "
                f"(needs {style.min_last_word_s} s), so start the next phrase with it"
            )
        if end - words[a].start < style.min_phrase_s - LENGTH_TOLERANCE_S:
            problems.append(
                f"{where} is on screen only {end - words[a].start:.2f} s before the next phrase: "
                f"each phrase needs at least {style.min_phrase_s} s, so join it with a neighbour"
            )
    return problems


def check_edit(decision: EditDecision, ctx: EditContext) -> list[str]:
    """Every hard rule from the prompt, checked. Empty list = the edit is acceptable."""
    problems = _structure_problems(decision, ctx)
    if problems:
        return problems + check_phrases(decision, ctx)  # times can't be computed reliably yet

    style = ctx.profile.edit
    shots = decision.shots
    duration = timeline_duration(ctx.vo_duration)
    times = shot_times(decision, ctx.transcript, duration)
    lengths = [end - start for start, end in times]

    for i, (shot, (start, end), length) in enumerate(zip(shots, times, lengths, strict=True)):
        clip = ctx.library.get(shot.clip_id)
        assert clip is not None
        word = ctx.transcript.words[shot.start_word].word
        where = f"shot {i} ('{word}', {start:.2f}-{end:.2f} s, {length:.2f} s)"
        is_last = i == len(shots) - 1
        max_len = style.max_shot_s + (LAST_SHOT_EXTRA_S if is_last else 0.0)
        if length < style.min_shot_s - LENGTH_TOLERANCE_S:
            problems.append(f"{where} is shorter than the minimum {style.min_shot_s} s")
        if length > max_len + LENGTH_TOLERANCE_S:
            problems.append(f"{where} is longer than the maximum {max_len} s")

        tail = CROSSFADE_S if not is_last and shots[i + 1].transition == "crossfade" else 0.0
        lo, hi = clip.usable
        needed_end = shot.in_point + length + tail
        if shot.in_point < lo - WINDOW_TOLERANCE_S:
            problems.append(
                f"{where}: in_point {shot.in_point} is before {clip.id}'s usable start {lo} s"
            )
        if needed_end > hi + WINDOW_TOLERANCE_S:
            problems.append(
                f"{where}: needs {clip.id} up to {needed_end:.2f} s but it is only usable up to "
                f"{hi} s (lower in_point to at most {max(lo, hi - length - tail):.2f})"
            )
        for name in ("zoom_from", "zoom_to"):
            if getattr(shot, name) > style.zoom_max + 1e-6:
                problems.append(f"{where}: {name} {getattr(shot, name)} exceeds {style.zoom_max}")
        if i and shot.clip_id == shots[i - 1].clip_id:
            problems.append(f"{where} repeats the previous shot's clip {shot.clip_id}")
        if shot.transition == "crossfade" and style.crossfade_share == 0:
            problems.append(f"{where}: profile '{ctx.profile.name}' allows hard cuts only")

    windows: dict[str, list[tuple[int, float, float]]] = {}
    for i, (shot, length) in enumerate(zip(shots, lengths, strict=True)):
        a0, a1 = shot.in_point, shot.in_point + length
        for j, b0, b1 in windows.get(shot.clip_id, []):
            overlap = min(a1, b1) - max(a0, b0)
            if overlap >= REUSE_OVERLAP_S:
                problems.append(
                    f"shot {i} shows {shot.clip_id} seconds {max(a0, b0):.1f}-{min(a1, b1):.1f} "
                    f"again (already in shot {j}): reuse a clip only with different footage "
                    f"(a different in_point)"
                )
        windows.setdefault(shot.clip_id, []).append((i, a0, a1))

    avg = sum(lengths) / len(lengths)
    target = style.avg_shot_s
    if abs(avg - target) > AVG_TOLERANCE * target:
        hint = "use more shots" if avg > target else "use fewer shots"
        problems.append(
            f"average shot length is {avg:.2f} s but the profile targets {target} s "
            f"(±{AVG_TOLERANCE:.0%}): {hint} "
            f"(about {round(duration / target)} for {duration:.1f} s)"
        )

    product_ids = ctx.library.product_ids
    first_product = next(
        (start for s, (start, _) in zip(shots, times, strict=True) if s.clip_id in product_ids),
        None,
    )
    if first_product is None or first_product >= style.product_by_s:
        problems.append(f"no product clip is on screen before {style.product_by_s} s")

    for w in product_mentions(ctx.transcript, ctx.product_terms):
        k = shot_at_word(decision, w)
        if shots[k].clip_id not in product_ids:
            word = ctx.transcript.words[w]
            problems.append(
                f"word {w} '{word.word}' ({word.start:.2f} s) mentions the product but shot {k} "
                f"shows {shots[k].clip_id}, which is not a product clip"
            )
    return problems + check_phrases(decision, ctx)
