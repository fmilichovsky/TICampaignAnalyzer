"""The military, space-support and ranking rules over synthetic analyzer events and situation reports."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from tests.narrative.support import (
    GREAT_SCALE,
    aggregated,
    annexation_reading,
    atomic,
    nation,
    nation_row,
    powered,
    situation,
    unification,
    with_rest,
)
from tinarrative.config import NarrativeSettings, NationMetricsSettings
from tinarrative.kinds import attributes, describe_event
from tinarrative.kinds.nations import RANK_CHANGED, SPACE_ASSETS_CHANGED
from tinarrative.model.entities import EntityRef
from tinarrative.model.events import Event, Role, Significance, SignificanceBasis
from tinarrative.model.kinds import Measure
from tinarrative.model.values import FrozenMap, Observed
from tinarrative.narrative import narrative_rules
from tinarrative.narrative.assets import (
    DEMOBILIZATION,
    MILITARY_BUILDUP,
    NAVY_ESTABLISHED,
    RANKING_CHANGED,
    SPACE_DEFENCES_ESTABLISHED,
    SPACE_PROGRAM_GROWTH,
)
from tinarrative.narrative.situation import NationSituation, SituationReport

K0 = "2032-01-01T00:00:00"
K1 = "2032-04-01T00:00:00"
K2 = "2032-07-01T00:00:00"
KEYS = (K0, K1, K2)
PREVIOUS = {K1: K0, K2: K1}
NORTH = nation("20", "Northland")
SOUTH = nation("21", "Southland")


def army(
    key: str, number: int, kind: str = "Standard", event_type: str = "army.appeared", home: EntityRef = NORTH
) -> Event:
    return atomic(
        f"{event_type}/army:{number}",
        key,
        not_before=PREVIOUS[key],
        entities=(nation(str(number)),),
        attributes=(("home_nation", home), ("deployment_type", kind)),
    )


def space(
    key: str, statistic: str, before: float, after: float, territory: float = 0.0, gained: float | None = 0.0
) -> Event:
    return atomic(
        f"{SPACE_ASSETS_CHANGED.event_type}/nation:20/{statistic}",
        key,
        not_before=PREVIOUS[key],
        entities=(NORTH,),
        attributes=attributes(
            SPACE_ASSETS_CHANGED,
            statistic=statistic,
            direction="growth" if after > before else "decline",
            before=before,
            after=after,
            relative_change=None if before == 0 else (after - before) / abs(before),
            territory_delta=territory,
            territory_share=territory / (after - before),
            gained_before=gained,
            regions_gained=(),
            regions_lost=(),
            interval_days=None,
        ),
    )


def rank(key: str, subject: EntityRef, before: int | None, after: int | None, metric: str = "GDP") -> Event:
    return atomic(
        f"{RANK_CHANGED.event_type}/{subject.entity_id}/{metric}",
        key,
        not_before=PREVIOUS[key],
        entities=(subject,),
        attributes=attributes(
            RANK_CHANGED,
            metric=metric,
            before_rank=before,
            after_rank=after,
            before=1.0 if before is not None else None,
            after=2.0 if after is not None else None,
        ),
        significance=Significance.TRIVIAL,
    )


def rows(north: dict[str, Observed], south: dict[str, Observed] | None = None) -> list[NationSituation]:
    """NORTH ranks below SOUTH by GDP and strength unless ``north`` says otherwise."""
    north_values: dict[str, Observed] = {"gdp": 10.0, "strength": 10.0, "regions": 1, **north}
    south_values: dict[str, Observed] = {"gdp": 100.0, "strength": 100.0, "regions": 1, **(south or {})}
    return [nation_row(NORTH, **north_values), nation_row(SOUTH, **south_values)]  # type: ignore[arg-type]


def reports(*north: dict[str, Observed], south: Sequence[dict[str, Observed]] = ()) -> list[SituationReport]:
    """One report per key, NORTH's values from ``north`` (and SOUTH's from ``south``), in order."""
    return [
        situation(key, nations=rows(values, south[index] if index < len(south) else None))
        for index, (key, values) in enumerate(zip(KEYS, north, strict=False))
    ]


def power_reports(weight: float, *north: dict[str, Observed]) -> list[SituationReport]:
    """One report per key, NORTH's power share ``weight`` over 1000 and its other values from ``north``, in order."""
    return [
        situation(key, nations=with_rest([powered(NORTH, weight, **values)]))
        for key, values in zip(KEYS, north, strict=False)
    ]


