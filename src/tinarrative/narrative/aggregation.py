"""Narrative aggregation: named rules that join the qualified event stream of a sequence into narrative events.

See ADR-0009. Rules run in layers derived from what they read and from which kinds own their constituents (ADR-0019).
"""

from __future__ import annotations

import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence, Set
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from graphlib import CycleError, TopologicalSorter
from typing import Protocol

from ..analyzers.common import event_id
from ..kinds import attributes as kind_attributes
from ..kinds import kind_for
from ..log import TIMING_LOGGER, fields, get_logger
from ..model.entities import EntityRef
from ..model.events import (
    Confidence,
    DateBasis,
    Event,
    EventStatus,
    Role,
    Significance,
    Standing,
)
from ..model.kinds import EventKind
from ..model.values import Observed, Unknown
from ..reconstruction.common import Support, cite, lower
from .chronology import chronological, interval_keys, interval_of, interval_sort_key, qualified_id
from .novelty import Kinds, lifted
from .shares import SaveShares
from .significance import IntervalShares, score_event
from .situation import SituationReport
from .stream import EventStream, UndeclaredRead

logger = get_logger(__name__)
timing = get_logger(TIMING_LOGGER)

_CONFIDENCE_ORDER = (Confidence.LOW, Confidence.MEDIUM, Confidence.HIGH)


class Join(StrEnum):
    """A heuristic join lowers confidence one level and is never objective."""

    ENTITY = "entity"
    """By a stable entity ID: a war, a federation, a nation across its own events."""
    HEURISTIC = "heuristic"
    """By a shared entity within a time window."""


@dataclass(frozen=True)
class MemberGate:
    """What a rule admits as the members of the larger narrative event it builds (glossary: Member).

    ``member_type`` is the event type grouped, ``admitted_levels`` the significance levels a member may have (an event
    above them stays a narrative event of its own) and ``minimum`` the fewest distinct members that make the larger
    event.
    """

    member_type: str
    admitted_levels: frozenset[Significance]
    minimum: int

    def admits(self, event: Event) -> bool:
        return event.event_type == self.member_type and event.significance in self.admitted_levels


def member_gates(rules: Sequence[NarrativeRule]) -> dict[str, MemberGate]:
    """Every member gate the ``rules`` declare through a ``member_gate`` property, by rule name."""
    return {rule.name: gate for rule in rules if isinstance(gate := getattr(rule, "member_gate", None), MemberGate)}


class NarrativeRule(Protocol):
    """A named rule building narrative events of its ``emitted_types``.

    It sees every atomic event and the narrative events of the types it ``reads`` or that ``explains`` its own away,
    in chronological order: the rules emitting those run in an earlier layer. ``explains`` names the types whose
    events keep one of its own from existing. An event the stream says is not ``citable`` is an exclusive constituent
    of an earlier narrative event of another kind: the rule may read it for context, never cite it.
    """

    @property
    def name(self) -> str: ...

    @property
    def emitted_types(self) -> frozenset[str]: ...

    @property
    def reads(self) -> frozenset[str]: ...

    @property
    def explains(self) -> frozenset[str]: ...

    def apply(
        self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder
    ) -> list[Event]: ...


@dataclass(frozen=True)
class AsOf:
    """What a rule's summary of a narrative event judges: its cited events up to ``interval`` and the situation reports
    up to that interval's later save (ADR-0025).

    For the whole event (``NarrativeBuilder.whole``) ``interval`` is the sequence's last, ``None`` without one. Up to an
    earlier interval, a cited narrative event that runs past it is its standing there.
    """

    constituents: tuple[Event, ...]
    corroborating: tuple[Event, ...]
    situations: Sequence[SituationReport]
    interval: str | None


@dataclass(frozen=True)
class Summary:
    """What a rule's summary says of a narrative event: who it concerns, its attributes and whether it is open."""

    roles: tuple[tuple[Role, EntityRef], ...]
    attributes: tuple[tuple[str, Observed], ...]
    open: bool


