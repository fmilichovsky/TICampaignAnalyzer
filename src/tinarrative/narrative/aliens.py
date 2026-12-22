"""The narrative rules for alien activity on Earth: crashdowns arriving and armies landing."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from ..kinds import aliens as alien_kinds
from ..kinds import military as army_kinds
from ..model.entities import EntityDomain, EntityId, EntityRef
from ..model.events import Event, Role
from .aggregation import Join, NarrativeBuilder
from .chronology import interval_of
from .rulekit import by_type, event_order, ref_attribute, subject
from .situation import SituationReport
from .stream import EventStream

CRASHDOWN = alien_kinds.CRASHDOWN.event_type
ALIEN_LANDING = alien_kinds.ALIEN_LANDING.event_type
APPEARED = army_kinds.APPEARED.event_type
CRASHDOWN_CHANGED = alien_kinds.CRASHDOWN_CHANGED.event_type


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


def _domain_ref(event: Event, domain: EntityDomain) -> EntityRef | None:
    return next((ref for ref in event.entities[1:] if ref.entity_id.domain is domain), None)


def alien_rules() -> tuple[CrashdownRule, AlienLandingRule]:
    return (CrashdownRule(), AlienLandingRule())
