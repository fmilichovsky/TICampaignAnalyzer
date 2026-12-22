"""The narrative rules for alien activity on Earth: crashdowns arriving, armies landing, and the alien facilities and
megafauna of each world area."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial

from ..kinds import aliens as alien_kinds
from ..kinds import military as army_kinds
from ..model.entities import EntityDomain, EntityId, EntityRef
from ..model.events import Event, Role
from ..model.kinds import EventKind
from ..model.world_areas import WorldArea
from .aggregation import AsOf, Join, NarrativeBuilder, Summary
from .chronology import interval_of
from .rulekit import anchored, anchored_open, by_type, event_order, ref_attribute, subject, unique_refs
from .situation import SituationReport
from .stream import EventStream
from .world_areas import area_of

CRASHDOWN = alien_kinds.CRASHDOWN.event_type
ALIEN_LANDING = alien_kinds.ALIEN_LANDING.event_type
APPEARED = army_kinds.APPEARED.event_type
DISAPPEARED = army_kinds.DISAPPEARED.event_type
CRASHDOWN_CHANGED = alien_kinds.CRASHDOWN_CHANGED.event_type
ALIEN_FACILITY_CHANGED = alien_kinds.ALIEN_FACILITY_CHANGED.event_type
ALIEN_FACTION_KIND = "alien"


@dataclass(frozen=True)
class CrashdownRule:
    """``region.crashdown``: one event per crashdown arriving, its flag turning on. A change of the crashdown time
    alone is not an arrival, and no clearing is told."""

    name: str = CRASHDOWN
    emitted_types: frozenset[str] = frozenset({CRASHDOWN})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()
    window_days: int | None = 0

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        built = []
        for change in sorted(by_type(stream, CRASHDOWN_CHANGED), key=event_order):
            region = subject(change)
            if change.attribute("before") is not False or change.attribute("after") is not True or region is None:
                continue
            if not stream.citable(change) or len(change.entities) < 2:
                continue
            nation = ref_attribute(change, "nation")
            built.append(
                build.event(
                    alien_kinds.CRASHDOWN,
                    id_parts=[change.entities[1].entity_id],
                    constituents=[change],
                    roles=[*(((Role.TARGET, nation),) if nation is not None else ()), (Role.LOCATION, region)],
                    join=Join.ENTITY,
                    open=False,
                )
            )
        return built


@dataclass(frozen=True)
class AlienLandingRule:
    """``region.alien_landing``: the invader armies appearing in one region in one interval are one landing, and
    cited by no other kind."""

    name: str = ALIEN_LANDING
    emitted_types: frozenset[str] = frozenset({ALIEN_LANDING})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()
    window_days: int | None = 0

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        landed: dict[tuple[str, EntityId], list[Event]] = defaultdict(list)
        regions: dict[EntityId, EntityRef] = {}
        for army in by_type(stream, APPEARED):
            region = _domain_ref(army, EntityDomain.REGION)
            if army.attribute("invader") is True and region is not None and stream.citable(army):
                landed[(interval_of(army.id), region.entity_id)].append(army)
                regions.setdefault(region.entity_id, region)
        built = []
        for (_, region_id), armies in sorted(landed.items(), key=lambda item: event_order(item[1][0])):
            armies.sort(key=event_order)
            nation = ref_attribute(armies[0], "region_nation")
            aliens = _domain_ref(armies[0], EntityDomain.FACTION)
            built.append(
                build.event(
                    alien_kinds.ALIEN_LANDING,
                    id_parts=[region_id],
                    constituents=armies,
                    roles=[
                        *(((Role.ACTOR, aliens),) if aliens is not None else ()),
                        *(((Role.TARGET, nation),) if nation is not None else ()),
                        (Role.LOCATION, regions[region_id]),
                    ],
                    join=Join.ENTITY,
                    attributes=(("armies", len(armies)),),
                    open=False,
                )
            )
        return built


@dataclass(frozen=True)
class WorldAreaGroupRule:
    """One kind of alien activity on Earth grouped by world area: every ``source`` event ``selects`` admits, in the
    world area of the region where it happened, within ``window_days`` of the group's first (as takeover waves group,
    ADR-0032 and ADR-0033). A group has no minimum size, and an event in a region without an area joins none.

    The group concerns every nation its events name under ``holder``, in one shared statement, and the aliens as its
    actor when ``aliens_act``.
    """

    kind: EventKind
    source: str
    selects: Callable[[Event], bool]
    holder: str
    window_days: int
    aliens_act: bool = False
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()

    @property
    def name(self) -> str:
        return self.kind.event_type

    @property
    def emitted_types(self) -> frozenset[str]:
        return frozenset({self.kind.event_type})

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        by_area: dict[WorldArea, list[Event]] = defaultdict(list)
        for event in by_type(stream, self.source):
            area = _area(event)
            if area is not None and self.selects(event) and stream.citable(event):
                by_area[area].append(event)
        built = []
        for area in sorted(by_area, key=lambda item: item.value):
            for run in anchored(by_area[area], self.window_days, stream):
                built.append(
                    build.summarized(
                        self.kind,
                        partial(self._summary, stream, area),
                        id_parts=[area.value, *run.discriminator],
                        id_interval=interval_of(run[0].id),
                        constituents=run,
                        join=Join.ENTITY,
                    )
                )
        return built

    def _summary(self, stream: EventStream, area: WorldArea, as_of: AsOf) -> Summary:
        """The group as it stood by then."""
        run = as_of.constituents
        nations = unique_refs(holder for event in run if (holder := ref_attribute(event, self.holder)) is not None)
        aliens = _aliens(as_of.situations) if self.aliens_act else None
        return Summary(
            roles=(
                *(((Role.ACTOR, aliens),) if aliens is not None else ()),
                *((Role.TARGET, item) for item in nations),
            ),
            attributes=(("nations", nations), ("count", len(run)), ("area", area.value)),
            open=anchored_open(run, self.window_days, stream, as_of.situations),
        )


def _area(event: Event) -> WorldArea | None:
    template = event.attribute("region_template")
    return area_of(template) if isinstance(template, str) else None


def _aliens(situations: Sequence[SituationReport]) -> EntityRef | None:
    """The alien faction as the latest report that lists it names it."""
    return next(
        (
            item.faction
            for report in reversed(situations)
            for item in report.factions
            if item.kind == ALIEN_FACTION_KIND
        ),
        None,
    )


def _facility_turned(after: bool) -> Callable[[Event], bool]:
    def selects(event: Event) -> bool:
        return event.attribute("before") is (not after) and event.attribute("after") is after

    return selects


def _megafauna(event: Event) -> bool:
    return event.attribute("megafauna") is True


def _domain_ref(event: Event, domain: EntityDomain) -> EntityRef | None:
    return next((ref for ref in event.entities[1:] if ref.entity_id.domain is domain), None)


def alien_rules(window_days: int) -> tuple[CrashdownRule | AlienLandingRule | WorldAreaGroupRule, ...]:
    """``window_days`` is the takeover wave's window, which the world-area groups share."""
    return (
        CrashdownRule(),
        AlienLandingRule(),
        WorldAreaGroupRule(
            alien_kinds.ALIEN_FACILITIES_BUILT,
            ALIEN_FACILITY_CHANGED,
            _facility_turned(True),
            "nation",
            window_days,
            aliens_act=True,
        ),
        WorldAreaGroupRule(
            alien_kinds.ALIEN_FACILITIES_DESTROYED,
            ALIEN_FACILITY_CHANGED,
            _facility_turned(False),
            "nation",
            window_days,
        ),
        WorldAreaGroupRule(alien_kinds.MEGAFAUNA_SPAWNED, APPEARED, _megafauna, "region_nation", window_days),
        WorldAreaGroupRule(alien_kinds.MEGAFAUNA_KILLED, DISAPPEARED, _megafauna, "region_nation", window_days),
    )
