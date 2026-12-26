"""What became of narrative events whose ID the other package lacks: the pairs that are one event under another ID,
how each kind's episodes split, merged or moved, and where an event that left the package went."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from enum import Enum, StrEnum
from typing import Any

from .calibration.compare import match_events
from .calibration.concerns import centers_on
from .calibration.must_tell import meets
from .calibration.state import LEVELS

Event = Mapping[str, Any]
Kinds = Mapping[str, Mapping[str, Any]]
"""Kind declarations as ``declared_kinds`` reads them; a kind's ``shared_roles`` decide what its events center on."""


class Outcome(Enum):
    """What happened to an episode of the base package, in the words of the report."""

    SAME = "same dates"
    SPLIT = "split into several"
    MERGED = "merged with others"
    MOVED = "same episode, different dates"
    GONE = "gone"


@dataclass(frozen=True)
class Episode:
    """A narrative event of the base package and what it is at head."""

    outcome: Outcome
    event: Event
    after: tuple[Event, ...]
    """The head events that continue it, in date order; none when it is gone."""
    merged_with: tuple[Event, ...] = ()
    """The other base events its one successor continues too."""


@dataclass(frozen=True)
class Episodes:
    """One campaign's episodes."""

    of_base: tuple[Episode, ...]
    new: tuple[Event, ...]
    """The head events that continue no base event."""


class Fate(StrEnum):
    BELOW = "below the level"
    """It fell there, or was there already and is no longer listed as a member of an event in the package."""
    ABSORBED = "absorbed by another event"
    GONE = "no longer exists"


@dataclass(frozen=True)
class Left:
    """What happened to an event that left the package."""

    fate: Fate
    to: Event | None = None
    """The event at its new level, or the one that absorbed it."""


def _row(event: Event, kinds: Kinds) -> dict[str, Any]:
    """``event`` under the names ``match_events`` reads: ``concerns`` is what it centers on, and ``window`` what the
    other event's span must meet."""
    roles: dict[str, list[str]] = defaultdict(list)
    for held in event.get("roles") or []:
        roles[held["role"]].append(held["entity"]["ref"])
    shared = kinds.get(event["event_type"], {}).get("shared_roles", [])
    center = centers_on({"roles": roles, "declared_roles": dict.fromkeys(shared, "shared")})
    start, end = event.get("start"), event.get("end")
    span = (start[:10], end[:10]) if isinstance(start, str) and isinstance(end, str) else None
    return {
        "id": event["id"],
        "type": event["event_type"],
        "concerns": sorted(center),
        "span": span,
        "window": None if span is None else _inside(span),
        "event": event,
    }


def _inside(span: tuple[str, str]) -> tuple[str, str]:
    """``span`` without its first and last day: episodes that only share the save between them do not overlap."""
    day = timedelta(days=1)
    first, last = date.fromisoformat(span[0]) + day, date.fromisoformat(span[1]) - day
    return (first.isoformat(), last.isoformat()) if first <= last else span


def center(event: Event, kinds: Kinds) -> tuple[str, ...]:
    """The names of the entities ``event`` centers on, by the role rule."""
    held = set(_row(event, kinds)["concerns"])
    entities = [role["entity"] for role in event.get("roles") or []]
    return tuple(
        dict.fromkeys(str(entity.get("name") or entity["ref"]) for entity in entities if entity["ref"] in held)
    )


def reidentified(base: Sequence[Event], head: Sequence[Event], kinds: Kinds) -> list[tuple[Event, Event]]:
    """The pairs among events only one side has that are one event under two IDs: the same type, centered on the same
    entities, at overlapping dates. An event that centers on nothing pairs with none."""
    sides = [[row for event in side if (row := _row(event, kinds))["concerns"]] for side in (base, head)]
    paired, _, _ = match_events(*sides)
    return [(old["event"], new["event"]) for old, new in paired]


