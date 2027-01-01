"""The geopolitical narrative rules: takeovers, wars, federations, territorial changes.

No rule names a motive or a public framing; that stays with the narrator (ADR-0014).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import partial

from ..analyzers.military.armies import APPEARED as ARMY_APPEARED
from ..analyzers.military.armies import DEPLOYMENT_TYPE_CHANGED
from ..analyzers.military.armies import DISAPPEARED as ARMY_DISAPPEARED
from ..analyzers.politics.control_points import DISAPPEARED as POINT_DISAPPEARED
from ..analyzers.politics.control_points import LOSS_RECORDED as POINT_LOSS_RECORDED
from ..analyzers.politics.nation_assets import GDP
from ..analyzers.politics.nation_metrics import coup_drove_shift
from ..config import GeopoliticsSettings
from ..kinds import control as control_kinds
from ..kinds import nations as nation_kinds
from ..kinds.faction import TRANSACTION_RECORDED
from ..kinds.federations import APPEARED as FEDERATION_APPEARED
from ..kinds.federations import DISAPPEARED as FEDERATION_DISAPPEARED
from ..kinds.federations import LIFECYCLE as FEDERATION_LIFECYCLE_KIND
from ..kinds.federations import MEMBERS_CHANGED as FEDERATION_MEMBERS_CHANGED
from ..kinds.federations import RENAMED as FEDERATION_RENAMED
from ..kinds.wars import ALLIANCE_CHANGED, LAST_FIGHTING_CHANGED
from ..kinds.wars import APPEARED as WAR_APPEARED
from ..kinds.wars import ARC as WAR_ARC_KIND
from ..kinds.wars import DISAPPEARED as WAR_DISAPPEARED
from ..model.entities import EntityDomain, EntityId, EntityRef
from ..model.events import DateBasis, Event, Role, Significance
from ..model.values import FieldValue, FrozenMap, Observed, number
from ..model.world_areas import WorldArea
from ..reconstruction.territorial import CONQUEST_LOG
from .aggregation import AsOf, Join, MemberGate, NarrativeBuilder, Summary, days_between, interval_reports, present_in
from .chronology import TIE_SEPARATOR, interval_of, interval_sort_key
from .rulekit import (
    NATION_ARMIES_CHANGED,
    STATISTIC_SHIFTED,
    DatedEvents,
    Run,
    anchored,
    anchored_open,
    army_home,
    bounded_shifts,
    by_subject,
    by_type,
    chained,
    chained_open,
    earliest,
    entity_of,
    event_order,
    intervals_of,
    joins,
    last_date,
    latest,
    literal,
    metric_shifts,
    overlaps,
    reaches,
    ref_attribute,
    refs_attribute,
    shifted,
    sorted_keys,
    subject,
    subject_id,
    unique_refs,
    window_end,
)
from .situation import NationSituation, SituationReport
from .stream import EventStream
from .world_areas import area_of

TAKEOVER = control_kinds.TAKEOVER.event_type
CONSOLIDATION = control_kinds.CONSOLIDATION.event_type
TAKEOVER_WAVE = control_kinds.TAKEOVER_WAVE.event_type
WAR_ARC = WAR_ARC_KIND.event_type
FEDERATION_LIFECYCLE = FEDERATION_LIFECYCLE_KIND.event_type
EXPANSION = nation_kinds.EXPANSION.event_type
CESSION = nation_kinds.CESSION.event_type
CONQUEST = nation_kinds.CONQUEST.event_type
MERGER = nation_kinds.MERGER.event_type
RELEASE = nation_kinds.RELEASE.event_type
BREAKAWAY = nation_kinds.BREAKAWAY.event_type
CLAIMS_DECLARED = nation_kinds.CLAIMS_DECLARED.event_type

NATION_CONTROL = control_kinds.NATION_CONTROL_CHANGED.event_type
BREAKAWAY_PARENT_CHANGED = nation_kinds.BREAKAWAY_PARENT_CHANGED.event_type
CONTROLLER_CHANGED = control_kinds.CONTROL_POINT_CONTROLLER_CHANGED.event_type
EXECUTIVE_RECORDED = nation_kinds.EXECUTIVE_CHANGE_RECORDED.event_type
UNREST_ATTEMPTS = nation_kinds.UNREST_ATTEMPTS_CHANGED.event_type
TRANSACTION = TRANSACTION_RECORDED.event_type
TERRITORY_GAINED = nation_kinds.TERRITORY_GAINED.event_type
TERRITORY_LOST = nation_kinds.TERRITORY_LOST.event_type
UNIFICATION = nation_kinds.UNIFICATION.event_type
ANNEXATION = nation_kinds.ANNEXATION.event_type
INDEPENDENCE = nation_kinds.INDEPENDENCE.event_type
NATION_DISAPPEARED = nation_kinds.DISAPPEARED.event_type
RELATION_CHANGED = nation_kinds.RELATION_CHANGED.event_type
RENAMED = nation_kinds.RENAMED.event_type
PCGDP_TREND = nation_kinds.PCGDP_TREND.event_type
POPULATION_CHANGED = nation_kinds.POPULATION_CHANGED.event_type
RANK_CHANGED = nation_kinds.RANK_CHANGED.event_type
SPACE_ASSETS_CHANGED = nation_kinds.SPACE_ASSETS_CHANGED.event_type

TAKEOVER_SCOPES = ("executive", "sole")
"""The ``faction.nation_control_changed`` scopes that anchor a takeover; a plurality is not control."""
INDEPENDENCE_CAUSE = "Independence"
"""A control change with this cause belongs to the release and breakaway rule, not to a takeover."""
PRECURSOR_STATISTICS = frozenset({"unrest", "publicOpinion"})
TAKEOVER_LEDGER_LABELS = frozenset({"Coup", "Purge", "Crackdown"})
"""Mission charges that corroborate a takeover under the bounds of ADR-0010."""
COUP_CAUSES = frozenset({"Coup", "RegimeChange"})
"""The executive-change causes of a coup takeover: only its takeover accounts for its effect on the statistics."""
READINGS = (UNIFICATION, ANNEXATION, INDEPENDENCE)
"""A gain without one of these readings is a cession candidate."""
MERGED_TERRITORY = frozenset({TERRITORY_GAINED, TERRITORY_LOST})
"""Territory aggregates that are the merger's exclusive constituents when they name two of its nations."""
MERGED_EITHER = frozenset({RENAMED})
"""Events of either merged nation that are the merger's exclusive constituents in its interval."""
MERGED_ABSORBED = frozenset(
    {
        RANK_CHANGED,
        NATION_DISAPPEARED,
        NATION_CONTROL,
        POPULATION_CHANGED,
        PCGDP_TREND,
        SPACE_ASSETS_CHANGED,
        NATION_ARMIES_CHANGED,
    }
)
"""Events of the absorbed nation only that are the merger's exclusive constituents in its interval. The absorbing
nation's own arsenal, armies and space assets are told by the rules that tell them, net of what the
absorption brought (``Absorptions``)."""
MERGED_POINTS = frozenset({CONTROLLER_CHANGED, POINT_DISAPPEARED, POINT_LOSS_RECORDED})
MERGED_ARMIES = frozenset({ARMY_APPEARED, ARMY_DISAPPEARED, DEPLOYMENT_TYPE_CHANGED})
"""Army events that are the merger's exclusive constituents when the army's home is an absorbed nation. An army that
moves to the absorbing nation fires no army event of its own (``higher-level-event-sources.md``), so the
absorbing nation's own army events are its own."""
MERGER_CONSTITUENT_TYPES = tuple(
    sorted(
        MERGED_TERRITORY
        | MERGED_EITHER
        | MERGED_ABSORBED
        | MERGED_POINTS
        | MERGED_ARMIES
        | {RELATION_CHANGED, STATISTIC_SHIFTED, BREAKAWAY_PARENT_CHANGED}
    )
)
"""Every event type ``_merger_constituent`` can accept."""


# --- Mergers -----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class MergerParties:
    """The nations of every ``nation.unification`` by interval, grouped by gainer: one gainer's readings of one
    interval are one merger."""

    gainers: Mapping[tuple[EntityId, str], EntityRef]
    """An absorbed nation and interval -> the nation that absorbed it."""
    nations: Mapping[tuple[EntityId, str], frozenset[EntityId]]
    """A merged nation (gainer or absorbed) and interval -> every nation of its gainer's merger."""

    @classmethod
    def of(cls, stream: Iterable[Event]) -> MergerParties:
        gainers: dict[tuple[EntityId, str], EntityRef] = {}
        groups: dict[tuple[EntityId, str], set[EntityId]] = defaultdict(set)
        for event in by_type(stream, UNIFICATION):
            key = interval_of(event.id)
            gainer = event.entities[0]
            for ref in refs_attribute(event, "unified"):
                gainers[(ref.entity_id, key)] = gainer
                groups[(gainer.entity_id, key)].add(ref.entity_id)
            groups[(gainer.entity_id, key)].add(gainer.entity_id)
        nations: dict[tuple[EntityId, str], frozenset[EntityId]] = {}
        for (_, key), members in groups.items():
            for member in members:
                nations[(member, key)] = frozenset(members)
        return cls(gainers, nations)

    def gainer(self, nation: EntityRef | EntityId | None, key: str) -> EntityRef | None:
        """The nation that absorbed ``nation`` in interval ``key``."""
        nation_id = entity_id(nation)
        return self.gainers.get((nation_id, key)) if nation_id is not None else None

    def moved_within(self, territory: Event) -> bool:
        """Whether a territory aggregate moved regions between two nations of one merger in its interval."""
        nation_id = subject_id(territory)
        found = self.nations.get((nation_id, interval_of(territory.id))) if nation_id is not None else None
        return found is not None and _between_merged(territory, found)


