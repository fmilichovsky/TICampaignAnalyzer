"""The nuclear strike rule over synthetic detonations, arsenal shifts and wars, and the warheads it takes from the
nuclear arcs."""

from __future__ import annotations

from collections.abc import Sequence

from tests.narrative.support import aggregated, atomic, nation, nation_row, ref, situation, war, war_row
from tinarrative.config import NarrativeSettings
from tinarrative.kinds import attributes, describe_event
from tinarrative.kinds.military import NUCLEAR_DETONATIONS_CHANGED
from tinarrative.kinds.nations import NUCLEAR_STRIKE as NUCLEAR_STRIKE_KIND
from tinarrative.kinds.nations import STATISTIC_SHIFTED
from tinarrative.model.entities import EntityDomain, EntityRef
from tinarrative.model.events import Event, Role, Significance
from tinarrative.narrative import narrative_rules
from tinarrative.narrative.nation_metrics import NUCLEAR_DISARMAMENT, NUCLEAR_STRIKE
from tinarrative.narrative.situation import NationSituation, SituationReport, WarSituation

K0 = "2035-06-16T00:00:00"
K1 = "2035-12-16T00:00:00"
NORTH = nation("20", "Northland")
SOUTH = nation("21", "Southland")
EAST = nation("22", "Eastland")
ALIENS = nation("23", "Alien Administration")
CITY = ref(EntityDomain.REGION, "40", "Capital City")
WAR = war("60")
OTHER_WAR = war("61")


def detonated(region: EntityRef, before: EntityRef | None, after: EntityRef | None = None, count: int = 1) -> Event:
    after = before if after is None else after
    return atomic(
        f"{NUCLEAR_DETONATIONS_CHANGED.event_type}/{region.entity_id}",
        K1,
        not_before=K0,
        entities=tuple(item for item in (region, after, before) if item is not None),
        attributes=attributes(
            NUCLEAR_DETONATIONS_CHANGED,
            transition="changed",
            before=0,
            after=count,
            nation_before=before,
            nation_after=after,
        ),
        significance=Significance.TRIVIAL,
    )


def weapons(subject: EntityRef, before: int, after: int) -> Event:
    return atomic(
        f"{STATISTIC_SHIFTED.event_type}/{subject.entity_id}/numNuclearWeapons",
        K1,
        not_before=K0,
        entities=(subject,),
        attributes=attributes(
            STATISTIC_SHIFTED,
            statistic="numNuclearWeapons",
            before=before,
            after=after,
            relative_change=(after - before) / before,
            interval_days=None,
        ),
        significance=Significance.TRIVIAL,
    )


def reports(
    start: Sequence[WarSituation] = (), end: Sequence[WarSituation] | None = None, *, warheads: int = 0
) -> list[SituationReport]:
    """The reports at K0 and K1, with ``start`` wars at K0 and ``end`` at K1 (the same by default)."""
    rows: list[EntityRef | NationSituation] = [
        nation_row(item, gdp=1.0, regions=1, nuclear_weapons=warheads) for item in (NORTH, SOUTH, EAST, ALIENS)
    ]
    return [
        situation(K0, nations=rows, wars=list(start)),
        situation(K1, nations=rows, wars=list(start if end is None else end)),
    ]


def built(stream: list[Event], situations: list[SituationReport], *types: str) -> list[Event]:
    events = aggregated(stream, situations, narrative_rules(NarrativeSettings()))
    return [event for event in events if event.event_type in (types or (NUCLEAR_STRIKE,))]


def roles(event: Event) -> dict[Role, list[EntityRef]]:
    found: dict[Role, list[EntityRef]] = {}
    for role, item in event.roles:
        found.setdefault(role, []).append(item)
    return found


def test_a_nation_striking_its_own_territory_in_a_war_that_ends_in_the_interval_is_a_defensive_strike() -> None:
    fought = war_row(WAR, attackers=[NORTH], defenders=[ALIENS])
    stream = [detonated(CITY, NORTH), weapons(NORTH, 2, 1)]

    (strike,) = built(stream, reports([fought], []))

    assert roles(strike) == {Role.ACTOR: [NORTH], Role.TARGET: [NORTH], Role.LOCATION: [CITY]}
    assert strike.attribute("wars") == (WAR,)
    assert strike.attribute("defensive") is True and strike.attribute("detonations") == 1
    assert set(strike.constituents) == {stream[0].id, stream[1].id}
    assert strike.significance is NUCLEAR_STRIKE_KIND.base
    assert describe_event(strike) == (
        "Northland (nation:20) struck Capital City (region:40), held by Northland (nation:20), with 1 nuclear "
        "detonation, defensively, in [war:60]"
    )


def test_a_strike_on_an_allys_territory_is_defensive() -> None:
    fought = war_row(WAR, attackers=[ALIENS], defenders=[NORTH, SOUTH])

    (strike,) = built([detonated(CITY, SOUTH), weapons(NORTH, 3, 2)], reports([fought]))

    assert roles(strike)[Role.ACTOR] == [NORTH] and roles(strike)[Role.TARGET] == [SOUTH]
    assert strike.attribute("defensive") is True


