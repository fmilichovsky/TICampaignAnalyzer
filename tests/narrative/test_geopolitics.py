"""The geopolitical narrative rules over synthetic qualified streams and situation reports."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

import pytest

from tests.narrative.support import (
    aggregated,
    atomic,
    faction,
    federation_row,
    nation,
    nation_row,
    powers,
    ref,
    situation,
    state_change,
    unification,
    war,
    war_row,
)
from tinarrative.config import GeopoliticsSettings, NarrativeSettings
from tinarrative.kinds import KINDS, describe_event
from tinarrative.kinds import attributes as kind_attributes
from tinarrative.kinds import control as control_kinds
from tinarrative.model.entities import EntityDomain, EntityRef
from tinarrative.model.events import (
    Confidence,
    DateBasis,
    Event,
    EventSource,
    EventStatus,
    Role,
    Significance,
    SignificanceBasis,
)
from tinarrative.model.kinds import Measure, Scaling
from tinarrative.model.values import FrozenMap, Observed, Unknown
from tinarrative.narrative import NARRATIVE_RULES, default_member_gates, narrative_rules, rule_layers
from tinarrative.narrative.geopolitics import TakeoverWaveRule
from tinarrative.narrative.rulekit import bounded_shifts, refs_attribute
from tinarrative.narrative.scalings import SCALINGS, scale
from tinarrative.narrative.situation import SituationReport

TAKEOVER_SCALING = SCALINGS[Scaling.FACTION_TAKEOVER]
TAKEOVER_GREAT_SCALE = scale(0.4, TAKEOVER_SCALING.rise, TAKEOVER_SCALING.drop)
"""The scale of the great power's 0.4 power share on the takeover's own scaling."""
TAKEOVER_MICRO_SCALE = scale(0.0001, TAKEOVER_SCALING.rise, TAKEOVER_SCALING.drop)
"""The scale of the micro-state's 0.0001 power share on the takeover's own scaling."""

K0 = "2032-01-01T00:00:00"
K1 = "2032-04-01T00:00:00"
K2 = "2032-07-01T00:00:00"
K3 = "2032-10-01T00:00:00"
PREVIOUS = {K1: K0, K2: K1, K3: K2}
NORTH = nation("20", "Northland")
SOUTH = nation("21", "Southland")
EAST = nation("22", "Eastland")
WEST = nation("23", "Westland")
RESISTANCE = faction("15", "Resistance")
SERVANTS = faction("16", "Servants")
ACADEMY = faction("17", "Academy")
UNION = ref(EntityDomain.FEDERATION, "60", "Union")
WAR = war("70")
POINT = ref(EntityDomain.CONTROL_POINT, "9")
COUNCILOR = ref(EntityDomain.COUNCILOR, "30")
NORTH_REGION = ref(EntityDomain.REGION, "40", "North")
EAST_REGION = ref(EntityDomain.REGION, "41", "East")
SOUTH_REGION = ref(EntityDomain.REGION, "42", "South")


DECLARED_KINDS = KINDS


def event(
    raw_type: str,
    key: str,
    subject: EntityRef,
    *parts: object,
    entities: Sequence[EntityRef] = (),
    attributes: Sequence[tuple[str, Observed]] = (),
    status: EventStatus = EventStatus.OBJECTIVE,
    **overrides: object,
) -> Event:
    """An event of interval ``key`` about ``subject``, dated by the interval, citing one change of the subject."""
    raw_id = "/".join([raw_type, str(subject.entity_id), *map(str, parts)])
    if raw_type in DECLARED_KINDS:  # the kind's constructor checks the keys; a call states only what it exercises
        kind = DECLARED_KINDS[raw_type]
        stated = {key for key, _ in attributes}
        attributes = kind_attributes(kind, attributes, **{key: Unknown() for key in sorted(kind.required - stated)})
    fields: dict[str, object] = {
        "not_before": PREVIOUS[key],
        "entities": (subject, *entities),
        "attributes": attributes,
        "status": status,
        "sources": (EventSource(state_change(subject)),) if subject.entity_id.key.isdigit() else (),
    }
    fields.update(overrides)
    return atomic(raw_id, key, **fields)  # type: ignore[arg-type]


def control(
    key: str,
    scope: str,
    before: EntityRef | None,
    after: EntityRef | None,
    subject: EntityRef = NORTH,
    cause: str | None = "Politics",
    tag: str = "",
    **overrides: object,
) -> Event:
    return event(
        "faction.nation_control_changed",
        key,
        subject,
        scope,
        *([tag] if tag else []),
        entities=[holder for holder in (before, after) if holder is not None],
        attributes=(("scope", scope), ("before", before), ("after", after), ("cause", cause)),
        status=EventStatus.INFERRED,
        **overrides,
    )


def point(key: str, after: EntityRef, subject: EntityRef = NORTH, point_ref: EntityRef = POINT) -> Event:
    return event(
        "control_point.controller_changed",
        key,
        point_ref,
        entities=[subject, after],
        attributes=(("transition", "changed"), ("after", after)),
    )


def shift(
    key: str,
    statistic: str,
    subject: EntityRef = NORTH,
    before: float = 1.0,
    after: float = 2.0,
    reason: str | None = None,
) -> Event:
    """``reason`` names the tracker reason of the whole move; ``<statistic>Reason_Test`` by default."""
    return event(
        "nation.statistic_shifted",
        key,
        subject,
        statistic,
        attributes=(
            ("statistic", statistic),
            ("before", before),
            ("after", after),
            ("relative_change", abs(after - before) / before),
            ("causes", FrozenMap(((reason or f"{statistic}Reason_Test", after - before),))),
        ),
    )


def territory(
    raw_type: str, key: str, subject: EntityRef, counterparts: Sequence[EntityRef], regions: Sequence[EntityRef]
) -> Event:
    return event(
        raw_type,
        key,
        subject,
        entities=[*counterparts, *regions],
        attributes=(("counterparts", tuple(counterparts)), ("regions", tuple(regions)), ("region_count", len(regions))),
        status=EventStatus.INFERRED,
        confidence=Confidence.HIGH,
    )


def transfer(key: str, gainer: EntityRef, loser: EntityRef, region: EntityRef) -> list[Event]:
    """The territory aggregates of one region moving from ``loser`` to ``gainer``."""
    return [
        territory("nation.territory_gained", key, gainer, [loser], [region]),
        territory("nation.territory_lost", key, loser, [gainer], [region]),
    ]


def annexation(
    key: str, gainer: EntityRef, loser: EntityRef, region: EntityRef, confidence: Confidence = Confidence.MEDIUM
) -> list[Event]:
    reading = event(
        "nation.annexation",
        key,
        gainer,
        loser.entity_id,
        entities=[loser, region],
        attributes=(("regions", (region,)), ("region_count", 1), ("signals", ("war",))),
        status=EventStatus.INFERRED,
        confidence=confidence,
        significance=Significance.MAJOR,
    )
    return [reading, *transfer(key, gainer, loser, region)]


def reports(*rows: SituationReport) -> list[SituationReport]:
    return list(rows)


def plain(*keys: str, **kwargs: object) -> list[SituationReport]:
    return [situation(key, **kwargs) for key in keys]  # type: ignore[arg-type]


def built(
    stream: Sequence[Event],
    situations: Sequence[SituationReport],
    settings: GeopoliticsSettings | None = None,
    regions: Sequence[tuple[EntityRef, Observed]] = (),
) -> list[Event]:
    """``regions`` are the region populations (millions) every save shares."""
    rules = NARRATIVE_RULES if settings is None else narrative_rules(NarrativeSettings(settings))
    return aggregated(stream, situations, rules, regions=regions)


EUROPE = "2026_Poland"
AFRICA = "2026_Kenya"
"""Capital region templates of two world areas."""


def placed(
    reports: SituationReport | Sequence[SituationReport], *nations: EntityRef, capital: str | None = EUROPE
) -> list[SituationReport]:
    """The reports with each of ``nations`` listed, its capital region the template ``capital``."""
    listed = [reports] if isinstance(reports, SituationReport) else list(reports)
    found = []
    for report in listed:
        rows = [replace(row, capital_template=capital) if row.nation in nations else row for row in report.nations] + [
            nation_row(item, capital_template=capital)
            for item in nations
            if item not in {r.nation for r in report.nations}
        ]
        found.append(replace(report, nations=tuple(rows)))
    return found


def of_type(events: Sequence[Event], event_type: str) -> list[Event]:
    return [item for item in events if item.event_type == event_type]


def only(events: Sequence[Event], event_type: str) -> Event:
    [found] = of_type(events, event_type)
    return found


TAKEOVER = "faction.takeover"


def by_target(events: Sequence[Event]) -> dict[EntityRef, Event]:
    return {next(ref for role, ref in item.roles if role is Role.TARGET): item for item in events}


def roles(item: Event) -> list[tuple[Role, str]]:
    return [(role, str(entity.entity_id)) for role, entity in item.roles]


def shift_ids(item: Event) -> list[str]:
    entries = item.attribute("metric_shifts")
    assert isinstance(entries, tuple)
    return [str(value) for entry in entries for name, ids in entry.items if name == "events" for value in ids]  # type: ignore[union-attr]


# --- faction.takeover --------------------------------------------------------------------------------------------


def test_no_executive_or_sole_change_to_a_faction_is_no_takeover() -> None:
    stream = [
        control(K1, "plurality", RESISTANCE, SERVANTS),
        control(K1, "executive", SERVANTS, None),
        point(K1, SERVANTS),
    ]

    assert of_type(built(stream, plain(K0, K1)), "faction.takeover") == []


def test_an_executive_change_is_a_takeover_with_its_points_records_and_the_loser_but_no_councilor() -> None:
    anchor = control(K1, "executive", RESISTANCE, SERVANTS)
    gained = point(K1, SERVANTS)
    record = event(
        "nation.executive_change_recorded",
        K1,
        NORTH,
        entities=[SERVANTS],
        attributes=[("recorded_on", "2032-02-15T00:00:00"), ("previous_executive", RESISTANCE)],
    )
    # A takeover attaches no councilor event: one interval is no link between a councilor and the nation.
    defector = event("councilor.faction_changed", K1, COUNCILOR, entities=[RESISTANCE, SERVANTS])
    departed = event("councilor.disappeared", K1, ref(EntityDomain.COUNCILOR, "31"), entities=[RESISTANCE])
    detained = event(
        "councilor.detaining_faction_changed", K1, ref(EntityDomain.COUNCILOR, "32"), entities=[RESISTANCE]
    )
    other_nation = point(K1, SERVANTS, subject=SOUTH, point_ref=ref(EntityDomain.CONTROL_POINT, "8"))
    stream = [anchor, gained, record, defector, departed, detained, other_nation]

    takeover = only(built(stream, plain(K0, K1)), "faction.takeover")

    assert roles(takeover) == [(Role.ACTOR, "faction:16"), (Role.TARGET, "nation:20"), (Role.LOSER, "faction:15")]
    assert takeover.constituents == tuple(sorted(item.id for item in (anchor, gained, record)))
    assert dict(takeover.attributes) | {"metric_shifts": ()} == {
        "scopes": ("executive",),
        "cause": "Politics",
        "executive_recorded_on": "2032-02-15T00:00:00",
        "previous_executive": RESISTANCE,
        "consolidated": False,
        "gdp_rank": None,
        "metric_shifts": (),
    }
    assert (takeover.status, takeover.confidence, takeover.significance) == (
        EventStatus.INFERRED,
        Confidence.MEDIUM,
        Significance.MINOR,
    )
    assert takeover.id == f"faction.takeover/nation:20/faction:16@{K1}"
    assert describe_event(takeover) == (
        "Servants (faction:16) took control of Northland (nation:20) from Resistance (faction:15)"
    )


def test_executive_then_every_point_is_one_takeover_and_a_late_one_is_a_second() -> None:
    stream = [control(K1, "executive", RESISTANCE, SERVANTS), control(K2, "sole", None, SERVANTS)]

    consolidated = only(built(stream, plain(K0, K1, K2)), "faction.takeover")
    assert consolidated.attribute("scopes") == ("executive", "sole")
    assert consolidated.attribute("executive_recorded_on") is consolidated.attribute("previous_executive") is None
    assert consolidated.attribute("consolidated") is True
    assert describe_event(consolidated).endswith(" and holds every control point")

    # The midpoints of K1 and K3 stand 182.5 days apart.
    late = [control(K1, "executive", RESISTANCE, SERVANTS), control(K3, "sole", None, SERVANTS)]
    short, long = (GeopoliticsSettings(takeover_consolidation_days=days) for days in (180, 190))
    assert len(of_type(built(late, plain(K0, K1, K2, K3), short), "faction.takeover")) == 2
    assert len(of_type(built(late, plain(K0, K1, K2, K3), long), "faction.takeover")) == 1


@pytest.mark.parametrize(("days", "takeovers"), [(100, 1), (60, 2)])
def test_a_point_gained_in_the_next_interval_consolidates_within_the_window_of_the_interval_midpoints(
    days: int, takeovers: int
) -> None:
    # K1's closing save opens K2's interval, but their midpoints stand 91 days apart.
    stream = [control(K1, "executive", RESISTANCE, SERVANTS), control(K2, "sole", None, SERVANTS)]
    settings = GeopoliticsSettings(takeover_consolidation_days=days)

    assert len(of_type(built(stream, plain(K0, K1, K2), settings), "faction.takeover")) == takeovers


def test_takeovers_of_one_nation_in_one_interval_are_ordered_by_the_later_ones_loser() -> None:
    stream = [
        control(K1, "executive", SERVANTS, RESISTANCE, tag="a"),
        control(K1, "executive", RESISTANCE, ACADEMY, tag="b"),
    ]

    found = {
        str(item.roles[0][1].entity_id): item for item in of_type(built(stream, plain(K0, K1)), "faction.takeover")
    }

    earlier, later = found["faction:15"], found["faction:17"]
    assert earlier.attribute("succeeded_by") == later.id
    assert later.attribute("succeeds") == earlier.id
    assert "ambiguous" not in dict(earlier.attributes) | dict(later.attributes)


def test_takeovers_of_one_interval_without_a_derivable_order_are_ambiguous() -> None:
    mutual = [
        control(K1, "executive", ACADEMY, RESISTANCE, tag="a"),
        control(K1, "executive", RESISTANCE, ACADEMY, tag="b"),
    ]
    unnamed = [
        control(K1, "executive", None, RESISTANCE, tag="a"),
        control(K1, "executive", None, ACADEMY, tag="b"),
    ]

    for stream in (mutual, unnamed):
        first, second = of_type(built(stream, plain(K0, K1)), "faction.takeover")
        for item, other in ((first, second), (second, first)):
            assert item.attribute("ambiguous") is True
            assert item.attribute("alternatives") == (other.id,)
            assert {"succeeds", "succeeded_by"}.isdisjoint(dict(item.attributes))


def test_a_takeover_standing_names_no_takeover_that_starts_after_its_save() -> None:
    guild = faction("18", "Guild")
    stream = [
        control(K1, "executive", None, ACADEMY, tag="a"),
        control(K1, "executive", ACADEMY, SERVANTS, tag="b"),
        control(K3, "sole", None, SERVANTS, tag="c"),
        control(K3, "sole", RESISTANCE, guild, tag="z"),
    ]

    consolidating = GeopoliticsSettings(takeover_consolidation_days=190)  # past K1's and K3's 182.5 days apart
    found = {
        str(item.roles[0][1].entity_id): item
        for item in of_type(built(stream, plain(K0, K1, K2, K3), consolidating), "faction.takeover")
    }

    predecessor, wave, successor = found["faction:17"], found["faction:16"], found["faction:18"]
    assert wave.attribute("ambiguous") is True
    assert wave.attribute("alternatives") == tuple(sorted((predecessor.id, successor.id)))
    [standing] = wave.standings
    assert standing.interval == K1
    assert dict(standing.attributes)["succeeds"] == predecessor.id
    assert {"ambiguous", "alternatives", "succeeded_by"}.isdisjoint(dict(standing.attributes))


def test_takeovers_of_one_nation_in_different_intervals_are_not_linked() -> None:
    stream = [control(K1, "executive", SERVANTS, RESISTANCE), control(K2, "executive", RESISTANCE, ACADEMY)]

    for item in of_type(built(stream, plain(K0, K1, K2)), "faction.takeover"):
        assert {"succeeds", "succeeded_by", "ambiguous", "alternatives"}.isdisjoint(dict(item.attributes))


def test_losing_the_seat_in_between_starts_a_new_takeover() -> None:
    stream = [
        control(K1, "executive", RESISTANCE, SERVANTS),
        control(K2, "executive", SERVANTS, ACADEMY),
        control(K3, "executive", ACADEMY, SERVANTS),
    ]

    found = of_type(built(stream, plain(K0, K1, K2, K3)), "faction.takeover")

    assert [(item.intervals[0], str(item.roles[0][1].entity_id)) for item in found] == [
        (K1, "faction:16"),
        (K2, "faction:17"),
        (K3, "faction:16"),
    ]


def test_a_retaken_nation_is_identified_by_the_retaking_interval_not_its_precursors() -> None:
    stream = [
        control(K1, "sole", None, SERVANTS),
        point(K1, SERVANTS),
        control(K2, "sole", SERVANTS, None),
        control(K3, "sole", None, SERVANTS),
    ]
    reaching = GeopoliticsSettings(takeover_precursor_days=180)

    first, second = of_type(built(stream, plain(K0, K1, K2, K3), reaching), "faction.takeover")

    assert second.intervals[0] == K1
    assert [first.id, second.id] == [
        f"faction.takeover/nation:20/faction:16@{K1}",
        f"faction.takeover/nation:20/faction:16@{K3}",
    ]


def test_an_independence_control_change_is_left_to_the_release_rule() -> None:
    stream = [control(K1, "executive", None, SERVANTS, cause="Independence")]

    assert of_type(built(stream, plain(K0, K1)), "faction.takeover") == []


def test_a_takeover_scales_with_its_nations_power_share_before_it() -> None:
    stream = [_seized(K1, NORTH), _seized(K1, SOUTH)]

    takeovers = by_target(of_type(built(stream, [powers(K0, (NORTH, 400.0), (SOUTH, 0.1)), powers(K1)]), TAKEOVER))

    great, micro = takeovers[NORTH], takeovers[SOUTH]
    assert great.significance is Significance.CAMPAIGN_DEFINING
    assert great.significance_basis == SignificanceBasis(
        base=Significance.MINOR.base,
        measure=Measure.POWER,
        share=pytest.approx(0.4),
        scale=TAKEOVER_GREAT_SCALE,
        entities=(NORTH,),
    )
    assert micro.significance_basis is not None and micro.significance_basis.scale == TAKEOVER_MICRO_SCALE
    assert micro.significance.rank < Significance.MAJOR.rank


def test_a_low_share_never_pulls_a_takeover_below_its_highest_cited_score() -> None:
    stream = [control(K1, "executive", RESISTANCE, SERVANTS, subject=SOUTH, significance=Significance.MAJOR, score=70)]

    takeover = only(built(stream, [powers(K0, (SOUTH, 0.1)), powers(K1)]), TAKEOVER)

    assert takeover.significance_basis is not None and takeover.significance_basis.scale == TAKEOVER_MICRO_SCALE
    assert takeover.score == 70


def _seized(key: str, subject: EntityRef, actor: EntityRef = SERVANTS) -> Event:
    return control(key, "executive", RESISTANCE if actor != RESISTANCE else SERVANTS, actor, subject=subject)


def test_takeovers_of_several_small_nations_by_one_faction_form_a_wave() -> None:
    stream = [_seized(K1, NORTH), _seized(K1, SOUTH), _seized(K2, EAST), _seized(K2, WEST, actor=ACADEMY)]

    events = built(stream, placed(plain(K0, K1, K2), NORTH, SOUTH, EAST, WEST))

    wave = only(events, "faction.takeover_wave")
    members = [item for item in of_type(events, "faction.takeover") if item.roles[0][1] == SERVANTS]
    assert set(wave.constituents) == {item.id for item in members}
    assert wave.attribute("nations") == (NORTH, SOUTH, EAST) and wave.attribute("count") == 3
    assert wave.roles == ((Role.ACTOR, SERVANTS), (Role.TARGET, NORTH), (Role.TARGET, SOUTH), (Role.TARGET, EAST))
    assert (wave.significance, wave.significance_basis) == (control_kinds.TAKEOVER_WAVE.base, None)
    assert wave.attribute("area") == "europe"
    assert describe_event(wave).startswith(f"{SERVANTS.label()} took control across Europe in quick succession (3 ")


def test_fewer_takeovers_than_the_minimum_are_no_wave() -> None:
    stream = [_seized(K1, NORTH), _seized(K2, SOUTH)]

    reports = placed(plain(K0, K1, K2), NORTH, SOUTH)
    assert not of_type(built(stream, reports), "faction.takeover_wave")
    loose = built(stream, reports, GeopoliticsSettings(takeover_wave_min_nations=2))
    assert only(loose, "faction.takeover_wave").attribute("count") == 2


@pytest.mark.parametrize(
    ("power", "level"),
    [(400.0, Significance.CAMPAIGN_DEFINING), (100.0, Significance.MAJOR)],
    ids=["defining", "major"],
)
def test_a_takeover_above_minor_stays_out_of_the_wave_while_minor_ones_join_it(
    power: float, level: Significance
) -> None:
    stream = [_seized(K1, nation_ref) for nation_ref in (NORTH, SOUTH, EAST, WEST)]
    before = powers(K0, (NORTH, power), (SOUTH, 1.0), (EAST, 1.0), (WEST, 1.0))

    events = built(stream, placed([before, powers(K1)], NORTH, SOUTH, EAST, WEST))

    assert by_target(of_type(events, TAKEOVER))[NORTH].significance is level
    wave = only(events, "faction.takeover_wave")
    assert wave.attribute("nations") == (SOUTH, EAST, WEST)
    assert wave.significance_basis is not None
    assert wave.significance_basis.entities == (SOUTH, EAST, WEST) and wave.significance_basis.share == 0.003


def test_major_takeovers_stand_alone_and_form_no_wave() -> None:
    stream = [_seized(K1, nation_ref) for nation_ref in (NORTH, SOUTH, EAST, WEST)]
    # Each a tenth of the world's power: a nation of global weight, short of a superstate.
    situations = [powers(K0, *((item, 100.0) for item in (NORTH, SOUTH, EAST, WEST))), powers(K1)]

    events = built(stream, placed(situations, NORTH, SOUTH, EAST, WEST))

    assert {item.significance for item in of_type(events, TAKEOVER)} == {Significance.MAJOR}
    assert not of_type(events, "faction.takeover_wave")


def test_a_gate_widened_to_major_admits_a_major_takeover_as_a_member() -> None:
    stream = [_seized(K1, nation_ref) for nation_ref in (NORTH, SOUTH, EAST, WEST)]
    situations = [powers(K0, *((item, 100.0) for item in (NORTH, SOUTH, EAST, WEST))), powers(K1)]
    up_to_major = tuple(
        replace(rule, admitted_levels=frozenset({Significance.TRIVIAL, Significance.MINOR, Significance.MAJOR}))
        if isinstance(rule, TakeoverWaveRule)
        else rule
        for rule in NARRATIVE_RULES
    )

    placed_situations = placed(situations, NORTH, SOUTH, EAST, WEST)
    assert only(aggregated(stream, placed_situations, up_to_major), "faction.takeover_wave").attribute("count") == 4


def test_every_declared_member_gate_is_listed_for_the_default_rules() -> None:
    gates = default_member_gates()

    gate = gates["faction.takeover_wave"]
    assert gate.member_type == TAKEOVER and gate.minimum == GeopoliticsSettings().takeover_wave_min_nations
    assert gate.admitted_levels == {Significance.TRIVIAL, Significance.MINOR}


def test_the_public_rule_layers_put_the_wave_after_the_takeovers_it_reads() -> None:
    layers = rule_layers(NARRATIVE_RULES, frozenset())

    position = {rule.name: index for index, layer in enumerate(layers) for rule in layer}
    assert position["faction.takeover_wave"] > position["faction.takeover"]


def _nations(count: int, first: int) -> list[EntityRef]:
    return [nation(str(first + index)) for index in range(count)]


def test_takeovers_in_two_world_areas_within_one_window_make_two_waves() -> None:
    europeans, africans = _nations(3, 100), _nations(3, 200)
    stream = [_seized(K1, item) for item in (*europeans, *africans)]
    reports = placed(placed(plain(K0, K1), *europeans), *africans, capital=AFRICA)

    waves = {wave.attribute("area"): wave for wave in of_type(built(stream, reports), "faction.takeover_wave")}

    assert set(waves) == {"europe", "africa"}
    assert waves["europe"].attribute("nations") == tuple(europeans)
    assert waves["africa"].attribute("nations") == tuple(africans)
    assert "/africa@" in waves["africa"].id and "/europe@" in waves["europe"].id
    assert describe_event(waves["africa"]).startswith(f"{SERVANTS.label()} took control across Africa in quick ")


def test_an_area_under_the_minimum_makes_no_wave_and_its_takeovers_stand_alone() -> None:
    europeans, africans = _nations(3, 100), _nations(2, 200)
    stream = [_seized(K1, item) for item in (*europeans, *africans)]
    reports = placed(placed(plain(K0, K1), *europeans), *africans, capital=AFRICA)

    events = built(stream, reports)

    assert [wave.attribute("area") for wave in of_type(events, "faction.takeover_wave")] == ["europe"]
    assert {ref for item in of_type(events, TAKEOVER) for role, ref in item.roles if role is Role.TARGET} >= set(
        africans
    )


@pytest.mark.parametrize("capital", [None, "2026_NoSuchRegion"], ids=["no-capital", "region-not-in-the-table"])
def test_a_takeover_of_a_nation_with_no_area_joins_no_wave(capital: str | None) -> None:
    europeans, lost = _nations(2, 100), nation("300")
    stream = [_seized(K1, item) for item in (*europeans, lost)]
    reports = placed(placed(plain(K0, K1), *europeans), lost, capital=capital)

    assert not of_type(built(stream, reports), "faction.takeover_wave")


def test_a_nation_takes_the_area_of_its_capital_in_the_save_ending_the_takeover() -> None:
    items = _nations(3, 100)
    stream = [_seized(K1, item) for item in items]
    before, after = placed(plain(K0), *items, capital=AFRICA), placed(plain(K1), *items)

    assert only(built(stream, [*before, *after]), "faction.takeover_wave").attribute("area") == "europe"


def test_one_areas_quiet_spell_does_not_end_another_areas_run() -> None:
    europeans, africans = _nations(3, 100), _nations(3, 200)
    # A run spans the window from its first takeover: the African takeover between two European ones is no gap.
    stream = [
        _seized(K1, europeans[0]),
        _seized(K1, africans[0]),
        _seized(K1, europeans[1]),
        _seized(K1, africans[1]),
        _seized(K1, europeans[2]),
        _seized(K1, africans[2]),
    ]
    reports = placed(placed(plain(K0, K1), *europeans), *africans, capital=AFRICA)

    waves = of_type(built(stream, reports), "faction.takeover_wave")

    assert sorted(wave.attribute("count") for wave in waves) == [3, 3]


def test_a_wave_of_many_nations_outranks_one_of_few_with_members_of_the_same_size() -> None:
    many = [nation(str(100 + index)) for index in range(20)]
    few = [nation(str(200 + index)) for index in range(2)]
    stream = [*(_seized(K1, item) for item in many), *(_seized(K1, item, actor=ACADEMY) for item in few)]
    before = powers(K0, *((item, 10.0) for item in (*many, *few)))

    events = built(stream, placed([before, powers(K1)], *many, *few), GeopoliticsSettings(takeover_wave_min_nations=2))

    waves = {wave.roles[0][1]: wave for wave in of_type(events, "faction.takeover_wave")}
    largest_member = max(item.score for item in of_type(events, TAKEOVER))
    assert waves[SERVANTS].score > waves[ACADEMY].score > largest_member


def test_a_takeover_after_the_window_starts_a_new_run() -> None:
    stream = [_seized(K1, NORTH), _seized(K1, SOUTH), _seized(K2, EAST), _seized(K3, WEST)]

    # Interval midpoints: K2's takeover is 91 days after K1's, K3's 181.5.
    settings = GeopoliticsSettings(takeover_wave_window_days=100)

    wave = only(
        built(stream, placed(plain(K0, K1, K2, K3), NORTH, SOUTH, EAST, WEST), settings), "faction.takeover_wave"
    )

    assert wave.attribute("nations") == (NORTH, SOUTH, EAST)


@pytest.mark.parametrize(("days", "is_open"), [(140, True), (120, False)])
def test_a_wave_is_open_while_the_window_from_its_first_midpoint_reaches_the_last_save(
    days: int, is_open: bool
) -> None:
    # K1's takeovers stand at its interval's midpoint, 136.5 days before the last save at K2, though K1 is 91 before.
    stream = [_seized(K1, NORTH), _seized(K1, SOUTH), _seized(K1, EAST)]
    settings = GeopoliticsSettings(takeover_wave_window_days=days)

    wave = only(built(stream, placed(plain(K0, K1, K2), NORTH, SOUTH, EAST), settings), "faction.takeover_wave")

    assert wave.open is is_open


def test_two_waves_starting_in_one_interval_get_distinct_ids_and_the_first_keeps_its_own() -> None:
    def on(subject: EntityRef, date: str) -> Event:
        return control(K1, "executive", RESISTANCE, SERVANTS, subject=subject, date=date, date_basis=DateBasis.RECORD)

    targets = [nation(str(key)) for key in range(80, 86)]
    early = [on(target, f"2032-01-0{day}T00:00:00") for day, target in enumerate(targets[:3], start=2)]
    late = [on(target, f"2032-03-2{day}T00:00:00") for day, target in enumerate(targets[3:], start=2)]

    settings = GeopoliticsSettings(takeover_wave_window_days=30)
    waves = of_type(built([*early, *late], placed(plain(K0, K1), *targets), settings), "faction.takeover_wave")

    assert [wave.attribute("nations") for wave in waves] == [tuple(targets[:3]), tuple(targets[3:])]
    assert [wave.id for wave in waves] == [
        f"faction.takeover_wave/{SERVANTS.entity_id}/europe@{K1}",
        f"faction.takeover_wave/{SERVANTS.entity_id}/europe/run2@{K1}",
    ]


@pytest.mark.parametrize(
    ("shares", "expected"),
    [([(SERVANTS, 2), (RESISTANCE, 1)], True), ([(SERVANTS, 3)], False)],
)
def test_a_takeover_is_open_while_the_faction_holds_the_executive_but_not_every_point(
    shares: list[tuple[EntityRef, int]], expected: bool
) -> None:
    last = situation(K1, nations=[nation_row(NORTH, executive=SERVANTS, shares=shares, control_points=3)])

    takeover = only(built([control(K1, "executive", RESISTANCE, SERVANTS)], [situation(K0), last]), "faction.takeover")

    assert takeover.open is expected


def charge(key: str, holder: EntityRef, label: str, date: str) -> Event:
    return event(
        "faction.transaction_recorded",
        key,
        holder,
        label,
        date,
        attributes=(("label", label), ("recorded_on", date)),
        date=date,
        date_basis=DateBasis.RECORD,
    )


def test_a_mission_charge_corroborates_only_when_the_faction_is_the_only_candidate() -> None:
    anchor = control(K2, "executive", RESISTANCE, SERVANTS)
    alone = charge(K2, SERVANTS, "Coup", "2032-04-10T00:00:00")
    early = charge(K1, SERVANTS, "Purge", "2032-02-01T00:00:00")
    shared = [
        charge(K2, SERVANTS, "Crackdown", "2032-05-01T00:00:00"),
        charge(K2, ACADEMY, "Crackdown", "2032-05-02T00:00:00"),
    ]
    situations = plain(K0, K1, K2)

    takeover = only(built([anchor, alone, early, *shared], situations), "faction.takeover")

    assert takeover.constituents == tuple(sorted([anchor.id, alone.id]))
    assert takeover.start == "2032-04-01T00:00:00"
    assert takeover.confidence is Confidence.MEDIUM


def test_a_charge_at_the_interval_end_corroborates_without_setting_the_takeovers_end() -> None:
    anchor = control(K2, "executive", RESISTANCE, SERVANTS)
    at_end = charge(K2, SERVANTS, "Crackdown", K2)

    takeover = only(built([anchor, at_end], plain(K0, K1, K2)), "faction.takeover")

    assert at_end.id in takeover.constituents
    assert (takeover.end, takeover.end_basis) == (anchor.date, anchor.date_basis)
    assert takeover.end_basis is not DateBasis.RECORD


def test_a_charge_is_listed_once_when_several_anchors_reach_it() -> None:
    first = control(K1, "executive", RESISTANCE, SERVANTS)
    second = control(K2, "executive", RESISTANCE, SERVANTS)
    near = charge(K1, SERVANTS, "Coup", "2032-03-25T00:00:00")

    takeover = only(built([first, second, near], plain(K0, K1, K2)), "faction.takeover")

    assert takeover.constituents.count(near.id) == 1


def test_one_untargeted_charge_may_corroborate_takeovers_of_two_nations_without_dating_either_end() -> None:
    north = control(K2, "executive", RESISTANCE, SERVANTS)
    south = control(K2, "executive", RESISTANCE, SERVANTS, subject=SOUTH)
    at_end = charge(K2, SERVANTS, "Crackdown", K2)

    takeovers = of_type(built([north, south, at_end], plain(K0, K1, K2)), "faction.takeover")

    assert len(takeovers) == 2
    assert all(at_end.id in t.constituents for t in takeovers)
    assert all(t.end_basis is not DateBasis.RECORD for t in takeovers)


def test_precursors_are_the_factions_unrest_attempts_and_the_nations_unrest_shifts_before_it() -> None:
    anchor = control(K2, "executive", RESISTANCE, SERVANTS)
    attempts = event("nation.unrest_attempts_changed", K1, NORTH, "faction:16", attributes=(("faction", SERVANTS),))
    rival = event("nation.unrest_attempts_changed", K1, NORTH, "faction:17", attributes=(("faction", ACADEMY),))
    unrest = shift(K1, "unrest")
    gdp = shift(K1, "GDP")

    takeover = only(built([anchor, attempts, rival, unrest, gdp], plain(K0, K1, K2)), "faction.takeover")

    assert set(takeover.constituents) == {anchor.id, attempts.id, unrest.id}
    assert takeover.start == K0
    late = control(K3, "executive", RESISTANCE, SERVANTS)
    narrow = GeopoliticsSettings(takeover_precursor_days=0)
    assert only(built([late, attempts], plain(K0, K1, K2, K3), narrow), "faction.takeover").constituents == (late.id,)


def test_metric_shifts_are_attributes_citing_the_shift_events_and_never_constituents() -> None:
    anchor = control(
        K1, "executive", RESISTANCE, SERVANTS, cause="Coup", date="2032-03-01T00:00:00", date_basis=DateBasis.RECORD
    )
    first = shift(K1, "democracy", before=5.0, after=3.0, reason="DemReason_Coup")
    second = shift(K2, "democracy", before=3.0, after=2.0, reason="DemReason_Coup")
    other = shift(K1, "GDP", subject=SOUTH)
    takeover = only(built([anchor, first, second, other], plain(K0, K1, K2)), "faction.takeover")

    assert takeover.constituents == (anchor.id,)
    assert takeover.start == "2032-03-01T00:00:00"
    (entry,) = takeover.attribute("metric_shifts")  # type: ignore[misc]
    assert dict(entry.items) == {
        "nation": NORTH,
        "statistic": "democracy",
        "before": 5.0,
        "after": 3.0,
        "relative_change": 0.4,
        "not_before": K0,
        "date": K1,
        "date_basis": "interval",
        "causes": FrozenMap((("DemReason_Coup", -2.0),)),
        "from_band": "Anocracy",
        "to_band": "Authoritarian",
        "events": (first.id,),
    }


@pytest.mark.parametrize("cause", ["Coup", "RegimeChange"])
def test_a_coup_takeover_carries_only_the_shifts_its_coup_drove(cause: str) -> None:
    anchor = control(K1, "executive", RESISTANCE, SERVANTS, cause=cause)
    driven = shift(K1, "democracy", before=5.0, after=3.0, reason=f"DemReason_{cause}")
    other = shift(K1, "unrest", before=1.0, after=4.0)

    takeover = only(built([anchor, driven, other], plain(K0, K1)), "faction.takeover")

    assert shift_ids(takeover) == [driven.id]


def test_a_takeover_without_a_coup_carries_no_metric_shifts() -> None:
    anchor = control(K1, "executive", RESISTANCE, SERVANTS, cause="Politics")
    stream = [anchor, shift(K1, "democracy", before=6.0, after=3.0, reason="DemReason_Revolution")]

    takeover = only(built(stream, plain(K0, K1), GeopoliticsSettings(metric_shifts_max=0)), "faction.takeover")

    assert takeover.attribute("metric_shifts") == ()
    assert "metric_shifts_omitted" not in dict(takeover.attributes)


# --- faction.consolidation ---------------------------------------------------------------------------------------

CONSOLIDATION = "faction.consolidation"


def governed(key: str, *nations: EntityRef, executive: Observed = SERVANTS) -> SituationReport:
    """A report in which ``executive`` holds the executive of each of ``nations``."""
    return situation(key, nations=[nation_row(item, executive=executive) for item in nations or (NORTH,)])


def test_gaining_every_point_of_a_nation_whose_executive_the_faction_held_is_a_consolidation() -> None:
    anchor = control(K1, "sole", None, SERVANTS, confidence=Confidence.MEDIUM)
    gained = point(K1, SERVANTS)
    purge = charge(K1, SERVANTS, "Purge", "2032-03-01T00:00:00")
    elsewhere = point(K1, SERVANTS, subject=SOUTH, point_ref=ref(EntityDomain.CONTROL_POINT, "8"))

    events = built([anchor, gained, purge, elsewhere], [governed(K0), governed(K1)])

    assert of_type(events, TAKEOVER) == []
    consolidation = only(events, CONSOLIDATION)
    assert roles(consolidation) == [(Role.ACTOR, "faction:16"), (Role.TARGET, "nation:20")]
    assert consolidation.constituents == tuple(sorted([anchor.id, gained.id]))
    assert consolidation.id == f"faction.consolidation/nation:20/faction:16@{K1}"
    assert consolidation.confidence is Confidence.MEDIUM
    assert consolidation.significance is KINDS[CONSOLIDATION].base
    assert describe_event(consolidation) == (
        "Servants (faction:16) consolidated its hold on Northland (nation:20) and holds every control point"
    )


@pytest.mark.parametrize("executive", [RESISTANCE, None, Unknown()])
def test_gaining_every_point_without_having_held_the_executive_stays_a_takeover(executive: Observed) -> None:
    stream = [control(K1, "sole", RESISTANCE, SERVANTS)]

    events = built(stream, [governed(K0, executive=executive), governed(K1)])

    assert of_type(events, CONSOLIDATION) == []
    assert only(events, TAKEOVER).attribute("scopes") == ("sole",)


def test_consolidations_form_no_takeover_wave() -> None:
    nations = (NORTH, SOUTH, EAST)
    stream = [control(K1, "sole", None, SERVANTS, subject=item) for item in nations]

    events = built(stream, [governed(K0, *nations), governed(K1, *nations)])

    assert len(of_type(events, CONSOLIDATION)) == 3
    assert of_type(events, TAKEOVER) == of_type(events, "faction.takeover_wave") == []


def statistics(item: Event) -> list[tuple[str, str]]:
    entries = item.attribute("metric_shifts")
    assert isinstance(entries, tuple)
    return [(str(dict(entry.items)["nation"].entity_id), str(dict(entry.items)["statistic"])) for entry in entries]  # type: ignore[union-attr]


def test_metric_shifts_are_bounded_per_narrative_event_and_the_cut_is_counted() -> None:
    stream = [
        *transfer(K1, SOUTH, NORTH, SOUTH_REGION),
        shift(K1, "democracy", before=1.0, after=2.0),
        shift(K1, "GDP", before=1.0, after=1.5),
        shift(K1, "unrest", before=1.0, after=4.0),
        shift(K1, "cohesion", subject=SOUTH, before=1.0, after=1.2),
    ]

    full = only(built(stream, plain(K0, K1)), "nation.cession")
    bounded = only(built(stream, plain(K0, K1), GeopoliticsSettings(metric_shifts_max=2)), "nation.cession")

    assert len(statistics(full)) == 4 and "metric_shifts_omitted" not in dict(full.attributes)
    assert statistics(bounded) == [("nation:20", "democracy"), ("nation:20", "unrest")]
    assert bounded.attribute("metric_shifts_omitted") == 2


def shift_entry(subject: EntityRef, statistic: str, relative: float | None) -> FrozenMap:
    return FrozenMap((("nation", subject), ("statistic", statistic), ("relative_change", relative)))


def test_bounded_shifts_rank_role_nations_then_nuclear_weapons_then_the_largest_change() -> None:
    entries = [
        shift_entry(NORTH, "GDP", 0.1),
        shift_entry(SOUTH, "democracy", 5.0),
        shift_entry(SOUTH, "numNuclearWeapons", None),
        shift_entry(SOUTH, "spaceFunding_year", None),
        shift_entry(SOUTH, "unrest", 0.5),
        shift_entry(WEST, "unrest", 0.5),
    ]
    roles = [(Role.ACTOR, NORTH), (Role.LOCATION, SOUTH_REGION)]

    def kept(limit: int) -> dict[str, object]:
        return dict(bounded_shifts(entries, roles, limit))

    assert kept(4) == {"metric_shifts": tuple(entries[index] for index in (0, 1, 2, 4)), "metric_shifts_omitted": 2}
    assert kept(5) == {"metric_shifts": tuple(entries[:3] + entries[4:]), "metric_shifts_omitted": 1}
    assert kept(6) == kept(12) == {"metric_shifts": tuple(entries)}
    assert kept(0) == {"metric_shifts": (), "metric_shifts_omitted": 6}


# --- war.arc -----------------------------------------------------------------------------------------------------


def war_event(raw_type: str, key: str, *, entities: Sequence[EntityRef] = (), **attributes: Observed) -> Event:
    kind = DECLARED_KINDS[raw_type]
    stated = set(attributes) & (kind.required | kind.optional)
    values = kind_attributes(
        kind,
        **{name: value for name, value in attributes.items() if name in kind.required | kind.optional},
        **{name: Unknown() for name in sorted(kind.required - stated)},
    )
    return event(
        raw_type,
        key,
        WAR,
        *attributes.get("_parts", ()),
        entities=entities,
        attributes=values,
        date=attributes.get("date"),
        date_basis=attributes.get("date_basis"),
        significance=Significance.MAJOR,
    )


def test_a_war_neither_appearing_nor_present_at_the_start_or_without_events_is_no_arc() -> None:
    fighting = war_event("war.last_fighting_changed", K2)
    later = [situation(K0), situation(K1, wars=[WAR]), situation(K2, wars=[WAR])]

    assert of_type(built([fighting], later), "war.arc") == []
    assert of_type(built([], plain(K0, K1, wars=[WAR])), "war.arc") == []


def test_a_war_arc_joins_its_events_by_war_id_and_states_sides_duration_and_strikes() -> None:
    row = war_row(WAR, [NORTH], [SOUTH], start_date="2032-02-01T00:00:00")
    situations = [
        situation(K0, nuclear_strikes=2),
        situation(K1, wars=[row], nuclear_strikes=3),
        situation(K2, wars=[war_row(WAR, [NORTH, WEST], [SOUTH])], nuclear_strikes=5),
        situation(K3, nuclear_strikes=6),
    ]
    appeared = war_event(
        "war.appeared",
        K1,
        entities=[NORTH, SOUTH],
        started_on="2032-02-01T00:00:00",
        date="2032-02-01T00:00:00",
        date_basis=DateBasis.RECORD,
    )  # type: ignore[arg-type]
    joined = war_event("war.alliance_changed", K2, entities=[WEST], side="attacking", member=WEST, _parts=("west",))
    ended = war_event("war.disappeared", K3)

    arc = only(built([appeared, joined, ended], situations), "war.arc")

    assert arc.constituents == tuple(sorted(item.id for item in (appeared, joined, ended)))
    assert (arc.status, arc.confidence, arc.significance, arc.open) == (
        EventStatus.OBJECTIVE,
        Confidence.HIGH,
        Significance.MAJOR,
        False,
    )
    assert roles(arc) == [(Role.ACTOR, "nation:20"), (Role.ACTOR, "nation:23"), (Role.TARGET, "nation:21")]
    assert arc.attribute("duration_days") is None
    assert arc.attribute("duration_days_at_most") == 243.0
    assert (arc.start, arc.start_basis) == ("2032-02-01T00:00:00", DateBasis.RECORD)
    assert arc.attribute("nuclear_strikes") == 4
    assert arc.attribute("war") == WAR
    assert describe_event(arc) == "war:70 between Northland (nation:20), Westland (nation:23) and Southland (nation:21)"


def test_a_record_dated_end_gives_the_duration_and_an_open_war_gives_none() -> None:
    row = war_row(WAR, [NORTH], [SOUTH], start_date="2032-02-01T00:00:00")
    appeared = war_event("war.appeared", K1, entities=[NORTH, SOUTH], started_on="2032-02-01T00:00:00")
    ended = replace(war_event("war.disappeared", K2), date="2032-05-01T00:00:00", date_basis=DateBasis.RECORD)

    closed = only(built([appeared, ended], [situation(K0), situation(K1, wars=[row]), situation(K2)]), "war.arc")
    running = only(built([appeared], [situation(K0), situation(K1, wars=[row]), situation(K2, wars=[row])]), "war.arc")

    assert closed.attribute("duration_days") == 90.0
    assert closed.attribute("duration_days_at_most") is None
    assert running.attribute("duration_days") is None
    assert running.attribute("duration_days_at_most") is None


def test_a_war_started_before_the_first_save_starts_at_its_own_start_date() -> None:
    row = war_row(WAR, [NORTH], [SOUTH], start_date="2031-11-15T00:00:00")
    fighting = replace(
        war_event("war.last_fighting_changed", K2, entities=[NORTH, SOUTH]),
        date="2032-05-01T00:00:00",
        date_basis=DateBasis.RECORD,
    )
    situations = [situation(K0, wars=[row]), situation(K1, wars=[row]), situation(K2, wars=[row])]

    arc = only(built([fighting], situations), "war.arc")

    assert arc.attribute("started_on") == "2031-11-15T00:00:00"
    assert (arc.start, arc.start_basis) == ("2031-11-15T00:00:00", DateBasis.RECORD)
    assert (arc.end, arc.end_basis) == ("2032-05-01T00:00:00", DateBasis.RECORD)


def test_a_war_arc_dates_each_side_change_by_its_closing_save() -> None:
    row = war_row(WAR, [NORTH], [SOUTH], start_date="2032-02-01T00:00:00")
    situations = [
        situation(K0),
        situation(K1, wars=[row]),
        situation(K2, wars=[war_row(WAR, [NORTH, WEST], [SOUTH])]),
        situation(K3, wars=[war_row(WAR, [NORTH], [SOUTH])]),
    ]
    appeared = war_event("war.appeared", K1, entities=[NORTH, SOUTH], started_on="2032-02-01T00:00:00")  # type: ignore[arg-type]
    joined = war_event(
        "war.alliance_changed", K2, entities=[WEST], side="attacking", member=WEST, transition="added", _parts=("w",)
    )
    left = war_event(
        "war.alliance_changed", K3, entities=[WEST], side="attacking", member=WEST, transition="removed", _parts=("x",)
    )

    changes = only(built([appeared, joined, left], situations), "war.arc").attribute("side_changes")

    assert isinstance(changes, tuple)
    assert [
        tuple(dict(change.items)[key] for key in ("date", "side", "member", "transition")) for change in changes
    ] == [  # type: ignore[union-attr]
        (K2, "attacking", WEST, "added"),
        (K3, "attacking", WEST, "removed"),
    ]


def test_a_war_arc_leaves_out_what_closed_before_its_start_date() -> None:
    row = war_row(WAR, [NORTH], [SOUTH], start_date="2032-08-01T00:00:00")
    older = [shift(K1, "democracy", NORTH), war_event("war.alliance_changed", K1, entities=[NORTH, SOUTH])]
    fighting = war_event("war.last_fighting_changed", K3, entities=[NORTH, SOUTH])
    situations = [situation(key, wars=[row]) for key in (K0, K1, K2, K3)]

    arc = only(built([*older, fighting], situations), "war.arc")

    assert (arc.start, arc.start_basis) == ("2032-08-01T00:00:00", DateBasis.RECORD)
    assert arc.intervals == (K3,)
    assert shift_ids(arc) == []


def _arc_of(attackers: Sequence[EntityRef], defenders: Sequence[EntityRef], before: SituationReport) -> Event:
    row = war_row(WAR, attackers, defenders, start_date="2032-02-01T00:00:00")
    appeared = war_event("war.appeared", K1, entities=[*attackers, *defenders], started_on="2032-02-01T00:00:00")
    return only(built([appeared], [before, situation(K1, wars=[row])]), "war.arc")


def test_a_multilateral_war_outranks_a_two_state_war_of_the_same_leading_belligerent() -> None:
    before = powers(K0, (NORTH, 30.0), (SOUTH, 10.0), (EAST, 30.0), (WEST, 30.0))

    two = _arc_of([NORTH], [SOUTH], before)
    many = _arc_of([NORTH, EAST], [SOUTH, WEST], before)

    assert two.score < many.score
    assert many.significance_basis is not None
    assert many.significance_basis.entities == (NORTH, EAST, SOUTH, WEST)


def test_a_disputed_reading_or_unknown_final_holding_does_not_establish_conquest() -> None:
    reading, *rest = annexation(K1, NORTH, SOUTH, SOUTH_REGION)
    earlier = situation(K0, nations=[nation_row(SOUTH, gdp=1, regions=1)])
    later = situation(K1, nations=[nation_row(SOUTH, gdp=1, regions=0)])
    ambiguous = replace(reading, attributes=(*reading.attributes, ("ambiguous", True)))
    assert not of_type(built([ambiguous, *rest], [earlier, later]), "nation.conquest")
    assert not of_type(built([reading, *rest], [earlier, situation(K1)]), "nation.conquest")


def test_a_conquest_owns_its_reading_while_the_expansion_and_war_keep_the_gain() -> None:
    sides = war_row(WAR, [NORTH], [SOUTH, EAST])
    situations = [
        situation(key, wars=[sides], nations=[nation_row(SOUTH, gdp=1, regions=int(key == K0))]) for key in (K0, K1, K2)
    ]
    first = annexation(K1, NORTH, SOUTH, SOUTH_REGION)
    second = annexation(K2, NORTH, EAST, EAST_REGION)
    appeared = war_event("war.appeared", K1, entities=[NORTH, SOUTH], started_on="2032-02-01T00:00:00")
    events = built([appeared, *first, *second], situations)
    conquest = only(events, "nation.conquest")
    assert conquest.constituents == (first[0].id,)
    assert conquest.confidence == first[0].confidence
    expansion = only(events, "nation.expansion")
    assert conquest.id in expansion.constituents
    assert expansion.attribute("mode") == "annexation"
    assert expansion.attribute("regions") == (EAST_REGION, SOUTH_REGION)
    arc = only(events, "war.arc")
    assert arc.constituents == (appeared.id,)
    assert arc.attribute("regions_transferred") == (EAST_REGION, SOUTH_REGION)


def test_two_expansions_keep_their_own_gains_and_leave_the_partition_together() -> None:
    situations = [
        situation(key, nations=[nation_row(SOUTH, gdp=1, regions=2 if key == K0 else 0)]) for key in (K0, K1, K2)
    ]
    north = annexation(K1, NORTH, SOUTH, SOUTH_REGION)
    west = annexation(K1, WEST, SOUTH, EAST_REGION, confidence=Confidence.LOW)
    other = ref(EntityDomain.REGION, "43")
    events = built(
        [
            *north[:2],
            *west[:2],
            territory("nation.territory_lost", K1, SOUTH, [NORTH, WEST], [SOUTH_REGION, EAST_REGION]),
            *annexation(K2, NORTH, EAST, NORTH_REGION),
            *annexation(K2, WEST, NORTH, other),
        ],
        situations,
    )
    conquest = only(events, "nation.conquest")
    assert set(conquest.constituents) == {north[0].id, west[0].id}
    assert conquest.confidence == Confidence.LOW
    expansions = of_type(events, "nation.expansion")
    assert {event.entities[0]: set(refs_attribute(event, "regions")) for event in expansions} == {
        NORTH: {SOUTH_REGION, NORTH_REGION},
        WEST: {EAST_REGION, other},
    }
    for expansion in expansions:
        assert conquest.id not in expansion.constituents
        assert expansion.attribute("mode") == "annexation"
        assert SOUTH in refs_attribute(expansion, "losers")


def test_annexations_between_belligerents_join_the_arc_and_an_expansion_is_read_not_cited() -> None:
    sides = war_row(WAR, [NORTH], [SOUTH, EAST])
    situations = [situation(key, wars=[sides]) for key in (K0, K1, K2)]
    first = annexation(K1, NORTH, SOUTH, SOUTH_REGION)
    second = annexation(K2, NORTH, EAST, EAST_REGION)
    unrelated = annexation(K2, WEST, SOUTH, ref(EntityDomain.REGION, "43"))
    appeared = war_event("war.appeared", K1, entities=[NORTH, SOUTH], started_on="2032-02-01T00:00:00")

    events = built([appeared, *first, *second, *unrelated], situations)
    expansion = only(of_type(events, "nation.expansion"), "nation.expansion")
    arc = only(events, "war.arc")

    assert expansion.attribute("mode") == "annexation"
    assert arc.constituents == (appeared.id,)
    assert arc.attribute("regions_transferred") == (EAST_REGION, SOUTH_REGION)

    alone = built([appeared, *first], situations)
    assert set(only(alone, "war.arc").constituents) == {appeared.id, first[0].id}


def test_a_war_that_ends_while_an_overlapping_expansion_is_open_keeps_its_own_span() -> None:
    row = war_row(WAR, [NORTH], [SOUTH], start_date="2032-02-01T00:00:00")
    situations = [situation(K0), situation(K1, wars=[row]), situation(K2), situation(K3)]
    appeared = war_event("war.appeared", K1, entities=[NORTH, SOUTH], started_on="2032-02-01T00:00:00")
    ended = war_event("war.disappeared", K2)
    held = annexation(K1, NORTH, SOUTH, SOUTH_REGION)
    later = annexation(K3, NORTH, EAST, EAST_REGION)

    events = built([appeared, ended, *held, *later], situations)
    expansion = only(of_type(events, "nation.expansion"), "nation.expansion")
    arc = only(events, "war.arc")

    assert expansion.open and expansion.id not in arc.constituents
    assert not arc.open
    assert K3 not in arc.intervals
    assert arc.attribute("regions_transferred") == (SOUTH_REGION,)


def test_two_wars_sharing_an_expansion_each_list_only_the_regions_between_their_own_sides() -> None:
    other = war("71")
    first_row = war_row(WAR, [NORTH], [SOUTH], start_date="2032-02-01T00:00:00")
    second_row = war_row(other, [NORTH], [EAST], start_date="2032-02-01T00:00:00")
    situations = [situation(K0), *(situation(key, wars=[first_row, second_row]) for key in (K1, K2, K3))]
    south_gain = annexation(K1, NORTH, SOUTH, SOUTH_REGION)
    east_gain = annexation(K2, NORTH, EAST, EAST_REGION)
    stranger = annexation(K3, NORTH, WEST, ref(EntityDomain.REGION, "43"))
    appeared = [
        war_event("war.appeared", K1, entities=[NORTH, SOUTH], started_on="2032-02-01T00:00:00"),
        replace(
            war_event("war.appeared", K1, entities=[NORTH, EAST], started_on="2032-02-01T00:00:00"),
            entities=(other, NORTH, EAST),
            id=event("war.appeared", K1, other, entities=[NORTH, EAST]).id,
        ),
    ]

    events = built([*appeared, *south_gain, *east_gain, *stranger], situations)
    arcs = {item.attribute("war"): item for item in of_type(events, "war.arc")}

    assert only(of_type(events, "nation.expansion"), "nation.expansion").id not in arcs[WAR].constituents
    assert arcs[WAR].attribute("regions_transferred") == (SOUTH_REGION,)
    assert arcs[other].attribute("regions_transferred") == (EAST_REGION,)


def test_a_war_standing_before_a_held_annexations_date_does_not_list_its_regions() -> None:
    row = war_row(WAR, [NORTH], [SOUTH, EAST], start_date="2032-02-01T00:00:00")
    situations = [situation(K0), *(situation(key, wars=[row]) for key in (K1, K2))]
    appeared = war_event("war.appeared", K1, entities=[NORTH, SOUTH], started_on="2032-02-01T00:00:00")
    fighting = war_event("war.last_fighting_changed", K2, entities=[NORTH, SOUTH])
    first = annexation(K1, NORTH, SOUTH, SOUTH_REGION)
    second = annexation(K2, NORTH, EAST, EAST_REGION)

    arc = only(built([appeared, fighting, *first, *second], situations), "war.arc")

    standings = {standing.interval: dict(standing.attributes) for standing in arc.standings}
    assert standings[K1]["regions_transferred"] == (SOUTH_REGION,)
    assert arc.attribute("regions_transferred") == (EAST_REGION, SOUTH_REGION)


def test_a_war_arcs_standing_names_only_the_belligerents_regions_and_strikes_of_its_save() -> None:
    early = war_row(WAR, [NORTH], [SOUTH], start_date="2032-02-01T00:00:00")
    later = war_row(WAR, [NORTH, WEST], [SOUTH, EAST], start_date="2032-02-01T00:00:00")
    situations = [
        situation(K0, nuclear_strikes=2),
        situation(K1, wars=[early], nuclear_strikes=3),
        situation(K2, wars=[later], nuclear_strikes=7),
        situation(K3, nuclear_strikes=8),
    ]
    appeared = war_event(
        "war.appeared",
        K1,
        entities=[NORTH, SOUTH],
        started_on="2032-02-01T00:00:00",
        date="2032-02-01T00:00:00",
        date_basis=DateBasis.RECORD,
    )  # type: ignore[arg-type]
    joined = war_event("war.alliance_changed", K2, entities=[WEST], side="attacking", member=WEST, _parts=("west",))
    ended = replace(war_event("war.disappeared", K3), date="2032-05-01T00:00:00", date_basis=DateBasis.RECORD)
    first = annexation(K1, NORTH, SOUTH, SOUTH_REGION)
    second = annexation(K2, NORTH, EAST, EAST_REGION)

    arc = only(built([appeared, joined, ended, *first, *second], situations), "war.arc")

    # The whole war has everything, and an end.
    assert arc.attribute("duration_days") == 90.0
    assert set(arc.attribute("regions_transferred")) == {SOUTH_REGION, EAST_REGION}  # type: ignore[arg-type]
    assert set(arc.attribute("attackers")) == {NORTH, WEST} and EAST in arc.attribute("defenders")  # type: ignore[operator]
    standings = {standing.interval: dict(standing.attributes) for standing in arc.standings}
    assert list(standings) == [K1, K2]
    # At K1 the war has a single belligerent per side, one annexation and the strikes of its own save.
    early_told = standings[K1]
    assert early_told["regions_transferred"] == (SOUTH_REGION,)
    assert early_told["attackers"] == (NORTH,) and early_told["defenders"] == (SOUTH,)
    assert early_told["nuclear_strikes"] < arc.attribute("nuclear_strikes")  # type: ignore[operator]
    assert WEST not in [ref for _, ref in arc.standings[0].roles] and arc.standings[0].open
    # At K2 it has widened, yet it has not ended: no standing has a duration.
    assert set(standings[K2]["attackers"]) == {NORTH, WEST}  # type: ignore[arg-type]
    assert all(told["duration_days"] is None and told["duration_days_at_most"] is None for told in standings.values())


# --- federation.lifecycle ----------------------------------------------------------------------------------------


def federation_event(raw_type: str, key: str, member: EntityRef | None = None, transition: str = "added") -> Event:
    kind = DECLARED_KINDS[raw_type]
    values = kind_attributes(
        kind,
        **({"member": member, "transition": transition} if member is not None else {}),
        **{name: Unknown() for name in sorted(kind.required - ({"member", "transition"} if member else set()))},
    )
    parts = (str(member.entity_id), transition) if member is not None else ()
    return event(raw_type, key, UNION, *parts, entities=[member] if member else [], attributes=values,
                 significance=Significance.MAJOR)  # fmt: skip


def test_a_federation_lifecycle_lists_its_member_timeline_and_is_objective() -> None:
    situations = [
        situation(K0, federations=[federation_row(UNION, [NORTH])]),
        situation(K1, federations=[federation_row(UNION, [NORTH, SOUTH])]),
        situation(K2, federations=[federation_row(UNION, [SOUTH])]),
    ]
    added = federation_event("federation.members_changed", K1, SOUTH)
    removed = federation_event("federation.members_changed", K2, NORTH, "removed")

    lifecycle = only(built([added, removed, shift(K2, "GDP", SOUTH)], situations), "federation.lifecycle")

    assert (lifecycle.status, lifecycle.significance, lifecycle.open) == (
        EventStatus.OBJECTIVE,
        Significance.MAJOR,
        True,
    )
    assert lifecycle.attribute("members_initial") == (NORTH,)
    assert lifecycle.attribute("members_final") == (SOUTH,)
    assert [dict(change.items)["transition"] for change in lifecycle.attribute("member_changes")] == [
        "added",
        "removed",
    ]  # type: ignore[union-attr]
    assert len(shift_ids(lifecycle)) == 1
    assert describe_event(lifecycle) == (
        "Union (federation:60) members: net +Southland (nation:21), -Northland (nation:20); "
        "[Northland (nation:20)] -> [Southland (nation:21)] (2 member changes)"
    )


def test_a_federation_lifecycle_gives_every_member_it_ever_had_a_side_role() -> None:
    # Forms with two members, gains a third and dissolves: all three hold its side, beside the federation as actor.
    situations = [
        situation(K0),
        situation(K1, federations=[federation_row(UNION, [NORTH, SOUTH])]),
        situation(K2, federations=[federation_row(UNION, [NORTH, SOUTH, EAST])]),
        situation(K3),
    ]
    stream = [
        federation_event("federation.appeared", K1),
        federation_event("federation.members_changed", K2, EAST),
        federation_event("federation.disappeared", K3),
    ]

    lifecycle = only(built(stream, situations), "federation.lifecycle")

    assert roles(lifecycle) == [
        (Role.ACTOR, str(UNION.entity_id)),
        (Role.SIDE, "nation:20"),
        (Role.SIDE, "nation:21"),
        (Role.SIDE, "nation:22"),
    ]


def test_a_federation_lifecycle_standing_takes_the_members_listed_at_its_save() -> None:
    situations = [
        situation(K0, federations=[federation_row(UNION, [NORTH])]),
        situation(K1, federations=[federation_row(UNION, [NORTH])]),
        situation(K2, federations=[federation_row(UNION, [NORTH, SOUTH])]),
    ]
    renamed = federation_event("federation.renamed", K1)
    joined = federation_event("federation.members_changed", K2, SOUTH)

    lifecycle = only(built([renamed, joined], situations), "federation.lifecycle")

    assert lifecycle.attribute("members_final") == (NORTH, SOUTH)
    [standing] = lifecycle.standings
    assert standing.interval == K1
    attributes = dict(standing.attributes)
    assert attributes["members_final"] == (NORTH,)
    assert attributes["member_changes"] == ()
    assert standing.open


def test_a_federation_lifecycle_scales_with_every_nation_that_was_a_member() -> None:
    situations = [
        powers(K0, (NORTH, 100.0), (SOUTH, 50.0), federations=[federation_row(UNION, [NORTH])]),
        powers(K1, federations=[federation_row(UNION, [NORTH, SOUTH])]),
    ]

    lifecycle = only(
        built([federation_event("federation.members_changed", K1, SOUTH)], situations), "federation.lifecycle"
    )

    assert lifecycle.significance_basis is not None
    assert lifecycle.significance_basis.entities == (
        NORTH,
        SOUTH,
    ) and lifecycle.significance_basis.share == pytest.approx(0.15)
    assert lifecycle.score > Significance.MAJOR.base


def test_a_federation_lifecycle_attaches_a_members_shifts_only_from_its_membership() -> None:
    situations = [
        situation(K0, federations=[federation_row(UNION, [NORTH])]),
        situation(K1, federations=[federation_row(UNION, [NORTH])]),
        situation(K2, federations=[federation_row(UNION, [NORTH, SOUTH])]),
        situation(K3, federations=[federation_row(UNION, [NORTH])]),
    ]
    joined = federation_event("federation.members_changed", K2, SOUTH)
    left = federation_event("federation.members_changed", K3, SOUTH, "removed")
    stream = [joined, left, shift(K1, "GDP", SOUTH), shift(K2, "GDP", SOUTH), shift(K3, "GDP", SOUTH)]

    lifecycle = only(built(stream, situations), "federation.lifecycle")

    (entry,) = lifecycle.attribute("metric_shifts")  # type: ignore[misc]
    assert dict(entry.items)["events"] == (stream[3].id, stream[4].id)  # the K1 shift predates the membership
    assert dict(entry.items)["not_before"] == K1


def test_a_federation_lifecycle_leaves_out_shifts_from_before_a_member_joined() -> None:
    situations = [
        situation(K0, federations=[federation_row(UNION, [NORTH])]),
        situation(K1, federations=[federation_row(UNION, [NORTH])]),
        situation(K2, federations=[federation_row(UNION, [NORTH, SOUTH])]),
        situation(K3, federations=[federation_row(UNION, [NORTH, SOUTH])]),
    ]
    joined = federation_event("federation.members_changed", K2, SOUTH)
    renamed = [federation_event("federation.renamed", K1), federation_event("federation.renamed", K3)]
    early, late = shift(K1, "GDP", SOUTH), shift(K3, "GDP", SOUTH)

    lifecycle = only(built([joined, *renamed, early, late], situations), "federation.lifecycle")

    assert shift_ids(lifecycle) == [late.id]


def test_a_federation_without_its_anchor_is_no_lifecycle() -> None:
    added = federation_event("federation.members_changed", K2, SOUTH)
    situations = [situation(K0), situation(K1, federations=[UNION]), situation(K2, federations=[UNION])]

    assert of_type(built([added], situations), "federation.lifecycle") == []
    appeared = federation_event("federation.appeared", K1)
    assert len(of_type(built([appeared, added], situations), "federation.lifecycle")) == 1


# --- nation.expansion and nation.cession -------------------------------------------------------------------------


def test_one_gain_is_no_expansion_and_its_territory_aggregate_does_not_count_twice() -> None:
    events = built(annexation(K1, NORTH, SOUTH, SOUTH_REGION), plain(K0, K1))

    assert of_type(events, "nation.expansion") == []


def test_gains_chained_within_the_gap_are_one_expansion_with_cessions_nested() -> None:
    situations = plain(K0, K1, K2, K3)
    ceded = transfer(K1, NORTH, SOUTH, SOUTH_REGION)
    taken = annexation(K2, NORTH, EAST, EAST_REGION)
    gone = event("nation.disappeared", K2, EAST, significance=Significance.CAMPAIGN_DEFINING)

    events = built([*ceded, *taken, gone], situations)
    cession = only(events, "nation.cession")
    expansion = only(events, "nation.expansion")

    assert set(expansion.constituents) == {cession.id, taken[0].id, taken[1].id, gone.id}
    assert expansion.attribute("mode") == "mixed"
    assert expansion.attribute("losers") == (SOUTH, EAST)
    assert expansion.attribute("regions") == (EAST_REGION, SOUTH_REGION)
    assert (expansion.status, expansion.significance) == (EventStatus.INFERRED, Significance.CAMPAIGN_DEFINING)
    assert expansion.open
    # Interval midpoints: K1's and K2's gains are 91 days apart, K1's and K3's 181.5; K2's to the last save is 137.5.
    short = GeopoliticsSettings(expansion_gap_days=91)
    assert not only(built([*ceded, *taken], situations, short), "nation.expansion").open  # the last save is too late
    far = [*ceded, *annexation(K3, NORTH, EAST, EAST_REGION)]
    assert of_type(built(far, situations, short), "nation.expansion") == []
    assert describe_event(expansion) == (
        "Northland (nation:20) expanded over Southland (nation:21), Eastland (nation:22): 2 regions (mixed)"
    )


@pytest.mark.parametrize(("days", "is_open"), [(140, True), (120, False)])
def test_an_expansion_is_open_while_the_gap_from_its_latest_midpoint_reaches_the_last_save(
    days: int, is_open: bool
) -> None:
    # K2's gain stands at its interval's midpoint, 137.5 days before the last save at K3, though K2 is 92 days before.
    stream = [*transfer(K1, NORTH, SOUTH, SOUTH_REGION), *annexation(K2, NORTH, EAST, EAST_REGION)]
    settings = GeopoliticsSettings(expansion_gap_days=days)
    assert only(built(stream, plain(K0, K1, K2, K3), settings), "nation.expansion").open is is_open


def dated_conquest(key: str, gainer: EntityRef, loser: EntityRef, region: EntityRef, date: str) -> list[Event]:
    """An annexation that cites a conquest notification recorded on ``date``."""
    note = event(
        "notification.LogArmyConquersNation",
        key,
        region,
        date=date,
        date_basis=DateBasis.RECORD,
    )
    reading, *rest = annexation(key, gainer, loser, region)
    return [replace(reading, constituents=(note.id,)), *rest, note]


def test_an_expansion_and_a_war_arc_date_each_annexation_a_conquest_notification_dates() -> None:
    sides = war_row(WAR, [NORTH], [SOUTH, EAST])
    situations = [situation(key, wars=[sides]) for key in (K0, K1, K2)]
    stream = [
        *dated_conquest(K1, NORTH, SOUTH, SOUTH_REGION, "2032-03-09T00:00:00"),
        *annexation(K2, NORTH, EAST, EAST_REGION),
        war_event("war.appeared", K1, entities=[NORTH, SOUTH], started_on="2032-02-01T00:00:00"),
    ]

    events = built(stream, situations)

    for item in (only(events, "nation.expansion"), only(events, "war.arc")):
        [conquest] = item.attribute("conquered_on")  # type: ignore[misc]
        assert dict(conquest.items) == {"nation": SOUTH, "date": "2032-03-09T00:00:00"}  # type: ignore[union-attr]


def test_an_expansion_of_medium_gains_is_medium_and_inferred() -> None:
    stream = [*annexation(K1, NORTH, SOUTH, SOUTH_REGION), *annexation(K2, NORTH, EAST, EAST_REGION)]

    expansion = only(built(stream, plain(K0, K1, K2, K3)), "nation.expansion")

    assert (expansion.confidence, expansion.status) == (Confidence.MEDIUM, EventStatus.INFERRED)


def test_an_expansion_citing_a_low_gain_stays_low() -> None:
    stream = [
        *annexation(K1, NORTH, SOUTH, SOUTH_REGION),
        *annexation(K2, NORTH, EAST, EAST_REGION, confidence=Confidence.LOW),
    ]

    expansion = only(built(stream, plain(K0, K1, K2, K3)), "nation.expansion")

    assert (expansion.confidence, expansion.status) == (Confidence.LOW, EventStatus.INFERRED)


def test_an_expansion_scales_with_the_population_share_of_every_region_it_gained() -> None:
    populations = [(SOUTH_REGION, 30.0), (EAST_REGION, 70.0), (NORTH_REGION, 900.0)]
    stream = [*transfer(K1, NORTH, SOUTH, SOUTH_REGION), *annexation(K2, NORTH, EAST, EAST_REGION)]

    expansion = only(built(stream, plain(K0, K1, K2, K3), regions=populations), "nation.expansion")

    basis = expansion.significance_basis
    assert basis is not None
    assert (basis.measure, basis.share, basis.entities) == (
        Measure.POPULATION,
        pytest.approx(0.1),
        (EAST_REGION, SOUTH_REGION),
    )


def test_a_cession_is_a_transfer_no_reading_or_war_explains_with_allies_as_context() -> None:
    before = situation(
        K0,
        nations=[nation_row(NORTH, federation=UNION, allies=[SOUTH]), nation_row(SOUTH, federation=UNION)],
    )
    stream = transfer(K1, SOUTH, NORTH, SOUTH_REGION)

    cession = only(built(stream, [before, situation(K1)]), "nation.cession")

    assert roles(cession) == [(Role.ACTOR, "nation:20"), (Role.BENEFICIARY, "nation:21"), (Role.LOCATION, "region:42")]
    assert (cession.attribute("allied"), cession.attribute("shared_federation")) == (True, UNION)
    assert (cession.confidence, cession.significance, cession.open) == (Confidence.MEDIUM, Significance.MINOR, False)
    assert describe_event(cession) == "Northland (nation:20) ceded 1 region to Southland (nation:21)"


def test_a_cession_scales_with_the_weight_of_the_regions_it_moved() -> None:
    populations = [(SOUTH_REGION, 50.0), (NORTH_REGION, 950.0)]

    cession = only(
        built(transfer(K1, SOUTH, NORTH, SOUTH_REGION), plain(K0, K1), regions=populations), "nation.cession"
    )

    basis = cession.significance_basis
    assert basis is not None
    assert (basis.measure, basis.share, basis.entities) == (
        Measure.REGION_WEIGHT,
        pytest.approx(0.14),  # a twentieth of the people and of the GDP, one of the two regions
        (SOUTH_REGION,),
    )
    assert cession.score > Significance.MAJOR.base


def test_no_cession_with_a_reading_a_war_between_the_two_or_an_unmatched_loss() -> None:
    at_war = [situation(K0, wars=[war_row(WAR, [SOUTH], [NORTH])]), situation(K1)]
    unmatched = [
        territory("nation.territory_gained", K1, SOUTH, [NORTH], [SOUTH_REGION]),
        territory("nation.territory_lost", K1, NORTH, [EAST], [SOUTH_REGION]),
    ]

    assert of_type(built(annexation(K1, SOUTH, NORTH, SOUTH_REGION), plain(K0, K1)), "nation.cession") == []
    assert of_type(built(transfer(K1, SOUTH, NORTH, SOUTH_REGION), at_war), "nation.cession") == []
    assert of_type(built(unmatched, plain(K0, K1)), "nation.cession") == []


# --- nation.merger -----------------------------------------------------------------------------------------------


def merged(key: str, gainer: EntityRef, absorbed: EntityRef, region: EntityRef) -> list[Event]:
    """A unification with the territory aggregates of the absorbed nation's one region."""
    return [
        unification(key, gainer, absorbed, not_before=PREVIOUS[key], unifier=RESISTANCE),
        *transfer(key, gainer, absorbed, region),
    ]