def follow(base: Sequence[Event], head: Sequence[Event], kinds: Kinds) -> Episodes:
    """What each event of ``base`` is in ``head``. Every base event has exactly one outcome."""
    olds, news = ([_row(event, kinds) for event in side] for side in (base, head))
    old_ids = {row["id"] for row in olds}
    new_by_id = {row["id"]: row for row in news}
    candidates: dict[tuple[str, tuple[str, ...]], list[dict[str, Any]]] = defaultdict(list)
    for row in news:
        if row["concerns"]:
            candidates[row["type"], tuple(row["concerns"])].append(row)

    def alike(old: Mapping[str, Any]) -> list[dict[str, Any]]:
        """The head events that could continue ``old``: its own ID, or its type and center unless both events live on
        under their own IDs."""
        own = new_by_id.get(old["id"])
        others = [
            new
            for new in candidates.get((old["type"], tuple(old["concerns"])), [])
            if new is not own and not (own is not None and new["id"] in old_ids)
        ]
        return [*([] if own is None else [own]), *others]

    unchanged: dict[str, dict[str, Any]] = {}
    taken: set[str] = set()
    for own_id in (True, False):
        for old in olds:
            for new in [] if old["id"] in unchanged else alike(old):
                if (new["id"] == old["id"]) is own_id and new["span"] == old["span"] and new["id"] not in taken:
                    unchanged[old["id"]] = new
                    taken.add(new["id"])
                    break
    after: dict[str, list[dict[str, Any]]] = {}
    before: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for old in olds:
        if old["id"] in unchanged:
            continue
        after[old["id"]] = [
            new
            for new in alike(old)
            if new["id"] not in taken
            and (new["id"] == old["id"] or (old["window"] is not None and meets(new["span"], old["window"])))
        ]
        for new in after[old["id"]]:
            before[new["id"]].append(old)
    episodes = []
    for old in olds:
        if old["id"] in unchanged:
            episodes.append(Episode(Outcome.SAME, old["event"], (unchanged[old["id"]]["event"],)))
            continue
        found = sorted(after[old["id"]], key=lambda row: (row["span"] or ("", ""), row["id"]))
        others = [row["event"] for row in before[found[0]["id"]] if row is not old] if len(found) == 1 else []
        if not found:
            outcome = Outcome.GONE
        elif len(found) > 1:
            outcome = Outcome.SPLIT
        else:
            outcome = Outcome.MERGED if others else Outcome.MOVED
        episodes.append(Episode(outcome, old["event"], tuple(row["event"] for row in found), tuple(others)))
    return Episodes(
        tuple(episodes),
        tuple(row["event"] for row in news if row["id"] not in taken and row["id"] not in before),
    )


def fates(
    left: Iterable[Event], base: Sequence[Event], head: Sequence[Event], package: Iterable[str], kinds: Kinds
) -> dict[str, Left]:
    """Where each event of ``left``, all in ``base``, went, by ID. ``head`` is every event of the head, ``base`` as
    many of the base as are known, and ``package`` the IDs of the head's package."""
    listed = set(package)
    episodes = follow(base, head, kinds)
    by_id = {episode.event["id"]: episode for episode in episodes.of_base}
    cited_before: dict[str, set[str]] = defaultdict(set)
    for episode in episodes.of_base:
        for event in episode.after:
            cited_before[event["id"]].update(episode.event.get("constituents") or [])
    citing: dict[str, list[Event]] = defaultdict(list)
    for event in head:
        for constituent in event.get("constituents") or []:
            if constituent not in cited_before[event["id"]]:
                citing[constituent].append(event)
    return {event["id"]: _fate(by_id[event["id"]], listed, citing) for event in left}


def with_absorbed(episodes: Episodes, went: Mapping[str, Left], package: Iterable[str]) -> Episodes:
    """``episodes`` where one that seemed gone, but was absorbed by an event of its own type in the ``package``, was
    merged. Only the fates tell: an absorbing event that keeps its dates looks as if nothing joined it."""
    listed = set(package)

    def settled(episode: Episode) -> Episode:
        left = went.get(episode.event["id"])
        if episode.outcome is not Outcome.GONE or left is None or left.fate is not Fate.ABSORBED or left.to is None:
            return episode
        if left.to["event_type"] != episode.event["event_type"] or left.to["id"] not in listed:
            return episode
        return replace(episode, outcome=Outcome.MERGED, after=(left.to,))

    return replace(episodes, of_base=tuple(map(settled, episodes.of_base)))


def _fate(episode: Episode, listed: set[str], citing: Mapping[str, Sequence[Event]]) -> Left:
    own = next((event for event in episode.after if event["id"] == episode.event["id"]), None)
    if own is not None:
        return Left(Fate.BELOW, own)
    in_package = [event for event in episode.after if event["id"] in listed]
    if in_package or episode.outcome is Outcome.MERGED:
        return Left(Fate.ABSORBED, max(in_package or episode.after, key=prominence))
    if episode.after:
        return Left(Fate.BELOW, max(episode.after, key=prominence))
    constituents = episode.event.get("constituents") or []
    absorbers: dict[str, list[Event]] = defaultdict(list)
    for constituent in constituents:
        for event in citing.get(constituent, []):
            absorbers[event["id"]].append(event)
    # Events of several nations cite one shared change, so a few common constituents are no absorption.
    holding_most = [cited for cited in absorbers.values() if 2 * len(cited) > len(constituents)]
    if not holding_most:
        return Left(Fate.GONE)
    return Left(Fate.ABSORBED, max(holding_most, key=lambda cited: (len(cited), prominence(cited[0])))[0])


def prominence(event: Event) -> tuple[int, float, str]:
    """Orders events by level, then score; the ID breaks ties."""
    level = event.get("significance")
    return (LEVELS.index(level) if level in LEVELS else -1, float(event.get("score") or 0), event["id"])
