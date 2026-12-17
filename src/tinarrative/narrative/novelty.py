"""Novelty: the early occurrences of a kind that declares one are lifted above what they would otherwise score.

See ADR-0031. An event is lifted once every event of its kind exists, before any narrative rule reads it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import replace

from ..kinds import kind_for
from ..model.events import SCORE_MAX, Event, Significance
from ..model.kinds import EventKind, Novelty
from .chronology import chronological
from .scalings import LEVEL_POINTS

Kinds = Callable[[str], EventKind | None]
"""A kind lookup, as ``kinds.kind_for``."""


def lift(novelty: Novelty, occurrence: int) -> int:
    """The points ``novelty`` adds at the ``occurrence``-th (from 1), as ``lift_points`` gives them."""
    return lift_points(novelty.lasts, occurrence)


def lift_points(lasts: int, occurrence: int) -> int:
    """The points a novelty that ``lasts`` occurrences adds at the ``occurrence``-th (from 1): a level at the first,
    an even step less at each repeat, each rounded to whole points with a half rounded up, and none once the novelty
    has lasted. The calibration replay tries a novelty by its count alone."""
    remaining = lasts - occurrence + 1
    if remaining <= 0:
        return 0
    return (2 * LEVEL_POINTS * remaining + lasts) // (2 * lasts)


def lifted_score(score: int, lasts: int, occurrence: int) -> int:
    """``score`` lifted by a novelty that ``lasts`` occurrences at the ``occurrence``-th, never past 100."""
    return min(SCORE_MAX, score + lift_points(lasts, occurrence))


def _count_key(event: Event, kinds: Kinds) -> str:
    """What the event's occurrence is counted by: its kind's declared type, so a prefix kind keeps one count."""
    kind = kinds(event.event_type)
    return event.event_type if kind is None else kind.event_type


def occurrences(events: Iterable[Event], kinds: Kinds = kind_for) -> dict[str, int]:
    """Each non-trivial event's occurrence by ID: its place among the non-trivial events of its kind, from 1, in
    chronological order. A trivial event is no occurrence."""
    counts: dict[str, int] = {}
    places: dict[str, int] = {}
    for event in chronological(events):
        if event.significance is Significance.TRIVIAL:
            continue
        key = _count_key(event, kinds)
        counts[key] = counts.get(key, 0) + 1
        places[event.id] = counts[key]
    return places


def lifted(events: Sequence[Event], kinds: Kinds = kind_for) -> list[Event]:
    """``events`` in their order, each non-trivial one of a kind that declares a novelty with its occurrence and its
    lift added to its finished score, which never passes 100. ``events`` hold every event of those kinds."""
    novelties = {event.id: novelty for event in events if (novelty := _novelty(event, kinds)) is not None}
    if not novelties:
        return list(events)
    places = occurrences((event for event in events if event.id in novelties), kinds)
    return [
        _with_lift(event, novelties[event.id], places[event.id]) if event.id in places else event for event in events
    ]


def _novelty(event: Event, kinds: Kinds) -> Novelty | None:
    kind = kinds(event.event_type)
    return None if kind is None else kind.novelty


def _with_lift(event: Event, novelty: Novelty, occurrence: int) -> Event:
    points = lift(novelty, occurrence)
    score = lifted_score(event.score, novelty.lasts, occurrence)
    return replace(event, score=score, significance=Significance.of(score), occurrence=occurrence, lift=points)