Summarize = Callable[[AsOf], Summary]
"""A rule's own summary: the one that gives the whole event its roles, attributes and ``open``, and its standings."""


@dataclass(frozen=True)
class _Dated:
    date: str
    basis: DateBasis

    @property
    def key(self) -> tuple[str, int]:
        return (self.date, 0 if self.basis is DateBasis.RECORD else 1)


def _start(event: Event) -> _Dated | None:
    if event.is_narrative:
        return _dated(event.start, event.start_basis)
    if event.date_basis is DateBasis.RECORD:
        return _dated(event.date, DateBasis.RECORD)
    return _dated(event.not_before, DateBasis.INTERVAL)


def _end(event: Event) -> _Dated | None:
    if event.is_narrative:
        return _dated(event.end, event.end_basis)
    return _dated(event.date, event.date_basis)


def _last_end(constituents: Iterable[Event]) -> _Dated | None:
    ends = [dated for dated in map(_end, constituents) if dated is not None]
    return max(ends, key=lambda dated: (dated.date, -dated.key[1])) if ends else None


def _up_to(events: Iterable[Event], key: str) -> tuple[Event, ...]:
    """The events begun by the interval ``key``, each as it stood there; a narrative event running past ``key`` with
    no standing by then is left out, since nothing of it can be judged without its later part."""
    upto = interval_sort_key(key)
    stood = (_as_of(event, key) for event in events if min(map(interval_sort_key, _intervals(event))) <= upto)
    return tuple(event for event in stood if event is not None)


def _as_of(event: Event, key: str) -> Event | None:
    """``event`` as it stood at the later save of the interval ``key``: a narrative event running past it is its
    latest standing by then, with its intervals up to ``key``; ``None`` without such a standing."""
    if not event.is_narrative:
        return event
    upto = interval_sort_key(key)
    intervals = tuple(interval for interval in event.intervals if interval_sort_key(interval) <= upto)
    if len(intervals) == len(event.intervals):
        return event
    standing = next(
        (standing for standing in reversed(event.standings) if interval_sort_key(standing.interval) <= upto), None
    )
    if standing is None:
        return None
    return replace(
        event,
        attributes=standing.attributes,
        roles=standing.roles,
        entities=tuple(ref for _, ref in standing.roles),
        date=standing.end,
        date_basis=standing.end_basis or DateBasis.INTERVAL,
        end=standing.end,
        end_basis=standing.end_basis,
        open=standing.open,
        intervals=intervals,
        standings=(),
    )


def _dated(value: Observed, basis: DateBasis | None) -> _Dated | None:
    if isinstance(value, str) and basis is not None:
        return _Dated(value, basis)
    return None


def _intervals(event: Event) -> tuple[str, ...]:
    return event.intervals if event.is_narrative else (interval_of(event.id),)


def days_between(earlier: Observed, later: Observed) -> float | None:
    """``None`` when either date is unknown or unparseable."""
    if not isinstance(earlier, str) or not isinstance(later, str):
        return None
    try:
        return (datetime.fromisoformat(later) - datetime.fromisoformat(earlier)).total_seconds() / 86400
    except ValueError:
        return None


def interval_reports(situations: Sequence[SituationReport]) -> dict[str, tuple[SituationReport, SituationReport]]:
    """Keyed as ``sequence.plan_sequence`` keys intervals."""
    dates = [str(report.date) for report in situations]
    keys = interval_keys(dates)
    return {keys[index]: (situations[index - 1], situations[index]) for index in range(1, len(situations))}


def interval_shares(situations: Sequence[SituationReport], shares: Sequence[SaveShares]) -> dict[str, IntervalShares]:
    """The shares of each interval's two saves, keyed as ``interval_reports`` keys them; ``shares`` are those of the
    ``situations``, one per save in the same order."""
    if len(shares) != len(situations):
        raise ValueError(f"{len(shares)} save shares for {len(situations)} situation reports")
    return {
        key: IntervalShares(shares[index - 1], shares[index])
        for index, key in enumerate(interval_keys([str(report.date) for report in situations]))
        if index > 0
    }