def built(stream: Sequence[Event], situations: Sequence[SituationReport], kind: str, **settings: object) -> list[Event]:
    narrative = NarrativeSettings(nation_metrics=NationMetricsSettings(**settings))  # type: ignore[arg-type]
    return [event for event in aggregated(stream, situations, narrative_rules(narrative)) if event.event_type == kind]


def test_standard_armies_growing_by_the_minimum_over_chained_appearances_are_a_buildup() -> None:
    stream = [army(K1, 110), army(K2, 111), army(K2, 112), army(K2, 113, "Naval")]
    situations = reports({"armies": 2}, {"armies": 3}, {"armies": 5})
    (buildup,) = built(stream, situations, MILITARY_BUILDUP)
    assert buildup.significance is Significance.MAJOR and buildup.open
    assert buildup.intervals == (K1, K2)
    assert len(buildup.constituents) == 3  # the naval army is not a standard one
    assert dict(buildup.attributes) == {"before": 2, "after": 5, "gdp_rank": 2, "strength_rank": 2}
    assert describe_event(buildup) == "Northland (nation:20) built up its standard armies: 2 -> 5"


def test_a_buildup_in_the_previous_interval_stays_open_while_its_window_reaches_the_last_save() -> None:
    # K1's armies stand at its interval's midpoint, 136.5 days before the last save at K2.
    situations = reports({"armies": 2}, {"armies": 4}, {"armies": 4})

    (buildup,) = built([army(K1, 110), army(K1, 111)], situations, MILITARY_BUILDUP)

    assert buildup.open


def test_one_army_is_no_buildup() -> None:
    assert built([army(K1, 110)], reports({"armies": 2}, {"armies": 3}), MILITARY_BUILDUP) == []
    assert built([army(K1, 110)], reports({"armies": 2}, {"armies": 4}), MILITARY_BUILDUP, buildup_min_armies=3) == []


@pytest.mark.parametrize(
    ("kind", "stream", "north"),
    [
        (MILITARY_BUILDUP, [army(K1, 110), army(K1, 111)], ({"armies": 2}, {"armies": 4})),
        (
            DEMOBILIZATION,
            [army(K1, 110, event_type="army.disappeared"), army(K1, 111, event_type="army.disappeared")],
            ({"armies": 4}, {"armies": 2}),
        ),
        (NAVY_ESTABLISHED, [army(K1, 110, "Naval")], ({"navies": 0}, {"navies": 1})),
    ],
)
def test_an_army_event_scales_with_its_nations_power_share(
    kind: str, stream: list[Event], north: tuple[dict[str, Observed], ...]
) -> None:
    (great,) = built(stream, power_reports(400.0, *north), kind)
    (micro,) = built(stream, power_reports(0.1, *north), kind)

    assert great.significance is Significance.CAMPAIGN_DEFINING
    assert great.significance_basis == SignificanceBasis(
        base=Significance.MAJOR.base,
        measure=Measure.POWER,
        share=pytest.approx(0.4),
        scale=GREAT_SCALE,
        entities=(NORTH,),
    )
    assert micro.significance is Significance.MINOR


def test_standard_armies_shrinking_are_a_demobilization() -> None:
    stream = [army(K1, 110, event_type="army.disappeared"), army(K1, 111, event_type="army.disappeared")]
    (demobilization,) = built(stream, reports({"armies": 4}, {"armies": 2}), DEMOBILIZATION)
    assert dict(demobilization.attributes)["after"] == 2
    assert describe_event(demobilization) == "Northland (nation:20) demobilized its standard armies: 4 -> 2"


# --- Absorptions --------------------------------------------------------------------------------------------------


def absorbing(north: tuple[int, int], south: int, *, south_left: int = 0) -> list[SituationReport]:
    """NORTH's standard armies at K0 and K1; SOUTH holds ``south`` armies and one region at K0, ``south_left`` at K1."""
    return reports(
        {"armies": north[0]}, {"armies": north[1]}, south=[{"armies": south}, {"armies": 0, "regions": south_left}]
    )


