"""``nation.diplomatic_realignment``: a nation formed or broke alliances and rivalries with several partners in a
period."""

from __future__ import annotations

from collections import defaultdict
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
from .aggregation import AsOf, Join, NarrativeBuilder, Summary, interval_reports
from .chronology import interval_of
from .geopolitics import TAKEOVER
from .rulekit import (
    bounded_shifts,
    by_type,
    chained,
    earliest,
    event_order,
    intervals_of,
    last_date,
    latest,
    literal,
    metric_shifts,
    overlaps,
    shifted,
    sorted_keys,
    unique_refs,
    within,
)
from .situation import SituationReport
from .stream import EventStream

REALIGNMENT = nation_kinds.DIPLOMATIC_REALIGNMENT.event_type
DIPLOMATIC_RELATIONS = ("allies", "rivals")
"""The ``relation`` values the rule reads; ``wars`` is war evidence and belongs to the war arc."""
ADDED = "added"
REMOVED = "removed"


@dataclass(frozen=True)
class DiplomaticRealignmentRule:
    """``nation.diplomatic_realignment``: one nation gained or lost several partners as allies or rivals, each change
    soon after the previous.

    A pair change is filed under both nations, so either side may realign.
    A takeover of the nation inside the window is cited as context: it precedes the effect, so it may date the
    start, and its faction is the ``executive`` attribute, never a stated cause.
    """

    settings: GeopoliticsSettings
    name: str = REALIGNMENT
    emitted_types: frozenset[str] = frozenset({REALIGNMENT})
    reads: frozenset[str] = frozenset({TAKEOVER})
    explains: frozenset[str] = frozenset()

    @property
    def window_days(self) -> int:
        return self.settings.realignment_window_days

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        days = self.settings.realignment_window_days
        reports = interval_reports(situations)
        by_nation: dict[EntityId, list[Event]] = defaultdict(list)
        for event in by_type(stream, RELATION_CHANGED.event_type):
            pair = event.entities[:2]
            if event.attribute("relation") not in DIPLOMATIC_RELATIONS or len(pair) < 2:
                continue
            if not stream.citable(event):
                continue
            for ref in pair:
                by_nation[ref.entity_id].append(event)
        takeovers = by_type(stream, TAKEOVER)
        built = []
        for nation_id in sorted_keys(by_nation):
            summarize = partial(self._realignment, stream, reports, nation_id)
            for run in chained(by_nation[nation_id], days, stream):
                partners = unique_refs(_partner(nation_id, event) for event in run)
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
        partners = unique_refs(_partner(nation_id, event) for event in run)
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
                *_lists(nation_id, run),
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
            open=within(latest(run[-1]), last_date(as_of.situations), self.settings.realignment_window_days),
        )


def _partner(nation_id: EntityId, event: Event) -> EntityRef:
    return next(ref for ref in event.entities[:2] if ref.entity_id != nation_id)


def _actor(takeover: Event) -> EntityRef | None:
    return next((ref for role, ref in takeover.roles if role is Role.ACTOR), None)


def _targets(takeover: Event, nation_id: EntityId) -> bool:
    return any(role is Role.TARGET and ref.entity_id == nation_id for role, ref in takeover.roles)


def _relation_change(nation_id: EntityId, event: Event) -> FrozenMap:
    items: tuple[tuple[str, FieldValue], ...] = (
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


def diplomacy_rules(settings: GeopoliticsSettings) -> tuple[DiplomaticRealignmentRule, ...]:
    return (DiplomaticRealignmentRule(settings),)
