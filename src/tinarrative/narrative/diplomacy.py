"""Bilateral diplomatic reversals and national realignments (ADR-0041)."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial

from ..analyzers.politics.nation_assets import GDP, STRENGTH
from ..config import GeopoliticsSettings
from ..kinds import nations as nation_kinds
from ..kinds.nations import RELATION_CHANGED
from ..model.entities import EntityId, EntityRef
from ..model.events import Event, Role
from ..model.values import FieldValue, FrozenMap, Observed
from .aggregation import AsOf, Join, NarrativeBuilder, Summary, days_between, interval_reports
from .chronology import interval_of, interval_sort_key
from .geopolitics import TAKEOVER
from .rulekit import (
    Run,
    bounded_shifts,
    by_type,
    chained_open,
    earliest,
    event_order,
    gap_span,
    intervals_of,
    joins,
    latest,
    literal,
    metric_shifts,
    numbered,
    overlaps,
    shifted,
    sorted_keys,
    unique_refs,
    within_gap,
)
from .situation import SituationReport
from .stream import EventStream

REVERSAL = nation_kinds.DIPLOMATIC_REVERSAL.event_type
REALIGNMENT = nation_kinds.DIPLOMATIC_REALIGNMENT.event_type
DIPLOMATIC_RELATIONS = ("allies", "rivals")
"""The ``relation`` values the rule reads; ``wars`` is war evidence and belongs to the war arc."""
ADDED = "added"
REMOVED = "removed"


@dataclass(frozen=True)
class DiplomaticRealignmentRule:
    """Overlapping groups of changes that leave a nation's ties with several partners altered.

    A pair change is filed under both nations, so either side may realign.
    A takeover of the nation inside the window is cited as context: it precedes the effect, so it may date the
    start, and its faction is the ``executive`` attribute, never a stated cause.
    """

    settings: GeopoliticsSettings
    name: str = REALIGNMENT
    emitted_types: frozenset[str] = frozenset({REALIGNMENT})
    reads: frozenset[str] = frozenset({TAKEOVER})
    explains: frozenset[str] = frozenset()

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        days = self.settings.realignment_window_days
        reports = interval_reports(situations)
        by_nation: dict[EntityId, list[Event]] = defaultdict(list)
        for event in _changes(stream):
            if _accession(event, reports) is None:
                for ref in event.entities[:2]:
                    by_nation[ref.entity_id].append(event)
        takeovers = by_type(stream, TAKEOVER)
        built = []
        for nation_id in sorted_keys(by_nation):
            summarize = partial(self._realignment, stream, reports, nation_id)
            for run in _bursts(nation_id, by_nation[nation_id], days, self.settings.realignment_min_partners, stream):
                partners = unique_refs(_partner(nation_id, event) for event in _net(nation_id, run))
                if len(partners) < self.settings.realignment_min_partners:
                    continue
                if intervals_of(run)[-1] not in reports:
                    continue
                low, high = shifted(earliest(run[0]), -days), latest(run[-1])
                context = sorted(
                    (t for t in takeovers if _targets(t, nation_id) and overlaps(t, low, high)), key=event_order
                )
                built.append(
                    build.summarized(
                        nation_kinds.DIPLOMATIC_REALIGNMENT,
                        summarize,
                        id_parts=[nation_id, *run.discriminator],
                        id_interval=interval_of(run[0].id),
                        constituents=run,
                        corroborating=context,
                        join=Join.ENTITY,
                    )
                )
        return built

    def _realignment(
        self,
        stream: EventStream,
        reports: Mapping[str, tuple[SituationReport, SituationReport]],
        nation_id: EntityId,
        as_of: AsOf,
    ) -> Summary:
        run = as_of.constituents
        net = _net(nation_id, run)
        partners = unique_refs(_partner(nation_id, event) for event in net)
        bounds = reports.get(intervals_of(run)[-1])
        report = bounds[1] if bounds is not None else None
        nation = next(ref for ref in run[0].entities[:2] if ref.entity_id == nation_id)
        context = sorted(as_of.corroborating, key=event_order)
        executive = _actor(context[0]) if context else None
        roles = ((Role.ACTOR, nation), *((Role.TARGET, partner) for partner in partners))
        shifts = metric_shifts(stream, [nation_id], intervals_of(run))
        return Summary(
            roles=roles,
            attributes=(
                *_lists(nation_id, net),
                (
                    "relation_changes",
                    tuple(_relation_change(nation_id, event) for event in sorted(run, key=event_order)),
                ),
                ("partner_count", len(partners)),
                ("executive", executive),
                ("gdp_rank", report.rank(nation_id, GDP) if report is not None else None),
                ("strength_rank", report.rank(nation_id, STRENGTH) if report is not None else None),
                *bounded_shifts(shifts, roles, self.settings.metric_shifts_max),
            ),
            open=chained_open(run, self.settings.realignment_window_days, stream, as_of.situations),
        )


def _bursts(
    nation_id: EntityId, changes: Sequence[Event], days: int, minimum: int, stream: EventStream
) -> tuple[Run, ...]:
    """Slide a half-open index range over the changes. Only overlapping qualifying windows can extend a burst."""
    events = sorted(changes, key=event_order)
    dates = [gap_span(event, stream)[0] for event in events]
    partners = [_partner(nation_id, event).entity_id for event in events]
    counts: Counter[EntityId] = Counter()
    spans: list[tuple[int, int]] = []
    right = 0
    for left, date in enumerate(dates):
        while right < len(events) and (right == left or within_gap(date, dates[right], days)):
            counts[partners[right]] += 1
            right += 1
        if len(counts) >= minimum:
            if spans and left < spans[-1][1]:
                spans[-1] = (spans[-1][0], right)
            else:
                spans.append((left, right))
        counts[partners[left]] -= 1
        if not counts[partners[left]]:
            del counts[partners[left]]
    return numbered([events[start:end] for start, end in spans])


def _net(nation_id: EntityId, run: Sequence[Event]) -> list[Event]:
    """For each tie the first step establishes its prior state and the last its final state."""
    ties: dict[tuple[EntityId, str], list[Event]] = defaultdict(list)
    for event in run:
        ties[_partner(nation_id, event).entity_id, str(event.attribute("relation"))].append(event)
    return [
        steps[-1] for steps in ties.values() if steps[0].attribute("transition") == steps[-1].attribute("transition")
    ]


def _partner(nation_id: EntityId, event: Event) -> EntityRef:
    return next(ref for ref in event.entities[:2] if ref.entity_id != nation_id)


def _actor(takeover: Event) -> EntityRef | None:
    return next((ref for role, ref in takeover.roles if role is Role.ACTOR), None)


def _targets(takeover: Event, nation_id: EntityId) -> bool:
    return any(role is Role.TARGET and ref.entity_id == nation_id for role, ref in takeover.roles)


def _relation_change(nation_id: EntityId, event: Event) -> FrozenMap:
    items: tuple[tuple[str, FieldValue], ...] = (
        ("event_id", event.id),
        ("date", literal(event.date)),
        ("nation", _partner(nation_id, event)),
        ("relation", literal(event.attribute("relation"))),
        ("transition", literal(event.attribute("transition"))),
    )
    return FrozenMap(items)


def _lists(nation_id: EntityId, run: Iterable[Event]) -> tuple[tuple[str, Observed], ...]:
    """The partners per relation and transition, and those that went from ally to rival or back within the run."""
    groups: dict[tuple[str, str], list[EntityRef]] = defaultdict(list)
    for event in run:
        relation, transition = event.attribute("relation"), event.attribute("transition")
        if isinstance(relation, str) and isinstance(transition, str):
            groups[(relation, transition)].append(_partner(nation_id, event))
    lists = {
        f"{relation}_{label}": unique_refs(groups[(relation, transition)])
        for relation in DIPLOMATIC_RELATIONS
        for transition, label in ((ADDED, "gained"), (REMOVED, "lost"))
    }
    reversed_partners = unique_refs(
        ref
        for lost, gained in (("allies_lost", "rivals_gained"), ("rivals_lost", "allies_gained"))
        for ref in lists[lost]
        if any(other.entity_id == ref.entity_id for other in lists[gained])
    )
    return (*lists.items(), ("reversed_partners", reversed_partners))


def _changes(stream: EventStream) -> Iterable[Event]:
    """The analyzer already merges mirrored listings into a single change per unordered pair."""
    for event in by_type(stream, RELATION_CHANGED.event_type):
        if event.attribute("relation") in DIPLOMATIC_RELATIONS and len(event.entities) >= 2 and stream.citable(event):
            yield event


Reports = Mapping[str, tuple[SituationReport, SituationReport]]


def _accession(event: Event, reports: Reports) -> FrozenMap | None:
    """An alliance of new co-members. A shared interval or an existing common federation alone is insufficient."""
    if event.attribute("relation") != "allies" or event.attribute("transition") != ADDED:
        return None
    bounds = reports.get(interval_of(event.id))
    if bounds is None:
        return None
    before, after = bounds
    pair = event.entities[:2]
    for group in after.federations:
        if not isinstance(group.members, tuple):
            continue
        members = {ref.entity_id for ref in group.members if isinstance(ref, EntityRef)}
        if not all(ref.entity_id in members for ref in pair):
            continue
        old = next(
            (row.members for row in before.federations if row.federation.entity_id == group.federation.entity_id), ()
        )
        if not isinstance(old, tuple):
            continue
        previous = {ref.entity_id for ref in old if isinstance(ref, EntityRef)}
        joined = tuple(ref for ref in pair if ref.entity_id not in previous)
        if joined:
            return FrozenMap((("federation", group.federation), ("joined", joined), ("date", literal(event.date))))
    return None


def _reversals(
    changes: Sequence[Event], first_save: Observed, days: int, stream: EventStream
) -> Iterable[tuple[Event, Event, float]]:
    """One pair's transitions. In a single observation the loss precedes the gain in either direction."""
    ended: Event | None = None
    since = first_save
    duration = 0.0
    for change in sorted(
        changes, key=lambda e: (interval_sort_key(interval_of(e.id)), e.attribute("transition") != REMOVED)
    ):
        if change.attribute("transition") == REMOVED:
            ended = change
            # Only the saves still showing the old tie bound its observed duration.
            duration = max(0.0, days_between(since, change.not_before) or 0.0)
            since = None
        elif change.attribute("transition") == ADDED:
            if (
                ended is not None
                and ended.attribute("relation") != change.attribute("relation")
                and joins(ended, change, days, stream)
            ):
                yield ended, change, duration
            # Restoration cancels an attempt and starts a fresh spell.
            since = change.date
            ended = None