@dataclass(frozen=True)
class Absorptions:
    """The nations absorbed whole in each interval: every nation a unification names, and every annexed nation that
    the interval's later report lists with no region. A nation the save gives no reading for is not one (ADR-0028)."""

    by_unification: Mapping[tuple[EntityId, EntityId, str], bool]
    """``(gainer, absorbed, interval)`` -> whether a unification absorbed it, not only an annexation."""
    ceased: frozenset[tuple[EntityId, str]]
    """``(absorbed, interval)``."""

    @classmethod
    def of(cls, stream: Iterable[Event], reports: Mapping[str, tuple[SituationReport, SituationReport]]) -> Absorptions:
        unified: dict[tuple[EntityId, EntityId, str], bool] = {}
        for event in by_type(stream, UNIFICATION):
            key = interval_of(event.id)
            for ref in refs_attribute(event, "unified"):
                unified[(event.entities[0].entity_id, ref.entity_id, key)] = True
        ceased = {(loser, key) for _, loser, key in unified}
        for event in by_type(stream, ANNEXATION):
            key, pair = interval_of(event.id), reports.get(interval_of(event.id))
            for ref in event.entities[1:2]:
                row = pair[1].nation(ref.entity_id) if pair is not None else None
                if ref.entity_id.domain is EntityDomain.NATION and row is not None and row.regions == 0:
                    ceased.add((ref.entity_id, key))
        for (loser, key), readings in _complete_annexations(stream, reports).items():
            if len(readings) == 1:
                unified.setdefault((readings[0].entities[0].entity_id, loser, key), False)
        return cls(unified, frozenset(ceased))

    def absorbed(self, nation: EntityId | None, key: str) -> bool:
        """Whether ``nation`` ceased to exist in interval ``key`` by being absorbed."""
        return nation is not None and (nation, key) in self.ceased

    def transferred(
        self,
        reports: Mapping[str, tuple[SituationReport, SituationReport]],
        gainer: EntityId,
        intervals: Sequence[str],
        holding: Callable[[NationSituation], Observed],
        *,
        unified_only: bool = False,
    ) -> float:
        """What the nations ``gainer`` absorbed from the first of ``intervals`` to the last held by ``holding`` in the
        earlier report of their absorption; an unknown holding counts as none."""
        low, high = interval_sort_key(intervals[0]), interval_sort_key(intervals[-1])
        total = 0.0
        for (nation, absorbed, key), by_unification in self.by_unification.items():
            pair = reports.get(key)
            if nation != gainer or not low <= interval_sort_key(key) <= high or pair is None:
                continue
            row = pair[0].nation(absorbed)
            if row is not None and (by_unification or not unified_only):
                total += number(holding(row)) or 0.0
        return total


def _complete_annexations(
    stream: Iterable[Event], reports: Mapping[str, tuple[SituationReport, SituationReport]]
) -> dict[tuple[EntityId, str], list[Event]]:
    """Only unopposed readings that account for the entire earlier holding can assign a conquest."""
    groups: dict[tuple[EntityId, str], list[Event]] = defaultdict(list)
    for event in by_type(stream, ANNEXATION):
        if len(event.entities) >= 2 and event.attribute("ambiguous") is not True:
            groups[event.entities[1].entity_id, interval_of(event.id)].append(event)
    complete = {}
    for (loser, key), readings in groups.items():
        pair = reports.get(key)
        if pair is None:
            continue
        before, after = pair[0].nation(loser), pair[1].nation(loser)
        if before is None or after is None or after.regions != 0:
            continue
        regions = [region.entity_id for event in readings for region in refs_attribute(event, "regions")]
        if not regions or len(set(regions)) != len(regions) or len(regions) != before.regions:
            continue
        if isinstance(before.region_refs, tuple) and set(regions) != _members(before.region_refs):
            continue
        complete[loser, key] = readings
    return complete


def _inheritance(
    pair: tuple[SituationReport, SituationReport], readings: Sequence[Event]
) -> tuple[tuple[str, FieldValue], ...]:
    if len(readings) != 1:
        return ()
    recipient, loser = readings[0].entities[:2]
    first, last = pair
    old, new = first.nation(loser.entity_id), last.nation(loser.entity_id)
    start, end = first.nation(recipient.entity_id), last.nation(recipient.entity_id)
    if old is None or new is None or start is None or end is None:
        return ()
    held = number(old.nuclear_weapons)
    before, after = number(start.nuclear_weapons), number(end.nuclear_weapons)
    if held is None or held <= 0 or number(new.nuclear_weapons) != 0:
        return ()
    if before is None or after is None or after - before != held:
        return ()
    if not all(count.is_integer() for count in (held, before, after)):
        return ()
    return (("inherited_warheads", int(held)), ("arsenal_before", int(before)), ("arsenal_after", int(after)))


@dataclass(frozen=True)
class ConquestRule:
    """One disappearance per loser, even when several nations took its last regions."""

    name: str = CONQUEST
    emitted_types: frozenset[str] = frozenset({CONQUEST})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        reports = interval_reports(situations)
        built = []
        for (loser, key), readings in _complete_annexations(stream, reports).items():
            regions = unique_refs(region for event in readings for region in refs_attribute(event, "regions"))
            acquisitions = tuple(
                FrozenMap((("recipient", event.entities[0]), ("regions", refs_attribute(event, "regions"))))
                for event in readings
            )
            built.append(
                build.event(
                    nation_kinds.CONQUEST,
                    id_parts=[loser],
                    constituents=readings,
                    roles=[
                        *((Role.ACTOR, event.entities[0]) for event in readings),
                        (Role.TARGET, readings[0].entities[1]),
                        *((Role.LOCATION, region) for region in regions),
                    ],
                    join=Join.ENTITY,
                    attributes=(
                        ("acquisitions", acquisitions),
                        ("regions", regions),
                        ("region_count", len(regions)),
                        ("conquered_on", tuple(dict.fromkeys(_conquered_on(stream, readings)))),
                        *_inheritance(reports[key], readings),
                    ),
                    open=False,
                )
            )
        return built


def _between_merged(territory: Event, nations: Collection[EntityId]) -> bool:
    """Whether ``territory`` is an aggregate of one of ``nations`` naming another of them as its counterpart.

    A merged nation's territory aggregate covers every counterpart of its interval, so one that also moved regions to
    or from another nation still belongs to the merger; one that names none of the merged nations does not.
    """
    nation = subject_id(territory)
    return nation in nations and any(
        ref.entity_id != nation and ref.entity_id in nations for ref in refs_attribute(territory, "counterparts")
    )


def entity_id(nation: EntityRef | EntityId | None) -> EntityId | None:
    return nation.entity_id if isinstance(nation, EntityRef) else nation


def _refs(value: Observed) -> tuple[EntityRef, ...]:
    return tuple(item for item in value if isinstance(item, EntityRef)) if isinstance(value, tuple) else ()


def _members(value: Observed) -> set[EntityId]:
    return {item.entity_id for item in _refs(value)}