def test_a_strike_on_the_enemy_is_not_marked_defensive() -> None:
    fought = war_row(WAR, attackers=[NORTH], defenders=[SOUTH])

    (strike,) = built([detonated(CITY, SOUTH), weapons(NORTH, 3, 2)], reports([fought]))

    assert roles(strike)[Role.ACTOR] == [NORTH] and roles(strike)[Role.TARGET] == [SOUTH]
    assert "defensive" not in dict(strike.attributes)


def test_a_region_that_changed_hands_is_never_a_certain_defensive_strike() -> None:
    fought = war_row(WAR, attackers=[ALIENS], defenders=[NORTH])

    (strike,) = built([detonated(CITY, NORTH, ALIENS), weapons(NORTH, 3, 2)], reports([fought]))

    assert roles(strike)[Role.ACTOR] == [NORTH]
    assert "defensive" not in dict(strike.attributes)


def test_when_both_sides_launch_the_strike_names_no_launcher() -> None:
    fought = war_row(WAR, attackers=[NORTH], defenders=[SOUTH])
    stream = [detonated(CITY, NORTH), weapons(NORTH, 3, 2), weapons(SOUTH, 3, 2)]

    (strike,) = built(stream, reports([fought]))

    assert Role.ACTOR not in roles(strike) and roles(strike)[Role.TARGET] == [NORTH]
    assert strike.attribute("wars") == (WAR,) and strike.attribute("candidates") == (NORTH, SOUTH)
    assert "defensive" not in dict(strike.attributes)
    assert describe_event(strike).startswith("An undetermined launcher struck Capital City (region:40)")


def test_a_detonation_with_no_war_to_pair_with_names_no_launcher_and_no_war() -> None:
    (strike,) = built([detonated(CITY, SOUTH), weapons(NORTH, 3, 2)], reports())

    assert Role.ACTOR not in roles(strike) and roles(strike)[Role.TARGET] == [SOUTH]
    assert strike.attribute("wars") == ()


def test_a_launcher_outside_the_targets_war_is_not_paired() -> None:
    fought = war_row(WAR, attackers=[ALIENS], defenders=[SOUTH])

    (strike,) = built([detonated(CITY, SOUTH), weapons(EAST, 3, 2)], reports([fought]))

    assert Role.ACTOR not in roles(strike) and strike.attribute("wars") == ()


def test_every_war_that_fits_the_launcher_and_the_target_is_named() -> None:
    first = war_row(WAR, attackers=[ALIENS], defenders=[NORTH, SOUTH])
    second = war_row(OTHER_WAR, attackers=[ALIENS], defenders=[EAST, SOUTH])

    (strike,) = built([detonated(CITY, SOUTH), weapons(SOUTH, 1, 0)], reports([first, second]))

    assert roles(strike)[Role.ACTOR] == [SOUTH]
    assert strike.attribute("wars") == (WAR, OTHER_WAR)


# --- Arsenal accounting -------------------------------------------------------------------------------------------


def test_the_warhead_a_strike_spent_is_no_disarmament() -> None:
    fought = war_row(WAR, attackers=[NORTH], defenders=[ALIENS])
    stream = [detonated(CITY, NORTH), weapons(NORTH, 2, 1)]

    assert built(stream, reports([fought], []), NUCLEAR_DISARMAMENT) == []
    assert built([weapons(NORTH, 2, 1)], reports([fought], []), NUCLEAR_DISARMAMENT) != []


def test_only_the_remainder_of_a_larger_drop_can_be_a_disarmament() -> None:
    fought = war_row(WAR, attackers=[NORTH], defenders=[SOUTH])

    (arc,) = built([detonated(CITY, SOUTH, count=2), weapons(NORTH, 12, 2)], reports([fought]), NUCLEAR_DISARMAMENT)
    assert arc.attribute("spent") == 2.0
    assert built([detonated(CITY, SOUTH), weapons(NORTH, 4, 2)], reports([fought]), NUCLEAR_DISARMAMENT) == []


def test_warheads_spent_count_only_up_to_the_arsenals_fall() -> None:
    fought = war_row(WAR, attackers=[NORTH], defenders=[SOUTH])
    stream = [detonated(CITY, SOUTH, count=2), weapons(NORTH, 1, 0)]

    assert built(stream, reports([fought]), "nation.nuclear_buildup", NUCLEAR_DISARMAMENT) == []


def test_an_undetermined_strike_counts_against_every_nation_that_may_have_launched_it() -> None:
    fought = war_row(WAR, attackers=[NORTH], defenders=[SOUTH])
    stream = [detonated(CITY, NORTH), weapons(NORTH, 2, 1), weapons(SOUTH, 2, 1)]

    assert built(stream, reports([fought]), NUCLEAR_DISARMAMENT) == []


def test_an_undetermined_strike_covers_at_most_its_detonations_of_each_candidates_fall() -> None:
    fought = war_row(WAR, attackers=[NORTH], defenders=[SOUTH])
    stream = [detonated(CITY, NORTH), weapons(NORTH, 6, 2), weapons(SOUTH, 2, 1)]

    (arc,) = built(stream, reports([fought]), NUCLEAR_DISARMAMENT)

    assert arc.entities == (NORTH,) and arc.attribute("spent") == 1.0
