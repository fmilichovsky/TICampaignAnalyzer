"""The diplomatic realignment rule over synthetic alliance and rivalry changes, takeovers and situation reports."""

from __future__ import annotations

import pytest

from tests.narrative.support import (
    GREAT_SCALE,
    aggregated,
    atomic,
    faction,
    nation,
    nation_row,
    powered,
    situation,
    with_rest,
)
from tinarrative.config import GeopoliticsSettings, NarrativeSettings
from tinarrative.kinds import attributes, describe_event
from tinarrative.kinds.control import NATION_CONTROL_CHANGED
from tinarrative.kinds.nations import RELATION_CHANGED
from tinarrative.model.entities import EntityRef
from tinarrative.model.events import Confidence, Event, EventStatus, Role, Significance, SignificanceBasis
from tinarrative.model.kinds import Measure
from tinarrative.model.values import FrozenMap
from tinarrative.narrative import narrative_rules
from tinarrative.narrative.diplomacy import REALIGNMENT
from tinarrative.narrative.situation import SituationReport

K0 = "2032-01-01T00:00:00"
K1 = "2032-04-01T00:00:00"
K2 = "2032-07-01T00:00:00"
K3 = "2034-01-01T00:00:00"
K4 = "2034-04-01T00:00:00"
PREVIOUS = {K1: K0, K2: K1, K3: K2, K4: K3}
NORTH = nation("20", "Northland")
SOUTH = nation("21", "Southland")
EAST = nation("22", "Eastland")
WEST = nation("23", "Westland")
FAR = nation("24", "Farland")
RESISTANCE = faction("15", "Resistance")
SERVANTS = faction("16", "Servants")


def relation(key: str, one: EntityRef, other: EntityRef, field: str = "allies", transition: str = "added") -> Event:
    pair = sorted((one, other), key=lambda ref: ref.entity_id.sort_key)
    return atomic(
        f"{RELATION_CHANGED.event_type}/{field}/{pair[0].entity_id}/{pair[1].entity_id}/{transition}",
        key,
        not_before=PREVIOUS[key],
        entities=tuple(pair),
        attributes=attributes(RELATION_CHANGED, relation=field, transition=transition, reciprocal=True),
    )


def executive_change(key: str, before: EntityRef, after: EntityRef, subject: EntityRef = NORTH) -> Event:
    return atomic(
        f"faction.nation_control_changed/{subject.entity_id}/executive",
        key,
        not_before=PREVIOUS[key],
        status=EventStatus.INFERRED,
        significance=Significance.MAJOR,
        entities=(subject, before, after),
        attributes=attributes(
            NATION_CONTROL_CHANGED,
            scope="executive",
            before=before,
            after=after,
            shares_before=FrozenMap(()),
            shares_after=FrozenMap(()),
            point_count_before=0,
            point_count_after=0,
            points_moved=0,
            cause="Politics",
            recorded_on=None,
            new_executive=None,
            seat=None,
            population=None,
        ),
    )


def reports() -> list[SituationReport]:
    """Reports at K0..K4; NORTH ranks second by GDP."""
    return [
        situation(
            key,
            nations=[nation_row(NORTH, gdp=1.0, regions=1), nation_row(SOUTH, gdp=100.0, regions=1), EAST, WEST, FAR],
        )
        for key in (K0, *PREVIOUS)
    ]


def power_reports(weight: float) -> list[SituationReport]:
    """Reports at K0..K4 in which NORTH's power share is ``weight`` over 1000; its partners have no known power."""
    return [
        situation(key, nations=[*with_rest([powered(NORTH, weight)]), SOUTH, EAST, WEST]) for key in (K0, *PREVIOUS)
    ]


def built(stream: list[Event], situations: list[SituationReport] | None = None, **settings: object) -> list[Event]:
    narrative = NarrativeSettings(geopolitics=GeopoliticsSettings(**settings))  # type: ignore[arg-type]
    events = aggregated(stream, reports() if situations is None else situations, narrative_rules(narrative))
    return [event for event in events if event.event_type == REALIGNMENT]


def three_partners(key: str = K1) -> list[Event]:
    return [relation(key, NORTH, SOUTH), relation(key, NORTH, EAST), relation(key, NORTH, WEST, "rivals", "removed")]


def test_three_partners_in_one_interval_are_one_objective_realignment() -> None:
    stream = three_partners()

    [item] = built(stream)

    assert item.id == f"{REALIGNMENT}/nation:20@{K1}"
    assert item.constituents == tuple(sorted(event.id for event in stream))
    assert [(role, ref.entity_id.key) for role, ref in item.roles] == [
        (Role.ACTOR, "20"),
        (Role.TARGET, "21"),
        (Role.TARGET, "22"),
        (Role.TARGET, "23"),
    ]
    assert dict(item.attributes) == {
        "allies_gained": (SOUTH, EAST),
        "allies_lost": (),
        "rivals_gained": (),
        "rivals_lost": (WEST,),
        "reversed_partners": (),
        "relation_changes": item.attribute("relation_changes"),
        "partner_count": 3,
        "executive": None,
        "gdp_rank": 2,
        "strength_rank": None,
        "metric_shifts": (),
    }
    assert (item.status, item.confidence, item.significance) == (
        EventStatus.OBJECTIVE,
        Confidence.HIGH,
        Significance.MAJOR,
    )
    assert (item.start, item.end, item.open) == (K0, K1, False)
    assert describe_event(item) == (
        "Northland (nation:20) realigned its diplomacy with 3 partners: allies +2/-0, rivals +0/-1"
    )