def late(key: str, gainer: EntityRef, absorbed: EntityRef, signal: str, unifier: EntityRef | None) -> Event:
    """A unification read from the absorption itself, one per absorbed nation, as the reconstruction emits it."""
    reading = unification(key, gainer, absorbed, not_before=PREVIOUS[key], unifier=unifier)
    return replace(
        reading,
        id=reading.id.replace(f"{gainer.entity_id}@", f"{gainer.entity_id}/{absorbed.entity_id}@"),
        attributes=(*reading.attributes, ("signals", (signal,))),
        confidence=Confidence.LOW,
    )


def test_a_nation_absorbed_without_a_war_reads_as_absorbed_not_as_a_cession() -> None:
    reading = late(K1, NORTH, SOUTH, "holder_at_merger", RESISTANCE)
    territories = transfer(K1, NORTH, SOUTH, SOUTH_REGION)

    events = built([reading, *territories], plain(K0, K1))

    merger = only(events, "nation.merger")
    assert set(merger.constituents) == {reading.id, *(item.id for item in territories)}
    assert merger.attribute("unifying_faction") == RESISTANCE
    assert of_type(events, "nation.cession") == []


def gains_from_both(reading: Sequence[Event]) -> list[Event]:
    """``reading`` with North's one gained aggregate taking South's region and East's."""
    return [
        *reading,
        territory("nation.territory_gained", K1, NORTH, [SOUTH, EAST], [SOUTH_REGION, EAST_REGION]),
        territory("nation.territory_lost", K1, SOUTH, [NORTH], [SOUTH_REGION]),
        territory("nation.territory_lost", K1, EAST, [NORTH], [EAST_REGION]),
    ]