# --- Rules -------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class TakeoverRule:
    """``faction.takeover``: a faction took a nation's executive or every control point, and what came with it.

    Executive, then sole control within the consolidation window is one takeover. Ledger charges corroborate only
    when no other faction carries the label in the window (ADR-0010, bound 4). Open while the faction holds
    the executive but not every point. A run of sole control alone, taken by the faction that held the executive at the
    save before, is a ``faction.consolidation``: no takeover label was checked against that effect, so no charge
    corroborates it (ADR-0010, bound 1).
    """

    settings: GeopoliticsSettings
    name: str = TAKEOVER
    emitted_types: frozenset[str] = frozenset({TAKEOVER, CONSOLIDATION})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        reports = interval_reports(situations)
        by_nation = by_subject(by_type(stream, NATION_CONTROL))
        charges = DatedEvents(
            event for event in by_type(stream, TRANSACTION) if event.attribute("label") in TAKEOVER_LEDGER_LABELS
        )
        built: list[Event] = []
        for nation_id in sorted_keys(by_nation):
            nation_built = []
            for run in self._runs(by_nation[nation_id], stream):
                if _consolidates(run, reports):
                    built.append(self._consolidation(stream, build, run))
                else:
                    nation_built.append((run, self._takeover(stream, charges, reports, build, run)))
            built.extend(_with_succession(nation_built))
        return built

    def _runs(self, changes: Sequence[Event], stream: EventStream) -> list[list[Event]]:
        runs: list[list[Event]] = []
        holder: EntityId | None = None
        for change in sorted(changes, key=event_order):
            if change.attribute("scope") not in TAKEOVER_SCOPES:
                continue
            before, after = ref_attribute(change, "before"), ref_attribute(change, "after")
            if holder is not None and before is not None and before.entity_id == holder:
                if after is None or after.entity_id != holder:
                    holder = None
            if after is None or after.entity_id.domain is not EntityDomain.FACTION:
                continue
            if change.attribute("cause") == INDEPENDENCE_CAUSE:
                continue
            window = self.settings.takeover_consolidation_days
            if runs and holder == after.entity_id and joins(runs[-1][0], change, window, stream):
                runs[-1].append(change)
            else:
                runs.append([change])
            holder = after.entity_id
        return runs

    def _takeover(
        self,
        stream: EventStream,
        charges: DatedEvents,
        reports: Mapping[str, tuple[SituationReport, SituationReport]],
        build: NarrativeBuilder,
        anchors: list[Event],
    ) -> Event:
        settings = self.settings
        nation = anchors[0].entities[0]
        actor = ref_attribute(anchors[0], "after")
        assert actor is not None
        start = min((date for date in map(earliest, anchors) if date is not None), default=None)
        end = max((date for date in map(latest, anchors) if date is not None), default=None)
        before_start = shifted(start, -settings.takeover_precursor_days)
        anchor_intervals = set(intervals_of(anchors))
        attached: list[Event] = []
        candidates = stream.union(
            stream.mentioning(nation.entity_id, CONTROLLER_CHANGED),
            stream.of_subject(nation.entity_id, EXECUTIVE_RECORDED, UNREST_ATTEMPTS, STATISTIC_SHIFTED),
        )
        for event in candidates:
            if event.event_type == CONTROLLER_CHANGED:
                if _gained_by(event, nation, actor) and overlaps(
                    event, before_start, shifted(end, settings.takeover_consolidation_days)
                ):
                    attached.append(event)
            elif event.event_type == EXECUTIVE_RECORDED:
                if subject_id(event) == nation.entity_id and interval_of(event.id) in anchor_intervals:
                    attached.append(event)
            elif event.event_type == UNREST_ATTEMPTS:
                attempts = ref_attribute(event, "faction")
                if (
                    subject_id(event) == nation.entity_id
                    and attempts is not None
                    and attempts.entity_id == actor.entity_id
                    and overlaps(event, before_start, end)
                ):
                    attached.append(event)
            elif event.event_type == STATISTIC_SHIFTED:
                if (
                    subject_id(event) == nation.entity_id
                    and event.attribute("statistic") in PRECURSOR_STATISTICS
                    and overlaps(event, before_start, end)
                ):
                    attached.append(event)
        constituents = [*anchors, *attached]
        return build.summarized(
            control_kinds.TAKEOVER,
            partial(self._summary, stream, reports, nation, actor),
            id_parts=[nation.entity_id, actor.entity_id],
            id_interval=intervals_of(anchors[:1])[0],
            constituents=constituents,
            corroborating=self._ledger(charges, anchors, actor),
            join=Join.HEURISTIC,
        )

    @staticmethod
    def _consolidation(stream: EventStream, build: NarrativeBuilder, anchors: list[Event]) -> Event:
        """Joined by the nation and the faction within the anchors' intervals, so no join lowers its confidence."""
        nation = anchors[0].entities[0]
        actor = ref_attribute(anchors[0], "after")
        assert actor is not None
        intervals = set(intervals_of(anchors))
        gained = [
            event
            for event in stream.mentioning(nation.entity_id, CONTROLLER_CHANGED)
            if interval_of(event.id) in intervals and _gained_by(event, nation, actor)
        ]
        return build.event(
            control_kinds.CONSOLIDATION,
            id_parts=[nation.entity_id, actor.entity_id],
            constituents=[*anchors, *gained],
            roles=[(Role.ACTOR, actor), (Role.TARGET, nation)],
            join=Join.ENTITY,
            attributes=[("point_count", anchors[-1].attribute("point_count_after"))],
        )

    def _summary(
        self,
        stream: EventStream,
        reports: Mapping[str, tuple[SituationReport, SituationReport]],
        nation: EntityRef,
        actor: EntityRef,
        as_of: AsOf,
    ) -> Summary:
        """The actor and nation are the takeover's own: an earlier standing may cite only its precursors."""
        anchors = [event for event in as_of.constituents if event.event_type == NATION_CONTROL]
        executive = [anchor for anchor in anchors if anchor.attribute("scope") == "executive"]
        loser = next(
            (ref for ref in (ref_attribute(anchor, "before") for anchor in (*executive, *anchors)) if ref is not None),
            None,
        )
        record = min(
            (event for event in as_of.constituents if event.event_type == EXECUTIVE_RECORDED),
            key=event_order,
            default=None,
        )
        recorded = {} if record is None else dict(record.attributes)
        first_after = reports.get(intervals_of(anchors[:1])[0]) if anchors else None
        rank = first_after[1].rank(nation.entity_id, GDP) if first_after is not None else None
        causes = [value for value in (anchor.attribute("cause") for anchor in anchors) if isinstance(value, str)]
        cause = next((value for value in causes if is_coup_cause(value)), next(iter(causes), None))
        roles = [(Role.ACTOR, actor), (Role.TARGET, nation)]
        if loser is not None:
            roles.append((Role.LOSER, loser))
        intervals = intervals_of([*as_of.constituents, *as_of.corroborating])
        return Summary(
            roles=tuple(roles),
            attributes=(
                ("scopes", tuple(sorted({str(anchor.attribute("scope")) for anchor in anchors}))),
                ("cause", cause),
                ("executive_recorded_on", recorded.get("recorded_on")),
                ("previous_executive", recorded.get("previous_executive")),
                ("consolidated", any(anchor.attribute("scope") == "sole" for anchor in anchors)),
                ("gdp_rank", rank),
                *bounded_shifts(
                    metric_shifts(_coup_shifts(stream, nation.entity_id, cause), [nation.entity_id], intervals),
                    roles,
                    self.settings.metric_shifts_max,
                ),
            ),
            open=_holds_executive_only(as_of.situations, nation.entity_id, actor.entity_id),
        )

    def _ledger(self, charges: DatedEvents, anchors: Sequence[Event], actor: EntityRef) -> list[Event]:
        """``charges`` are the stream's transactions with a takeover label."""
        found: dict[str, Event] = {}
        for anchor in anchors:
            low = shifted(earliest(anchor), -self.settings.ledger_window_days)
            window = charges.overlapping(low, latest(anchor))
            for label in sorted(TAKEOVER_LEDGER_LABELS):
                labelled = [charge for charge in window if charge.attribute("label") == label]
                candidates = {ref.entity_id for ref in map(subject, labelled) if ref is not None}
                if candidates == {actor.entity_id}:
                    found.update((charge.id, charge) for charge in labelled)
        return list(found.values())


def is_coup_cause(cause: Observed) -> bool:
    """Whether a takeover's executive cause is a coup or a regime change."""
    return cause in COUP_CAUSES


def _coup_shifts(stream: EventStream, nation_id: EntityId, cause: Observed) -> list[Event]:
    """The nation's statistic shifts a coup takeover's coup drove; none for any other takeover."""
    if not is_coup_cause(cause):
        return []
    return [event for event in stream.of_subject(nation_id, STATISTIC_SHIFTED) if coup_drove_shift(event)]


def _gained_by(point: Event, nation: EntityRef, actor: EntityRef) -> bool:
    """A control point of ``nation`` passed to ``actor``."""
    point_nation, gained = entity_of(point, EntityDomain.NATION), ref_attribute(point, "after")
    return (
        point_nation is not None
        and point_nation.entity_id == nation.entity_id
        and gained is not None
        and gained.entity_id == actor.entity_id
    )


def _consolidates(anchors: Sequence[Event], reports: Mapping[str, tuple[SituationReport, SituationReport]]) -> bool:
    """Sole control taken by the faction that held the executive at the save before the run."""
    if any(anchor.attribute("scope") != "sole" for anchor in anchors):
        return False
    pair = reports.get(interval_of(anchors[0].id))
    nation = pair[0].nation(anchors[0].entities[0].entity_id) if pair is not None else None
    actor = ref_attribute(anchors[0], "after")
    return (
        nation is not None
        and actor is not None
        and isinstance(nation.executive, EntityRef)
        and nation.executive.entity_id == actor.entity_id
    )


def _role(event: Event, role: Role) -> EntityId | None:
    return next((ref.entity_id for found, ref in event.roles if found is role), None)


def _with_succession(built: Sequence[tuple[list[Event], Event]]) -> list[Event]:
    """Takeovers sharing an anchor interval have no date order: derive one from actor and loser, else mark both
    ``ambiguous``. A standing links only takeovers that start by its interval, and judges ``ambiguous`` and
    ``alternatives`` over those alone (ADR-0025)."""
    anchor_intervals = [set(intervals_of(anchors)) for anchors, _ in built]
    result = []
    for index, (_, event) in enumerate(built):
        shared = {
            other_index: anchor_intervals[index] & anchor_intervals[other_index]
            for other_index in range(len(built))
            if other_index != index
        }
        rivals = [built[other_index][1] for other_index, keys in shared.items() if keys]
        links = _links(event, rivals, None)
        standings = tuple(
            replace(
                standing,
                attributes=(
                    *standing.attributes,
                    *_links(
                        event,
                        [
                            built[other_index][1]
                            for other_index, keys in shared.items()
                            if any(interval_sort_key(key) <= interval_sort_key(standing.interval) for key in keys)
                        ],
                        standing.interval,
                    ),
                ),
            )
            for standing in event.standings
        )
        result.append(replace(event, attributes=(*event.attributes, *links), standings=standings))
    return result