def present_in(report: SituationReport, ref: EntityRef) -> bool:
    listed = (
        *(nation.nation for nation in report.nations),
        *(federation.federation for federation in report.federations),
        *(war.war for war in report.wars),
        *(faction.faction for faction in report.factions),
    )
    return any(item.entity_id == ref.entity_id for item in listed)


class NarrativeBuilder:
    """Applies the shared policy: confidence is the constituents' minimum, the score and its basis are significance's
    (``score_event``, the share read from the saves' shares of the event's first interval, the nuclear share also
    from its last), and ``open`` while the anchor is in the last report.

    A rule chooses no level: the kind's base level, context rule and share do, never below the highest-scored cited
    event.
    """

    def __init__(
        self,
        situations: Sequence[SituationReport],
        shares: Sequence[SaveShares] | None = None,
    ) -> None:
        """``shares`` are the saves' shares, one per situation report; without them no event has a share."""
        self._situations = tuple(situations)
        self._last = self._situations[-1] if self._situations else None
        self._shares = {} if shares is None else interval_shares(self._situations, shares)
        keys = interval_keys([str(report.date) for report in self._situations])
        self._closing = {key: position for position, key in enumerate(keys) if position > 0}
        self._last_key = keys[-1] if len(keys) > 1 else None

    def whole(self, constituents: Iterable[Event], corroborating: Iterable[Event] = ()) -> AsOf:
        """What a summary judges of the whole event: every cited event and every situation report."""
        return AsOf(tuple(constituents), tuple(corroborating), self._situations, self._last_key)

    def event(
        self,
        kind: EventKind,
        *,
        id_parts: Sequence[object],
        constituents: Sequence[Event],
        roles: Iterable[tuple[Role, EntityRef]],
        join: Join,
        attributes: Iterable[tuple[str, Observed]] = (),
        anchor: EntityRef | None = None,
        confidence: Confidence | None = None,
        open: bool | None = None,
        starts_on: str | None = None,
        corroborating: Sequence[Event] = (),
        id_interval: str | None = None,
        standing: Summarize | None = None,
        undating: Sequence[Event] = (),
    ) -> Event:
        """The ID is qualified by ``id_interval``, else by the first interval.

        A rule passes ``id_interval`` when it may cite events from before its anchor: two events of one rule and one
        ``id_parts`` could otherwise share the earliest cited interval. A run rule adds ``Run.discriminator`` to its
        ``id_parts``: two runs of one group may start in one interval.

        A rule that overrides ``confidence``, ``open`` or ``starts_on`` documents why. ``corroborating`` events date
        only a start and never lower confidence: they precede the effect they corroborate. A kind's attributes are
        checked by its constructor. ``undating`` constituents are content, not timing: they are cited but never
        decide the start or the end, and the event has no standing before a constituent that does.

        ``standing`` is the rule's own summary, the one that gave ``roles``, ``attributes`` and ``open``: with it, the
        event carries its standing at each of its intervals but the last (ADR-0025). A standing applies no minimum and
        chooses no type: the summary is called on whatever was cited by then.
        """
        attributes = kind_attributes(kind, attributes)
        event_type = kind.event_type
        if not constituents:
            raise ValueError(f"narrative event {event_type} has no constituents")
        if not kind.narrative:
            raise ValueError(f"event type {event_type} is not a narrative-event kind")
        supporting = [event for event in corroborating if event not in constituents]
        cited = [*constituents, *supporting]
        intervals = tuple(sorted({key for event in cited for key in _intervals(event)}, key=interval_sort_key))
        skip = {item.id for item in undating}
        starts = [dated for dated in (_start(e) for e in cited if e.id not in skip) if dated is not None]
        start = min(starts, key=lambda dated: dated.key) if starts else None
        if starts_on is not None:
            start = _Dated(starts_on, DateBasis.RECORD)
        end = _last_end(event for event in constituents if event.id not in skip)
        bounds = [event.not_before for event in cited if isinstance(event.not_before, str)]
        role_list = tuple(roles)
        event = Event(
            id=qualified_id(event_id(event_type, *id_parts), id_interval or intervals[0]),
            event_type=event_type,
            status=self._status(cited, join),
            confidence=confidence or self._confidence(constituents, join),
            date=end.date if end else Unknown(),
            date_basis=end.basis if end else DateBasis.INTERVAL,
            not_before=min(bounds) if bounds else Unknown(),
            sources=tuple(cite(cited, Support())),
            entities=tuple(ref for _, ref in sorted(role_list, key=lambda item: item[0].rank)),
            attributes=tuple(attributes),
            significance=kind.base,
            score=kind.base.base,
            constituents=tuple(event.id for event in cited),
            start=start.date if start else Unknown(),
            start_basis=start.basis if start else None,
            end=end.date if end else Unknown(),
            end_basis=end.basis if end else None,
            open=self._open(anchor) if open is None else open,
            intervals=intervals,
            roles=role_list,
            standings=()
            if standing is None
            else self._standings(kind, constituents, supporting, intervals, standing, skip),
        )
        scored = score_event(
            kind, event, cited, shares=self._shares.get(intervals[0]), last=self._shares.get(intervals[-1])
        )
        return scored.applied_to(event)

    def summarized(
        self,
        kind: EventKind,
        summarize: Summarize,
        *,
        id_parts: Sequence[object],
        constituents: Sequence[Event],
        join: Join,
        corroborating: Sequence[Event] = (),
        starts_on: str | None = None,
        id_interval: str | None = None,
        undating: Sequence[Event] = (),
    ) -> Event:
        """``event`` with the roles, attributes and ``open`` that ``summarize`` gives the whole event, and the
        standings it gives each earlier interval."""
        told = summarize(self.whole(constituents, corroborating))
        return self.event(
            kind,
            id_parts=id_parts,
            constituents=constituents,
            roles=told.roles,
            join=join,
            attributes=told.attributes,
            open=told.open,
            starts_on=starts_on,
            corroborating=corroborating,
            id_interval=id_interval,
            standing=summarize,
            undating=undating,
        )

    def _standings(
        self,
        kind: EventKind,
        constituents: Sequence[Event],
        corroborating: Sequence[Event],
        intervals: Sequence[str],
        summarize: Summarize,
        undating: Set[str],
    ) -> tuple[Standing, ...]:
        """One per interval but the last that closes on a save and by which a constituent that dates the event had
        begun; ``undating`` are the IDs of those that do not."""
        standings = []
        for key in intervals[:-1]:
            closing = self._closing.get(key)
            prefix = _up_to(constituents, key)
            dating = [event for event in prefix if event.id not in undating]
            if closing is None or not dating:
                continue
            told = summarize(AsOf(prefix, _up_to(corroborating, key), self._situations[: closing + 1], key))
            end = _last_end(dating)
            standings.append(
                Standing(
                    interval=key,
                    attributes=kind_attributes(kind, told.attributes),
                    roles=told.roles,
                    end=end.date if end else Unknown(),
                    end_basis=end.basis if end else None,
                    open=told.open,
                )
            )
        return tuple(standings)

    def _open(self, anchor: EntityRef | None) -> bool:
        return anchor is not None and self._last is not None and present_in(self._last, anchor)

    @staticmethod
    def _status(constituents: Sequence[Event], join: Join) -> EventStatus:
        objective = join is Join.ENTITY and all(event.status is EventStatus.OBJECTIVE for event in constituents)
        return EventStatus.OBJECTIVE if objective else EventStatus.INFERRED

    @staticmethod
    def _confidence(constituents: Sequence[Event], join: Join) -> Confidence:
        least = min((event.confidence for event in constituents), key=_CONFIDENCE_ORDER.index)
        return lower(least) if join is Join.HEURISTIC else least