def test_one_gainers_unifications_of_an_interval_are_one_merger_led_by_the_earlier_saves_reading() -> None:
    published = unification(K1, NORTH, SOUTH, not_before=K0, unifier=RESISTANCE)
    absorbed = late(K1, NORTH, EAST, "merge_log", SERVANTS)
    stream = gains_from_both([absorbed, published])

    events = built(stream, plain(K0, K1))

    merger = only(events, "nation.merger")
    assert set(merger.constituents) == {item.id for item in stream}
    assert {ref.entity_id for ref in refs_attribute(merger, "absorbed")} == {SOUTH.entity_id, EAST.entity_id}
    assert merger.attribute("unifying_faction") == RESISTANCE
    bases = merger.attribute("bases")
    assert isinstance(bases, tuple) and len(bases) == 2
    assert of_type(events, "nation.cession") == []


def test_a_reading_leaves_the_gainers_other_transfers_of_the_interval_to_be_cessions() -> None:
    reading, *_ = annexation(K1, NORTH, SOUTH, SOUTH_REGION)
    stream = gains_from_both([reading])

    events = built(stream, plain(K0, K1))

    cession = only(events, "nation.cession")
    assert roles(cession) == [(Role.ACTOR, "nation:22"), (Role.BENEFICIARY, "nation:20"), (Role.LOCATION, "region:41")]
    assert set(cession.constituents) == {stream[1].id, stream[3].id}


