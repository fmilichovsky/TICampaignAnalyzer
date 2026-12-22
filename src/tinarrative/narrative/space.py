"""The space narrative rules: campaigns, colonisation, milestones, fleet buildups.

No rule names a motive: a campaign is the pair's own recorded losses, held together by theatre or by ships, and the
combats only it could claim (ADR-0034).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import partial
from itertools import combinations

from ..config import SpaceSettings
from ..kinds import campaign as campaign_kinds
from ..kinds import space as space_kinds
from ..kinds.faction import TRANSACTION_RECORDED
from ..kinds.space import (
    FACTION_COMBAT_RECORDED,
    FACTION_FIRST_HAB_ON_BODY,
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

SPACE_CAMPAIGN = space_kinds.SPACE_CAMPAIGN.event_type
COLONISATION_WAVE = space_kinds.COLONISATION_WAVE.event_type
FIRST_MILESTONE = campaign_kinds.FIRST_MILESTONE.event_type
FLEET_BUILDUP = space_kinds.FLEET_BUILDUP.event_type
TECHNOLOGY_MILESTONE = TECHNOLOGY_MILESTONE_KIND.event_type

SPACE_LOSSES = FACTION_SPACE_LOSSES.event_type
HAB_DESTROYED = HAB_DESTROYED_KIND.event_type
COMBAT_RECORDED = FACTION_COMBAT_RECORDED.event_type
HAB_DESTRUCTION_RECORDED = FACTION_HAB_DESTRUCTION_RECORDED.event_type
FIRST_HAB_ON_BODY = FACTION_FIRST_HAB_ON_BODY.event_type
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


def _dedupe(events: Sequence[Event]) -> list[Event]:
    seen: dict[str, Event] = {}
    for event in events:
        seen.setdefault(event.id, event)
    return list(seen.values())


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
    """A campaign being grouped: its losses so far, their latest gap date and what later losses can link to."""

    members: list[Event]
    start: datetime | None
    end: datetime | None
    theatres: set[EntityId] = field(default_factory=set)
    ships: set[EntityId] = field(default_factory=set)

    def links(self, theatre: EntityId | None, ships: set[EntityId]) -> bool:
        return (theatre is not None and theatre in self.theatres) or bool(ships & self.ships)

    def take(self, event: Event, low: datetime | None, high: datetime | None) -> None:
        self.members.append(event)
        self.widen(low, high)
        theatre = _theatre_id(event)
        if theatre is not None:
            self.theatres.add(theatre)
        self.ships |= _ship_ids(event)

    def absorb(self, other: _Forming) -> None:
        self.members.extend(other.members)
        self.widen(other.start, other.end)
        self.theatres |= other.theatres
        self.ships |= other.ships

    def widen(self, low: datetime | None, high: datetime | None) -> None:
        """Stretch the gap dates to take in ``low`` and ``high``; an unknown one changes nothing."""
        self.start = min((moment for moment in (self.start, low) if moment is not None), default=None)
        self.end = max((moment for moment in (self.end, high) if moment is not None), default=None)


def _theatres_in_order_of_first_loss(losses: Sequence[Event]) -> tuple[EntityRef, ...]:
    """The theatres of ``losses``, in the order the losses are."""
    seen: dict[EntityId, EntityRef] = {}
    for theatre in (ref_attribute(event, "theatre") for event in losses):
        if theatre is not None:
            seen.setdefault(theatre.entity_id, theatre)
    return tuple(seen.values())


def _theatre_id(event: Event) -> EntityId | None:
    theatre = ref_attribute(event, "theatre")
    return theatre.entity_id if theatre is not None else None


def _ship_ids(event: Event) -> set[EntityId]:
    """The ships of either side that fought the losses (ADR-0034)."""
    return {ref.entity_id for name in ("destroyer_ships", "victim_ships") for ref in refs_attribute(event, name)}


def _linked_campaigns(losses: Sequence[Event], days: int, stream: EventStream) -> tuple[Run, ...]:
    """One pair's losses grouped into campaigns (ADR-0034).

    A loss with a theatre or ships extends every campaign whose latest gap date is within ``days`` of its own and
    that shares a theatre or a ship with any member so far; the campaigns it extends become one. Otherwise it starts
    a campaign. A loss with neither then joins the one campaign whose span it falls within ``days`` of, if there is
    exactly one, and starts none."""
    forming: list[_Forming] = []
    bare: list[Event] = []
    for event in sorted(losses, key=event_order):
        theatre, ships = _theatre_id(event), _ship_ids(event)
        if theatre is None and not ships:
            bare.append(event)
            continue
        low, high = gap_span(event, stream)
        matches = [item for item in forming if within_gap(item.end, low, days) and item.links(theatre, ships)]
        if not matches:
            matches = [_Forming([], None, None)]
            forming.append(matches[0])
        for other in matches[1:]:
            matches[0].absorb(other)
            forming.remove(other)
        matches[0].take(event, low, high)
    for event in bare:
        low, high = gap_span(event, stream)
        candidates = [
            item for item in forming if within_gap(item.end, low, days) and within_gap(high, item.start, days)
        ]
        if len(candidates) == 1:
            candidates[0].members.append(event)
    runs = [sorted(item.members, key=event_order) for item in forming]
    return numbered(sorted(runs, key=lambda run: event_order(run[0])))


def _covers(run: Sequence[Event], combat: Event) -> bool:
    """Whether ``combat``'s interval lies between the first and last interval of ``run``'s losses."""
    keys = intervals_of(run)
    key = interval_sort_key(interval_of(combat.id))
    return bool(keys) and interval_sort_key(keys[0]) <= key <= interval_sort_key(keys[-1])


@dataclass(frozen=True)
class SpaceCampaignRule:
    """``faction.space_campaign``: two factions' space losses of either direction, held together by theatre or by
    ships, and the recorded combats only it could claim (ADR-0023, ADR-0034).

    Only losses start or extend a campaign. A combat belongs to a campaign of a pair of its sides when exactly that
    one campaign of the pair covers the combat's interval; it never moves the campaign's span. Counts are summed from
    the events it cites, each told once.
    """

    settings: SpaceSettings
    name: str = SPACE_CAMPAIGN
    emitted_types: frozenset[str] = frozenset({SPACE_CAMPAIGN})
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
        runs = {
            pair: _linked_campaigns(events, self.settings.campaign_gap_days, stream) for pair, events in pairs.items()
        }
        attached: dict[tuple[EntityId, EntityId], list[list[Event]]] = {pair: [[] for _ in runs[pair]] for pair in runs}
        for combat in by_type(stream, COMBAT_RECORDED):
            for pair in combinations(sorted(_side_ids(combat), key=lambda item: item.sort_key), 2):
                covering = [index for index, run in enumerate(runs.get(pair, ())) if _covers(run, combat)]
                if len(covering) == 1:
                    attached[pair][covering[0]].append(combat)
        built = []
        for pair in sorted(runs, key=lambda item: (item[0].sort_key, item[1].sort_key)):
            for run, combats in zip(runs[pair], attached[pair], strict=True):
                built.append(self._campaign(stream, build, pair, run, combats, refs))
        return built

    def _campaign(
        self,
        stream: EventStream,
        build: NarrativeBuilder,
        pair: tuple[EntityId, EntityId],
        run: Run,
        combats: Sequence[Event],
        refs: dict[EntityId, EntityRef],
    ) -> Event:
        return build.summarized(
            space_kinds.SPACE_CAMPAIGN,
            partial(self._summary, stream, (refs[pair[0]], refs[pair[1]])),
            id_parts=[*pair, *run.discriminator],
            constituents=[*run, *sorted(combats, key=event_order)],
            join=Join.HEURISTIC,
        )

    def _summary(self, stream: EventStream, sides: tuple[EntityRef, EntityRef], as_of: AsOf) -> Summary:
        run = as_of.constituents
        pair = tuple(side.entity_id for side in sides)
        losses = sorted((event for event in run if event.event_type == SPACE_LOSSES), key=event_order)
        combats = [event for event in run if event.event_type == COMBAT_RECORDED]
        lost = [[event for event in losses if _victim_id(event) == entity_id] for entity_id in pair]
        tied = {ref.entity_id for event in losses for ref in refs_attribute(event, "habs")}
        keys = set(intervals_of(run))
        located = [
            ref_attribute(hab, "body")
            for hab in stream.in_intervals(keys, HAB_DESTROYED)
            if hab.attribute("ambiguous") is False and hab.entities and hab.entities[0].entity_id in tied
        ]
        bodies = unique_refs(ref for ref in located if ref is not None)
        theatres = _theatres_in_order_of_first_loss(losses)
        start = earliest(losses[0]) if losses else None
        end = max((date for date in map(latest, losses) if date), default=None)
        return Summary(
            roles=(
                *((Role.SIDE, side) for side in sides),
                *((Role.BODY, body) for body in bodies),
                *((Role.THEATRE, theatre) for theatre in theatres),
            ),
            attributes=(
                ("sides", sides),
                ("alien", tuple(_alien(run, side) for side in sides)),
                ("ships_lost", tuple(_total(events, "ships_lost") for events in lost)),
                ("habs_lost", tuple(_total(events, "habs_lost") for events in lost)),
                ("combat_count", len(combats)),
                ("combats", _combats_told(stream, sides, losses, combats)),
                ("combats_won", tuple(sum(_winner(event) == entity_id for event in combats) for entity_id in pair)),
                ("theatres", theatres),
                ("bodies", bodies),
                ("span_from", start),
                ("span_to", end),
            ),
            open=chained_open(losses, self.settings.campaign_gap_days, stream, as_of.situations),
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


def _habs_told(run: Sequence[Event], established: Sequence[Event]) -> tuple[FrozenMap, ...]:
    """One entry per hab the wave tells, in founding order, undated ones last. A hab is dated by the record date of
    its establishment, else by that of its first-hab event when that names it alone."""
    founded = {subject_id(event): event for event in established}
    told: dict[EntityId, tuple[str | None, FrozenMap]] = {}
    for event in run:
        habs = refs_attribute(event, "habs")
        for hab in habs:
            source = founded.get(hab.entity_id)
            body = (ref_attribute(source, "body") if source is not None else None) or ref_attribute(event, "body")
            by = next((e for e in (source, event if len(habs) == 1 else None) if _recorded(e)), None)
            on = by.date if by is not None and isinstance(by.date, str) else None
            items: list[tuple[str, FieldValue]] = [("hab", hab), ("body", body)]
            if on is not None:
                items.append(("established_on", on))
            told.setdefault(hab.entity_id, (on, FrozenMap(tuple(items))))
    ordered = sorted(told.items(), key=lambda item: (item[1][0] is None, item[1][0] or "", item[0].sort_key))
    return tuple(entry for _, (_, entry) in ordered)


def _recorded(event: Event | None) -> bool:
    return event is not None and event.date_basis is DateBasis.RECORD and isinstance(event.date, str)


@dataclass(frozen=True)
class ColonisationWaveRule:
    """``faction.colonisation_wave``: a faction reached two or more new bodies close together."""

    settings: SpaceSettings
    name: str = COLONISATION_WAVE
    emitted_types: frozenset[str] = frozenset({COLONISATION_WAVE})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        by_faction: dict[EntityId, list[Event]] = {}
        for event in by_type(stream, FIRST_HAB_ON_BODY):
            key = subject_id(event)
            if key is not None:
                by_faction.setdefault(key, []).append(event)
        established = by_type(stream, HAB_ESTABLISHED)
        days = self.settings.colonisation_window_days
        built = []
        for faction_id in sorted(by_faction, key=lambda item: item.sort_key):
            for run in anchored(by_faction[faction_id], days, stream):
                body_refs = [ref for ref in (ref_attribute(event, "body") for event in run) if ref is not None]
                if len({ref.entity_id for ref in body_refs}) < 2:
                    continue
                habs = {ref.entity_id for event in run for ref in refs_attribute(event, "habs")}
                keys = set(intervals_of(run))
                attached = [
                    event for event in established if subject_id(event) in habs and interval_of(event.id) in keys
                ]
                faction = run[0].entities[0]
                built.append(
                    build.event(
                        space_kinds.COLONISATION_WAVE,
                        id_parts=[faction_id, *run.discriminator],
                        constituents=_dedupe([*run, *attached]),
                        roles=[(Role.ACTOR, faction), *((Role.BODY, ref) for ref in body_refs)],
                        join=Join.ENTITY,
                        attributes=(
                            ("bodies", tuple(body_refs)),
                            ("hab_count", _total(run, "hab_count")),
                            ("habs", _habs_told(run, attached)),
                            (
                                "first_of_any_faction",
                                tuple(event.attribute("first_of_any_faction") is True for event in run),
                            ),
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
            event = build.event(
                campaign_kinds.FIRST_MILESTONE,
                id_parts=[anchor.entities[0].entity_id if anchor.entities else "", anchor.attribute("milestone")],
                constituents=[anchor, *charges],
                roles=roles,
                join=Join.ENTITY,
                attributes=(("milestone", anchor.attribute("milestone")), ("faction", faction)),
                open=False,
            )
            dates = [charge.date for charge in charges if charge.date_basis is DateBasis.RECORD]
            if dates and isinstance(dates[0], str) and len(set(dates)) == 1:
                event = replace(
                    event, date=dates[0], date_basis=DateBasis.RECORD, end=dates[0], end_basis=DateBasis.RECORD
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
) -> tuple[SpaceCampaignRule, ColonisationWaveRule, FirstMilestoneRule, FleetBuildupRule, TechnologyMilestoneRule]:
    return (
        SpaceCampaignRule(settings),
        ColonisationWaveRule(settings),
        FirstMilestoneRule(settings),
        FleetBuildupRule(settings),
        TechnologyMilestoneRule(settings),
    )