def aggregate(
    stream: Sequence[Event],
    situations: Sequence[SituationReport],
    rules: Sequence[NarrativeRule],
    *,
    kinds: Callable[[str], EventKind | None] = kind_for,
    shares: Sequence[SaveShares] | None = None,
) -> list[Event]:
    """Rules run in layers derived from what they read and which ``kinds`` have exclusive constituents, each layer by
    rule name. ``kinds`` is the registry; tests pass their own to declare fixture kinds exclusive. ``shares`` are the
    saves' shares (one per situation report) that scale the narrative events; without them none is scaled. A type's
    events are lifted by their kind's novelty once its last emitting layer has run.

    Narrative events already in ``stream`` are hidden from a rule that does not read their type, like those the rules
    build. These programming errors raise ``ValueError``: a duplicate rule name or event ID (naming the rule when one
    rule repeats it), rules reading each other in a cycle, a typed lookup of a narrative type the rule does not read,
    a narrative event of a type its rule does not emit, a citation of an event the rule cannot see, and a citation of
    an exclusive constituent of a narrative event of another kind, at any order.
    """
    names = [rule.name for rule in rules]
    duplicated = sorted({name for name in names if names.count(name) > 1})
    if duplicated:
        raise ValueError(f"narrative rules share a name: {duplicated}")
    narrative_types = frozenset(
        {event_type for rule in rules for event_type in rule.emitted_types}
        | {event.event_type for event in stream if event.is_narrative}
    )
    exclusive = frozenset(
        event_type
        for event_type in narrative_types
        if (kind := kinds(event_type)) is not None and kind.exclusive_constituents
    )
    layers = rule_layers(rules, exclusive)
    last_emitted = {
        event_type: index for index, layer in enumerate(layers) for rule in layer for event_type in rule.emitted_types
    }
    started = time.perf_counter()
    build = NarrativeBuilder(situations, shares)
    built: list[Event] = []
    for layer, layer_rules in enumerate(layers):
        visible = EventStream(chronological([*stream, *built]))
        owners = _owners(visible, exclusive)
        produced = []
        for rule in layer_rules:
            withheld = (
                constituent
                for constituent, owned in owners.items()
                if any(owner.event_type not in rule.emitted_types for owner in owned)
            )
            seen = visible.hiding(narrative_types - rule.reads - rule.explains).withholding(withheld)
            produced.append((rule, seen, _timed_apply(rule, seen, situations, build)))
        same_layer = {event.id for _, _, events in produced for event in events}
        for rule, seen, events in produced:
            _check_unique(rule, events)
            for event in events:
                _check(rule, event, seen, same_layer)
            logger.debug("narrative rule done %s", fields(rule=rule.name, layer=layer, events=len(events)))
            built.extend(events)
        built = _lift_complete(
            built, {event_type for event_type, index in last_emitted.items() if index == layer}, kinds
        )
    _check_exclusive(built, _owners(chronological([*stream, *built]), exclusive))
    narrative = chronological(built)
    logger.info("narrative aggregated %s", fields(rules=len(rules), stream=len(stream), events=len(narrative)))
    timing.info("aggregate %s", fields(seconds=round(time.perf_counter() - started, 4)))
    return narrative