def test_a_merging_nations_gain_from_a_nation_outside_the_merger_is_a_cession_citing_only_that_loss() -> None:
    stream = gains_from_both([unification(K1, NORTH, SOUTH, not_before=K0, unifier=RESISTANCE)])
    gained, east_lost = stream[1], stream[3]

    events = built(stream, plain(K0, K1))

    assert gained.id in only(events, "nation.merger").constituents
    cession = only(events, "nation.cession")
    assert roles(cession) == [(Role.ACTOR, "nation:22"), (Role.BENEFICIARY, "nation:20"), (Role.LOCATION, "region:41")]
    assert cession.constituents == (east_lost.id,)


def test_a_merger_carries_the_absorbed_nations_losses_and_both_nations_changes() -> None:
    reading = merged(K1, NORTH, SOUTH, SOUTH_REGION)
    lost_executive = control(K1, "executive", RESISTANCE, None, subject=SOUTH)
    gone_point = event("control_point.disappeared", K1, POINT, entities=[SOUTH, RESISTANCE])
    alliance = event("nation.relation_changed", K1, EAST, "allies", entities=[SOUTH])
    fallen = event("nation.rank_changed", K1, SOUTH, "GDP", attributes=(("metric", "GDP"),))
    renamed = event("nation.renamed", K1, NORTH, attributes=(("before", "Northland"), ("after", "Union")))
    arsenal = shift(K1, "numNuclearWeapons", SOUTH, 2.0, 0.0)
    unrelated = [
        event("nation.rank_changed", K1, NORTH, "GDP", attributes=(("metric", "GDP"),)),
        event("nation.rank_changed", K2, SOUTH, "GDP", attributes=(("metric", "GDP"),)),
    ]
    stream = [*reading, lost_executive, gone_point, alliance, fallen, renamed, arsenal, *unrelated]

    events = built(stream, plain(K0, K1, K2))
    merger = only(events, "nation.merger")

    assert roles(merger) == [(Role.ACTOR, "nation:20"), (Role.TARGET, "nation:21"), (Role.LOCATION, "region:42")]
    assert set(merger.constituents) == {
        *(item.id for item in reading),
        lost_executive.id,
        gone_point.id,
        alliance.id,
        fallen.id,
        renamed.id,
        arsenal.id,
    }
    assert merger.attribute("absorbed") == (SOUTH,) and merger.attribute("regions") == (SOUTH_REGION,)
    assert merger.attribute("unifying_faction") == RESISTANCE
    assert shift_ids(merger) == [arsenal.id]
    assert (merger.significance, merger.open) == (Significance.MAJOR, False)
    assert of_type(events, "nation.cession") == [] and of_type(events, "faction.takeover") == []
    assert describe_event(merger) == (
        "Northland (nation:20) absorbed Southland (nation:21) by unification under Resistance (faction:15)"
    )


