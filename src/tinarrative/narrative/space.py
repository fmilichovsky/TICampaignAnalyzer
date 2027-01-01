"""The space narrative rules: operations, colonisation, milestones, fleet buildups.

No rule names a motive: a space operation is the pair's own recorded losses in one theatre, and the combats only it
could claim (ADR-0039).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from functools import partial
from itertools import combinations

from ..config import SpaceSettings
from ..kinds import campaign as campaign_kinds
from ..kinds import space as space_kinds
from ..kinds.faction import TRANSACTION_RECORDED
from ..kinds.space import (
    FACTION_COMBAT_RECORDED,
    FACTION_HAB_DESTRUCTION_RECORDED,
    FACTION_SPACE_LOSSES,
)
from ..kinds.space import (
    HAB_DESTROYED as HAB_DESTROYED_KIND,
)
from ..kinds.space import (
    HAB_ESTABLISHED as HAB_ESTABLISHED_KIND,
)
from ..kinds.space import (
    SHIP_APPEARED as SHIP_APPEARED_KIND,
)
from ..kinds.technology import MILESTONE as TECHNOLOGY_MILESTONE_KIND
from ..model.entities import EntityId, EntityRef
from ..model.events import DateBasis, Event, Role
from ..model.values import FieldValue, FrozenMap
from .aggregation import AsOf, Join, NarrativeBuilder, Summary
from .chronology import interval_of, interval_sort_key
from .milestones import PROJECT_COMPLETED, TECHNOLOGY_COMPLETED, completed_template, milestone_of
from .rulekit import (
    Run,
    anchored,
    anchored_open,
    by_type,
    chained,
    chained_open,
    earliest,
    event_order,
    gap_span,
    intervals_of,
    latest,
    numbered,
    overlaps,
    ref_attribute,
    refs_attribute,
    subject,
    subject_id,
    unique_refs,
    within_gap,
)
from .situation import SituationReport
from .stream import EventStream

SPACE_OPERATION = space_kinds.SPACE_OPERATION.event_type
COLONISATION_WAVE = space_kinds.COLONISATION_WAVE.event_type
FIRST_MILESTONE = campaign_kinds.FIRST_MILESTONE.event_type
FLEET_BUILDUP = space_kinds.FLEET_BUILDUP.event_type
TECHNOLOGY_MILESTONE = TECHNOLOGY_MILESTONE_KIND.event_type

SPACE_LOSSES = FACTION_SPACE_LOSSES.event_type
HAB_DESTROYED = HAB_DESTROYED_KIND.event_type
COMBAT_RECORDED = FACTION_COMBAT_RECORDED.event_type
HAB_DESTRUCTION_RECORDED = FACTION_HAB_DESTRUCTION_RECORDED.event_type
HAB_ESTABLISHED = HAB_ESTABLISHED_KIND.event_type
GLOBAL_MILESTONE = campaign_kinds.GLOBAL_MILESTONE_RECORDED.event_type
TRANSACTION = TRANSACTION_RECORDED.event_type
SHIP_APPEARED = SHIP_APPEARED_KIND.event_type
MILESTONE_LEDGER_LABEL = "Global Milestone"
SHIP_LEDGER_LABEL = "Ship Construction"


def _kind(event: Event, ref: EntityRef) -> str | None:
    kinds = event.attribute("faction_kinds")
    if isinstance(kinds, FrozenMap):
        value = dict(kinds.items).get(str(ref.entity_id))
        return value if isinstance(value, str) else None
    return None


def _ledger(stream: Sequence[Event], label: str, faction: EntityId, low: str | None, high: str | None) -> list[Event]:
    """Empty unless no other faction carries ``label`` in the window (ADR-0010, bound 4)."""
    labelled = [
        event
        for event in by_type(stream, TRANSACTION)
        if event.attribute("label") == label and overlaps(event, low, high)
    ]
    candidates = {key for key in map(subject_id, labelled) if key is not None}
    return labelled if candidates == {faction} else []


@dataclass
class _Forming:
    """A placeless operation being grouped: its losses so far, their latest gap date and the ships that fought them."""

    members: list[Event] = field(default_factory=list)
    end: datetime | None = None
    ships: set[EntityId] = field(default_factory=set)

    def take(self, members: Sequence[Event], end: datetime | None, ships: set[EntityId]) -> None:
        self.members.extend(members)
        self.end = max((moment for moment in (self.end, end) if moment is not None), default=None)
        self.ships |= ships


@dataclass(frozen=True)
class _Operation:
    """One pair's operation: the losses that span it, in one theatre or in none, and those ``placed`` in it, which
    count and never move its span (ADR-0039)."""

    run: Run
    placed: tuple[Event, ...] = ()

    @property
    def theatre(self) -> EntityRef | None:
        return ref_attribute(self.run[0], "theatre")

    @property
    def losses(self) -> tuple[Event, ...]:
        return (*self.run, *self.placed)

    def starts_no_later_than(self, other: _Operation) -> bool:
        """Whether it started at an earlier save than ``other`` or at the same one."""
        return _interval_key(self.run[0]) <= _interval_key(other.run[0])


def _interval_key(event: Event) -> tuple[str, int]:
    return interval_sort_key(interval_of(event.id))


def _theatre_id(event: Event) -> EntityId | None:
    theatre = ref_attribute(event, "theatre")
    return theatre.entity_id if theatre is not None else None


def _ship_ids(event: Event) -> set[EntityId]:
    """The ships of either side that fought the losses (ADR-0034)."""
    return {ref.entity_id for name in ("destroyer_ships", "victim_ships") for ref in refs_attribute(event, name)}


def _ships_of(losses: Iterable[Event]) -> set[EntityId]:
    return {ship for event in losses for ship in _ship_ids(event)}


def _gap_bounds(losses: Iterable[Event], stream: EventStream) -> tuple[datetime | None, datetime | None]:
    """The earliest and latest gap date of ``losses``."""
    moments = [moment for event in losses for moment in gap_span(event, stream) if moment is not None]
    return min(moments, default=None), max(moments, default=None)


def _distance(event: Event, run: Sequence[Event], days: int, stream: EventStream) -> timedelta | None:
    """How far ``event``'s gap date lies outside the span of ``run``'s, zero inside it; ``None`` beyond ``days``."""
    low, high = gap_span(event, stream)
    start, end = _gap_bounds(run, stream)
    if low is None or high is None or start is None or end is None:
        return None
    distance = max(low - end, start - high, timedelta(0))
    return distance if distance <= timedelta(days=days) else None


def _nearest(
    event: Event, runs: Sequence[tuple[Sequence[Event], set[EntityId]]], days: int, stream: EventStream
) -> int | None:
    """The index of the one run strictly nearest to ``event`` in time that a ship of its losses fought in; ``None``
    without one or on a tie."""
    ships = _ship_ids(event)
    found = sorted(
        (distance, index)
        for index, (run, fought) in enumerate(runs)
        if ships & fought and (distance := _distance(event, run, days, stream)) is not None
    )
    if not found or (len(found) > 1 and found[0][0] == found[1][0]):
        return None
    return found[0][1]


def _by_ships(losses: Sequence[Event], days: int, stream: EventStream) -> list[list[Event]]:
    """Losses without a theatre grouped into placeless operations: each extends every group whose latest gap date is
    within ``days`` of its own and that shares a ship with it, and the groups it extends become one."""
    forming: list[_Forming] = []
    for event in losses:
        low, high = gap_span(event, stream)
        ships = _ship_ids(event)
        matches = [item for item in forming if within_gap(item.end, low, days) and ships & item.ships]
        if not matches:
            matches = [_Forming()]
            forming.append(matches[0])
        for other in matches[1:]:
            matches[0].take(other.members, other.end, other.ships)
            forming.remove(other)
        matches[0].take([event], high, ships)
    return [sorted(item.members, key=event_order) for item in forming]


def _operations(losses: Sequence[Event], days: int, stream: EventStream) -> tuple[_Operation, ...]:
    """One pair's losses grouped into operations (ADR-0039).

    Losses with a theatre chain within it. One without is placed in the operation its ships fought in, else it forms
    placeless operations with others like it. A loss with neither theatre nor ships is placed in the one operation it
    falls within ``days`` of, and is left out when there is not exactly one."""
    ordered = sorted(losses, key=event_order)
    by_theatre: dict[EntityId, list[Event]] = {}
    for event in ordered:
        if (theatre := _theatre_id(event)) is not None:
            by_theatre.setdefault(theatre, []).append(event)
    located = [run.members for events in by_theatre.values() for run in chained(events, days, stream)]
    fought = [(members, _ships_of(members)) for members in located]
    placed: dict[str, list[Event]] = {members[0].id: [] for members in located}
    unclaimed, bare = [], []
    for event in ordered:
        if _theatre_id(event) is not None:
            continue
        if not _ship_ids(event):
            bare.append(event)
        elif (index := _nearest(event, fought, days, stream)) is not None:
            placed[located[index][0].id].append(event)
        else:
            unclaimed.append(event)
    runs = numbered(sorted([*located, *_by_ships(unclaimed, days, stream)], key=lambda run: event_order(run[0])))
    for event in bare:
        near = [run for run in runs if _distance(event, run, days, stream) is not None]
        if len(near) == 1:
            placed.setdefault(near[0][0].id, []).append(event)
    return tuple(_Operation(run, tuple(placed.get(run[0].id, ()))) for run in runs)


def _known_by(losses: Iterable[Event], interval: str) -> list[Event]:
    """The ``losses`` up to ``interval``."""
    return [event for event in losses if _interval_key(event) <= interval_sort_key(interval)]


def _sweep(
    operation: _Operation, pair: Sequence[_Operation], interval: str, days: int, stream: EventStream
) -> tuple[FrozenMap, ...]:
    """Where the ships of ``operation`` fought in the ``pair``'s other operations, as known by ``interval``: the
    theatre and start date of each that started no later than it and lies within ``days`` of it (ADR-0039). A placeless
    one names no place and is left out."""
    ships = _ships_of(_known_by(operation.losses, interval))
    start = _gap_bounds(operation.run, stream)[0]
    links = []
    for other in pair:
        theatre = other.theatre
        if theatre is None or other is operation or not other.starts_no_later_than(operation):
            continue
        end = _gap_bounds(_known_by(other.run, interval), stream)[1]
        if within_gap(end, start, days) and ships & _ships_of(_known_by(other.losses, interval)):
            links.append(FrozenMap((("theatre", theatre), ("start", earliest(other.run[0])))))
    return tuple(links)


def _covers(run: Sequence[Event], combat: Event) -> bool:
    """Whether ``combat``'s interval lies between the first and last interval of ``run``'s losses."""
    keys = intervals_of(run)
    key = interval_sort_key(interval_of(combat.id))
    return bool(keys) and interval_sort_key(keys[0]) <= key <= interval_sort_key(keys[-1])


@dataclass(frozen=True)
class SpaceOperationRule:
    """``faction.space_operation``: two factions' space losses of either direction in one theatre, those their ships
    place in it, and the recorded combats only it could claim (ADR-0023, ADR-0039).

    Only losses the save places start or extend an operation, or losses no theatre holds a placeless one. A combat
    belongs to an operation of a pair of its sides when exactly that one operation of the pair covers the combat's
    interval; it never moves the operation's span. Counts are summed from the events it cites, each told once.
    """

    settings: SpaceSettings
    name: str = SPACE_OPERATION
    emitted_types: frozenset[str] = frozenset({SPACE_OPERATION})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        pairs: dict[tuple[EntityId, EntityId], list[Event]] = {}
        refs: dict[EntityId, EntityRef] = {}
        for losses in by_type(stream, SPACE_LOSSES):
            victim, destroyer = ref_attribute(losses, "victim"), subject(losses)
            if victim is not None and destroyer is not None:
                refs.update({victim.entity_id: victim, destroyer.entity_id: destroyer})
                pairs.setdefault(_pair(destroyer.entity_id, victim.entity_id), []).append(losses)
        operations = {
            pair: _operations(events, self.settings.operation_gap_days, stream) for pair, events in pairs.items()
        }
        attached: dict[tuple[EntityId, EntityId], list[list[Event]]] = {
            pair: [[] for _ in found] for pair, found in operations.items()
        }
        for combat in by_type(stream, COMBAT_RECORDED):
            for pair in combinations(sorted(_side_ids(combat), key=lambda item: item.sort_key), 2):
                covering = [index for index, item in enumerate(operations.get(pair, ())) if _covers(item.run, combat)]
                if len(covering) == 1:
                    attached[pair][covering[0]].append(combat)
        built = []
        for pair in sorted(operations, key=lambda item: (item[0].sort_key, item[1].sort_key)):
            sides = (refs[pair[0]], refs[pair[1]])
            for operation, combats in zip(operations[pair], attached[pair], strict=True):
                event = build.summarized(
                    space_kinds.SPACE_OPERATION,
                    partial(self._summary, stream, sides, operation, operations[pair]),
                    id_parts=[*pair, *operation.run.discriminator],
                    id_interval=interval_of(operation.run[0].id),
                    constituents=[*sorted(operation.losses, key=event_order), *sorted(combats, key=event_order)],
                    undating=operation.placed,
                    join=Join.HEURISTIC,
                )
                # The builder bounds an event by every constituent; a placed loss moves no date of its operation.
                built.append(replace(event, not_before=operation.run[0].not_before))
        return built

    def _summary(
        self,
        stream: EventStream,
        sides: tuple[EntityRef, EntityRef],
        operation: _Operation,
        pair: Sequence[_Operation],
        as_of: AsOf,
    ) -> Summary:
        cited = as_of.constituents
        losses = sorted((event for event in cited if event.event_type == SPACE_LOSSES), key=event_order)
        combats = [event for event in cited if event.event_type == COMBAT_RECORDED]
        placed = {event.id for event in operation.placed}
        spanning = [event for event in losses if event.id not in placed]
        lost = [[event for event in losses if _victim_id(event) == side.entity_id] for side in sides]
        tied = {ref.entity_id for event in losses for ref in refs_attribute(event, "habs")}
        located = [
            ref_attribute(hab, "body")
            for hab in stream.in_intervals(set(intervals_of(cited)), HAB_DESTROYED)
            if hab.attribute("ambiguous") is False and hab.entities and hab.entities[0].entity_id in tied
        ]
        bodies = unique_refs(ref for ref in located if ref is not None)
        theatre = operation.theatre
        days = self.settings.operation_gap_days
        # Judged at the last save cited, not the sequence's: a later fight of its ships is past what it tells.
        sweep = _sweep(operation, pair, intervals_of(cited)[-1], days, stream)
        return Summary(
            roles=(
                *((Role.SIDE, side) for side in sides),
                *((Role.BODY, body) for body in bodies),
                *(((Role.THEATRE, theatre),) if theatre is not None else ()),
            ),
            attributes=(
                ("sides", sides),
                ("alien", tuple(_alien(cited, side) for side in sides)),
                ("ships_lost", tuple(_total(events, "ships_lost") for events in lost)),
                ("habs_lost", tuple(_total(events, "habs_lost") for events in lost)),
                ("combat_count", len(combats)),
                ("combats", _combats_told(stream, sides, losses, combats)),
                ("combats_won", tuple(sum(_winner(event) == side.entity_id for event in combats) for side in sides)),
                *((("theatre", theatre),) if theatre is not None else ()),
                ("bodies", bodies),
                ("span_from", earliest(spanning[0])),
                ("span_to", max((date for date in map(latest, spanning) if date), default=None)),
                *((("sweep", sweep),) if sweep else ()),
            ),
            open=chained_open(spanning, days, stream, as_of.situations),
        )


def _recorded_on(event: Event) -> str | None:
    value = event.attribute("recorded_on")
    return value if isinstance(value, str) else None


def _loss(
    kind: str, name: FieldValue, owner: FieldValue, destroyer: FieldValue, theatre: EntityRef | None
) -> FrozenMap:
    items: list[tuple[str, FieldValue]] = [("type", kind), ("name", name), ("owner", owner), ("destroyer", destroyer)]
    return FrozenMap((*items, *((("theatre", theatre),) if theatre is not None else ())))


def _theatre_of(found: Sequence[FrozenMap]) -> EntityRef | None:
    """The one theatre every loss in ``found`` names, if they all name the same one."""
    theatres = [dict(loss.items).get("theatre") for loss in found]
    first = theatres[0] if theatres else None
    return first if isinstance(first, EntityRef) and all(theatre == first for theatre in theatres) else None


def _combats_told(
    stream: EventStream, sides: tuple[EntityRef, EntityRef], losses: Sequence[Event], combats: Sequence[Event]
) -> tuple[FrozenMap, ...]:
    """One entry per recorded combat, then per date and body of the hab destructions no combat took in, then per
    ship loss no single combat dates; in date order. A destruction belongs to the combat of its date at its owner's
    hab, and a ship loss to the only combat between its two sides inside its interval (ADR-0005). Each loss names
    its theatre when known, and each entry the one theatre all its losses name (ADR-0034)."""
    ordered = sorted(combats, key=lambda event: (_recorded_on(event) or "~", event.id))
    taken: dict[str, list[FrozenMap]] = {combat.id: [] for combat in ordered}
    bodies: dict[str, EntityRef] = {}
    winners = {combat.id: ref_attribute(combat, "winner") for combat in ordered}
    free: dict[tuple[str | None, EntityId | None], list[tuple[EntityRef | None, FrozenMap]]] = {}
    alone: list[FrozenMap] = []
    for loss in sorted(losses, key=lambda event: event.id):
        destroyer, victim, theatre = subject(loss), ref_attribute(loss, "victim"), ref_attribute(loss, "theatre")
        for entry in (stream.get(item) for item in loss.constituents):
            if entry is None or entry.event_type != HAB_DESTRUCTION_RECORDED:
                continue
            owner = ref_attribute(entry, "owner") or entry.entities[0]
            by = ref_attribute(entry, "destroyer") or destroyer
            hab_type = entry.attribute("hab_type")
            habbed = ref_attribute(entry, "hab") or (hab_type if isinstance(hab_type, str) else None)
            body, date = ref_attribute(entry, "space_body"), _recorded_on(entry)
            found = _loss("hab", habbed, owner, by, theatre)
            match = next(
                (
                    combat
                    for combat in ordered
                    if date is not None
                    and _recorded_on(combat) == date
                    and (hab_faction := ref_attribute(combat, "hab_faction")) is not None
                    and hab_faction.entity_id == owner.entity_id
                ),
                None,
            )
            if match is not None:
                taken[match.id].append(found)
                if body is not None:
                    bodies.setdefault(match.id, body)
            else:
                free.setdefault((date, body.entity_id if body else None), []).append((body, found))
        ships = refs_attribute(loss, "ships")
        if ships and destroyer is not None and victim is not None:
            candidates = [combat for combat in ordered if overlaps(combat, earliest(loss), latest(loss))]
            candidates = [
                combat for combat in candidates if {destroyer.entity_id, victim.entity_id} <= _side_ids(combat)
            ]
            found_ships = [_loss("ship", ship, victim, destroyer, theatre) for ship in ships]
            if len(candidates) == 1:
                taken[candidates[0].id].extend(found_ships)
            else:
                alone.append(_entry(found_ships))
    entries: list[tuple[tuple[bool, str], FrozenMap]] = []
    for combat in ordered:
        date, winner, body = _recorded_on(combat), winners[combat.id], bodies.get(combat.id)
        told = (("recorded_on", date), ("body", body), ("winner", winner))
        entries.append(((date is None, date or ""), _entry(taken[combat.id], told)))
    for (date, _body), group in free.items():
        placed = (("recorded_on", date), ("body", group[0][0]))
        entries.append(((date is None, date or ""), _entry([found for _, found in group], placed)))
    entries += [((True, ""), entry) for entry in alone]
    return tuple(entry for _, entry in sorted(entries, key=lambda item: item[0]))


def _entry(found: Sequence[FrozenMap], told: Sequence[tuple[str, FieldValue]] = ()) -> FrozenMap:
    """A ``combats`` entry: its losses, the ``told`` values that are set and the theatre all its losses name."""
    items: list[tuple[str, FieldValue]] = [("losses", tuple(found))]
    items += [(name, value) for name, value in told if value]
    theatre = _theatre_of(found)
    return FrozenMap((*items, *((("theatre", theatre),) if theatre is not None else ())))


def _pair(first: EntityId, second: EntityId) -> tuple[EntityId, EntityId]:
    return (first, second) if first.sort_key <= second.sort_key else (second, first)


def _victim_id(event: Event) -> EntityId | None:
    victim = ref_attribute(event, "victim")
    return victim.entity_id if victim is not None else None


def _winner(event: Event) -> EntityId | None:
    winner = ref_attribute(event, "winner")
    return winner.entity_id if winner is not None else None


def _alien(run: Sequence[Event], side: EntityRef) -> bool:
    return any(_kind(event, side) == "alien" for event in run)


def _side_refs(event: Event) -> list[EntityRef]:
    sides = event.attribute("sides")
    found: list[EntityRef] = []
    if isinstance(sides, tuple):
        for side in sides:
            if isinstance(side, tuple) and side and isinstance(side[0], EntityRef):
                found.append(side[0])
    return found


def _side_ids(event: Event) -> set[EntityId]:
    return {ref.entity_id for ref in _side_refs(event)}


def _total(events: Sequence[Event], name: str) -> int:
    return sum(
        value for value in (event.attribute(name) for event in events) if isinstance(value, int) and value is not True
    )


def _habs_told(run: Sequence[Event]) -> tuple[FrozenMap, ...]:
    def dated(event: Event) -> str | None:
        return event.date if event.date_basis is DateBasis.RECORD and isinstance(event.date, str) else None

    told = []
    for event in sorted(run, key=lambda e: (dated(e) is None, dated(e) or "", e.entities[0].entity_id.sort_key)):
        items: list[tuple[str, FieldValue]] = [("hab", event.entities[0]), ("body", ref_attribute(event, "body"))]
        if (on := dated(event)) is not None:
            items.append(("established_on", on))
        told.append(FrozenMap(tuple(items)))
    return tuple(told)


@dataclass(frozen=True)
class ColonisationWaveRule:
    """One faction's regional expansion and the independent settlement of a body's last sites."""

    settings: SpaceSettings
    name: str = COLONISATION_WAVE
    emitted_types: frozenset[str] = frozenset({COLONISATION_WAVE, space_kinds.SATURATION.event_type})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        groups: dict[tuple[EntityId, str], list[Event]] = {}
        settled: dict[tuple[EntityId, str], list[Event]] = {}
        for event in by_type(stream, HAB_ESTABLISHED):
            body = ref_attribute(event, "body")
            if body is None:
                continue
            if isinstance(event.attribute("saturated_sites"), int):
                settled.setdefault((body.entity_id, interval_of(event.id)), []).append(event)
            faction = ref_attribute(event, "faction")
            region = event.attribute("surface_region")
            if faction and isinstance(region, str):
                groups.setdefault((faction.entity_id, region), []).append(event)

        built = []
        for (body_id, _), events in settled.items():
            body = ref_attribute(events[0], "body")
            assert body is not None
            # Settlement is complete only at the last founding. A missing date leaves the interval open to doubt.
            completed = [e.date for e in events if e.date_basis is DateBasis.RECORD and isinstance(e.date, str)]
            built.append(
                build.event(
                    space_kinds.SATURATION,
                    starts_on=max(completed) if len(completed) == len(events) else None,
                    id_parts=[body_id],
                    constituents=events,
                    roles=[(Role.BODY, body)],
                    join=Join.ENTITY,
                    attributes=(("site_count", events[0].attribute("saturated_sites")),),
                )
            )
        days = self.settings.colonisation_window_days
        for (faction_id, region), events in groups.items():
            for run in anchored(events, days, stream):
                bodies: dict[EntityId, EntityRef] = {}
                counts: Counter[EntityId] = Counter()
                new, first = set(), set()
                for event in run:
                    body = ref_attribute(event, "body")
                    assert body is not None
                    bodies.setdefault(body.entity_id, body)
                    counts[body.entity_id] += 1
                    if event.attribute("first_surface") is True:
                        new.add(body.entity_id)
                    if event.attribute("first_surface_overall") is True:
                        first.add(body.entity_id)
                if len(new) < 2 and max(counts.values()) < 3:
                    continue
                faction = ref_attribute(run[0], "faction")
                assert faction is not None
                built.append(
                    build.event(
                        space_kinds.COLONISATION_WAVE,
                        id_parts=[faction_id, region, *run.discriminator],
                        constituents=run,
                        roles=[(Role.ACTOR, faction), *((Role.BODY, ref) for ref in bodies.values())],
                        join=Join.ENTITY,
                        attributes=(
                            ("region", region),
                            ("bodies", tuple(bodies.values())),
                            ("hab_count", len(run)),
                            ("habs", _habs_told(run)),
                            ("first_of_any_faction", tuple(key in first for key in bodies)),
                        ),
                        open=anchored_open(run, days, stream, situations),
                    )
                )
        return built


@dataclass(frozen=True)
class FirstMilestoneRule:
    """``campaign.first_milestone``: a campaign-wide first, dated by the ledger when that is unambiguous."""

    settings: SpaceSettings
    name: str = FIRST_MILESTONE
    emitted_types: frozenset[str] = frozenset({FIRST_MILESTONE})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        built = []
        for anchor in by_type(stream, GLOBAL_MILESTONE):
            faction = ref_attribute(anchor, "faction")
            charges: list[Event] = []
            if faction is not None:
                same = stream.in_intervals(interval_of(anchor.id), TRANSACTION)
                charges = _ledger(same, MILESTONE_LEDGER_LABEL, faction.entity_id, earliest(anchor), latest(anchor))
            roles = [(Role.ACTOR, faction)] if faction is not None else []
            bases = [
                hab
                for hab in stream.in_intervals(interval_of(anchor.id), HAB_ESTABLISHED)
                if anchor.id in hab.constituents
            ]
            if bases:
                for role in (Role.BODY, Role.THEATRE):
                    place = ref_attribute(bases[0], role.value)
                    if place:
                        roles.append((role, place))
            event = build.event(
                campaign_kinds.FIRST_MILESTONE,
                id_parts=[anchor.entities[0].entity_id if anchor.entities else "", anchor.attribute("milestone")],
                constituents=[anchor, *charges, *bases],
                roles=roles,
                join=Join.ENTITY,
                attributes=(("milestone", anchor.attribute("milestone")), ("faction", faction)),
                open=False,
            )
            dates = {
                charge.date
                for charge in charges
                if charge.date_basis is DateBasis.RECORD and isinstance(charge.date, str)
            }
            completions = [
                base.date for base in bases if base.date_basis is DateBasis.RECORD and isinstance(base.date, str)
            ]
            recorded = next(iter(dates)) if len(dates) == 1 else min(completions, default=None)
            if recorded:
                event = replace(
                    event, date=recorded, date_basis=DateBasis.RECORD, end=recorded, end_basis=DateBasis.RECORD
                )
            built.append(event)
        return built


@dataclass(frozen=True)
class FleetBuildupRule:
    """``faction.fleet_buildup``: a faction put several ships of one hull into service in one interval."""

    settings: SpaceSettings
    name: str = FLEET_BUILDUP
    emitted_types: frozenset[str] = frozenset({FLEET_BUILDUP})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        groups: dict[tuple[str, EntityId, str], list[Event]] = {}
        for ship in by_type(stream, SHIP_APPEARED):
            hull = ship.attribute("hull")
            owner = ship.entities[2] if len(ship.entities) > 2 else None
            if isinstance(hull, str) and owner is not None:
                groups.setdefault((interval_of(ship.id), owner.entity_id, hull), []).append(ship)
        built = []
        for key in sorted(groups, key=lambda item: (item[0], item[1].sort_key, item[2])):
            ships = groups[key]
            if len(ships) < self.settings.buildup_min_ships:
                continue
            key_interval, owner_id, hull = key
            charges = _ledger(
                stream.in_intervals(key_interval, TRANSACTION),
                SHIP_LEDGER_LABEL,
                owner_id,
                earliest(ships[0]),
                latest(ships[0]),
            )
            built.append(
                build.event(
                    space_kinds.FLEET_BUILDUP,
                    id_parts=[owner_id, hull],
                    constituents=[*ships, *charges],
                    roles=[(Role.ACTOR, ships[0].entities[2])],
                    join=Join.ENTITY,
                    attributes=(("hull", hull), ("count", len(ships))),
                    open=False,
                )
            )
        return built


@dataclass(frozen=True)
class TechnologyMilestoneRule:
    """``technology.milestone``: a completion whose template name is in ``MILESTONE_TEMPLATES``, at its tier.

    A technology is campaign-wide, so it has no actor; a project's faction is part of the identity, as factions
    complete projects independently. Only the campaign's first completion of a project is a milestone: the public
    meets what it brings once, and another faction completing it later tells nothing new. Completions on the same
    date are ordered by the event's sort key, so the first is the same on every run.
    """

    settings: SpaceSettings
    name: str = TECHNOLOGY_MILESTONE
    emitted_types: frozenset[str] = frozenset({TECHNOLOGY_MILESTONE})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        built = []
        completed_projects: set[str] = set()
        completions = sorted(by_type(stream, TECHNOLOGY_COMPLETED, PROJECT_COMPLETED), key=lambda event: event.sort_key)
        for event in completions:
            ref, milestone, name = subject(event), milestone_of(event), completed_template(event)
            if ref is None or milestone is None or name is None:
                continue
            is_project = event.event_type == PROJECT_COMPLETED
            if is_project:
                if name in completed_projects:
                    continue
                completed_projects.add(name)
            built.append(
                build.event(
                    TECHNOLOGY_MILESTONE_KIND,
                    id_parts=[event.event_type, *([ref.entity_id] if is_project else []), name],
                    constituents=[event],
                    roles=[(Role.ACTOR, ref)] if is_project else [],
                    join=Join.ENTITY,
                    attributes=(("template", name), ("rationale", milestone.rationale)),
                    open=False,
                )
            )
        return built


def space_rules(
    settings: SpaceSettings,
) -> tuple[SpaceOperationRule, ColonisationWaveRule, FirstMilestoneRule, FleetBuildupRule, TechnologyMilestoneRule]:
    return (
        SpaceOperationRule(settings),
        ColonisationWaveRule(settings),
        FirstMilestoneRule(settings),
        FleetBuildupRule(settings),
        TechnologyMilestoneRule(settings),
    )
