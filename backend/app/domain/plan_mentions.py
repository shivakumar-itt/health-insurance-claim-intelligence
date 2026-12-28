"""Which plans a text names. Small spelling mistakes are allowed in words, never in numbers.
Pure functions."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from rapidfuzz import fuzz

_WORDS = re.compile(r"[^\W\d_]+|\d+")


@dataclass(frozen=True, slots=True)
class PlanNames:
    plan_id: str
    insurer: str
    names: tuple[str, ...]
    insurer_names: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class NameMatching:
    threshold: float  # 0 to 100
    exact_below_letters: int
    everyday_words: frozenset[str] = frozenset()  # never a misspelled name


@dataclass(frozen=True, slots=True)
class OtherPlansWords:
    """One of ``other`` followed by one of ``plans``, with only words of ``between`` in between."""

    other: tuple[str, ...]
    between: frozenset[str]  # lower case
    plans: tuple[str, ...]
    alone: tuple[str, ...]  # these are enough on their own


@dataclass(frozen=True, slots=True)
class _Span:
    start: int
    end: int

    def inside(self, other: _Span) -> bool:
        return self != other and other.start <= self.start and self.end <= other.end


def words_in(text: str) -> tuple[str, ...]:
    return tuple(_WORDS.findall(text.lower()))


def contains_phrase(text: str, phrases: Iterable[str]) -> str | None:
    """The first phrase that appears in ``text`` as whole words."""
    padded = f" {' '.join(words_in(text))} "
    return next((p for p in phrases if f" {' '.join(words_in(p))} " in padded), None)


def without_phrases(text: str, phrases: Iterable[str]) -> str:
    """The words of ``text`` without the phrases."""
    padded = f" {' '.join(words_in(text))} "
    for phrase in phrases:
        padded = padded.replace(f" {' '.join(words_in(phrase))} ", " ")
    return padded.strip()


def words_before(text: str, phrases: Iterable[str]) -> str:
    """The words of ``text`` before the first of the phrases in it; all of them if there is none."""
    padded = f" {' '.join(words_in(text))} "
    found = (padded.find(f" {' '.join(words_in(phrase))} ") for phrase in phrases)
    return padded[: min((at for at in found if at >= 0), default=len(padded))].strip()


def contains_like(text: str, phrases: Iterable[str], matching: NameMatching) -> bool:
    """Whether one of the phrases appears in ``text``, also with a small spelling mistake."""
    return bool(_spans(words_in(text), phrases, matching))


def asks_about_others(text: str, words: OtherPlansWords, matching: NameMatching) -> bool:
    """Whether ``text`` asks about plans besides the one being discussed: "any other health
    insurance?", "which policy ...?", "look into others"."""
    written = words_in(text)
    if contains_phrase(text, words.alone):  # exact: "other" is not "others"
        return True
    plans_start = {span.start for span in _spans(written, words.plans, matching)}
    plans_start.add(len(written))  # "show me another"
    return any(
        start >= span.end and all(word in words.between for word in written[span.end : start])
        for span in _spans(written, words.other, matching)
        for start in plans_start
    )


def excerpt_about(text: str, phrases: Iterable[str], before: int, after: int) -> str | None:
    """The words around the first of the phrases in ``text``: about ``before`` and ``after``
    characters, whole words only. None if no phrase appears."""
    wanted = "|".join(r"\W+".join(map(re.escape, words_in(phrase))) for phrase in phrases)
    found = re.search(rf"\b(?:{wanted})\b", text, re.IGNORECASE)
    if found is None:
        return None
    start, end = max(0, found.start() - before), min(len(text), found.end() + after)
    while start and not text[start - 1].isspace():
        start -= 1
    while end < len(text) and not text[end].isspace():
        end += 1
    return text[start:end].strip()


def mentioned_plans(
    text: str, plans: Iterable[PlanNames], matching: NameMatching
) -> tuple[str, ...]:
    """Ids of the plans named in ``text``, in the order named.

    A longer name wins over a shorter one inside it ("ReAssure 2.0" is not "ReAssure"). When plans
    share a name, a named insurer decides between them. An insurer named without any of its plans
    stands for all of them.
    """
    words = words_in(text)
    listed = list(plans)
    plan_spans = _longest({p.plan_id: _spans(words, p.names, matching) for p in listed})
    insurer_spans = {p.insurer: _spans(words, p.insurer_names, matching) for p in listed}
    insurer_of = {p.plan_id: p.insurer for p in listed}

    first_seen: dict[str, int] = {}
    for span in sorted({s for spans in plan_spans.values() for s in spans}, key=lambda s: s.start):
        sharing = [plan_id for plan_id, spans in plan_spans.items() if span in spans]
        chosen = [plan_id for plan_id in sharing if insurer_spans[insurer_of[plan_id]]]
        for plan_id in chosen or sharing:
            first_seen.setdefault(plan_id, span.start)
    named_insurers = {insurer_of[plan_id] for plan_id in first_seen}
    for plan in listed:
        spans = insurer_spans[plan.insurer]
        if spans and plan.insurer not in named_insurers:
            first_seen[plan.plan_id] = min(span.start for span in spans)
    return tuple(sorted(first_seen, key=lambda plan_id: first_seen[plan_id]))


def _longest(found: Mapping[str, set[_Span]]) -> dict[str, set[_Span]]:
    every = [span for spans in found.values() for span in spans]
    return {
        key: {span for span in spans if not any(span.inside(other) for other in every)}
        for key, spans in found.items()
    }


def _spans(words: tuple[str, ...], names: Iterable[str], matching: NameMatching) -> set[_Span]:
    found: set[_Span] = set()
    for name in names:
        wanted = words_in(name)
        for start in range(len(words) - len(wanted) + 1):
            if _alike(words[start : start + len(wanted)], wanted, matching):
                found.add(_Span(start, start + len(wanted)))
    return found


def _alike(written: tuple[str, ...], wanted: tuple[str, ...], matching: NameMatching) -> bool:
    if written == wanted:
        return True
    if " ".join(written) in matching.everyday_words:
        return False
    if sum(len(word) for word in wanted) < matching.exact_below_letters:
        return False
    numbers_match = all(
        a == b for a, b in zip(written, wanted, strict=True) if a.isdigit() or b.isdigit()
    )
    return numbers_match and fuzz.ratio(" ".join(written), " ".join(wanted)) >= matching.threshold