def test_a_cession_by_the_absorbing_nation_to_a_third_nation_is_not_part_of_its_merger() -> None:
    reading = merged(K1, NORTH, SOUTH, SOUTH_REGION)
    ceded = transfer(K1, EAST, NORTH, NORTH_REGION)
    events = built([*reading, *ceded], plain(K0, K1))

    merger, cession = only(events, "nation.merger"), only(events, "nation.cession")

    assert set(merger.constituents) == {item.id for item in reading}
    assert set(cession.constituents) == {item.id for item in ceded}
    assert roles(cession) == [(Role.ACTOR, "nation:20"), (Role.BENEFICIARY, "nation:22"), (Role.LOCATION, "region:40")]


def test_an_absorbed_nations_regions_that_went_to_a_third_nation_are_a_cession_citing_only_that_gain() -> None:
    reading = unification(K1, NORTH, SOUTH, not_before=PREVIOUS[K1], unifier=RESISTANCE)
    territories = [
        territory("nation.territory_gained", K1, NORTH, [SOUTH], [SOUTH_REGION]),
        territory("nation.territory_lost", K1, SOUTH, [NORTH, EAST], [SOUTH_REGION, EAST_REGION]),
    ]
    third = territory("nation.territory_gained", K1, EAST, [SOUTH], [EAST_REGION])

    events = built([reading, *territories, third], plain(K0, K1))

    assert set(only(events, "nation.merger").constituents) == {reading.id, *(item.id for item in territories)}
    cession = only(events, "nation.cession")
    assert cession.entities[:2] == (SOUTH, EAST)
    assert cession.constituents == (third.id,)


