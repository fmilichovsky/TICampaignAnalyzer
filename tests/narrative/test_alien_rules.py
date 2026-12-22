"""The crashdown and alien landing rules over synthetic analyzer events."""

from __future__ import annotations

from collections.abc import Sequence

from tests.narrative.support import aggregated, atomic, faction, nation, nation_row, ref, situation
from tinarrative.config import DEFAULT_SETTINGS
from tinarrative.kinds import describe_event
from tinarrative.kinds.aliens import ALIEN_LANDING, CRASHDOWN
from tinarrative.model.entities import EntityDomain, EntityRef
from tinarrative.model.events import Event, Role
from tinarrative.model.values import Observed
from tinarrative.narrative import narrative_rules

K0 = "2035-01-01T00:00:00"
K1 = "2035-07-01T00:00:00"
K2 = "2036-01-01T00:00:00"
PREVIOUS = {K1: K0, K2: K1}
PAKISTAN = nation("20", "Pakistan")
QUETTA = ref(EntityDomain.REGION, "40", "Quetta")
ELSEWHERE = ref(EntityDomain.REGION, "41", "Elsewhere")
ALIENS = faction("30", "Aliens")


def built(stream: Sequence[Event], event_type: str) -> list[Event]:
    situations = [situation(key) for key in (K0, K1, K2)]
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
