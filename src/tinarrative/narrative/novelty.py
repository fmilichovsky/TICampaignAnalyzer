"""Novelty: the early occurrences of a kind that declares one are lifted above what they would otherwise score.

See ADR-0031. Its contribution goes into the own score (ADR-0036) once every event of its kind exists, before any
narrative rule reads it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import replace

from ..kinds import kind_for
from ..model.contributions import Contribution, Source
from ..model.events import Event, Significance
from ..model.kinds import EventKind, Novelty
from .chronology import chronological
from .contributions import kept_own, raised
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
    """``events`` in their order, each non-trivial one of a kind that declares a novelty with the contribution of its
    occurrence added to its own score, and its score settled again on the events it cites (ADR-0036). ``events``
    hold every event of those kinds."""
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
    """A novelty only raises, so the cited maximum below the old score is below the new own score too, and the old
    score stands in for it."""
    if Significance.of(event.own_score) is Significance.TRIVIAL:
        return event
    contribution = Contribution(Source.NOVELTY, occurrence, lift(novelty, occurrence))
    own = raised(event.own_score, contribution.source, contribution.points)
    score = max(own, event.score)
    return replace(
        event,
        score=score,
        significance=Significance.of(score),
        contributions=(*event.contributions, contribution),
        own=kept_own(own, score),
    )
