"""The crashdown, alien landing, alien facility and megafauna rules over synthetic analyzer events."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from tests.narrative.support import aggregated, atomic, faction, nation, nation_row, ref, situation
from tinarrative.config import DEFAULT_SETTINGS
from tinarrative.kinds import describe_event
from tinarrative.kinds.aliens import (
    ALIEN_FACILITIES_BUILT,
    ALIEN_FACILITIES_DESTROYED,
    ALIEN_LANDING,
    CRASHDOWN,
    MEGAFAUNA_KILLED,
    MEGAFAUNA_SPAWNED,
)
from tinarrative.model.entities import EntityDomain, EntityRef
from tinarrative.model.events import Event, Role
from tinarrative.model.values import Observed, Unknown
from tinarrative.narrative import narrative_rules
from tinarrative.narrative.situation import FactionSituation, SituationReport

K0 = "2035-01-01T00:00:00"
K1 = "2035-07-01T00:00:00"
K2 = "2036-01-01T00:00:00"
PREVIOUS = {K1: K0, K2: K1}
PAKISTAN = nation("20", "Pakistan")
QUETTA = ref(EntityDomain.REGION, "40", "Quetta")
ELSEWHERE = ref(EntityDomain.REGION, "41", "Elsewhere")
ALIENS = faction("30", "Aliens")


CHINA = nation("21", "China")
FRANCE = nation("22", "France")
BEIJING = ref(EntityDomain.REGION, "50", "Beijing")
SHANGHAI = ref(EntityDomain.REGION, "51", "Shanghai")
PARIS = ref(EntityDomain.REGION, "52", "Paris")
PLACES = {BEIJING: (CHINA, "2026_Beijing"), SHANGHAI: (CHINA, "2026_Shanghai"), PARIS: (FRANCE, "2026_Paris")}
INNER_MONGOLIA = ref(EntityDomain.REGION, "53", "Inner Mongolia")
MONGOLIA = nation("23", "Mongolia")
PLACES[INNER_MONGOLIA] = (MONGOLIA, "2026_InnerMongolia")
UNPLACED = ref(EntityDomain.REGION, "54", "Nowhere")
PLACES[UNPLACED] = (CHINA, "2026_NoSuchRegion")
K3 = "2036-07-01T00:00:00"
PREVIOUS[K3] = K2


def with_aliens(report: SituationReport) -> SituationReport:
    return replace(report, factions=(FactionSituation(ALIENS, "alien", 0, (), 0, 0, Unknown()),))


def built(stream: Sequence[Event], event_type: str) -> list[Event]:
    situations = [with_aliens(situation(key)) for key in (K0, K1, K2, K3)]
    narrative = aggregated(stream, situations, narrative_rules(DEFAULT_SETTINGS.narrative))
    return [event for event in narrative if event.event_type == event_type]


def crashdown_change(key: str, region: EntityRef, before: Observed, after: Observed, state: str = "100") -> Event:
    return atomic(
        f"region.crashdown_changed/region alien state:{state}",
        key,
        not_before=PREVIOUS[key],
        entities=(region, ref(EntityDomain.REGION_ALIEN_STATE, state)),
        attributes=(("transition", "changed"), ("before", before), ("after", after), ("nation", PAKISTAN)),
    )


def invader(key: str, number: int, region: EntityRef = QUETTA, *, invader: bool = True) -> Event:
    marks: tuple[tuple[str, Observed], ...] = (("invader", True), ("region_nation", PAKISTAN)) if invader else ()
    marks += (("home_nation", PAKISTAN), ("deployment_type", "Standard"))
    return atomic(
        f"army.appeared/army:{number}",
        key,
        not_before=PREVIOUS[key],
        entities=(ref(EntityDomain.ARMY, str(number)), ALIENS, region),
        attributes=(("side", "after"), *marks),
    )


def test_a_crashdown_arriving_is_told_at_its_region_and_the_nation_holding_it() -> None:
    (crashdown,) = built([crashdown_change(K1, QUETTA, False, True)], CRASHDOWN.event_type)
    assert (Role.TARGET, PAKISTAN) in crashdown.roles and (Role.LOCATION, QUETTA) in crashdown.roles
    assert crashdown.intervals == (K1,) and not crashdown.open
    assert all(label in describe_event(crashdown) for label in ("Quetta", "Pakistan"))


def test_a_change_of_the_crashdown_time_alone_and_a_cleared_crashdown_are_not_crashdowns() -> None:
    redated = crashdown_change(K1, QUETTA, "2035-02-01T00:00:00", "2035-03-01T00:00:00")
    cleared = crashdown_change(K1, ELSEWHERE, True, False, state="101")
    assert built([redated, cleared], CRASHDOWN.event_type) == []


def test_every_crashdown_is_one_event_even_in_the_same_interval() -> None:
    stream = [crashdown_change(K1, QUETTA, False, True), crashdown_change(K1, ELSEWHERE, False, True, state="101")]
    assert len(built(stream, CRASHDOWN.event_type)) == 2


def test_invader_armies_landing_in_a_region_in_one_interval_are_one_landing_of_the_aliens() -> None:
    stream = [invader(K1, 1), invader(K1, 2), invader(K1, 3)]
    (landing,) = built(stream, ALIEN_LANDING.event_type)
    assert len(landing.constituents) == 3 and landing.attribute("armies") == 3
    assert (Role.ACTOR, ALIENS) in landing.roles and (Role.TARGET, PAKISTAN) in landing.roles
    assert (Role.LOCATION, QUETTA) in landing.roles
    assert all(label in describe_event(landing) for label in ("Aliens", "Quetta", "Pakistan"))


def test_invader_armies_landing_in_two_regions_are_two_landings() -> None:
    stream = [invader(K1, 1), invader(K1, 2, ELSEWHERE), invader(K2, 3)]
    assert len(built(stream, ALIEN_LANDING.event_type)) == 3


def test_an_army_that_is_not_an_invader_is_not_a_landing() -> None:
    assert built([invader(K1, 1, invader=False)], ALIEN_LANDING.event_type) == []


def test_landed_armies_are_cited_by_no_buildup_or_navy_rule() -> None:
    stream = [invader(K1, number) for number in range(1, 8)]
    rows = [nation_row(PAKISTAN, armies=count) for count in (0, 7, 7)]
    situations = [situation(key, nations=[row]) for key, row in zip((K0, K1, K2), rows, strict=True)]
    narrative = aggregated(stream, situations, narrative_rules(DEFAULT_SETTINGS.narrative))
    assert any(event.event_type == "nation.military_buildup" for event in narrative) is False
    cited = [event for event in narrative if event.constituents and event.event_type != ALIEN_LANDING.event_type]
    assert not any(set(event.constituents) & {army.id for army in stream} for event in cited)


def facility(key: str, region: EntityRef, before: bool, after: bool, state: int = 110) -> Event:
    holder, template = PLACES[region]
    return atomic(
        f"region.alien_facility_changed/region alien state:{state}",
        key,
        not_before=PREVIOUS[key],
        entities=(region, ref(EntityDomain.REGION_ALIEN_STATE, str(state))),
        attributes=(
            ("transition", "changed"),
            ("before", before),
            ("after", after),
            ("nation", holder),
            ("region_template", template),
        ),
    )


def beast(key: str, number: int, region: EntityRef, *, appeared: bool = True, megafauna: bool = True) -> Event:
    holder, template = PLACES[region]
    marks: tuple[tuple[str, Observed], ...] = (
        (("megafauna", True), ("region_nation", holder), ("region_template", template)) if megafauna else ()
    )
    return atomic(
        f"army.{'appeared' if appeared else 'disappeared'}/army:{number}",
        key,
        not_before=PREVIOUS[key],
        entities=(ref(EntityDomain.ARMY, str(number)), faction("31", "Megafauna"), region),
        attributes=(("side", "after" if appeared else "before"), *marks),
    )


def targets(event: Event) -> list[EntityRef]:
    return [holder for role, holder in event.roles if role is Role.TARGET]


def test_facilities_built_in_one_world_area_within_the_window_are_one_group_of_the_aliens() -> None:
    stream = [
        facility(K1, BEIJING, False, True, 110),
        facility(K1, SHANGHAI, False, True, 111),
        facility(K1, INNER_MONGOLIA, False, True, 112),
        facility(K1, PARIS, False, True, 113),
    ]
    groups = built(stream, ALIEN_FACILITIES_BUILT.event_type)
    assert len(groups) == 2
    (east,) = [group for group in groups if group.attribute("area") == "east_asia"]
    assert east.attribute("count") == 3 and len(east.constituents) == 3
    assert (Role.ACTOR, ALIENS) in east.roles and targets(east) == [CHINA, MONGOLIA]
    text = describe_event(east)
    assert all(label in text for label in ("Aliens", "East Asia", "China", "Mongolia"))


def test_a_facility_after_the_window_starts_a_new_group_and_a_single_facility_is_a_group() -> None:
    stream = [facility(K1, BEIJING, False, True, 110), facility(K2, SHANGHAI, False, True, 111)]
    groups = built(stream, ALIEN_FACILITIES_BUILT.event_type)
    assert [group.attribute("count") for group in groups] == [1, 1]


def test_facilities_destroyed_are_their_own_group_naming_every_nation_and_no_destroyer() -> None:
    stream = [facility(K1, BEIJING, True, False, 110), facility(K1, INNER_MONGOLIA, True, False, 112)]
    assert built(stream, ALIEN_FACILITIES_BUILT.event_type) == []
    (destroyed,) = built(stream, ALIEN_FACILITIES_DESTROYED.event_type)
    assert targets(destroyed) == [CHINA, MONGOLIA]
    assert all(role is Role.TARGET for role, _ in destroyed.roles)
    assert "Aliens" not in describe_event(destroyed)


def test_megafauna_spawned_and_killed_group_by_world_area_and_other_armies_are_left_out() -> None:
    stream = [
        beast(K1, 1, BEIJING),
        beast(K1, 2, INNER_MONGOLIA),
        beast(K1, 3, PARIS, megafauna=False),
        beast(K2, 4, BEIJING, appeared=False),
        beast(K2, 5, SHANGHAI, appeared=False),
    ]
    (spawned,) = built(stream, MEGAFAUNA_SPAWNED.event_type)
    assert spawned.attribute("count") == 2 and targets(spawned) == [CHINA, MONGOLIA]
    assert all(role is Role.TARGET for role, _ in spawned.roles)
    (killed,) = built(stream, MEGAFAUNA_KILLED.event_type)
    assert killed.attribute("count") == 2 and targets(killed) == [CHINA]
    assert all(label in describe_event(killed) for label in ("East Asia", "China"))


def test_an_event_in_a_region_without_a_world_area_joins_no_group() -> None:
    assert built([facility(K1, UNPLACED, False, True)], ALIEN_FACILITIES_BUILT.event_type) == []
    assert built([beast(K1, 1, UNPLACED)], MEGAFAUNA_SPAWNED.event_type) == []