def _seen(event: Event, interval: str | None) -> tuple[tuple[Role, EntityRef], ...]:
    """The roles of ``event`` as they stood at ``interval``: its latest standing by then, else the actor alone."""
    if interval is None or interval_sort_key(event.intervals[-1]) <= interval_sort_key(interval):
        return event.roles
    upto = interval_sort_key(interval)
    standing = next((s for s in reversed(event.standings) if interval_sort_key(s.interval) <= upto), None)
    if standing is not None:
        return standing.roles
    # No standing by then: the loser is judged from the whole event, which may run past ``interval``, so it is left
    # unknown here and the link reads as ambiguous rather than ordered on evidence from after the save.
    return tuple((role, ref) for role, ref in event.roles if role is Role.ACTOR)


def _links(
    event: Event, rivals: Sequence[Event], interval: str | None
) -> tuple[tuple[str, tuple[str, ...] | str | bool], ...]:
    """The succession attributes of ``event`` among ``rivals``, as of ``interval`` (``None``: the whole event)."""
    if not rivals:
        return ()
    actor, loser = _role(event, Role.ACTOR), _role(event, Role.LOSER)
    if interval is not None:
        roles = _seen(event, interval)
        actor = next((ref.entity_id for role, ref in roles if role is Role.ACTOR), None)
        loser = next((ref.entity_id for role, ref in roles if role is Role.LOSER), None)

    def of(other: Event, role: Role) -> EntityId | None:
        return next((ref.entity_id for found, ref in _seen(other, interval) if found is role), None)

    earlier = [r for r in rivals if of(r, Role.ACTOR) == loser and loser is not None]
    later = [r for r in rivals if of(r, Role.LOSER) == actor and actor is not None]
    # An order is derived only when every rival agrees and none names the other direction too.
    if len(rivals) == 1 and (earlier == rivals) != (later == rivals):
        return (("succeeds" if earlier else "succeeded_by", rivals[0].id),)
    return (("ambiguous", True), ("alternatives", tuple(sorted(r.id for r in rivals))))


def _holds_executive_only(situations: Sequence[SituationReport], nation_id: EntityId, faction_id: EntityId) -> bool:
    if not situations:
        return False
    nation = situations[-1].nation(nation_id)
    if nation is None or not isinstance(nation.executive, EntityRef) or nation.executive.entity_id != faction_id:
        return False
    if not isinstance(nation.shares, FrozenMap) or not isinstance(nation.control_points, int):
        return False
    held = dict(nation.shares.items).get(str(faction_id))
    return isinstance(held, int) and held < nation.control_points


@dataclass(frozen=True)
class TakeoverWaveRule:
    """``faction.takeover_wave``: one faction took several nations in a short period.

    A wave is a run of routine turnovers: only trivial and minor takeovers join it. A major or campaign-defining
    takeover, such as a great power's government changing hands, stays a narrative event of its own and never joins a
    wave. ``member_gate`` declares that.

    A wave is one faction's takeovers within one world area (ADR-0032): the area of the target's capital in the save
    that ends the takeover's interval. A takeover with no area joins no wave.
    """

    settings: GeopoliticsSettings
    admitted_levels: frozenset[Significance] = frozenset({Significance.TRIVIAL, Significance.MINOR})
    name: str = TAKEOVER_WAVE
    emitted_types: frozenset[str] = frozenset({TAKEOVER_WAVE})
    reads: frozenset[str] = frozenset({TAKEOVER})
    explains: frozenset[str] = frozenset()

    @property
    def member_gate(self) -> MemberGate:
        return MemberGate(TAKEOVER, self.admitted_levels, self.settings.takeover_wave_min_nations)

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        days = self.settings.takeover_wave_window_days
        gate = self.member_gate
        reports = interval_reports(situations)
        by_group: dict[tuple[EntityId, WorldArea], list[Event]] = defaultdict(list)
        for takeover in by_type(stream, TAKEOVER):
            actor = _role(takeover, Role.ACTOR)
            area = _area_of(takeover, reports)
            if actor is not None and area is not None and gate.admits(takeover):
                by_group[(actor, area)].append(takeover)
        built = []
        for faction_id, area in sorted(by_group, key=lambda group: (group[0].sort_key, group[1].value)):
            for run in anchored(by_group[(faction_id, area)], days, stream):
                nations = unique_refs(ref for event in run for role, ref in event.roles if role is Role.TARGET)
                if len(nations) < gate.minimum:
                    continue
                built.append(
                    build.summarized(
                        control_kinds.TAKEOVER_WAVE,
                        partial(self._summary, stream, area),
                        id_parts=[faction_id, area.value, *run.discriminator],
                        id_interval=interval_of(run[0].id),
                        constituents=run,
                        join=Join.ENTITY,
                    )
                )
        return built

    def _summary(self, stream: EventStream, area: WorldArea, as_of: AsOf) -> Summary:
        """Each takeover as it stood by then."""
        run = as_of.constituents
        nations = unique_refs(ref for event in run for role, ref in event.roles if role is Role.TARGET)
        faction = next(ref for role, ref in run[0].roles if role is Role.ACTOR)
        return Summary(
            roles=((Role.ACTOR, faction), *((Role.TARGET, nation) for nation in nations)),
            attributes=(("nations", nations), ("count", len(run)), ("area", area.value)),
            open=anchored_open(run, self.settings.takeover_wave_window_days, stream, as_of.situations),
        )


def _area_of(takeover: Event, reports: Mapping[str, tuple[SituationReport, SituationReport]]) -> WorldArea | None:
    """The area of the target's capital in the save that shows the new executive."""
    target = _role(takeover, Role.TARGET)
    pair = reports.get(interval_of(takeover.id))
    if target is None or pair is None:
        return None
    row = next((item for item in pair[1].nations if item.nation.entity_id == target), None)
    return area_of(row.capital_template) if row is not None else None


def _membership_windows(
    reports: Mapping[str, tuple[SituationReport, SituationReport]], federation_id: EntityId, nations: Iterable[EntityId]
) -> dict[EntityId, set[str]]:
    """Intervals with the nation a member at either end, so the interval of a join or leave counts."""
    windows: dict[EntityId, set[str]] = {nation: set() for nation in nations}
    for key, pair in reports.items():
        for report in pair:
            for item in report.federations:
                if item.federation.entity_id == federation_id:
                    for member in _members(item.members):
                        if member in windows:
                            windows[member].add(key)
    return windows


@dataclass(frozen=True)
class FederationLifecycleRule:
    """``federation.lifecycle``: a federation's formation, member changes, renames and dissolution, by its ID.

    The federation is its actor, and every nation that was a member up to the save shares one ``side``: those listed
    when it formed or first reported, those that joined or left, and those listed when it dissolved or last reported.
    A federation no event mentions is not reported. A federation that ends in one nation's mergers cites them as its
    own (ADR-0030).
    """

    settings: GeopoliticsSettings
    name: str = FEDERATION_LIFECYCLE
    emitted_types: frozenset[str] = frozenset({FEDERATION_LIFECYCLE})
    reads: frozenset[str] = frozenset({MERGER})
    explains: frozenset[str] = frozenset()

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        types = tuple(
            kind.event_type
            for kind in (
                FEDERATION_APPEARED,
                FEDERATION_MEMBERS_CHANGED,
                FEDERATION_RENAMED,
                FEDERATION_DISAPPEARED,
            )
        )
        by_federation = by_subject(by_type(stream, *types))
        first = {item.federation.entity_id for item in situations[0].federations} if situations else set()
        reports = interval_reports(situations)
        parties = MergerParties.of(stream)
        mergers = {
            (subject_id(merger), interval_of(merger.id)): merger
            for merger in by_type(stream, MERGER)
            if stream.citable(merger)
        }
        built = []
        for federation_id in sorted_keys(by_federation):
            events = sorted(by_federation[federation_id], key=event_order)
            if federation_id not in first and not any(
                event.event_type == FEDERATION_APPEARED.event_type for event in events
            ):
                continue
            told = _mergers_to_tell(events, _last_members(situations, federation_id), parties, mergers)
            built.append(
                build.summarized(
                    FEDERATION_LIFECYCLE_KIND,
                    partial(self._summary, stream, reports, parties, events[0].entities[0]),
                    id_parts=[federation_id],
                    constituents=[*events, *told],
                    join=Join.ENTITY,
                )
            )
        return built

    def _summary(
        self,
        stream: EventStream,
        reports: Mapping[str, tuple[SituationReport, SituationReport]],
        parties: MergerParties,
        federation: EntityRef,
        as_of: AsOf,
    ) -> Summary:
        """The members listed by the last report up to the save, and the changes and shifts dated up to it. The mergers
        it tells add none: they are told as themselves."""
        events = sorted((event for event in as_of.constituents if not event.is_narrative), key=event_order)
        listed = [
            item
            for report in as_of.situations
            for item in report.federations
            if item.federation.entity_id == federation.entity_id
        ]
        initial = unique_refs(_refs(listed[0].members)) if listed else ()
        final = unique_refs(_refs(listed[-1].members)) if listed else ()
        changes = (
            *(
                _member_change(event, parties)
                for event in events
                if event.event_type == FEDERATION_MEMBERS_CHANGED.event_type
                and ref_attribute(event, "member") is not None
            ),
            *_dissolution_changes(events, final, parties),
        )
        held = unique_refs(
            (
                *initial,
                *final,
                *(ref for event in events for ref in event.entities[1:] if ref.entity_id.domain is EntityDomain.NATION),
            )
        )
        members = {ref.entity_id for ref in held}
        windows = _membership_windows(reports, federation.entity_id, members)
        roles = ((Role.ACTOR, federation), *((Role.SIDE, member) for member in held))
        shifts = metric_shifts(stream, members, intervals_of(events), windows)
        last = as_of.situations[-1] if as_of.situations else None
        return Summary(
            roles=roles,
            attributes=(
                ("members_initial", initial),
                ("member_changes", changes),
                ("members_final", final),
                *bounded_shifts(shifts, roles, self.settings.metric_shifts_max),
            ),
            open=last is not None and present_in(last, federation),
        )