def _step(event: Event) -> FrozenMap:
    return FrozenMap(
        (
            ("event_id", event.id),
            ("not_before", literal(event.not_before)),
            ("date", literal(event.date)),
            ("date_basis", event.date_basis.value),
            ("relation", literal(event.attribute("relation"))),
            ("transition", literal(event.attribute("transition"))),
            ("reciprocal", literal(event.attribute("reciprocal"))),
            ("listed_by", literal(event.attribute("listed_by"))),
        )
    )


@dataclass(frozen=True)
class DiplomaticReversalRule:
    """Only the new tie dates the story. The end of the old one is background, even across chapters."""

    settings: GeopoliticsSettings
    name: str = REVERSAL
    emitted_types: frozenset[str] = frozenset({REVERSAL})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        reports = interval_reports(situations)
        by_pair: dict[tuple[EntityId, ...], list[Event]] = defaultdict(list)
        for event in _changes(stream):
            pair = tuple(sorted((ref.entity_id for ref in event.entities[:2]), key=lambda key: key.sort_key))
            by_pair[pair].append(event)

        built = []
        first_save = situations[0].date if situations else None
        for pair, changes in by_pair.items():
            for ended, change, duration in _reversals(changes, first_save, self.settings.reversal_gap_days, stream):
                attributes: list[tuple[str, Observed]] = [
                    ("before", ended.attribute("relation")),
                    ("after", change.attribute("relation")),
                    ("relation_changes", (_step(ended), _step(change))),
                    ("observed_days", duration),
                ]
                if (accession := _accession(change, reports)) is not None:
                    attributes.append(("accession", accession))
                built.append(
                    build.event(
                        nation_kinds.DIPLOMATIC_REVERSAL,
                        id_parts=pair,
                        id_interval=interval_of(change.id),
                        constituents=(ended, change),
                        undating=(ended,),
                        roles=tuple((Role.SIDE, ref) for ref in change.entities[:2]),
                        join=Join.ENTITY,
                        open=False,
                        attributes=attributes,
                    )
                )
        return built


def diplomacy_rules(settings: GeopoliticsSettings) -> tuple[DiplomaticRealignmentRule, DiplomaticReversalRule]:
    return DiplomaticRealignmentRule(settings), DiplomaticReversalRule(settings)