def test_a_buildup_after_a_unification_is_judged_on_the_nations_own_armies_and_names_the_transferred() -> None:
    stream = [unification(K1, NORTH, SOUTH, not_before=K0), army(K1, 110)]

    (buildup,) = built(stream, absorbing((5, 15), 2), MILITARY_BUILDUP, buildup_min_armies=8)

    assert (buildup.attribute("before"), buildup.attribute("after"), buildup.attribute("transferred")) == (5, 15, 2)
    assert built(stream, absorbing((5, 15), 2), MILITARY_BUILDUP, buildup_min_armies=9) == []


def test_armies_that_only_came_with_a_unification_are_no_buildup() -> None:
    stream = [unification(K1, NORTH, SOUTH, not_before=K0), army(K1, 110)]

    assert built(stream, absorbing((5, 7), 2), MILITARY_BUILDUP, buildup_min_armies=1) == []


def test_a_conquerors_army_growth_in_an_annexation_is_its_own() -> None:
    stream = [annexation_reading(K1, NORTH, SOUTH, not_before=K0), army(K1, 110)]

    (buildup,) = built(stream, absorbing((5, 8), 2), MILITARY_BUILDUP, buildup_min_armies=3)

    assert (buildup.attribute("before"), buildup.attribute("after")) == (5, 8)
    assert "transferred" not in dict(buildup.attributes)


def test_a_nation_annexed_whole_is_not_demobilized() -> None:
    lost = [army(K1, number, event_type="army.disappeared", home=SOUTH) for number in (110, 111)]
    stream = [annexation_reading(K1, NORTH, SOUTH, not_before=K0), *lost]

    assert built(stream, absorbing((5, 5), 4), DEMOBILIZATION, buildup_min_armies=4) == []
    assert built(stream, absorbing((5, 5), 4, south_left=1), DEMOBILIZATION, buildup_min_armies=4) != []


def test_a_space_program_after_a_unification_is_judged_on_its_own_growth_and_names_the_transferred() -> None:
    stream = [unification(K1, NORTH, SOUTH, not_before=K0), space(K1, "boost", 20.0, 30.0, 2.0, gained=2.0)]

    (program,) = built(stream, reports({}, {}), SPACE_PROGRAM_GROWTH)

    attributes = dict(program.attributes)
    assert (attributes["boost_before"], attributes["boost_after"], attributes["boost_transferred"]) == (20.0, 30.0, 2.0)
    assert "mission_control_transferred" not in attributes


@pytest.mark.parametrize("reading", ["unification", "annexation"])
def test_space_assets_that_only_came_with_gained_regions_are_no_space_program(reading: str) -> None:
    anchor = (
        unification(K1, NORTH, SOUTH, not_before=K0)
        if reading == "unification"
        else annexation_reading(K1, NORTH, SOUTH, not_before=K0)
    )
    stream = [anchor, space(K1, "boost", 20.0, 30.0, 10.0, gained=10.0)]

    assert built(stream, reports({}, {}), SPACE_PROGRAM_GROWTH) == []


def test_a_space_program_after_a_partial_annexation_is_judged_without_the_conquered_regions_assets() -> None:
    reading = annexation_reading(K1, NORTH, SOUTH, not_before=K0)
    grown = space(K1, "missionControl", 4.0, 8.0, 1.0, gained=1.0)
    situations = reports({}, {}, south=[{}, {"regions": 1}])

    (program,) = built([reading, grown], situations, SPACE_PROGRAM_GROWTH)

    assert program.attribute("mission_control_transferred") == 1.0
    assert program.attribute("mission_control_after") == 8.0
    mostly_conquered = space(K1, "missionControl", 4.0, 8.0, 3.0, gained=3.0)
    assert built([reading, mostly_conquered], situations, SPACE_PROGRAM_GROWTH) == []


def test_a_first_naval_army_establishes_a_navy() -> None:
    situations = reports({"navies": 0}, {"navies": 1}, {"navies": 2})
    (navy,) = built([army(K1, 110, "Naval"), army(K2, 111, "Naval")], situations, NAVY_ESTABLISHED)
    assert navy.intervals == (K1,) and navy.significance is Significance.MAJOR and not navy.open
    assert dict(navy.attributes) == {"navies": 1, "gdp_rank": 2, "strength_rank": 2}
    assert describe_event(navy) == "Northland (nation:20) established a navy (1 naval army)"
    assert built([army(K1, 110, "Standard")], situations, NAVY_ESTABLISHED) == []