def _last_members(situations: Sequence[SituationReport], federation_id: EntityId) -> tuple[EntityRef, ...]:
    """The members of the last report listing the federation: those it had when it dissolved, if it did."""
    listed = [
        item for report in situations for item in report.federations if item.federation.entity_id == federation_id
    ]
    return unique_refs(_refs(listed[-1].members)) if listed else ()


def _dissolution(events: Sequence[Event]) -> Event | None:
    return next((event for event in events if event.event_type == FEDERATION_DISAPPEARED.event_type), None)


def _left_at_dissolution(
    events: Sequence[Event], final: Sequence[EntityRef], parties: MergerParties, key: str
) -> tuple[list[tuple[EntityRef, EntityRef]], list[EntityRef]]:
    """The members still in a federation when it dissolved in interval ``key``, split into those that merged into
    another nation in that interval (with their absorber) and those that stayed. ``final`` are the members of its last
    listing; a member that joined after it is still in it at dissolution."""
    joined: dict[EntityRef, bool] = {}
    for event in events:
        member, transition = ref_attribute(event, "member"), event.attribute("transition")
        if event.event_type == FEDERATION_MEMBERS_CHANGED.event_type and member is not None:
            joined[member] = transition == "added"
    listed = unique_refs((*final, *(member for member, added in joined.items() if added)))
    left: list[tuple[EntityRef, EntityRef]] = []
    stayed: list[EntityRef] = []
    for member in listed:
        gainer = parties.gainer(member, key)
        if gainer is None:
            stayed.append(member)
        else:
            left.append((member, gainer))
    return left, stayed


def _mergers_to_tell(
    events: Sequence[Event],
    final: Sequence[EntityRef],
    parties: MergerParties,
    mergers: Mapping[tuple[EntityId | None, str], Event],
) -> list[Event]:
    """The mergers a federation that ended in one nation's mergers tells, in date order; none for any other (ADR-0030).
    ``final`` are the members of its last listing."""
    dissolved = _dissolution(events)
    if dissolved is None:
        return []
    absorbed: list[tuple[EntityRef | None, str]] = []
    for event in events:
        if event.event_type != FEDERATION_MEMBERS_CHANGED.event_type:
            continue
        member, transition = ref_attribute(event, "member"), event.attribute("transition")
        if transition not in ("added", "removed") or member is None:
            return []
        if transition == "removed":
            absorbed.append((parties.gainer(member, interval_of(event.id)), interval_of(event.id)))
    key = interval_of(dissolved.id)
    left, stayed = _left_at_dissolution(events, final, parties, key)
    absorbed.extend((gainer, key) for _, gainer in left)
    absorbers = {entity_id(gainer) for gainer, _ in absorbed}
    if len(absorbers) != 1 or None in absorbers or any(member.entity_id not in absorbers for member in stayed):
        return []
    (absorber,) = absorbers
    told = {mergers.get((absorber, interval)) for _, interval in absorbed}
    return [] if None in told else sorted((merger for merger in told if merger is not None), key=event_order)


def _dissolution_changes(
    events: Sequence[Event], final: Sequence[EntityRef], parties: MergerParties
) -> list[FrozenMap]:
    """A ``removed`` change for each member that merged into another nation in the interval the federation dissolved:
    the game removes the federation then, not the member, so no change event names it. A member already removed in
    that interval has its own change."""
    dissolved = _dissolution(events)
    if dissolved is None:
        return []
    key = interval_of(dissolved.id)
    removed = {
        ref_attribute(event, "member")
        for event in events
        if event.event_type == FEDERATION_MEMBERS_CHANGED.event_type
        and event.attribute("transition") == "removed"
        and interval_of(event.id) == key
    }
    left, _ = _left_at_dissolution(events, final, parties, key)
    return [
        FrozenMap(
            (
                ("date", literal(dissolved.date)),
                ("nation", member),
                ("transition", "removed"),
                ("merged_into", gainer),
            )
        )
        for member, gainer in left
        if member not in removed
    ]


def _member_change(event: Event, parties: MergerParties) -> FrozenMap:
    """A member that left by merging into another nation names it in ``merged_into``."""
    member = ref_attribute(event, "member")
    items: list[tuple[str, FieldValue]] = [
        ("date", literal(event.date)),
        ("nation", member),
        ("transition", literal(event.attribute("transition"))),
    ]
    gainer = parties.gainer(member, interval_of(event.id)) if event.attribute("transition") == "removed" else None
    if gainer is not None:
        items.append(("merged_into", gainer))
    return FrozenMap(tuple(items))


@dataclass(frozen=True)
class CessionRule:
    """``nation.cession``: in one interval, a nation's regions went to another with no reading or war explaining it.

    A conquest without a war looks the same, hence the heuristic join. A reading explains only the transfers between
    its own nations, so a gainer's other transfers of that interval can still be cessions. A territory aggregate naming
    two nations of one merger is that merger's, so the cession yields it (ADR-0019): it reads that aggregate but cites
    only the other one.
    """

    settings: GeopoliticsSettings
    name: str = CESSION
    emitted_types: frozenset[str] = frozenset({CESSION})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        reports = interval_reports(situations)
        explained = explained_pairs(stream)
        parties = MergerParties.of(stream)
        lost = {(subject_id(event), interval_of(event.id)): event for event in by_type(stream, TERRITORY_LOST)}
        built = []
        for gain in sorted(by_type(stream, TERRITORY_GAINED), key=lambda event: event.id):
            gainer, key = gain.entities[0], interval_of(gain.id)
            for loser in refs_attribute(gain, "counterparts"):
                loss = lost.get((loser.entity_id, key))
                if (
                    loss is None
                    or (gainer.entity_id, loser.entity_id, key) in explained
                    or not any(ref.entity_id == gainer.entity_id for ref in refs_attribute(loss, "counterparts"))
                ):
                    continue
                around = reports.get(key, ())
                if any(report.opposed_wars(gainer.entity_id, loser.entity_id) for report in around):
                    continue
                cited = tuple(event for event in (gain, loss) if not parties.moved_within(event))
                if cited:
                    built.append(self._cession(stream, build, gain, loss, cited, around[0] if around else None))
        return built

    def _cession(
        self,
        stream: EventStream,
        build: NarrativeBuilder,
        gain: Event,
        loss: Event,
        cited: Sequence[Event],
        before: SituationReport | None,
    ) -> Event:
        """``cited`` is ``gain`` and ``loss`` without the one a merger holds."""
        gainer, loser = gain.entities[0], loss.entities[0]
        lost_regions = {ref.entity_id for ref in refs_attribute(loss, "regions")}
        regions = tuple(ref for ref in refs_attribute(gain, "regions") if ref.entity_id in lost_regions)
        allied, shared = None, None
        if before is not None:
            first, second = before.nation(gainer.entity_id), before.nation(loser.entity_id)
            if first is not None and second is not None:
                allied = loser.entity_id in _members(first.allies) or gainer.entity_id in _members(second.allies)
                if isinstance(first.federation, EntityRef) and isinstance(second.federation, EntityRef):
                    if first.federation.entity_id == second.federation.entity_id:
                        shared = first.federation
        constituents = list(cited)
        roles = [(Role.ACTOR, loser), (Role.BENEFICIARY, gainer), *((Role.LOCATION, region) for region in regions)]
        shifts = metric_shifts(stream, [gainer.entity_id, loser.entity_id], intervals_of(constituents))
        return build.event(
            nation_kinds.CESSION,
            id_parts=[loser.entity_id, gainer.entity_id],
            constituents=constituents,
            roles=roles,
            join=Join.HEURISTIC,
            attributes=(
                ("regions", regions),
                ("region_count", len(regions)),
                ("allied", allied),
                ("shared_federation", shared),
                *bounded_shifts(shifts, roles, self.settings.metric_shifts_max),
            ),
            open=False,
        )