def _lift_complete(built: list[Event], complete: set[str], kinds: Kinds) -> list[Event]:
    """``built`` with the events of the ``complete`` types, whose every emitter has run, lifted by their kinds'
    novelties, before any rule that reads them runs (ADR-0031)."""
    if not complete:
        return built
    finished = lifted([event for event in built if event.event_type in complete], kinds)
    by_id = {event.id: event for event in finished}
    return [by_id.get(event.id, event) for event in built]


def rule_layers(rules: Sequence[NarrativeRule], exclusive: frozenset[str]) -> list[list[NarrativeRule]]:
    """The order ``aggregate`` runs ``rules`` in: each rule one layer after the latest rule emitting a type it reads or
    that explains its events, and after every owner (a rule emitting an ``exclusive`` type) it does not feed. Two
    owners are ordered only by their reads. ``exclusive`` holds the narrative types whose kind has exclusive
    constituents. A cycle raises ``ValueError``.
    """
    emitters: dict[str, set[str]] = defaultdict(set)
    for rule in rules:
        for event_type in rule.emitted_types:
            emitters[event_type].add(rule.name)
    graph = {
        rule.name: {name for event_type in rule.reads | rule.explains for name in emitters.get(event_type, ())}
        for rule in rules
    }
    owners = [rule.name for rule in rules if rule.emitted_types & exclusive]
    feeding = {owner: _ancestors(graph, owner) for owner in owners}
    for rule in rules:
        if rule.name not in feeding:
            graph[rule.name] |= {owner for owner in owners if rule.name not in feeding[owner]}
    sorter = TopologicalSorter(graph)
    try:
        sorter.prepare()
    except CycleError as error:
        raise ValueError(f"narrative rules read each other in a cycle: {error.args[1]}") from error
    by_name = {rule.name: rule for rule in rules}
    layers = []
    while sorter.is_active():
        ready = sorted(sorter.get_ready())
        layers.append([by_name[name] for name in ready])
        sorter.done(*ready)
    return layers