def test_chained_boost_growth_is_one_space_program_that_says_the_nation_entered_the_top() -> None:
    stream = [space(K1, "boost", 5.0, 8.0), space(K2, "boost", 8.0, 20.0, 12.0), space(K2, "missionControl", 2.0, 4.0)]
    situations = reports(
        {"boost": 5.0, "mission_control": 2.0},
        {"boost": 8.0},
        {"boost": 20.0, "mission_control": 4.0},
        south=[{"boost": 10.0}] * 3,
    )
    (program,) = built(stream, situations, SPACE_PROGRAM_GROWTH, ranking_top_n=1)
    assert program.open
    attributes = dict(program.attributes)
    assert (attributes["boost_before"], attributes["boost_after"], attributes["boost_rank"]) == (5.0, 20.0, 1)
    assert (attributes["mission_control_before"], attributes["mission_control_after"]) == (2.0, 4.0)
    assert (attributes["boost_territory_share"], attributes["mission_control_territory_share"]) == (0.8, 0.0)
    assert attributes["entered_top"] is True
    assert describe_event(program) == (
        "Northland (nation:20) space program grew: boost 5.0 -> 20.0, mission control 2.0 -> 4.0"
    )
    (already_there,) = built(stream, situations, SPACE_PROGRAM_GROWTH, ranking_top_n=2)
    assert already_there.attribute("entered_top") is False
    assert already_there.score == program.score


def program_share(*stream: Event, boost: float = 100.0, mission_control: float = 100.0) -> float:
    """The share of the one space program ``stream`` builds in a world of these totals."""
    situations = reports({}, {}, south=[{"boost": boost, "mission_control": mission_control}] * 2)
    (program,) = built(stream, situations, SPACE_PROGRAM_GROWTH)
    basis = program.significance_basis
    assert basis is not None and basis.measure is Measure.SPACE_PROGRAM and basis.entities == (NORTH,)
    return basis.share


def test_a_space_program_share_is_the_mean_of_its_own_growth_in_boost_and_mission_control() -> None:
    boost, control = space(K1, "boost", 10.0, 30.0), space(K1, "missionControl", 4.0, 14.0)

    assert program_share(boost, control) == pytest.approx((0.2 + 0.1) / 2)
    assert program_share(boost) == pytest.approx(0.2 / 2)
    assert program_share(boost, boost=200.0) == pytest.approx(0.1 / 2)


def test_what_gained_regions_brought_is_no_part_of_a_space_program_share() -> None:
    alone = program_share(space(K1, "boost", 10.0, 30.0))

    assert program_share(space(K1, "boost", 10.0, 50.0, 20.0, gained=20.0)) == pytest.approx(alone)


def test_a_leap_in_space_outranks_a_step_whoever_is_already_ahead() -> None:
    def program(before: float, after: float) -> Event:
        situations = reports({}, {}, south=[{"boost": 100.0}] * 2)
        return built([space(K1, "boost", before, after)], situations, SPACE_PROGRAM_GROWTH)[0]

    assert program(10.0, 90.0).score > program(50.0, 65.0).score


def test_a_space_program_in_a_world_of_unknown_totals_is_not_scaled() -> None:
    (program,) = built([space(K1, "boost", 10.0, 30.0)], reports({}, {}), SPACE_PROGRAM_GROWTH)

    assert program.significance_basis is None


@pytest.mark.parametrize(("days", "is_open"), [(140, True), (120, False)])
def test_space_program_growth_is_open_while_the_window_from_its_latest_midpoint_reaches_the_last_save(
    days: int, is_open: bool
) -> None:
    # K1's growth stands at its interval's midpoint, 136.5 days before the last save at K2.
    situations = reports({"boost": 5.0}, {"boost": 8.0}, {"boost": 8.0}, south=[{"boost": 10.0}] * 3)
    stream = [space(K1, "boost", 5.0, 8.0)]

    (program,) = built(stream, situations, SPACE_PROGRAM_GROWTH, space_assets_window_days=days)

    assert program.open is is_open


