"""The pollution rules over synthetic sustainability moves, territory aggregates and situation reports."""

from __future__ import annotations

import pytest

from tests.narrative.support import aggregated, atomic, nation, nation_row, situation
from tinarrative.config import NarrativeSettings, NationMetricsSettings
from tinarrative.kinds import attributes
from tinarrative.kinds.nations import SUSTAINABILITY_MOVED, TERRITORY_GAINED, TERRITORY_LOST
from tinarrative.model.entities import EntityRef
from tinarrative.model.events import Confidence, Event, EventStatus
from tinarrative.narrative import narrative_rules
from tinarrative.narrative.nation_metrics import EMISSIONS_NEUTRAL, POLLUTION_CAP, POLLUTION_DECLINE

K0 = "2039-07-01T00:00:00"
K1 = "2039-10-01T00:00:00"
K2 = "2040-01-01T00:00:00"
K3 = "2040-04-01T00:00:00"
K4 = "2040-07-01T00:00:00"
K5 = "2040-10-01T00:00:00"
KEYS = (K0, K1, K2, K3, K4, K5)
LONG_KEYS = ("2041-01-01T00:00:00", "2043-01-01T00:00:00", "2045-01-01T00:00:00")
"""Two-year save intervals after ``KEYS``: their midpoints stand two years apart, past the default pollution window."""
PREVIOUS = {
    **dict(zip(KEYS[1:], KEYS, strict=False)),
    **dict(zip(LONG_KEYS[1:], LONG_KEYS, strict=False)),
}
NORTH = nation("20", "Northland")
SOUTH = nation("21", "Southland")
REGION = nation("40")
MINIMUM = NationMetricsSettings().pollution_decline_min
STEP = MINIMUM * 0.4
"""Two steps fall short of the minimum, three reach it."""


def moved(key: str, before: float, after: float, subject: EntityRef = NORTH) -> Event:
    return atomic(
        f"{SUSTAINABILITY_MOVED.event_type}/{subject.entity_id}",
        key,
        not_before=PREVIOUS[key],
        entities=(subject,),
        attributes=attributes(SUSTAINABILITY_MOVED, before=before, after=after, interval_days=None),
    )


def regions_changed(key: str, subject: EntityRef = NORTH, gained: bool = True) -> Event:
    kind = TERRITORY_GAINED if gained else TERRITORY_LOST
    return atomic(
        f"{kind.event_type}/{subject.entity_id}",
        key,
        not_before=PREVIOUS[key],
        entities=(subject, SOUTH),
        status=EventStatus.INFERRED,
        confidence=Confidence.HIGH,
        attributes=(
            ("regions", (REGION,)),
            ("region_count", 1),
            ("population", 1.0),
            ("counterparts", (SOUTH,)),
            ("territory_causes", ()),
        ),
    )


def built(stream: list[Event], event_type: str, keys: tuple[str, ...] = KEYS) -> list[Event]:
    reports = [
        situation(key, nations=[nation_row(NORTH, gdp=100.0, regions=1), nation_row(SOUTH, gdp=1.0, regions=1)])
        for key in keys
    ]
    events = aggregated(stream, reports, narrative_rules(NarrativeSettings()))
    return [event for event in events if event.event_type == event_type]


def falls(*keys: str, start: float = 2 * MINIMUM) -> list[Event]:
    """One fall of ``STEP`` in each of ``keys``, each starting where the previous ended."""
    events = []
    value = start
    for key in keys:
        events.append(moved(key, value, value - STEP))
        value -= STEP
    return events


# --- Pollution decline ---------------------------------------------------------------------------------------------


def test_falls_over_consecutive_intervals_past_the_minimum_chain_into_one_decline_from_first_to_last_value() -> None:
    stream = falls(K1, K2, K3)
    (decline,) = built(stream, POLLUTION_DECLINE)
    assert set(decline.constituents) == {event.id for event in stream}
    assert decline.start == K0 and decline.end == K3
    assert decline.attribute("first_value") == 2 * MINIMUM
    assert decline.attribute("last_value") == 2 * MINIMUM - 3 * STEP