@dataclass(frozen=True)
class MergerRule:
    """``nation.merger``: a nation absorbed others by unification, with what the merge did to both in that interval.

    Its kind's constituents are exclusive: the rules running after it may read them, never cite them.
    """

    settings: GeopoliticsSettings
    name: str = MERGER
    emitted_types: frozenset[str] = frozenset({MERGER})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        groups: dict[tuple[EntityId, str], list[Event]] = defaultdict(list)
        for anchor in sorted(by_type(stream, UNIFICATION), key=_published_first):
            groups[(anchor.entities[0].entity_id, interval_of(anchor.id))].append(anchor)
        built = []
        for (_, key), anchors in sorted(groups.items(), key=lambda item: (item[0][1], item[0][0].sort_key)):
            gainer = anchors[0].entities[0]
            absorbed = unique_refs(ref for anchor in anchors for ref in refs_attribute(anchor, "unified"))
            absorbed_ids = {ref.entity_id for ref in absorbed}
            attached = [
                event
                for event in stream.in_intervals(key, *MERGER_CONSTITUENT_TYPES)
                if event not in anchors
                and not event.is_narrative
                and _merger_constituent(event, gainer.entity_id, absorbed_ids)
            ]
            regions = unique_refs(
                region
                for event in attached
                if event.event_type == TERRITORY_LOST and subject_id(event) in absorbed_ids
                for region in refs_attribute(event, "regions")
            )
            roles = [
                (Role.ACTOR, gainer),
                *((Role.TARGET, ref) for ref in absorbed),
                *((Role.LOCATION, region) for region in regions),
            ]
            shifts = metric_shifts(stream, [gainer.entity_id, *absorbed_ids], [key])
            first = anchors[0]
            built.append(
                build.event(
                    nation_kinds.MERGER,
                    id_parts=[gainer.entity_id],
                    constituents=[*anchors, *attached],
                    roles=roles,
                    join=Join.ENTITY,
                    attributes=(
                        ("absorbed", absorbed),
                        ("regions", regions),
                        ("region_count", len(regions)),
                        ("unifying_faction", first.attribute("unifying_faction")),
                        ("bases", tuple(basis for anchor in anchors for basis in _bases(anchor))),
                        ("executive_since", first.attribute("executive_since")),
                        *bounded_shifts(shifts, roles, self.settings.metric_shifts_max),
                    ),
                    open=False,
                )
            )
        return built


def _published_first(anchor: Event) -> tuple[bool, str]:
    """A unification read from the earlier snapshot's conditions leads its gainer's merger; one read from the
    absorption (it carries ``signals``) follows."""
    return (isinstance(anchor.attribute("signals"), tuple), anchor.id)


def _bases(anchor: Event) -> tuple[FrozenMap, ...]:
    value = anchor.attribute("bases")
    return tuple(basis for basis in value if isinstance(basis, FrozenMap)) if isinstance(value, tuple) else ()


def _merger_constituent(event: Event, gainer: EntityId, absorbed: Collection[EntityId]) -> bool:
    nation = subject_id(event)
    if event.event_type in MERGED_TERRITORY:
        return _between_merged(event, {gainer, *absorbed})
    if event.event_type in MERGED_EITHER:
        return nation == gainer or nation in absorbed
    if event.event_type in MERGED_ABSORBED:
        return nation in absorbed
    if event.event_type in MERGED_POINTS:
        point_nation = entity_of(event, EntityDomain.NATION)
        return point_nation is not None and point_nation.entity_id in absorbed
    if event.event_type == RELATION_CHANGED:
        return any(ref.entity_id in absorbed for ref in event.entities)
    if event.event_type in MERGED_ARMIES:
        home = army_home(event)
        return home is not None and home.entity_id in absorbed
    if event.event_type == STATISTIC_SHIFTED:
        return event.attribute("statistic") == "numNuclearWeapons" and nation in absorbed
    if event.event_type == BREAKAWAY_PARENT_CHANGED:
        return nation in absorbed
    return False


def explained_pairs(stream: Iterable[Event]) -> set[tuple[EntityId, EntityId, str]]:
    """``(gainer, loser, interval)`` for every transfer a reading explains: a unification its absorbed nations, an
    annexation its loser, an independence its parents."""
    found: set[tuple[EntityId, EntityId, str]] = set()
    for event in by_type(stream, *READINGS):
        gainer = subject_id(event)
        if gainer is None:
            continue
        if event.event_type == UNIFICATION:
            losers = refs_attribute(event, "unified")
        elif event.event_type == INDEPENDENCE:
            losers = refs_attribute(event, "parents")
        else:
            losers = tuple(ref for ref in event.entities[1:2] if ref.entity_id.domain is EntityDomain.NATION)
        found.update((gainer, ref.entity_id, interval_of(event.id)) for ref in losers)
    return found


def readings(stream: Iterable[Event]) -> dict[tuple[EntityId, str], Event]:
    """Each nation and interval a reading (unification, annexation or independence) covers, with the first such
    reading by ID; a territory gain there is part of the reading."""
    found: dict[tuple[EntityId, str], Event] = {}
    for event in sorted(by_type(stream, *READINGS), key=lambda item: item.id):
        key = subject_id(event)
        if key is not None:
            found.setdefault((key, interval_of(event.id)), event)
    return found


@dataclass(frozen=True)
class IndependenceRule:
    """``nation.release`` / ``nation.breakaway``: a nation became independent, with its own events that follow.

    ``executive_faction`` is context, never a claim that the faction acted. The claims the nation was formed with are
    cited and their regions lifted into ``claims``, but they never date it: a nation and its claims only matter once it
    exists, so the start is its own interval's. The claims are every claims change of the nation while it held no
    regions, from its previous independence (else the first save) through this one's interval, whatever the window.
    They are what the nation would be, which ``ClaimsDeclaredRule`` never tells on its own.
    """

    settings: GeopoliticsSettings
    name: str = "nation.independence_arc"
    emitted_types: frozenset[str] = frozenset({RELEASE, BREAKAWAY})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        reports = interval_reports(situations)
        days = self.settings.release_window_days
        own_types = (nation_kinds.APPEARED.event_type, BREAKAWAY_PARENT_CHANGED, NATION_CONTROL)
        own = by_subject(by_type(stream, *own_types))
        claims = by_subject(by_type(stream, nation_kinds.CLAIMS_CHANGED.event_type))
        previous: dict[EntityId, str] = {}
        built = []
        for anchor in sorted(by_type(stream, INDEPENDENCE), key=event_order):
            nation = anchor.entities[0]
            high = window_end(anchor, days, stream)
            attached = [
                event
                for event in own.get(nation.entity_id, [])
                if overlaps(event, earliest(anchor), high) and stream.citable(event)
            ]
            interval = interval_of(anchor.id)
            founding = [
                event
                for event in claims.get(nation.entity_id, [])
                if _founding_claim(event, previous.get(nation.entity_id), interval, reports) and stream.citable(event)
            ]
            previous[nation.entity_id] = interval
            constituents = [anchor, *attached]
            claimed = tuple(dict.fromkeys(region for event in founding for region in refs_attribute(event, "added")))
            released = anchor.attribute("released") is True
            parents = refs_attribute(anchor, "parents")
            releasing = ref_attribute(anchor, "releasing_nation")
            if released:
                roles = [(Role.BENEFICIARY, nation)] + ([(Role.ACTOR, releasing)] if releasing is not None else [])
            else:
                roles = [(Role.ACTOR, nation), *((Role.TARGET, parent) for parent in parents)]
            built.append(
                build.event(
                    nation_kinds.RELEASE if released else nation_kinds.BREAKAWAY,
                    id_parts=[nation.entity_id],
                    constituents=[*constituents, *founding],
                    undating=founding,
                    roles=roles,
                    join=Join.ENTITY,
                    id_interval=interval,
                    attributes=(
                        ("parents", parents),
                        ("releasing_nation", releasing),
                        *((("claims", claimed),) if claimed else ()),
                        ("executive_faction", _executive_after(attached, reports, anchor, nation.entity_id)),
                        *bounded_shifts(
                            metric_shifts(
                                stream, [nation.entity_id, *(p.entity_id for p in parents)], intervals_of(constituents)
                            ),
                            roles,
                            self.settings.metric_shifts_max,
                        ),
                    ),
                    open=reaches(anchor, last_date(situations), days, stream),
                )
            )
        return built


def _executive_after(
    attached: Sequence[Event],
    reports: Mapping[str, tuple[SituationReport, SituationReport]],
    anchor: Event,
    nation_id: EntityId,
) -> EntityRef | None:
    controls = [
        event for event in attached if event.event_type == NATION_CONTROL and event.attribute("scope") == "executive"
    ]
    for control in sorted(controls, key=event_order, reverse=True):
        holder = ref_attribute(control, "after")
        if holder is not None:
            return holder
    around = reports.get(interval_of(anchor.id))
    nation = around[1].nation(nation_id) if around is not None else None
    return nation.executive if nation is not None and isinstance(nation.executive, EntityRef) else None


@dataclass(frozen=True)
class ClaimsDeclaredRule:
    """``nation.claims_declared``: a nation's claim list gained regions held by other nations.

    A claimant holding no regions in either save of the interval is skipped: a placeholder nation's claims, the claims
    a nation is formed with and those of a nation losing its last region are part of what it would be, not something
    it did. The alien administration is one such placeholder until it holds territory. An unknown count holds regions.
    """

    settings: GeopoliticsSettings
    name: str = CLAIMS_DECLARED
    emitted_types: frozenset[str] = frozenset({CLAIMS_DECLARED})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        built = []
        reports = interval_reports(situations)
        for anchor in sorted(by_type(stream, nation_kinds.CLAIMS_CHANGED.event_type), key=lambda event: event.id):
            nation = anchor.entities[0]
            if _holds_no_regions(nation.entity_id, reports.get(interval_of(anchor.id))):
                continue
            regions = refs_attribute(anchor, "added")
            targets = [ref for ref in refs_attribute(anchor, "added_owners") if ref.entity_id != nation.entity_id]
            if not regions or not targets:
                continue
            roles = [(Role.ACTOR, nation), *((Role.TARGET, target) for target in targets)]
            shifts = metric_shifts(stream, [nation.entity_id], intervals_of([anchor]))
            built.append(
                build.event(
                    nation_kinds.CLAIMS_DECLARED,
                    id_parts=[nation.entity_id],
                    constituents=[anchor],
                    roles=roles,
                    join=Join.ENTITY,
                    attributes=(
                        ("regions", regions),
                        *bounded_shifts(shifts, roles, self.settings.metric_shifts_max),
                    ),
                    open=False,
                )
            )
        return built