def _ancestors(graph: Mapping[str, set[str]], name: str) -> set[str]:
    found: set[str] = set()
    pending = list(graph.get(name, ()))
    while pending:
        current = pending.pop()
        if current not in found:
            found.add(current)
            pending.extend(graph.get(current, ()))
    return found


def _owners(events: Iterable[Event], exclusive: frozenset[str]) -> dict[str, list[Event]]:
    """Each exclusive constituent with the narrative events of an ``exclusive`` kind that cite it."""
    owners: dict[str, list[Event]] = defaultdict(list)
    for event in events:
        if event.is_narrative and event.event_type in exclusive:
            for constituent in event.constituents:
                owners[constituent].append(event)
    return owners


def _check_exclusive(built: Iterable[Event], owners: Mapping[str, list[Event]]) -> None:
    for event in built:
        for constituent in event.constituents:
            for owner in owners.get(constituent, ()):
                if owner.event_type != event.event_type:
                    raise ValueError(
                        f"narrative event {event.id} cites {constituent}, an exclusive constituent of {owner.id}"
                    )


def _timed_apply(
    rule: NarrativeRule, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder
) -> list[Event]:
    started = time.perf_counter()
    try:
        events = rule.apply(stream, situations, build)
    except UndeclaredRead as error:
        raise ValueError(f"narrative rule {rule.name} {error}") from error
    timing.info("rule %s", fields(name=rule.name, seconds=round(time.perf_counter() - started, 4)))
    return events


def _check_unique(rule: NarrativeRule, events: Sequence[Event]) -> None:
    counts = Counter(event.id for event in events)
    repeated = sorted(event_id for event_id, count in counts.items() if count > 1)
    if repeated:
        raise ValueError(f"narrative rule {rule.name} emitted duplicate event IDs: {repeated[:3]}")


def _check(rule: NarrativeRule, event: Event, seen: EventStream, same_layer: set[str]) -> None:
    if not event.is_narrative:
        raise ValueError(f"narrative rule {rule.name} emitted a non-narrative event {event.id}")
    if event.event_type not in rule.emitted_types:
        raise ValueError(f"narrative rule {rule.name} emitted {event.event_type}, which it does not declare")
    for constituent in event.constituents:
        if constituent in same_layer:
            raise ValueError(
                f"narrative rule {rule.name} cites {constituent} of its own layer; a rule builds only on narrative "
                "events of an earlier layer"
            )
        if seen.get(constituent) is None:
            raise ValueError(
                f"narrative rule {rule.name} cites {constituent}, which is neither in the stream nor a narrative "
                "event of a type it reads"
            )