def test_fewer_partners_than_the_threshold_is_no_realignment() -> None:
    assert built(three_partners()[:2]) == []
    assert len(built(three_partners()[:2], realignment_min_partners=2)) == 1


def test_a_change_beyond_the_window_starts_a_new_run() -> None:
    stream = [*three_partners()[:2], relation(K4, NORTH, WEST)]

    assert built(stream) == []
    [item] = built(stream, realignment_window_days=1000)
    assert item.intervals == (K1, K4)
    assert item.open is True


@pytest.mark.parametrize(("days", "is_open"), [(370, True), (360, False)])
def test_a_realignment_is_open_while_the_window_from_its_latest_midpoint_reaches_the_last_save(
    days: int, is_open: bool
) -> None:
    # K3's long interval has its midpoint 364.5 days before the last save at K4, though K3 itself is 90 days before it.
    [item] = built(three_partners(K3), realignment_window_days=days)
    assert item.open is is_open


def test_the_same_partner_counts_once_and_an_ally_turned_rival_is_reversed() -> None:
    stream = [
        relation(K1, NORTH, SOUTH, "allies", "removed"),
        relation(K2, NORTH, SOUTH, "rivals", "added"),
        relation(K2, NORTH, EAST),
        relation(K2, NORTH, WEST),
    ]

    [item] = built(stream)

    attributes = dict(item.attributes)
    assert (attributes["partner_count"], attributes["reversed_partners"]) == (3, (SOUTH,))
    assert attributes["allies_lost"] == attributes["rivals_gained"] == (SOUTH,)
    assert describe_event(item) == (
        "Northland (nation:20) realigned its diplomacy with 3 partners: allies +2/-1, rivals +1/-0; "
        "reversed with [Southland (nation:21)]"
    )


def test_a_pair_change_counts_for_both_nations() -> None:
    stream = [*three_partners(), relation(K1, SOUTH, EAST), relation(K1, SOUTH, WEST)]

    items = built(stream)

    assert [item.entities[0] for item in items] == [NORTH, SOUTH]
    assert dict(items[1].attributes)["allies_gained"] == (NORTH, EAST, WEST)


def test_a_takeover_inside_the_window_is_cited_as_context_and_names_the_executive() -> None:
    control = executive_change(K1, RESISTANCE, SERVANTS)
    stream = [control, *three_partners(K2)]

    [item] = built(stream)

    assert f"faction.takeover/nation:20/faction:16@{K1}" in item.constituents
    assert item.status is EventStatus.INFERRED
    assert dict(item.attributes)["executive"] == SERVANTS
    assert (item.start, item.end) == (K0, K2)
    assert describe_event(item).endswith("; executive Servants (faction:16)")


def test_two_runs_citing_one_takeover_keep_their_own_ids() -> None:
    takeover = [executive_change(K1, RESISTANCE, SERVANTS), executive_change(K2, RESISTANCE, SERVANTS)]
    stream = [*takeover, *three_partners(K1), *three_partners(K3)]

    items = built(stream, realignment_window_days=30)

    assert [item.id for item in items] == [f"{REALIGNMENT}/nation:20@{K1}", f"{REALIGNMENT}/nation:20@{K3}"]
    assert all(any(item.startswith("faction.takeover") for item in event.constituents) for event in items)


def test_a_takeover_outside_the_window_or_of_another_nation_is_not_cited() -> None:
    far_back = executive_change(K1, RESISTANCE, SERVANTS)
    other = executive_change(K4, RESISTANCE, SERVANTS, subject=SOUTH)

    [item] = built([far_back, other, *three_partners(K4)])

    assert all(not constituent.startswith("faction.takeover") for constituent in item.constituents)
    assert dict(item.attributes)["executive"] is None


def test_a_realignment_scales_with_its_nations_power_share_alone() -> None:
    great, micro = (built(three_partners(), power_reports(weight)) for weight in (400.0, 0.1))

    [item] = great
    assert item.significance is Significance.CAMPAIGN_DEFINING
    assert item.significance_basis == SignificanceBasis(
        base=Significance.MAJOR.base,
        measure=Measure.POWER,
        share=pytest.approx(0.4),
        scale=GREAT_SCALE,
        entities=(NORTH,),
    )
    assert [item.significance for item in micro] == [Significance.MINOR]


def test_war_entries_and_one_sided_lists_are_not_diplomacy() -> None:
    stream = [relation(K1, NORTH, SOUTH, "wars"), relation(K1, NORTH, EAST, "wars"), relation(K1, NORTH, WEST, "wars")]

    assert built(stream) == []


def test_the_order_of_the_stream_does_not_matter() -> None:
    stream = [executive_change(K1, RESISTANCE, SERVANTS), *three_partners(K2), relation(K2, NORTH, SOUTH, "rivals")]

    items = built(stream)

    assert items
    assert built(list(reversed(stream))) == items


def test_a_realignment_dates_each_relation_change_by_its_closing_save() -> None:
    stream = [
        relation(K1, NORTH, SOUTH),
        relation(K2, NORTH, EAST, "rivals", "added"),
        relation(K2, NORTH, WEST, "allies", "removed"),
    ]

    [item] = built(stream)

    changes = item.attribute("relation_changes")
    assert isinstance(changes, tuple)
    assert [
        tuple(dict(change.items)[key] for key in ("date", "nation", "relation", "transition"))  # type: ignore[union-attr]
        for change in changes
    ] == [
        (K1, SOUTH, "allies", "added"),
        (K2, WEST, "allies", "removed"),
        (K2, EAST, "rivals", "added"),
    ]