def test_first_space_defences_are_established_and_later_ones_are_not() -> None:
    stream = [space(K1, "spaceDefences", 0, 2), space(K2, "spaceDefences", 2, 4)]
    (defences,) = built(stream, reports({}, {}, {}), SPACE_DEFENCES_ESTABLISHED)
    assert defences.intervals == (K1,) and defences.significance is Significance.MAJOR
    assert describe_event(defences) == "Northland (nation:20) established space defences (2 regions)"


@pytest.mark.parametrize("reading", ["unification", "annexation"])
def test_space_defences_that_only_came_with_gained_regions_are_not_established(reading: str) -> None:
    anchor = (
        unification(K1, NORTH, SOUTH, not_before=K0)
        if reading == "unification"
        else annexation_reading(K1, NORTH, SOUTH, not_before=K0)
    )
    stream = [anchor, space(K1, "spaceDefences", 0, 2, 2.0, gained=2.0)]

    assert built(stream, reports({}, {}), SPACE_DEFENCES_ESTABLISHED) == []


def test_space_defences_built_beside_gained_ones_are_established_and_name_the_transferred() -> None:
    stream = [unification(K1, NORTH, SOUTH, not_before=K0), space(K1, "spaceDefences", 0, 3, 2.0, gained=2.0)]

    (defences,) = built(stream, reports({}, {}), SPACE_DEFENCES_ESTABLISHED)

    assert (defences.attribute("regions"), defences.attribute("transferred")) == (3, 2.0)


def test_a_top_change_confirmed_by_the_next_report_lists_entrants_and_leavers() -> None:
    stream = [rank(K1, NORTH, 2, 1), rank(K1, SOUTH, 1, 2)]
    situations = reports({}, {"gdp": 200.0}, {"gdp": 200.0})
    (ranking,) = built(stream, situations, RANKING_CHANGED, ranking_top_n=1)
    assert ranking.significance is Significance.MAJOR and not ranking.open
    assert ranking.roles == ((Role.BENEFICIARY, NORTH), (Role.LOSER, SOUTH))
    attributes = dict(ranking.attributes)
    assert (attributes["metric"], attributes["top"]) == ("GDP", 1)
    assert attributes["entrants"] == (FrozenMap((("nation", NORTH), ("rank", 1), ("value", 200.0))),)
    assert attributes["leavers"] == (FrozenMap((("nation", SOUTH), ("rank", 1), ("value", 100.0))),)
    assert describe_event(ranking) == "Northland (nation:20) entered the top 1 by GDP; Southland (nation:21) left it"
    # Two places of ten: the membership of the top ten did not change.
    assert built(stream, situations, RANKING_CHANGED) == []


def test_a_top_change_the_next_report_reverses_is_dropped_and_the_last_one_is_open() -> None:
    reverted = reports({}, {"gdp": 200.0}, {})
    assert built([rank(K1, NORTH, 2, 1), rank(K1, SOUTH, 1, 2)], reverted, RANKING_CHANGED, ranking_top_n=1) == []
    (latest,) = built([rank(K2, NORTH, 2, 1)], reports({}, {}, {"gdp": 200.0}), RANKING_CHANGED, ranking_top_n=1)
    assert latest.open and latest.intervals == (K2,)
    assert describe_event(latest) == "Northland (nation:20) entered the top 1 by GDP"


def test_a_tie_across_the_top_boundary_is_in_neither_and_zero_is_never_in_the_top() -> None:
    tied = {"mission_control": 2.0}
    situations = reports(tied, {"mission_control": 3.0}, {"mission_control": 3.0}, south=[tied] * 3)
    stream = [rank(K1, NORTH, 2, 1, "mission_control"), rank(K1, SOUTH, 1, 2, "mission_control")]
    # NORTH held the first place by ID while tied, so it did not enter; SOUTH never held it clearly, nor left.
    assert built(stream, situations, RANKING_CHANGED, ranking_top_n=1) == []
    zero = reports({"boost": 0.0}, {"boost": 0.0}, {"boost": 0.0}, south=[{"boost": 0.0}] * 3)
    assert built([rank(K1, NORTH, 2, 1, "boost")], zero, RANKING_CHANGED, ranking_top_n=1) == []