def test_absorbing_a_micro_state_ranks_below_absorbing_a_great_power_and_is_not_campaign_defining() -> None:
    def merger(weight: float) -> Event:
        situations = [powers(K0, (NORTH, 100.0), (SOUTH, weight)), powers(K1)]
        return only(built(merged(K1, NORTH, SOUTH, SOUTH_REGION), situations), "nation.merger")

    micro, great = merger(0.1), merger(400.0)

    assert micro.significance_basis is not None and micro.significance_basis.entities == (SOUTH,)
    assert micro.significance is not Significance.CAMPAIGN_DEFINING
    assert great.significance is Significance.CAMPAIGN_DEFINING and great.score > micro.score


def test_the_absorbing_nations_own_armies_stay_out_of_its_merger_and_build_up() -> None:
    reading = unification(K1, NORTH, SOUTH, not_before=K0, unifier=RESISTANCE)
    raised = event(
        "army.appeared", K1, NORTH, "raised", attributes=(("home_nation", NORTH), ("deployment_type", "Standard"))
    )
    situations = [
        situation(K0, nations=[nation_row(NORTH, armies=1), nation_row(SOUTH, armies=0)]),
        situation(K1, nations=[nation_row(NORTH, armies=3), nation_row(SOUTH, armies=0)]),
    ]

    events = built([reading, *transfer(K1, NORTH, SOUTH, SOUTH_REGION), raised], situations)

    assert raised.id not in only(events, "nation.merger").constituents
    assert only(events, "nation.military_buildup").constituents == (raised.id,)