def test_falls_in_consecutive_long_intervals_are_as_far_apart_as_their_interval_midpoints() -> None:
    _, first, second = LONG_KEYS
    stream = [moved(first, 4 * MINIMUM, 2 * MINIMUM), moved(second, 2 * MINIMUM, 0.0)]
    declines = built(stream, POLLUTION_DECLINE, LONG_KEYS)
    assert [decline.intervals for decline in declines] == [(first,), (second,)]


@pytest.mark.parametrize(("keys", "is_open"), [(KEYS, True), (LONG_KEYS, False)])
def test_a_decline_is_open_while_the_window_from_its_latest_midpoint_reaches_the_last_save(
    keys: tuple[str, ...], is_open: bool
) -> None:
    (decline,) = built([moved(keys[-1], 2 * MINIMUM, 0.0)], POLLUTION_DECLINE, keys)
    assert decline.open is is_open


def test_a_fall_short_of_the_minimum_is_no_decline() -> None:
    assert built(falls(K1, K2), POLLUTION_DECLINE) == []


def test_a_territory_change_in_the_middle_interval_splits_the_fall() -> None:
    assert built([*falls(K1, K2, K3), regions_changed(K2)], POLLUTION_DECLINE) == []
    whole = [moved(K1, 6 * MINIMUM, 4 * MINIMUM), moved(K2, 4 * MINIMUM, 2 * MINIMUM), moved(K3, 2 * MINIMUM, 0.0)]
    split = built([*whole, regions_changed(K2)], POLLUTION_DECLINE)
    assert [decline.intervals for decline in split] == [(K1,), (K3,)]


def test_a_single_territory_jump_of_the_same_size_is_no_decline() -> None:
    stream = [moved(K1, 2 * MINIMUM, MINIMUM / 2), regions_changed(K1, gained=False)]
    assert built(stream, POLLUTION_DECLINE) == []


def test_a_rise_between_falls_splits_them() -> None:
    first, second = falls(K1, K2)
    reached = 2 * MINIMUM - 2 * STEP
    third = moved(K4, reached + STEP, reached - STEP)
    assert built([first, second, third], POLLUTION_DECLINE) == []


def test_a_fall_from_above_the_cap_is_no_decline() -> None:
    assert built([moved(K1, POLLUTION_CAP + 2 * MINIMUM, POLLUTION_CAP)], POLLUTION_DECLINE) == []


# --- Emissions neutrality ------------------------------------------------------------------------------------------


def test_reaching_zero_without_a_territory_change_makes_a_nation_emissions_neutral() -> None:
    reached = moved(K2, STEP, 0.0)
    (neutral,) = built([moved(K1, 2 * STEP, STEP), reached], EMISSIONS_NEUTRAL)
    assert neutral.constituents == (reached.id,)
    assert neutral.attribute("before") == STEP


def test_reaching_zero_on_losing_regions_is_not_neutrality() -> None:
    assert built([moved(K1, 1.97, 0.0), regions_changed(K1, gained=False)], EMISSIONS_NEUTRAL) == []


def test_returning_to_zero_after_absorbing_regions_is_no_second_neutrality() -> None:
    stream = [
        moved(K1, STEP, 0.0),
        moved(K2, 0.0, STEP),
        regions_changed(K2),
        moved(K3, STEP, STEP / 2),
        moved(K4, STEP / 2, 0.0),
    ]
    assert [event.intervals for event in built(stream, EMISSIONS_NEUTRAL)] == [(K1,)]


def test_returning_to_zero_after_leaving_it_without_a_territory_change_is_a_new_neutrality() -> None:
    stream = [moved(K1, STEP, 0.0), moved(K2, 0.0, STEP), moved(K3, STEP, 0.0)]
    assert [event.intervals for event in built(stream, EMISSIONS_NEUTRAL)] == [(K1,), (K3,)]