def _founding_claim(
    event: Event,
    after: str | None,
    through: str,
    reports: Mapping[str, tuple[SituationReport, SituationReport]],
) -> bool:
    """A claims change that added regions while its nation held none, after the interval ``after`` (if any) and no
    later than ``through``."""
    key = interval_sort_key(interval_of(event.id))
    return (
        bool(refs_attribute(event, "added"))
        and (after is None or key > interval_sort_key(after))
        and key <= interval_sort_key(through)
        and _holds_no_regions(event.entities[0].entity_id, reports.get(interval_of(event.id)))
    )


def _holds_no_regions(nation: EntityId, around: tuple[SituationReport, SituationReport] | None) -> bool:
    """Whether either save of the interval shows ``nation`` holding no regions; a missing row or count holds some."""
    rows = [report.nation(nation) for report in around] if around is not None else []
    return any(row is not None and row.regions == 0 for row in rows)


@dataclass(frozen=True)
class ExpansionRule:
    """``nation.expansion``: one nation gained from others two or more times, each gain soon after the previous.

    A territory aggregate in an interval with a reading is part of that reading, not a gain of its own. A federation
    that told its mergers is one gain in their place (ADR-0030).

    The join is by entity: the chain is one gainer's own gains within a window and adds no inference beyond the gains
    it cites, which are already inferred (and lowered by their own joins where they need it). Its confidence is
    therefore its constituents' minimum, as for ``TakeoverWaveRule``; a heuristic join would lower it twice.
    """

    settings: GeopoliticsSettings
    name: str = EXPANSION
    emitted_types: frozenset[str] = frozenset({EXPANSION})
    reads: frozenset[str] = frozenset({CESSION, MERGER, CONQUEST, FEDERATION_LIFECYCLE})
    explains: frozenset[str] = frozenset()

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        explained = readings(stream)
        nested = [event for event in by_type(stream, CESSION, MERGER) if stream.citable(event)]
        nested += [event for event in by_type(stream, FEDERATION_LIFECYCLE) if _mergers_told_by(stream, event)]
        gains: dict[EntityId, list[Event]] = defaultdict(list)
        # A sole recipient can tell the conquest inside its expansion. A partition stays independent:
        # each expansion reads its annexation and cites its own territory aggregate instead.
        whole = {event.constituents[0]: event for event in by_type(stream, CONQUEST) if len(event.constituents) == 1}
        for event in by_type(stream, ANNEXATION):
            key = subject_id(event)
            if key is not None:
                gains[key].append(whole.get(event.id, event))
        for event in nested:
            gains[_gainer(stream, event).entity_id].append(event)
        aggregates = by_subject(by_type(stream, TERRITORY_GAINED))
        for gainer_id, events in aggregates.items():
            for event in events:
                if (gainer_id, interval_of(event.id)) not in explained and stream.citable(event):
                    gains[gainer_id].append(event)
        days = self.settings.expansion_gap_days
        built = []
        for gainer_id in sorted_keys(gains):
            for run in chained(gains[gainer_id], days, stream):
                if len(run) >= 2:
                    built.append(self._expansion(stream, build, run, aggregates.get(gainer_id, [])))
        return built

    def _expansion(
        self,
        stream: EventStream,
        build: NarrativeBuilder,
        run: Run,
        aggregates: Sequence[Event],
    ) -> Event:
        gainer = _gainer(stream, run[0])
        losers = unique_refs(loser for gain in run for loser in _losers(stream, gain))
        keys = set(intervals_of(event for gain in run for event in _mergers_told_by(stream, gain) or [gain]))
        territory = [event for event in aggregates if interval_of(event.id) in keys and stream.citable(event)]
        start = min((date for date in map(earliest, run) if date is not None), default=None)
        end = max((date for date in map(latest, run) if date is not None), default=None)
        loser_ids = {ref.entity_id for ref in losers}
        candidates = stream.union(
            stream.of_subject(loser_ids, NATION_DISAPPEARED), stream.of_subject(gainer.entity_id, RENAMED)
        )
        attached = [
            event
            for event in candidates
            if (
                (event.event_type == NATION_DISAPPEARED and subject_id(event) in loser_ids)
                or (event.event_type == RENAMED and subject_id(event) == gainer.entity_id)
            )
            and overlaps(event, start, end)
            and stream.citable(event)
        ]
        cited = [event for event in run if stream.citable(event)]
        constituents = [*cited, *(event for event in territory if event not in run), *attached]
        return build.summarized(
            nation_kinds.EXPANSION,
            partial(self._summary, stream, gainer, run),
            id_parts=[gainer.entity_id, *run.discriminator],
            constituents=constituents,
            join=Join.ENTITY,
        )

    def _summary(self, stream: EventStream, gainer: EntityRef, gains: Run, as_of: AsOf) -> Summary:
        constituents = as_of.constituents
        keys = set(intervals_of(constituents))
        gain_ids = {gain.id for gain in gains}
        run = [event for event in constituents if event.id in gain_ids]
        run.extend(gain for gain in gains if not stream.citable(gain) and interval_of(gain.id) in keys)
        aggregates = [item for item in constituents if item.event_type == TERRITORY_GAINED and item.id not in gain_ids]
        territory = [told for event in [*run, *aggregates] for told in _mergers_told_by(stream, event) or [event]]
        losers = unique_refs(loser for gain in run for loser in _losers(stream, gain))
        regions = unique_refs(region for event in territory for region in refs_attribute(event, "regions"))
        kinds = {MERGER if _mergers_told_by(stream, gain) else gain.event_type for gain in run}
        if CONQUEST in kinds:
            kinds.remove(CONQUEST)
            kinds.add(ANNEXATION)
        readings = kinds & {MERGER, ANNEXATION}
        mode = None
        if readings:
            mode = (
                ("unification" if readings == {MERGER} else "annexation")
                if kinds == readings and len(readings) == 1
                else "mixed"
            )
        roles = ((Role.ACTOR, gainer), *((Role.TARGET, loser) for loser in losers))
        loser_ids = [ref.entity_id for ref in losers]
        shifts = metric_shifts(stream, [gainer.entity_id, *loser_ids], intervals_of(constituents))
        return Summary(
            roles=roles,
            attributes=(
                ("losers", losers),
                ("regions", regions),
                ("region_count", len(regions)),
                ("conquered_on", _conquered_on(stream, (g for g in run if g.event_type in (ANNEXATION, CONQUEST)))),
                ("mode", mode),
                *bounded_shifts(shifts, roles, self.settings.metric_shifts_max),
            ),
            open=chained_open(run, self.settings.expansion_gap_days, stream, as_of.situations),
        )


def _mergers_told_by(stream: EventStream, gain: Event) -> list[Event]:
    """The mergers a federation lifecycle tells, as far as it stood (ADR-0030); none for any other gain."""
    if gain.event_type != FEDERATION_LIFECYCLE:
        return []
    cited = (stream.get(event_id) for event_id in gain.constituents)
    return [
        event
        for event in cited
        if event is not None and event.event_type == MERGER and set(event.intervals) <= set(gain.intervals)
    ]


def _gainer(stream: EventStream, gain: Event) -> EntityRef:
    if gain.event_type == CESSION:
        return next(ref for role, ref in gain.roles if role is Role.BENEFICIARY)
    if told := _mergers_told_by(stream, gain):
        return told[0].entities[0]
    return gain.entities[0]


def _losers(stream: EventStream, gain: Event) -> tuple[EntityRef, ...]:
    if gain.event_type == FEDERATION_LIFECYCLE:
        return unique_refs(
            loser for merger in _mergers_told_by(stream, gain) for loser in refs_attribute(merger, "absorbed")
        )
    if gain.event_type == MERGER:
        return refs_attribute(gain, "absorbed")
    if gain.event_type in (ANNEXATION, CONQUEST):
        return tuple(ref for ref in gain.entities[1:2] if ref.entity_id.domain is EntityDomain.NATION)
    if gain.event_type == CESSION:
        return tuple(ref for role, ref in gain.roles if role is Role.ACTOR)
    return refs_attribute(gain, "counterparts")


def _since(keys: Iterable[str], started: str | None) -> list[str]:
    """All keys when ``started`` is unknown."""
    return [key for key in keys if (gap := days_between(started, key.partition(TIE_SEPARATOR)[0])) is None or gap >= 0]


def _closed_before(event: Event, started: str | None) -> bool:
    """Such an event cannot belong to a war begun later."""
    keys = intervals_of([event])
    return bool(keys) and not _since(keys, started) and event.event_type != WAR_APPEARED.event_type


@dataclass(frozen=True)
class _WarFacts:
    """What ``WarArcRule`` knows of one war before judging any save: the evidence a summary reads up to its save."""

    stream: EventStream
    situations: Sequence[SituationReport]
    reports: Mapping[str, tuple[SituationReport, SituationReport]]
    keys: tuple[str, ...]
    war: EntityRef
    started: str | None
    events: tuple[Event, ...]
    annexations: tuple[Event, ...]