def test_a_merger_carries_events_skipped_by_every_rule_that_checks_its_parties() -> None:
    reading = unification(K1, NORTH, SOUTH, not_before=K0, unifier=RESISTANCE)
    armies = [
        event(
            event_type,
            K1,
            home if event_type == "nation.armies_changed" else NORTH,
            event_type,
            attributes=tuple(
                ([("home_nation", home)] if event_type.startswith("army.") else [])
                + ([("deployment_type", "Standard")] if event_type in {"army.appeared", "army.disappeared"} else [])
                + ([("before", "Standard"), ("after", "Naval")] if event_type == "army.deployment_type_changed" else [])
            ),
        )
        for event_type, home in (
            ("nation.armies_changed", SOUTH),
            ("army.appeared", SOUTH),
            ("army.disappeared", SOUTH),
            ("army.deployment_type_changed", SOUTH),
        )
    ]
    naval = event(
        "army.appeared",
        K1,
        NORTH,
        "naval",
        attributes=(("home_nation", SOUTH), ("deployment_type", "Naval")),
    )
    nuclear_shifts = [shift(K1, "numNuclearWeapons", SOUTH, 20.0, 25.0)]
    relations = [
        event(
            "nation.relation_changed",
            K1,
            nation,
            "allies",
            partner.entity_id.key,
            entities=[partner],
            attributes=(("relation", "allies"), ("transition", "added")),
        )
        for nation, partner in ((NORTH, SOUTH), (SOUTH, EAST), (SOUTH, WEST))
    ]
    parent = event("nation.breakaway_parent_changed", K1, SOUTH, entities=[NORTH])
    population = event(
        "nation.population_changed",
        K1,
        SOUTH,
        attributes=(("direction", "drop"), ("before", 100.0), ("after", 50.0), ("relative_change", 0.5)),
    )
    trend = event("nation.pcgdp_trend", K1, SOUTH)
    space = event(
        "nation.space_assets_changed",
        K1,
        SOUTH,
        attributes=(("statistic", "boost"), ("direction", "growth"), ("before", 1.0), ("after", 2.0)),
    )
    space_defences = event(
        "nation.space_assets_changed",
        K1,
        SOUTH,
        "spaceDefences",
        attributes=(("statistic", "spaceDefences"), ("before", 0), ("after", 2)),
    )
    rank = event("nation.rank_changed", K1, SOUTH, "GDP", attributes=(("metric", "GDP"),))
    control_loss = control(K1, "executive", RESISTANCE, None, subject=SOUTH)
    release_anchor = event(
        "nation.independence",
        K2,
        SOUTH,
        entities=[NORTH],
        attributes=(("parents", (NORTH,)), ("released", True), ("releasing_nation", NORTH)),
        status=EventStatus.INFERRED,
        significance=Significance.MAJOR,
    )
    regained_control = control(K2, "executive", None, SERVANTS, subject=SOUTH, cause="Independence")
    carried = [
        *armies,
        naval,
        *nuclear_shifts,
        *relations,
        parent,
        population,
        trend,
        space,
        space_defences,
        rank,
        control_loss,
    ]

    events = built(
        [reading, *carried, release_anchor, regained_control],
        plain(K0, K1, K2),
        GeopoliticsSettings(realignment_min_partners=2),
    )
    merger = only(events, "nation.merger")

    assert {item.id for item in carried} <= set(merger.constituents)
    assert not [
        narrative
        for narrative in events
        if narrative.event_type != "nation.merger" and set(narrative.constituents) & {item.id for item in carried}
    ]


def relation(key: str, nation: EntityRef, partner: EntityRef) -> Event:
    return event(
        "nation.relation_changed",
        key,
        nation,
        "allies",
        partner.entity_id.key,
        entities=[partner],
        attributes=(("relation", "allies"), ("transition", "added")),
    )


def test_a_merger_leaves_the_absorbing_nations_relations_with_third_nations_to_a_realignment() -> None:
    reading = merged(K1, NORTH, SOUTH, SOUTH_REGION)
    third = [relation(K1, NORTH, EAST), relation(K1, NORTH, WEST)]

    events = built([*reading, *third], plain(K0, K1), GeopoliticsSettings(realignment_min_partners=2))

    assert not set(only(events, "nation.merger").constituents) & {item.id for item in third}
    realignment = only(events, "nation.diplomatic_realignment")
    assert realignment.entities[0] == NORTH
    assert set(realignment.constituents) == {item.id for item in third}


def test_the_absorbed_nations_relations_stay_the_mergers_and_it_does_not_realign() -> None:
    reading = merged(K1, NORTH, SOUTH, SOUTH_REGION)
    absorbed = [relation(K1, SOUTH, EAST), relation(K1, NORTH, SOUTH), relation(K1, WEST, SOUTH)]

    events = built([*reading, *absorbed], plain(K0, K1), GeopoliticsSettings(realignment_min_partners=2))

    assert {item.id for item in absorbed} <= set(only(events, "nation.merger").constituents)
    assert of_type(events, "nation.diplomatic_realignment") == []


def test_a_merger_leaves_the_absorbing_nations_own_arsenal_space_assets_and_army_count() -> None:
    reading = merged(K1, NORTH, SOUTH, SOUTH_REGION)
    own = [
        shift(K1, "numNuclearWeapons", NORTH, 20.0, 25.0),
        event(
            "nation.space_assets_changed",
            K1,
            NORTH,
            attributes=(("statistic", "boost"), ("direction", "growth"), ("before", 1.0), ("after", 2.0)),
        ),
        event(
            "nation.space_assets_changed",
            K1,
            NORTH,
            "spaceDefences",
            attributes=(("statistic", "spaceDefences"), ("before", 0), ("after", 2)),
        ),
        event("nation.armies_changed", K1, NORTH),
    ]

    events = built([*reading, *own], plain(K0, K1))

    assert not set(only(events, "nation.merger").constituents) & {item.id for item in own}


def test_an_expansion_of_mergers_is_a_unification_and_a_member_leaving_by_merger_names_its_new_nation() -> None:
    situations = [situation(key, federations=[federation_row(UNION, [NORTH, SOUTH, EAST])]) for key in (K0, K1, K2)]
    left = federation_event("federation.members_changed", K1, SOUTH, "removed")
    stayed = federation_event("federation.members_changed", K2, WEST, "removed")
    stream = [*merged(K1, NORTH, SOUTH, SOUTH_REGION), *merged(K2, NORTH, EAST, EAST_REGION), left, stayed]

    events = built(stream, situations)
    expansion = only(events, "nation.expansion")
    mergers = of_type(events, "nation.merger")

    assert set(expansion.constituents) == {merger.id for merger in mergers} and len(mergers) == 2
    assert expansion.attribute("mode") == "unification"
    assert expansion.attribute("losers") == (SOUTH, EAST)
    changes = only(events, "federation.lifecycle").attribute("member_changes")
    assert [dict(change.items).get("merged_into") for change in changes] == [NORTH, None]  # type: ignore[union-attr]


def unifying_federation(
    *, absorber: EntityRef = NORTH, final: Sequence[EntityRef] = (NORTH, EAST)
) -> tuple[list[SituationReport], list[Event]]:
    """Union [North, South, East]: South leaves at K1 merging into North, and Union dissolves at K2 with ``final``
    listed, East merging into ``absorber``."""
    situations = [
        situation(K0, federations=[federation_row(UNION, [NORTH, SOUTH, EAST])]),
        situation(K1, federations=[federation_row(UNION, list(final))]),
        situation(K2),
    ]
    stream = [
        *merged(K1, NORTH, SOUTH, SOUTH_REGION),
        *merged(K2, absorber, EAST, EAST_REGION),
        federation_event("federation.members_changed", K1, SOUTH, "removed"),
        federation_event("federation.disappeared", K2),
    ]
    return situations, stream


def test_a_federation_ended_by_one_nations_mergers_tells_them_and_no_expansion_repeats_them() -> None:
    situations, stream = unifying_federation()

    events = built(stream, situations)
    lifecycle = only(events, "federation.lifecycle")
    mergers = of_type(events, "nation.merger")

    assert len(mergers) == 2 and {merger.id for merger in mergers} <= set(lifecycle.constituents)
    assert of_type(events, "nation.expansion") == []  # the federation is the one telling of the unification
    sides = {ref.entity_id for role, ref in lifecycle.roles if role is Role.SIDE}
    assert sides == {NORTH.entity_id, SOUTH.entity_id, EAST.entity_id}  # its mergers add no member


def absorptions(events: Sequence[Event]) -> list[tuple[object, object, object]]:
    changes = only(events, "federation.lifecycle").attribute("member_changes")
    return [
        (dict(change.items)["date"], dict(change.items)["nation"], dict(change.items).get("merged_into"))
        for change in changes  # type: ignore[union-attr]
    ]


def test_a_federation_tells_the_members_absorbed_in_the_interval_it_dissolves() -> None:
    situations, stream = unifying_federation()

    changes = only(built(stream, situations), "federation.lifecycle").attribute("member_changes")

    rows = [dict(change.items) for change in changes]  # type: ignore[union-attr]
    assert [(row["nation"], row["transition"], row["merged_into"]) for row in rows] == [
        (SOUTH, "removed", NORTH),
        (EAST, "removed", NORTH),
    ]


def test_a_two_member_federation_dissolving_by_one_member_merging_into_the_other_tells_that_absorption() -> None:
    situations = [
        situation(K0, federations=[federation_row(UNION, [NORTH, EAST])]),
        situation(K1, federations=[federation_row(UNION, [NORTH, EAST])]),
        situation(K2),
    ]
    stream = [*merged(K2, NORTH, EAST, EAST_REGION), federation_event("federation.disappeared", K2)]

    events = built(stream, situations)

    assert [(nation, merged_into) for _, nation, merged_into in absorptions(events)] == [(EAST, NORTH)]


def test_a_member_still_in_the_federation_at_dissolution_that_did_not_merge_gets_no_change() -> None:
    situations, stream = unifying_federation(final=(NORTH, EAST, WEST))

    assert [nation for _, nation, _ in absorptions(built(stream, situations))] == [SOUTH, EAST]


def test_an_open_federation_tells_no_dissolution_absorption() -> None:
    situations, stream = unifying_federation()
    situations[-1] = situation(K2, federations=[federation_row(UNION, [NORTH])])
    still_open = [item for item in stream if item.event_type != "federation.disappeared"]

    assert [nation for _, nation, _ in absorptions(built(still_open, situations))] == [SOUTH]


def test_a_member_removed_in_the_dissolution_interval_is_not_listed_twice() -> None:
    situations, stream = unifying_federation()
    stream.append(federation_event("federation.members_changed", K2, EAST, "removed"))

    assert [nation for _, nation, _ in absorptions(built(stream, situations))] == [SOUTH, EAST]


def tells_no_merger(events: Sequence[Event]) -> bool:
    lifecycle = only(events, "federation.lifecycle")
    return not set(lifecycle.constituents) & {merger.id for merger in of_type(events, "nation.merger")}


def test_a_federation_keeps_only_its_own_story_unless_every_member_merged_into_one_nation() -> None:
    # East is absorbed by West, not North; then West stays listed at dissolution without merging.
    for situations, stream in (
        unifying_federation(absorber=WEST),
        unifying_federation(final=(NORTH, EAST, WEST)),
    ):
        assert tells_no_merger(built(stream, situations))


def test_a_federation_a_member_left_without_merging_keeps_only_its_own_story() -> None:
    situations, stream = unifying_federation()
    left = [item for item in stream if item.event_type != "nation.unification" or K1 not in item.id]

    assert tells_no_merger(built(left, situations))


def test_a_member_joining_after_the_last_listing_and_not_merging_keeps_the_federations_own_story() -> None:
    situations, stream = unifying_federation()

    assert tells_no_merger(built([*stream, federation_event("federation.members_changed", K2, WEST)], situations))


