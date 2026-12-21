"""Helpers shared by the narrative rule modules: dates and windows, entity and attribute access, grouping, metric
shifts.

Windows are in game days.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import overload

from ..analyzers.politics.bands import BANDS, band
from ..kinds import nations as nation_kinds
from ..kinds.military import NATION_ARMIES_CHANGED as NATION_ARMIES_CHANGED_KIND
from ..model.entities import EntityDomain, EntityId, EntityRef
from ..model.events import DateBasis, Event, Role
from ..model.values import FieldValue, FrozenMap, Observed, Unknown, number
from .aggregation import days_between
from .chronology import interval_of, interval_sort_key
from .situation import SituationReport
from .stream import EventStream

# --- Dates and windows -------------------------------------------------------------------------------------------


def earliest(event: Event) -> str | None:
    """Its start, record date or ``not_before``."""
    if event.is_narrative:
        value: Observed = event.start
    elif event.date_basis is DateBasis.RECORD:
        value = event.date
    else:
        value = event.not_before
    return value if isinstance(value, str) else None


def latest(event: Event) -> str | None:
    value = event.date
    return value if isinstance(value, str) else None


def overlaps(event: Event, low: str | None, high: str | None) -> bool:
    """Inclusive; an unknown bound never matches."""
    after_low, before_high = days_between(low, latest(event)), days_between(earliest(event), high)
    return after_low is not None and before_high is not None and after_low >= 0 and before_high >= 0


class DatedEvents:
    """Events queried repeatedly by ``overlaps``: a point-dated event is found by bisection, any other one is checked
    with ``overlaps``. Results keep the input order."""

    def __init__(self, events: Iterable[Event]) -> None:
        points: list[tuple[datetime, int, Event]] = []
        self._others: list[tuple[int, Event]] = []
        for position, event in enumerate(events):
            moment = _moment(latest(event)) if earliest(event) == latest(event) else None
            if moment is None:
                self._others.append((position, event))
            else:
                points.append((moment, position, event))
        points.sort(key=lambda point: (point[0], point[1]))
        self._moments = [moment for moment, _, _ in points]
        self._points = [(position, event) for _, position, event in points]

    def overlapping(self, low: str | None, high: str | None) -> list[Event]:
        """Equals ``[event for event in events if overlaps(event, low, high)]``."""
        first, last = _moment(low), _moment(high)
        if first is None or last is None:
            return []
        found = self._points[bisect_left(self._moments, first) : bisect_right(self._moments, last)]
        found += [(position, event) for position, event in self._others if overlaps(event, low, high)]
        return [event for _, event in sorted(found, key=lambda item: item[0])]


def _moment(date: str | None) -> datetime | None:
    """Parsed as ``days_between`` parses."""
    try:
        return datetime.fromisoformat(date) if date is not None else None
    except ValueError:
        return None


def shifted(date: str | None, days: int) -> str | None:
    if date is None:
        return None
    try:
        return (datetime.fromisoformat(date) + timedelta(days=days)).isoformat()
    except ValueError:
        return None


def event_order(event: Event) -> tuple[str, tuple[str, int], str]:
    return (earliest(event) or "", interval_sort_key(intervals_of([event])[0]), event.id)


@dataclass(frozen=True)
class Run(Sequence[Event]):
    """A run's members in date order, and the ``id_parts`` that keep its ID apart from the other runs of its group.

    The discriminator is empty for the first run starting in an interval (the interval of its first member's ID) and
    ``runN`` for the N-th: a run of a group is identified by that interval and its group. A rule citing events from
    before that interval passes it as ``id_interval``.
    """

    members: tuple[Event, ...]
    discriminator: tuple[str, ...] = ()

    @overload
    def __getitem__(self, index: int) -> Event: ...

    @overload
    def __getitem__(self, index: slice) -> tuple[Event, ...]: ...

    def __getitem__(self, index: int | slice) -> Event | tuple[Event, ...]:
        return self.members[index]

    def __len__(self) -> int:
        return len(self.members)

    def __iter__(self) -> Iterator[Event]:
        return iter(self.members)


def anchored(events: Iterable[Event], days: int, stream: EventStream) -> tuple[Run, ...]:
    """Bounded runs: each member's gap date within ``days`` of the run's first member's (ADR-0033); ``stream`` holds
    the constituents of any narrative member."""
    runs: list[list[Event]] = []
    first_end: datetime | None = None
    for event in sorted(events, key=event_order):
        low, high = gap_span(event, stream)
        if runs and within_gap(first_end, low, days):
            runs[-1].append(event)
        else:
            runs.append([event])
            first_end = high
    return numbered(runs)


def chained(events: Iterable[Event], days: int, stream: EventStream) -> tuple[Run, ...]:
    """Unbounded runs: each member's gap date within ``days`` of the run's latest one, so a run can last years
    (ADR-0033); ``stream`` holds the constituents of any narrative member."""
    runs: list[list[Event]] = []
    run_end: datetime | None = None
    for event in sorted(events, key=event_order):
        low, high = gap_span(event, stream)
        if runs and within_gap(run_end, low, days):
            runs[-1].append(event)
            run_end = max((moment for moment in (run_end, high) if moment is not None), default=None)
        else:
            runs.append([event])
            run_end = high
    return numbered(runs)


def gap_span(event: Event, stream: EventStream) -> tuple[datetime | None, datetime | None]:
    """The earliest and latest gap date of ``event`` (ADR-0033). An interval-dated event without a ``not_before``
    stands at its ``date``; constituents ``stream`` does not show are left out."""
    if not event.is_narrative:
        moment = _gap_date(event)
        return moment, moment
    moments = [
        moment
        for part in (stream.get(event_id) for event_id in event.constituents)
        if part is not None
        for moment in gap_span(part, stream)
        if moment is not None
    ]
    return (min(moments), max(moments)) if moments else (None, None)


def joins(earlier: Event, later: Event, days: int, stream: EventStream) -> bool:
    """Whether ``later``'s earliest gap date is within ``days`` of ``earlier``'s latest one (ADR-0033)."""
    return within_gap(gap_span(earlier, stream)[1], gap_span(later, stream)[0], days)


def reaches(event: Event, date: str | None, days: int, stream: EventStream) -> bool:
    """Whether ``date``, a save's, is within ``days`` of ``event``'s latest gap date (ADR-0033)."""
    return within_gap(gap_span(event, stream)[1], _moment(date), days)


def window_end(event: Event, days: int, stream: EventStream) -> str | None:
    """The date ``days`` after ``event``'s latest gap date, where a window that bounds an episode from it ends
    (ADR-0033)."""
    moment = gap_span(event, stream)[1]
    return None if moment is None else (moment + timedelta(days=days)).isoformat()


def chained_open(run: Sequence[Event], days: int, stream: EventStream, situations: Sequence[SituationReport]) -> bool:
    """Whether a run ``chained`` joins could still go on: the last save is within ``days`` of its members' latest gap
    date, so a later event could still join it."""
    latest_gap = max((moment for event in run if (moment := gap_span(event, stream)[1]) is not None), default=None)
    return within_gap(latest_gap, _moment(last_date(situations)), days)


def anchored_open(run: Sequence[Event], days: int, stream: EventStream, situations: Sequence[SituationReport]) -> bool:
    """Whether a run ``anchored`` joins could still go on: the last save is within ``days`` of its first member's gap
    date."""
    return bool(run) and reaches(run[0], last_date(situations), days, stream)


def _gap_date(event: Event) -> datetime | None:
    date = _moment(latest(event))
    if date is None or event.date_basis is DateBasis.RECORD:
        return date
    opening = _moment(event.not_before) if isinstance(event.not_before, str) else None
    return date if opening is None else opening + (date - opening) / 2


def within_gap(earlier: datetime | None, later: datetime | None, days: int) -> bool:
    """Whether ``later`` is no more than ``days`` after ``earlier``; an unknown moment never is."""
    return earlier is not None and later is not None and later - earlier <= timedelta(days=days)


def numbered(runs: Sequence[Sequence[Event]]) -> tuple[Run, ...]:
    """``runs`` as ``Run``s, each after the first to start in one interval told apart by a discriminator."""
    started: dict[str, int] = defaultdict(int)
    numbered = []
    for members in runs:
        key = interval_of(members[0].id)
        started[key] += 1
        numbered.append(Run(tuple(members), (f"run{started[key]}",) if started[key] > 1 else ()))
    return tuple(numbered)


def intervals_of(events: Iterable[Event]) -> list[str]:
    keys = {key for event in events for key in (event.intervals if event.is_narrative else (interval_of(event.id),))}
    return sorted(keys, key=interval_sort_key)


def last_date(situations: Sequence[SituationReport]) -> str | None:
    date = situations[-1].date if situations else None
    return date if isinstance(date, str) else None


# --- Entities and attributes -------------------------------------------------------------------------------------


def subject(event: Event) -> EntityRef | None:
    return event.entities[0] if event.entities else None


def subject_id(event: Event) -> EntityId | None:
    ref = subject(event)
    return ref.entity_id if ref is not None else None


def ref_attribute(event: Event, name: str) -> EntityRef | None:
    value = event.attribute(name)
    return value if isinstance(value, EntityRef) else None


def refs_attribute(event: Event, name: str) -> tuple[EntityRef, ...]:
    value = event.attribute(name)
    return tuple(item for item in value if isinstance(item, EntityRef)) if isinstance(value, tuple) else ()


def mentions(event: Event, entity_id: EntityId) -> bool:
    return any(ref.entity_id == entity_id for ref in event.entities)


def entity_of(event: Event, domain: EntityDomain) -> EntityRef | None:
    return next((ref for ref in event.entities[1:] if ref.entity_id.domain is domain), None)


NATION_ARMIES_CHANGED = NATION_ARMIES_CHANGED_KIND.event_type


def army_home(event: Event) -> EntityRef | None:
    """The nation an army event belongs to: the subject of a nation's army list change, else the army's home."""
    if event.event_type == NATION_ARMIES_CHANGED:
        return subject(event)
    return ref_attribute(event, "home_nation")


def unique_refs(refs: Iterable[EntityRef]) -> tuple[EntityRef, ...]:
    """The first seen keeps its name."""
    seen: dict[EntityId, EntityRef] = {}
    for ref in refs:
        seen.setdefault(ref.entity_id, ref)
    return tuple(seen[key] for key in sorted(seen, key=lambda entity_id: entity_id.sort_key))


def by_type(stream: Iterable[Event], *types: str) -> list[Event]:
    if isinstance(stream, EventStream):
        return stream.of_type(*types)
    return [event for event in stream if event.event_type in types]


def by_subject(events: Iterable[Event]) -> dict[EntityId, list[Event]]:
    grouped: dict[EntityId, list[Event]] = defaultdict(list)
    for event in events:
        key = subject_id(event)
        if key is not None:
            grouped[key].append(event)
    return grouped


def sorted_keys(grouped: Mapping[EntityId, object]) -> list[EntityId]:
    return sorted(grouped, key=lambda entity_id: entity_id.sort_key)


# --- Metric shifts -----------------------------------------------------------------------------------------------

STATISTIC_SHIFTED = nation_kinds.STATISTIC_SHIFTED.event_type
LEADING_STATISTICS = frozenset({"numNuclearWeapons"})
"""Rank ahead of any relative change when shifts are bounded: a shift from zero has no relative change but is the
story."""


def literal(value: Observed) -> FieldValue:
    """A known value as it is; ``None`` for an unknown one."""
    return None if isinstance(value, Unknown) else value


def metric_shifts(
    stream: Iterable[Event],
    nations: Iterable[EntityId],
    intervals: Iterable[str],
    windows: Mapping[EntityId, Collection[str]] | None = None,
) -> tuple[FrozenMap, ...]:
    """One net entry per nation, statistic and key over the ``nation.statistic_shifted`` events in ``intervals``.

    The net covers the reported shifts only: an interval whose change stayed below the analyzer's threshold is missing
    from it. ``relative_change`` is unsigned. ``windows`` limits a nation to its own intervals; a nation without a
    window keeps all of ``intervals``. Shifts are context, never constituents.
    """
    wanted, keys = set(nations), set(intervals)
    groups: dict[tuple[EntityId, str, str], list[Event]] = defaultdict(list)
    for event in EventStream.of(stream).of_subject(wanted, STATISTIC_SHIFTED):
        nation = subject_id(event)
        if nation is None or interval_of(event.id) not in keys:
            continue
        if windows is not None and nation in windows and interval_of(event.id) not in windows[nation]:
            continue
        key = event.attribute("key")
        groups[(nation, str(event.attribute("statistic")), key if isinstance(key, str) else "")].append(event)
    entries = []
    for (_, statistic, key), shifts in sorted(groups.items(), key=lambda item: (item[0][0].sort_key, item[0][1:])):
        shifts.sort(key=lambda event: interval_sort_key(interval_of(event.id)))
        before, after = literal(shifts[0].attribute("before")), literal(shifts[-1].attribute("after"))
        low, high = number(before), number(after)
        relative = abs(high - low) / abs(low) if low is not None and high is not None and low != 0 else None
        items: list[tuple[str, FieldValue]] = [
            ("nation", shifts[0].entities[0]),
            ("statistic", statistic),
            ("before", before),
            ("after", after),
            ("relative_change", relative),
            ("not_before", literal(shifts[0].not_before)),
            ("date", literal(shifts[-1].date)),
            ("date_basis", shifts[-1].date_basis.value),
            ("events", tuple(event.id for event in shifts)),
        ]
        if key:
            items.append(("key", key))
        if statistic in BANDS and low is not None and high is not None:
            items.extend((("from_band", band(statistic, low)), ("to_band", band(statistic, high))))
        causes = _summed_causes(shifts)
        if causes is not None:
            items.append(("causes", causes))
        entries.append(FrozenMap(tuple(items)))
    return tuple(entries)


def _summed_causes(shifts: Sequence[Event]) -> FrozenMap | None:
    maps = [value for value in (event.attribute("causes") for event in shifts) if isinstance(value, FrozenMap)]
    if not maps:
        return None
    totals: dict[str, float] = defaultdict(float)
    for causes in maps:
        for reason, delta in causes.items:
            amount = number(delta)
            if amount is not None:
                totals[reason] += amount
    return FrozenMap(tuple((reason, total) for reason, total in totals.items() if total != 0))


def bounded_shifts(
    entries: Sequence[FrozenMap], roles: Iterable[tuple[Role, EntityRef]], limit: int
) -> tuple[tuple[str, FieldValue], ...]:
    """At most ``limit`` entries, with ``metric_shifts_omitted`` counting the cut.

    Selection prefers role nations, then ``LEADING_STATISTICS``, then the largest ``relative_change``; the kept entries
    keep their original order.
    """
    first = {ref.entity_id for _, ref in roles if ref.entity_id.domain is EntityDomain.NATION}

    def rank(position: int) -> tuple[bool, bool, bool, float, int]:
        entry = dict(entries[position].items)
        relative = number(entry.get("relative_change"))
        nation = entry.get("nation")
        return (
            not (isinstance(nation, EntityRef) and nation.entity_id in first),
            entry.get("statistic") not in LEADING_STATISTICS,
            relative is None,
            -(relative or 0.0),
            position,
        )

    kept = sorted(sorted(range(len(entries)), key=rank)[:limit])
    attributes: tuple[tuple[str, FieldValue], ...] = (("metric_shifts", tuple(entries[index] for index in kept)),)
    if len(kept) < len(entries):
        attributes += (("metric_shifts_omitted", len(entries) - len(kept)),)
    return attributes