@dataclass(frozen=True)
class WarArcRule:
    """``war.arc``: a war from its start (or the first save) to its end (or the last save), joined by the war's ID.

    The war reads, and does not cite, the annexations between its sides: ``regions_transferred`` takes every
    ``nation.annexation`` between opposite sides inside the war's own intervals (a standing: dated at or before its
    save), including those a ``nation.expansion`` holds, but only the citable ones are constituents. Citing the
    expansion would lend the war the expansion's intervals and ``end`` (a finished war would read as continuing) and
    every region the expansion took from anyone, whenever. ``nuclear_strikes`` is the campaign-wide counter over the
    war's span, not attributed to the war.
    """

    settings: GeopoliticsSettings
    name: str = WAR_ARC
    emitted_types: frozenset[str] = frozenset({WAR_ARC})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        reports = interval_reports(situations)
        types = tuple(
            kind.event_type for kind in (WAR_APPEARED, ALLIANCE_CHANGED, LAST_FIGHTING_CHANGED, WAR_DISAPPEARED)
        )
        by_war = by_subject(by_type(stream, *types))
        listed: dict[EntityId, EntityRef] = {war.war.entity_id: war.war for report in situations for war in report.wars}
        first = {war.war.entity_id for war in situations[0].wars} if situations else set()
        built = []
        for war_id in sorted(set(by_war) | first, key=lambda entity_id: entity_id.sort_key):
            events = by_war.get(war_id, [])
            if war_id not in first and not any(event.event_type == WAR_APPEARED.event_type for event in events):
                continue
            ref = events[0].entities[0] if events else listed[war_id]
            event = self._arc(stream, situations, reports, build, ref, events)
            if event is not None:
                built.append(event)
        return built

    def _arc(
        self,
        stream: EventStream,
        situations: Sequence[SituationReport],
        reports: Mapping[str, tuple[SituationReport, SituationReport]],
        build: NarrativeBuilder,
        war: EntityRef,
        events: list[Event],
    ) -> Event | None:
        keys = [key for key, pair in reports.items() if any(_war_in(report, war.entity_id) for report in pair)]

        def belligerents(gainer: EntityId, loser: EntityId, key: str) -> bool:
            return any(
                any(found.war.entity_id == war.entity_id for found in report.opposed_wars(gainer, loser))
                for report in reports.get(key, ())
            )

        annexations = [
            event
            for event in by_type(stream, ANNEXATION)
            if interval_of(event.id) in keys
            and len(event.entities) > 1
            and belligerents(event.entities[0].entity_id, event.entities[1].entity_id, interval_of(event.id))
        ]
        constituents = [*events, *(event for event in annexations if stream.citable(event))]
        if not constituents:
            return None
        appeared = next((event for event in events if event.event_type == WAR_APPEARED.event_type), None)
        started = appeared.attribute("started_on") if appeared is not None else None
        if not isinstance(started, str):
            started = next(
                (
                    w.start_date
                    for r in situations
                    for w in r.wars
                    if w.war.entity_id == war.entity_id and isinstance(w.start_date, str)
                ),
                None,
            )
        constituents = [event for event in constituents if not _closed_before(event, started)]
        if not constituents:
            return None
        summarize = partial(
            self._summary,
            _WarFacts(stream, situations, reports, tuple(keys), war, started, tuple(events), tuple(annexations)),
        )
        return build.summarized(
            WAR_ARC_KIND,
            summarize,
            id_parts=[war.entity_id],
            constituents=constituents,
            join=Join.ENTITY,
            starts_on=started,
        )

    def _summary(self, facts: _WarFacts, as_of: AsOf) -> Summary:
        """The arc as judged up to ``as_of`` (ADR-0025): a standing sees only what was begun by its interval, and the
        war has not ended in it, so it has no duration."""
        stream, reports, war, started, events = facts.stream, facts.reports, facts.war, facts.started, facts.events
        upto = None if as_of.interval is None else interval_sort_key(as_of.interval)
        # The whole event judges every report; a standing stops at its interval's later save, before the last.
        whole = as_of.situations[-1] is facts.situations[-1] if as_of.situations else True
        attackers, defenders = self._sides(as_of.situations, war.entity_id, _begun_by(events, upto))
        regions = unique_refs(
            region for event in _begun_by(facts.annexations, upto) for region in refs_attribute(event, "regions")
        )
        disappeared = next((event for event in events if event.event_type == WAR_DISAPPEARED.event_type), None)
        duration = None
        recorded = False
        if whole:
            duration = days_between(started, None if disappeared is None else latest(disappeared))
            # An interval-dated end is the save by which the war had ended, so the span is only an upper bound; an
            # open war has no length yet.
            recorded = disappeared is not None and disappeared.date_basis is DateBasis.RECORD
        measured = None if duration is None else round(duration, 1)
        ordered = sorted(
            (key for key in facts.keys if upto is None or interval_sort_key(key) <= upto), key=interval_sort_key
        )
        strikes = None
        if ordered:
            strikes = _counter_delta(reports[ordered[0]][0], reports[ordered[-1]][1], "nuclearStrikes")
        sides = {ref.entity_id for ref in (*attackers, *defenders)}
        roles = tuple((*((Role.ACTOR, ref) for ref in attackers), *((Role.TARGET, ref) for ref in defenders)))
        shifts = metric_shifts(stream, sides, _since(intervals_of(as_of.constituents), started))
        return Summary(
            roles=roles,
            attributes=(
                ("war", war),
                ("started_on", started),
                ("duration_days", measured if recorded else None),
                ("duration_days_at_most", None if recorded else measured),
                ("attackers", attackers),
                ("defenders", defenders),
                ("side_changes", _side_changes(_begun_by(events, upto))),
                ("regions_transferred", regions),
                ("conquered_on", _conquered_on(stream, _begun_by(facts.annexations, upto))),
                ("nuclear_strikes", strikes),
                *bounded_shifts(shifts, roles, self.settings.metric_shifts_max),
            ),
            open=bool(as_of.situations) and present_in(as_of.situations[-1], war),
        )

    @staticmethod
    def _sides(
        situations: Sequence[SituationReport], war_id: EntityId, events: Sequence[Event]
    ) -> tuple[tuple[EntityRef, ...], tuple[EntityRef, ...]]:
        attackers: list[EntityRef] = []
        defenders: list[EntityRef] = []
        for report in situations:
            for war in report.wars:
                if war.war.entity_id == war_id:
                    for side, value in ((attackers, war.attacking_alliance), (defenders, war.defending_alliance)):
                        side.extend(_refs(value))
        for event in events:
            member = ref_attribute(event, "member")
            if event.event_type == ALLIANCE_CHANGED.event_type and member is not None:
                (attackers if event.attribute("side") == "attacking" else defenders).append(member)
        return unique_refs(attackers), unique_refs(defenders)


def _conquered_on(stream: EventStream, annexations: Iterable[Event]) -> tuple[FieldValue, ...]:
    """The annexed nations whose conquest a notification dates, with its record date, in date order."""
    found = []
    for annexation in annexations:
        if annexation.event_type == CONQUEST:
            reading = stream.get(annexation.constituents[0])
            if reading is None:
                continue
            annexation = reading
        dates = sorted(
            note.date
            for note_id in annexation.constituents
            if (note := stream.get(note_id)) is not None
            and note.event_type == CONQUEST_LOG
            and note.date_basis is DateBasis.RECORD
            and isinstance(note.date, str)
        )
        if dates and len(annexation.entities) > 1:
            found.append((dates[0], annexation.entities[1]))
    found.sort(key=lambda item: (item[0], item[1].entity_id.sort_key))
    return tuple(FrozenMap((("nation", nation), ("date", date))) for date, nation in found)


def _side_changes(events: Iterable[Event]) -> tuple[FieldValue, ...]:
    """One entry per alliance change that names its member, in date order."""
    return tuple(
        FrozenMap(
            (
                ("date", literal(event.date)),
                ("side", literal(event.attribute("side"))),
                ("member", member),
                ("transition", literal(event.attribute("transition"))),
            )
        )
        for event in sorted(events, key=event_order)
        if event.event_type == ALLIANCE_CHANGED.event_type and (member := ref_attribute(event, "member")) is not None
    )


def _begun_by(events: Iterable[Event], upto: tuple[str, int] | None) -> list[Event]:
    """The events with an interval at or before ``upto``; all of them without one."""
    return [
        event
        for event in events
        if upto is None or not (keys := intervals_of([event])) or min(map(interval_sort_key, keys)) <= upto
    ]


def _war_in(report: SituationReport, war_id: EntityId) -> bool:
    return any(war.war.entity_id == war_id for war in report.wars)


def _counter_delta(before: SituationReport, after: SituationReport, name: str) -> int | None:
    first, last = dict(before.world.nuclear).get(name), dict(after.world.nuclear).get(name)
    if isinstance(first, int) and isinstance(last, int) and not isinstance(first, bool) and not isinstance(last, bool):
        return last - first
    return None


def geopolitical_rules(
    settings: GeopoliticsSettings,
) -> tuple[
    TakeoverRule,
    TakeoverWaveRule,
    FederationLifecycleRule,
    CessionRule,
    ConquestRule,
    MergerRule,
    IndependenceRule,
    ClaimsDeclaredRule,
    ExpansionRule,
    WarArcRule,
]:
    return (
        TakeoverRule(settings),
        TakeoverWaveRule(settings),
        FederationLifecycleRule(settings),
        CessionRule(settings),
        ConquestRule(),
        MergerRule(settings),
        IndependenceRule(settings),
        ClaimsDeclaredRule(settings),
        ExpansionRule(settings),
        WarArcRule(settings),
    )