def test_an_open_federation_keeps_only_its_own_story() -> None:
    situations, stream = unifying_federation()
    situations[-1] = situation(K2, federations=[federation_row(UNION, [NORTH])])
    still_open = [item for item in stream if item.event_type != "federation.disappeared"]

    events = built(still_open, situations)

    assert tells_no_merger(events)
    assert len(of_type(events, "nation.merger")) == 2


def test_an_expansion_holds_a_federation_that_told_its_mergers_in_place_of_them() -> None:
    situations, stream = unifying_federation()
    situations.append(situation(K3))
    later = [*merged(K3, NORTH, WEST, NORTH_REGION)]

    events = built([*stream, *later], situations)
    lifecycle = only(events, "federation.lifecycle")
    expansion = only(events, "nation.expansion")
    alone = next(merger for merger in of_type(events, "nation.merger") if merger.id not in lifecycle.constituents)

    assert set(expansion.constituents) >= {lifecycle.id, alone.id}
    assert not set(expansion.constituents) & set(lifecycle.constituents)
    assert expansion.attribute("mode") == "unification"
    assert expansion.attribute("losers") == (SOUTH, EAST, WEST)
    assert set(refs_attribute(expansion, "regions")) == {SOUTH_REGION, EAST_REGION, NORTH_REGION}


@pytest.mark.parametrize(("days", "expanded"), [(92, True), (91, False)])
def test_an_expansion_measures_a_federation_it_holds_by_the_federations_constituents(days: int, expanded: bool) -> None:
    # The federation's constituents end in the K1-K2 interval (midpoint 2032-05-16T12:00), 91.5 days before the later
    # merger's midpoint; the federation's own end, K2, is only 46 days before it.
    situations, stream = unifying_federation()
    situations.append(situation(K3))
    later = [*merged(K3, NORTH, WEST, NORTH_REGION)]

    events = built([*stream, *later], situations, GeopoliticsSettings(expansion_gap_days=days))

    assert len(of_type(events, "nation.expansion")) == expanded


def test_the_federation_reads_the_mergers_and_the_expansion_reads_the_federation() -> None:
    layers = [[rule.name for rule in layer] for layer in rule_layers(NARRATIVE_RULES, _exclusive_types())]
    position = {name: index for index, layer in enumerate(layers) for name in layer}

    assert position["nation.merger"] < position["federation.lifecycle"] < position["nation.expansion"]


def _exclusive_types() -> frozenset[str]:
    return frozenset(kind.event_type for kind in KINDS.values() if kind.exclusive_constituents)


# --- nation.release / nation.breakaway ---------------------------------------------------------------------------


def independence(key: str, released: bool, releasing: EntityRef | None = NORTH) -> Event:
    attributes: list[tuple[str, Observed]] = [("parents", (NORTH,)), ("released", released)]
    if released:
        attributes.append(("releasing_nation", releasing))
    return event("nation.independence", key, EAST, entities=[NORTH], attributes=attributes,
                 status=EventStatus.INFERRED, significance=Significance.MAJOR)  # fmt: skip


def test_a_release_attaches_the_new_nations_control_event_within_the_window() -> None:
    anchor = independence(K1, True)
    control_after = control(K2, "executive", None, SERVANTS, subject=EAST, cause="Independence")
    parent = event("nation.breakaway_parent_changed", K1, EAST, entities=[NORTH])

    release = only(built([anchor, control_after, parent], plain(K0, K1, K2)), "nation.release")

    assert set(release.constituents) == {anchor.id, control_after.id, parent.id}
    assert roles(release) == [(Role.ACTOR, "nation:20"), (Role.BENEFICIARY, "nation:22")]
    assert release.attribute("executive_faction") == SERVANTS
    assert release.confidence is Confidence.HIGH and release.status is EventStatus.INFERRED
    assert describe_event(release) == "Northland (nation:20) released Eastland (nation:22)"
    later = control(K3, "executive", None, SERVANTS, subject=EAST, cause="Independence")
    situations = plain(K0, K1, K2, K3)
    assert later.id in only(built([anchor, later], situations), "nation.release").constituents
    narrow = built([anchor, later], situations, GeopoliticsSettings(release_window_days=30))
    assert only(narrow, "nation.release").constituents == (anchor.id,)


def test_a_breakaway_names_the_parents_and_is_open_while_the_window_reaches_past_the_last_save() -> None:
    breakaway = only(built([independence(K2, False)], plain(K0, K1, K2)), "nation.breakaway")

    assert roles(breakaway) == [(Role.ACTOR, "nation:22"), (Role.TARGET, "nation:20")]
    assert breakaway.open
    assert not only(built([independence(K1, False)], plain(K0, K1, K2, K3)), "nation.breakaway").open
    assert describe_event(breakaway) == "Eastland (nation:22) broke away from Northland (nation:20)"


@pytest.mark.parametrize(("days", "attached"), [(170, True), (120, False)])
def test_a_release_attaches_events_up_to_its_window_from_the_independences_midpoint(days: int, attached: bool) -> None:
    # K1's midpoint is 2032-02-15T12; K3's control change can lie as early as K2, 136.5 days later.
    anchor = independence(K1, True)
    later = control(K3, "executive", None, SERVANTS, subject=EAST, cause="Independence")
    settings = GeopoliticsSettings(release_window_days=days)

    release = only(built([anchor, later], plain(K0, K1, K2, K3), settings), "nation.release")

    assert (later.id in release.constituents) is attached


@pytest.mark.parametrize(("days", "is_open"), [(140, True), (120, False)])
def test_a_breakaway_is_open_while_the_window_from_its_midpoint_reaches_the_last_save(days: int, is_open: bool) -> None:
    # K1's independence stands at its interval's midpoint, 136.5 days before the last save at K2.
    settings = GeopoliticsSettings(release_window_days=days)
    breakaway = only(built([independence(K1, False)], plain(K0, K1, K2), settings), "nation.breakaway")

    assert breakaway.open is is_open


@pytest.mark.parametrize(("released", "event_type"), [(True, "nation.release"), (False, "nation.breakaway")])
def test_a_release_or_breakaway_takes_the_score_of_the_independence_it_cites(released: bool, event_type: str) -> None:
    cited = independence(K1, released)

    wrapper = only(built([cited], plain(K0, K1, K2)), event_type)

    assert wrapper.score == cited.score


# --- nation.claims_declared --------------------------------------------------------------------------------------


def claims(key: str, added: Sequence[EntityRef], owners: Sequence[EntityRef], subject: EntityRef = SOUTH) -> Event:
    return event(
        "nation.claims_changed",
        key,
        subject,
        entities=[*added, *owners],
        attributes=(("added", tuple(added)), ("removed", ()), ("added_owners", tuple(owners))),
        significance=Significance.MAJOR,
    )


def test_claims_on_another_nations_regions_are_declared_and_on_its_own_are_not() -> None:
    declared = only(built([claims(K1, [NORTH_REGION], [NORTH])], plain(K0, K1)), "nation.claims_declared")

    assert roles(declared) == [(Role.ACTOR, "nation:21"), (Role.TARGET, "nation:20")]
    assert (declared.status, declared.significance, declared.open) == (EventStatus.OBJECTIVE, Significance.MAJOR, False)
    assert describe_event(declared) == "Southland (nation:21) claimed regions of Northland (nation:20)"
    assert of_type(built([claims(K1, [SOUTH_REGION], [SOUTH])], plain(K0, K1)), "nation.claims_declared") == []
    assert of_type(built([claims(K1, [], [])], plain(K0, K1)), "nation.claims_declared") == []


def test_declared_claims_scale_with_the_population_share_of_the_claimed_regions() -> None:
    populations = [(NORTH_REGION, 20.0), (SOUTH_REGION, 980.0)]

    declared = only(
        built([claims(K1, [NORTH_REGION], [NORTH])], plain(K0, K1), regions=populations), "nation.claims_declared"
    )

    assert declared.significance_basis is not None
    assert (declared.significance_basis.entities, declared.significance_basis.share) == ((NORTH_REGION,), 0.02)


# --- Across rules ------------------------------------------------------------------------------------------------


def scenario() -> tuple[list[Event], list[SituationReport]]:
    """One stream that builds every geopolitical type, each with at least one metric shift."""
    sides = war_row(WAR, [NORTH], [SOUTH, EAST])
    situations = [
        situation(K0, wars=[sides], federations=[federation_row(UNION, [NORTH])]),
        situation(K1, wars=[sides], federations=[federation_row(UNION, [NORTH, WEST])]),
        situation(K2, wars=[sides], federations=[federation_row(UNION, [NORTH, WEST])]),
        situation(K3, federations=[federation_row(UNION, [NORTH, WEST])]),
    ]
    stream = [
        control(K1, "executive", RESISTANCE, SERVANTS, subject=WEST, cause="Coup"),
        shift(K1, "democracy", WEST, reason="DemReason_Coup"),
        *annexation(K1, NORTH, SOUTH, SOUTH_REGION),
        *annexation(K2, NORTH, EAST, EAST_REGION),
        shift(K2, "GDP", NORTH),
        shift(K2, "GDP", SOUTH),
        war_event("war.disappeared", K3),
        federation_event("federation.members_changed", K1, WEST),
        *transfer(K3, WEST, SOUTH, ref(EntityDomain.REGION, "44")),
        shift(K3, "unrest", WEST),
        independence(K3, False),
        shift(K3, "cohesion", EAST),
        claims(K3, [NORTH_REGION], [NORTH]),
        shift(K3, "GDP", SOUTH),
        shift(K1, "cohesion", ref(EntityDomain.NATION, "24", "Farland")),
        shift(K1, "unrest", ref(EntityDomain.NATION, "24", "Farland")),
    ]
    return stream, situations


def test_every_geopolitical_type_is_built_and_carries_metric_shifts() -> None:
    stream, situations = scenario()

    events = built(stream, situations)

    by_type = {item.event_type: item for item in events}
    assert set(by_type) == {
        "faction.takeover",
        "war.arc",
        "federation.lifecycle",
        "nation.expansion",
        "nation.cession",
        "nation.breakaway",
        "nation.claims_declared",
    }
    for item in events:
        assert shift_ids(item), item.event_type


def test_traceability_holds_and_the_result_does_not_depend_on_stream_order() -> None:
    stream, situations = scenario()
    events = built(stream, situations)
    visible = {item.id: item for item in [*stream, *events]}

    for item in events:
        assert item.is_narrative
        assert all(constituent in visible for constituent in item.constituents)
        assert all(shift_id in {event.id for event in stream} for shift_id in shift_ids(item))
        assert set(item.sources) >= {source for c in item.constituents for source in visible[c].sources}
        assert set(shift_ids(item)).isdisjoint(item.constituents)
    assert built(list(reversed(stream)), situations) == events


def held(*regions: int, nation: EntityRef = SOUTH) -> list[SituationReport]:
    """One save per count, K0 onwards, in which ``nation`` holds that many regions."""
    keys = (K0, K1, K2, K3)
    return [situation(keys[index], nations=[nation_row(nation, regions=count)]) for index, count in enumerate(regions)]


def test_a_placeholder_nations_claims_are_not_declared() -> None:
    assert of_type(built([claims(K1, [NORTH_REGION], [NORTH])], held(0, 0)), "nation.claims_declared") == []


def test_a_nation_is_not_told_claiming_what_it_was_formed_with_but_its_later_claims_are() -> None:
    stream = [claims(K1, [NORTH_REGION], [NORTH]), claims(K2, [EAST_REGION], [EAST])]

    declared = only(built(stream, held(0, 1, 1)), "nation.claims_declared")

    assert declared.constituents == (stream[1].id,)


def test_a_nation_losing_its_last_region_is_not_told_claiming_more() -> None:
    assert of_type(built([claims(K1, [NORTH_REGION], [NORTH])], held(3, 0)), "nation.claims_declared") == []


def test_the_alien_administration_is_told_like_any_nation_holding_regions() -> None:
    stream = [claims(K1, [NORTH_REGION], [NORTH])]

    placeholder = plain(K0, K1, nations=[nation_row(SOUTH, alien=True, regions=0)])
    assert of_type(built(stream, placeholder), "nation.claims_declared") == []
    holding = plain(K0, K1, nations=[nation_row(SOUTH, alien=True, regions=2)])
    assert len(of_type(built(stream, holding), "nation.claims_declared")) == 1


def test_a_release_cites_the_claims_the_nation_was_formed_with_and_its_later_claims_are_declared() -> None:
    founding = claims(K1, [NORTH_REGION], [NORTH], subject=EAST)
    at_release = claims(K2, [SOUTH_REGION], [SOUTH], subject=EAST)
    anchor = independence(K2, True)
    later = claims(K3, [ref(EntityDomain.REGION, "44")], [WEST], subject=EAST)
    situations = held(0, 0, 1, 1, nation=EAST)

    events = built([founding, at_release, anchor, later], situations)

    release = only(events, "nation.release")
    assert set(release.constituents) == {anchor.id, founding.id, at_release.id}
    assert release.attribute("claims") == (NORTH_REGION, SOUTH_REGION)
    assert release.id == only(built([anchor], situations), "nation.release").id
    alone = only(built([anchor], situations), "nation.release")
    assert (release.start, release.start_basis) == (alone.start, alone.start_basis)
    assert describe_event(release) == "Northland (nation:20) released Eastland (nation:22), claiming 2 regions"
    assert only(events, "nation.claims_declared").constituents == (later.id,)


def test_a_nation_released_again_cites_only_the_claims_made_since_its_previous_release() -> None:
    first = claims(K1, [NORTH_REGION], [NORTH], subject=EAST)
    since = claims(K2, [SOUTH_REGION], [SOUTH], subject=EAST)
    stream = [first, independence(K1, True), since, independence(K3, True)]

    releases = of_type(built(stream, held(0, 0, 0, 1, nation=EAST)), "nation.release")

    assert [release.attribute("claims") for release in releases] == [(NORTH_REGION,), (SOUTH_REGION,)]
