"""Significance rules on synthetic events: one test per rule and branch, plus coverage of every event type."""

from __future__ import annotations

from dataclasses import replace

import pytest

from tests.analyzers.support import (
    AFTER,
    BEFORE,
    MEGAFAUNA_STATE_TYPE,
    analyze,
    councilor_ref,
    faction_ref,
    nation_ref,
    only,
    ranked,
    region_ref,
    snapshot,
    state,
)
from tests.narrative.support import declared_attributes, ref
from tinarrative.analyzers import POLITICS_ANALYZERS, run_analyzers
from tinarrative.analyzers.base import Analyzer
from tinarrative.analyzers.common import Lookup
from tinarrative.analyzers.military import ArmyAnalyzer
from tinarrative.analyzers.politics import CouncilorAnalyzer, NationMetricAnalyzer, OrganizationAnalyzer
from tinarrative.diff.state_diff import diff_states
from tinarrative.kinds import KINDS
from tinarrative.kinds.campaign import NOTIFICATION_ENTRY, NOTIFICATION_UNKNOWN_TEMPLATE
from tinarrative.kinds.nations import BAND_SHIFTS, POPULATION_COLLAPSE
from tinarrative.model.contributions import Contribution, Source
from tinarrative.model.entities import EntityDomain, EntityId, EntityRef
from tinarrative.model.events import (
    SCORE_BANDS,
    SCORE_MAX,
    SIGNIFICANCE_ORDER,
    Confidence,
    DateBasis,
    Event,
    EventStatus,
    Role,
    Significance,
    SignificanceBasis,
)
from tinarrative.model.kinds import UNEXAMINED, EventKind, Measure, Rule, Scaling, ShareOf
from tinarrative.model.snapshot import SaveSnapshot
from tinarrative.model.values import Observed, Unknown
from tinarrative.narrative import assign_significance, significance_of
from tinarrative.narrative.milestones import MILESTONE_TEMPLATES
from tinarrative.narrative.scalings import SCALINGS
from tinarrative.narrative.shares import CONTEST_RATIO, SaveShares
from tinarrative.narrative.significance import (
    RULE_IMPLEMENTATIONS,
    SHARE_IMPLEMENTATIONS,
    IntervalShares,
    ShareVariant,
    decide,
    scale,
    score_event,
    settled_score,
)

COUNCILOR = EntityDomain.COUNCILOR
FACTION = EntityDomain.FACTION
NATION = EntityDomain.NATION
ORG = EntityDomain.ORGANIZATION
ARMY = EntityDomain.ARMY


def bare_event(event_type: str, **attributes: Observed) -> Event:
    """An event of ``event_type`` with no sources and no entities; the rules must cope with it."""
    values = declared_attributes(event_type, attributes.items())
    return Event(
        id=f"{event_type}/x",
        event_type=event_type,
        status=EventStatus.OBJECTIVE,
        confidence=Confidence.HIGH,
        date=Unknown(),
        date_basis=DateBasis.INTERVAL,
        not_before=Unknown(),
        sources=(),
        entities=(),
        attributes=values,
    )


def empty_lookup() -> Lookup:
    return Lookup(snapshot(BEFORE), snapshot(AFTER))


def classified(analyzer: Analyzer, before: SaveSnapshot, after: SaveSnapshot) -> tuple[Event, ...]:
    return ranked(analyze(analyzer, before, after), before, after)


# --- Councilor presence ----------------------------------------------------------------------------------


def test_councilor_presence_is_trivial_with_a_faction_or_in_the_recruit_pool() -> None:
    before = snapshot(
        BEFORE,
        state(COUNCILOR, "100", BEFORE, faction=faction_ref("15")),
        state(COUNCILOR, "102", BEFORE, faction=None),
        state(FACTION, "15", BEFORE, councilors=(councilor_ref("100"),)),
    )
    after = snapshot(
        AFTER,
        state(COUNCILOR, "101", AFTER, faction=faction_ref("15")),
        state(COUNCILOR, "103", AFTER, faction=None),
        state(FACTION, "15", AFTER, councilors=(councilor_ref("101"),)),
    )
    events = classified(CouncilorAnalyzer(), before, after)
    presence = [event for event in events if event.event_type in {"councilor.appeared", "councilor.disappeared"}]
    assert len(presence) == 4
    assert {event.significance for event in presence} == {Significance.TRIVIAL}
    assert {event.context_rule for event in presence} == {None}


def test_the_pass_names_the_context_rule_only_where_it_decided_the_level() -> None:
    before = snapshot(BEFORE, state(NATION, "20", BEFORE, wars=()), state(NATION, "22", BEFORE, wars=()))
    after = snapshot(
        AFTER,
        state(NATION, "20", AFTER, wars=(nation_ref("22"),)),
        state(NATION, "22", AFTER, wars=(nation_ref("20"),)),
    )
    decided = ranked(run_analyzers(POLITICS_ANALYZERS, before, after, diff_states(before, after)), before, after)
    deferred = classified(
        CouncilorAnalyzer(), snapshot(BEFORE, state(COUNCILOR, "100", BEFORE, faction=None)), snapshot(AFTER)
    )
    assert [event.context_rule for event in decided] == [Rule.RELATION_CHANGED]
    assert [event.context_rule for event in deferred] == [None]
    assert "context_rule" not in deferred[0].to_dict()


# --- Relations, executives, organizations, megafauna -------------------------------------------------------


def test_a_war_relation_is_major_and_an_alliance_is_minor() -> None:
    before = snapshot(
        BEFORE,
        state(NATION, "20", BEFORE, allies=(), wars=()),
        state(NATION, "21", BEFORE, allies=(), wars=()),
        state(NATION, "22", BEFORE, allies=(), wars=()),
    )
    after = snapshot(
        AFTER,
        state(NATION, "20", AFTER, allies=(nation_ref("21"),), wars=(nation_ref("22"),)),
        state(NATION, "21", AFTER, allies=(nation_ref("20"),), wars=()),
        state(NATION, "22", AFTER, allies=(), wars=(nation_ref("20"),)),
    )
    events = ranked(run_analyzers(POLITICS_ANALYZERS, before, after, diff_states(before, after)), before, after)
    by_relation = {event.attribute("relation"): event.significance for event in events}
    assert by_relation == {"allies": Significance.MINOR, "wars": Significance.MAJOR}


def test_an_executive_change_is_judged_by_the_nation_and_not_by_its_cause() -> None:
    def recorded(cause: str, share: float) -> Event:
        event = scaled_event("nation.executive_change_recorded", nation_ref(BIG), cause=cause)
        return scored(event, power={BIG: share, OTHER: 1 - share})

    small_coup = recorded("Coup", 0.0006)
    assert small_coup.context_rule is None and small_coup.significance is Significance.MINOR
    assert small_coup.score == recorded("Politics", 0.0006).score
    assert recorded("Coup", 0.5).significance is Significance.MAJOR


def test_an_organization_changing_hands_is_scaled_by_its_tier_share() -> None:
    def assigned(tier: int) -> Event:
        orgs = {"70": tier, "71": 3, "72": 3, "73": 3, "74": 3, "75": 3, "76": 3, "77": 3, "78": 3, "79": 3}
        before = snapshot(
            BEFORE,
            *(
                state(ORG, key, BEFORE, assignedCouncilor=None, homeRegion=region_ref("40"), tier=t)
                for key, t in orgs.items()
            ),
        )
        after = snapshot(
            AFTER,
            *(
                state(
                    ORG,
                    key,
                    AFTER,
                    assignedCouncilor=councilor_ref("100") if key == "70" else None,
                    homeRegion=region_ref("40"),
                    tier=t,
                )
                for key, t in orgs.items()
            ),
        )
        return only(classified(OrganizationAnalyzer(), before, after), "organization.assigned_councilor_changed")

    top, low = assigned(3), assigned(1)
    assert top.score > low.score
    assert top.significance_basis is not None
    assert top.significance_basis.measure == "organization"
    assert top.significance_basis.share == 0.1
    assert top.significance_basis.scale == 10
    assert low.significance_basis is not None and low.significance_basis.scale < top.significance_basis.scale


def test_megafauna_presence_scores_as_any_army_presence() -> None:
    before = snapshot(BEFORE, state(ARMY, "110", BEFORE, faction=faction_ref("15"), currentRegion=region_ref("40")))
    after = snapshot(
        AFTER,
        state(
            ARMY,
            "112",
            AFTER,
            state_type=MEGAFAUNA_STATE_TYPE,
            faction=faction_ref("16"),
            currentRegion=region_ref("41"),
        ),
    )
    events = classified(ArmyAnalyzer(), before, after)
    assert only(events, "army.disappeared").significance is Significance.MINOR
    assert only(events, "army.appeared").significance is Significance.MINOR
    assert {event.context_rule for event in events} == {None}


def test_every_statistic_shift_is_trivial() -> None:
    regions = (region_ref("40"),)
    before = snapshot(BEFORE, state(NATION, "20", BEFORE, regions=regions, numNuclearWeapons=0, GDP=1.0e9))
    after = snapshot(AFTER, state(NATION, "20", AFTER, regions=regions, numNuclearWeapons=1, GDP=2.0e9))
    events = classified(NationMetricAnalyzer(), before, after)
    levels = {event.attribute("statistic"): event.significance for event in events}
    assert levels == {"numNuclearWeapons": Significance.TRIVIAL, "GDP": Significance.TRIVIAL}
    lookup = empty_lookup()
    assert significance_of(bare_event("nation.statistic_shifted", statistic="numControlPoints"), lookup) is (
        Significance.TRIVIAL
    )
    assert significance_of(bare_event("nation.statistic_shifted"), lookup) is Significance.TRIVIAL


def test_a_population_drop_is_major_growth_minor_and_a_gdp_trend_trivial() -> None:
    lookup = empty_lookup()
    assert significance_of(bare_event("nation.population_changed", direction="drop"), lookup) is Significance.MAJOR
    assert significance_of(bare_event("nation.population_changed", direction="growth"), lookup) is Significance.MINOR
    assert significance_of(bare_event("nation.pcgdp_trend"), lookup) is Significance.TRIVIAL


def test_first_space_defences_are_major_other_space_assets_minor_and_a_rank_change_trivial() -> None:
    lookup = empty_lookup()
    first = bare_event("nation.space_assets_changed", statistic="spaceDefences", before=0)
    more = bare_event("nation.space_assets_changed", statistic="spaceDefences", before=2)
    boost = bare_event("nation.space_assets_changed", statistic="boost", before=0)
    assert significance_of(first, lookup) is Significance.MAJOR
    assert significance_of(more, lookup) is Significance.MINOR
    assert significance_of(boost, lookup) is Significance.MINOR
    assert significance_of(bare_event("nation.rank_changed"), lookup) is Significance.TRIVIAL


# --- Table, defaults and the pass itself -------------------------------------------------------------------


def test_notification_types_take_their_kind_and_an_undeclared_type_is_a_code_bug() -> None:
    lookup = empty_lookup()
    assert significance_of(bare_event("notification.FixtureTemplate"), lookup) is NOTIFICATION_ENTRY.base
    assert significance_of(bare_event("notification.unknown_template"), lookup) is NOTIFICATION_UNKNOWN_TEMPLATE.base
    with pytest.raises(ValueError, match="declared by no kind"):
        significance_of(bare_event("fleet.fixture_unknown"), lookup)


def test_space_bookkeeping_ranks_below_the_destruction_it_records() -> None:
    def rank(event_type: str) -> int:
        return KINDS[event_type].base.base

    assert rank("hab.destroyed") > rank("faction.hab_destruction_recorded") > rank("hab.disappeared")
    assert rank("ship.disappeared") == rank("fleet.disappeared") == rank("hab.disappeared")


def test_a_narrative_event_kind_is_never_ranked_here() -> None:
    narrative = [event_type for event_type, kind in KINDS.items() if kind.narrative]
    assert narrative
    for event_type in narrative:
        with pytest.raises(ValueError, match="narrative event"):
            significance_of(bare_event(event_type), empty_lookup())


def test_table_entries_resolve_without_context() -> None:
    lookup = empty_lookup()
    expected = {
        "ship.fleet_changed": Significance.TRIVIAL,
        "hab.tier_changed": Significance.MINOR,
        "nation.regions_changed": Significance.MINOR,
        "nation.claims_changed": Significance.MINOR,
        "nation.hostile_claims_changed": Significance.MINOR,
        "faction.finished_project_names_changed": Significance.TRIVIAL,
        "nation.unrest_attempts_changed": Significance.MINOR,
        "nation.new_government_recorded": Significance.MINOR,
        "nation.nuclear_program_changed": Significance.MINOR,
        "nation.policy_changed": Significance.MINOR,
        "control_point.controller_changed": Significance.MINOR,
        "nation.renamed": Significance.MAJOR,
        "federation.renamed": Significance.MAJOR,
        "campaign.global_milestone_recorded": Significance.MAJOR,
        "nation.disappeared": Significance.CAMPAIGN_DEFINING,
    }
    assert {event_type: significance_of(bare_event(event_type), lookup) for event_type in expected} == expected


def test_a_completion_is_evidence_for_its_milestone() -> None:
    lookup = empty_lookup()

    def technology(name: str) -> Event:
        return replace(bare_event("technology.completed"), entities=(ref(EntityDomain.TECHNOLOGY, name),))

    def project(name: str) -> Event:
        return bare_event("faction.project_completed", project=name)

    assert significance_of(technology("DeuteriumTritiumFusion"), lookup) is Significance.TRIVIAL
    assert significance_of(technology("CleanEnergy"), lookup) is Significance.TRIVIAL
    assert significance_of(technology("KineticsWarfareDoctrine"), lookup) is Significance.TRIVIAL
    assert significance_of(project("Project_CoexistencePact"), lookup) is Significance.TRIVIAL
    assert significance_of(project("Project_KilltheHive"), lookup) is Significance.TRIVIAL
    assert significance_of(project("Project_SpaceTugs"), lookup) is Significance.TRIVIAL
    assert significance_of(bare_event("faction.project_completed"), lookup) is Significance.TRIVIAL


def test_the_pass_gives_every_event_the_base_score_of_its_level(monkeypatch: pytest.MonkeyPatch) -> None:
    major = replace(KINDS["nation.renamed"], event_type="test.major", base=Significance.MAJOR, required=frozenset())
    monkeypatch.setattr("tinarrative.kinds.registry.KINDS", {**KINDS, major.event_type: major})
    snap = snapshot(BEFORE)
    events = [
        bare_event("campaign.sea_level_rise_triggered"),  # campaign_defining in the table
        bare_event(major.event_type),  # a synthetic kind with a major base
        bare_event("hab.tier_changed"),  # minor in the table
        bare_event("nation.rank_changed"),  # trivial in the table
        bare_event("nation.relation_changed", relation="wars"),  # major by its context rule
    ]
    assigned = ranked(events, snap, snap)
    assert [event.score for event in assigned] == [
        Significance.CAMPAIGN_DEFINING.base,
        Significance.MAJOR.base,
        Significance.MINOR.base,
        Significance.TRIVIAL.base,
        Significance.MAJOR.base,
    ]
    assert all(event.score == event.significance.base for event in assigned)


def test_a_ledger_charge_is_minor_and_named_in_the_kind() -> None:
    assert KINDS["faction.transaction_recorded"].base is Significance.MINOR  # corroboration only (ADR-0010)
    assert significance_of(bare_event("faction.transaction_recorded"), empty_lookup()) is Significance.MINOR


def test_every_atomic_kind_resolves_to_a_level() -> None:
    lookup = empty_lookup()
    for event_type, kind in KINDS.items():
        if not kind.narrative and not kind.is_prefix:
            assert significance_of(bare_event(event_type), lookup) in SIGNIFICANCE_ORDER, event_type


def test_a_kind_without_a_context_rule_is_judged_by_its_base_level() -> None:
    lookup = empty_lookup()
    for event_type, kind in KINDS.items():
        if not kind.narrative and kind.rule is None:
            assert significance_of(bare_event(event_type), lookup) is kind.base, event_type


def test_every_rule_and_share_has_exactly_one_implementation() -> None:
    assert set(RULE_IMPLEMENTATIONS) == set(Rule)
    assert set(SHARE_IMPLEMENTATIONS) == set(ShareOf)


def test_every_kind_names_an_implemented_context_rule_and_share() -> None:
    for event_type, kind in KINDS.items():
        assert kind.rule is None or kind.rule in RULE_IMPLEMENTATIONS, event_type
        assert kind.share is None or kind.share in SHARE_IMPLEMENTATIONS, event_type


def test_no_narrative_kind_uses_a_context_rule_that_needs_the_lookup() -> None:
    narrative = [kind for kind in KINDS.values() if kind.narrative]
    assert narrative
    for kind in narrative:
        assert kind.rule is None or not RULE_IMPLEMENTATIONS[kind.rule].needs_lookup, kind.event_type


def test_a_rule_that_needs_the_lookup_cannot_be_judged_without_one() -> None:
    kind = KINDS["hab.faction_changed"]
    assert RULE_IMPLEMENTATIONS[kind.rule].needs_lookup  # type: ignore[index]
    with pytest.raises(ValueError, match="needs the snapshot lookup"):
        decide(kind, bare_event(kind.event_type))


def test_only_the_declared_variants_take_a_share_otherwise_than_by_summing_entities() -> None:
    variants = {share: reading.variant for share, reading in SHARE_IMPLEMENTATIONS.items() if reading.variant}
    assert variants == {
        ShareOf.CONTROL_POINT: ShareVariant.PER_POINT,
        ShareOf.COMBAT: ShareVariant.BATTLE,
        ShareOf.NUCLEAR_ARC: ShareVariant.NET_MOVE,
        ShareOf.SPACE_PROGRAM: ShareVariant.OWN_GROWTH,
        ShareOf.PAIR_POWER: ShareVariant.PAIR,
        ShareOf.CONTESTED_POWER: ShareVariant.CONTESTED,
        ShareOf.SPACE_OPERATION: ShareVariant.LOST_OR_STAKED,
    }


def test_the_pass_keeps_order_and_ids_and_is_idempotent() -> None:
    before = snapshot(
        BEFORE,
        state(COUNCILOR, "100", BEFORE, faction=None),
        state(COUNCILOR, "102", BEFORE, faction=faction_ref("15"), location=region_ref("40")),
        state(FACTION, "15", BEFORE, councilors=(councilor_ref("102"),)),
    )
    after = snapshot(
        AFTER,
        state(COUNCILOR, "101", AFTER, faction=None),
        state(COUNCILOR, "102", AFTER, faction=faction_ref("15"), location=region_ref("41")),
        state(FACTION, "15", AFTER, councilors=(councilor_ref("102"),)),
    )
    raw = run_analyzers(POLITICS_ANALYZERS, before, after, diff_states(before, after))
    assert all(event.significance is Significance.MINOR for event in raw)  # the Event default
    assigned = ranked(raw, before, after)
    assert [event.id for event in assigned] == [event.id for event in raw]
    assert ranked(assigned, before, after) == assigned
    assert {event.significance for event in assigned} == {Significance.TRIVIAL}
    assert {event.score for event in assigned} == {Significance.TRIVIAL.base}
    assert len(assigned) == 3  # two recruit-pool presences and one location move


def test_serialization_carries_the_level_and_score() -> None:
    event = bare_event("fleet.orbit_changed")
    assert event.to_dict()["significance"] == "minor"
    assert event.to_dict()["score"] == Significance.MINOR.base


# --- Entity-scaled score ----------------------------------------------------------------------------------

BIG, MICRO, OTHER = "20", "21", "22"


def scaled_event(
    event_type: str, *entities: EntityRef, constituents: tuple[str, ...] = (), **attributes: Observed
) -> Event:
    return replace(bare_event(event_type, **attributes), entities=entities, constituents=constituents)


def keyed(shares: dict[str, float] | None, domain: EntityDomain) -> dict[EntityId, float]:
    return {EntityId(domain, key): share for key, share in (shares or {}).items()}


def saved(
    power: dict[str, float] | None = None,
    regions: dict[str, float] | None = None,
    control_points: dict[str, int] | None = None,
) -> SaveShares:
    """The shares of a save, from plain numbers."""
    return SaveShares(
        power=keyed(power, NATION),
        population=keyed(regions, EntityDomain.REGION),
        control_points={EntityId(NATION, key): count for key, count in (control_points or {}).items()},
    )


def scored(
    event: Event,
    *,
    power: dict[str, float] | None = None,
    regions: dict[str, float] | None = None,
    control_points: dict[str, int] | None = None,
    evidence: tuple[Event, ...] = (),
) -> Event:
    shares = saved(power, regions, control_points)
    return assign_significance([event], snapshot(BEFORE), snapshot(AFTER), (shares, shares), evidence=evidence)[0]


POWER = {BIG: 0.3, MICRO: 0.001, OTHER: 0.1}
NATION_TYPES = (
    "nation.executive_change_recorded",
    "nation.appeared",
    "nation.disappeared",
    "nation.statistic_shifted",
    "nation.federation_changed",
    "faction.nation_control_changed",
)


@pytest.mark.parametrize("event_type", NATION_TYPES)
def test_a_nation_event_scores_higher_for_a_large_nation_than_a_micro_state(event_type: str) -> None:
    big = scored(scaled_event(event_type, nation_ref(BIG)), power=POWER)
    micro = scored(scaled_event(event_type, nation_ref(MICRO)), power=POWER)
    assert big.score > micro.score
    assert big.significance_basis is not None and micro.significance_basis is not None
    assert (big.significance_basis.measure, big.significance_basis.share) == ("power", 0.3)
    assert micro.significance_basis.scale == -10
    assert big.significance_basis.entities == (nation_ref(BIG),)


def test_a_micro_states_disappearance_is_major_and_a_large_states_campaign_defining() -> None:
    power = {BIG: 0.3, MICRO: 0.0005}
    micro = scored(scaled_event("nation.disappeared", nation_ref(MICRO)), power=power)
    big = scored(scaled_event("nation.disappeared", nation_ref(BIG)), power=power)
    assert micro.significance is Significance.MAJOR
    assert big.significance is Significance.CAMPAIGN_DEFINING


def test_a_share_at_the_midpoint_keeps_the_level_and_size_never_drops_an_event_below_minor() -> None:
    at_midpoint = scored(scaled_event("nation.disappeared", nation_ref(BIG)), power={BIG: 0.01, OTHER: 0.99})
    assert at_midpoint.score == Significance.CAMPAIGN_DEFINING.base
    assert at_midpoint.significance_basis is not None and at_midpoint.significance_basis.scale == 0
    tiny = scored(scaled_event("nation.disappeared", nation_ref(BIG)), power={BIG: 1e-12, OTHER: 1.0})
    assert tiny.significance_basis is not None and tiny.significance_basis.scale == -100
    assert tiny.significance is Significance.MINOR and tiny.score == SCORE_BANDS[Significance.MINOR][0]
    empty = scored(scaled_event("nation.disappeared", nation_ref(BIG)), power={BIG: 0.0})
    assert empty.significance is Significance.MINOR


def test_a_share_moves_an_event_past_the_former_clamp() -> None:
    event = scaled_event("nation.executive_change_recorded", nation_ref(BIG), cause="Politics")
    whole = scored(event, power={BIG: 1.0})
    # Minor at a share 100x the midpoint: +20 points, past the former clamp of +15, into major.
    assert whole.significance_basis is not None and whole.significance_basis.scale == 20
    assert whole.score == Significance.MINOR.base + 20
    assert whole.significance is Significance.MAJOR


def test_a_context_rule_sets_the_starting_level_and_the_share_moves_from_there() -> None:
    def relation(kind: str, share: float) -> Event:
        event = scaled_event("nation.relation_changed", nation_ref(BIG), nation_ref(OTHER), relation=kind)
        return scored(event, power={BIG: share / 2, OTHER: share / 2, MICRO: 1 - share})

    war = relation("wars", 0.001)
    assert war.context_rule is Rule.RELATION_CHANGED and war.significance_basis is not None
    assert war.significance_basis.base == Significance.MAJOR.base
    assert war.score == Significance.MAJOR.base - 10
    assert relation("wars", 1e-9).significance is Significance.MINOR


def test_a_context_rule_that_names_trivial_decides_outright() -> None:
    kind = EventKind(
        "councilor.scaled",
        lambda event: "",
        frozenset({"side"}),
        base=Significance.MINOR,
        reason=UNEXAMINED,
        rule=Rule.STAKED_HAB,
        share=ShareOf.NATION,
        scaling=Scaling.POWER,
    )
    event = replace(
        bare_event("nation.appeared"), event_type=kind.event_type, entities=(councilor_ref("100"), nation_ref(BIG))
    )
    event = replace(event, attributes=(("side", "before"),))
    lookup = Lookup(snapshot(BEFORE, state(COUNCILOR, "100", BEFORE, faction=None)), snapshot(AFTER))
    shares = IntervalShares(saved(power={BIG: 1.0}), saved(power={BIG: 1.0}))
    result = score_event(kind, event, shares=shares, lookup=lookup)
    assert result.rule is Rule.STAKED_HAB and result.level is Significance.TRIVIAL
    assert result.basis is None and result.score == Significance.TRIVIAL.base


def test_a_kind_declares_a_scaling_exactly_with_a_share() -> None:
    with pytest.raises(ValueError, match="declared together"):
        EventKind(
            "x.y",
            lambda event: "",
            frozenset(),
            base=Significance.MINOR,
            reason=UNEXAMINED,
            share=ShareOf.NATION,
        )
    with pytest.raises(ValueError, match="declared together"):
        EventKind(
            "x.y",
            lambda event: "",
            frozenset(),
            base=Significance.MINOR,
            reason=UNEXAMINED,
            scaling=Scaling.POWER,
        )


def test_a_scaling_on_another_measure_than_the_reading_is_a_code_bug() -> None:
    kind = next(kind for kind in KINDS.values() if kind.share is ShareOf.NATION)
    shares = IntervalShares(saved(power={BIG: 1.0}), saved(power={BIG: 1.0}))
    with pytest.raises(ValueError, match="cannot read"):
        score_event(
            kind,
            scaled_event(kind.event_type, nation_ref(BIG)),
            shares=shares,
            reading=SHARE_IMPLEMENTATIONS[ShareOf.NATION],
            scaling=SCALINGS[Scaling.POPULATION],
        )


def test_the_share_is_read_on_the_later_side_for_an_entity_that_exists_only_there() -> None:
    event = scaled_event("nation.appeared", nation_ref(BIG))
    shares = (saved(), saved(power={BIG: 0.2}))
    result = assign_significance([event], snapshot(BEFORE), snapshot(AFTER), shares)[0]
    assert result.significance_basis is not None and result.significance_basis.share == 0.2


def test_a_war_sums_both_nations() -> None:
    pair = (nation_ref(BIG), nation_ref(OTHER))
    war = scaled_event("nation.relation_changed", *pair, relation="wars")
    result = scored(war, power=POWER)
    assert result.significance_basis is not None and result.significance_basis.share == 0.4


def test_only_wars_are_scaled_among_relations() -> None:
    pair = (nation_ref(BIG), nation_ref(OTHER))
    allies = scored(scaled_event("nation.relation_changed", *pair, relation="allies"), power=POWER)
    assert allies.significance_basis is None and allies.score == Significance.MINOR.base


REGIONS = {"40": 0.2, "41": 0.0005}


def test_a_transfer_is_scaled_by_the_population_share_of_the_territory() -> None:
    large = scored(scaled_event("region.nation_changed", region_ref("40")), regions=REGIONS)
    small = scored(scaled_event("region.nation_changed", region_ref("41")), regions=REGIONS)
    assert large.score > small.score
    assert large.significance_basis is not None and large.significance_basis.measure == "population"
    both = scored(
        scaled_event(
            "nation.territory_gained",
            nation_ref(BIG),
            region_ref("40"),
            region_ref("41"),
            regions=(region_ref("40"), region_ref("41")),
        ),
        regions=REGIONS,
    )
    assert both.significance_basis is not None and both.significance_basis.share == 0.2005


@pytest.mark.parametrize("absorbed", [(MICRO,), (MICRO, OTHER, MICRO)])
def test_unification_and_merger_count_the_same_absorbed_power_once(absorbed: tuple[str, ...]) -> None:
    gainer = nation_ref(BIG)
    targets = tuple(nation_ref(key) for key in absorbed)
    transfer = scaled_event("region.nation_changed", region_ref("40"))
    union = scaled_event("nation.unification", gainer, *targets, unified=targets, constituents=(transfer.id,))
    merger = replace(
        scaled_event("nation.merger", gainer, *targets),
        roles=((Role.ACTOR, gainer), *((Role.TARGET, target) for target in targets)),
    )
    shares = (saved(POWER, REGIONS), saved({BIG: 1.0}))
    reading, telling = assign_significance(
        [union, merger], snapshot(BEFORE), snapshot(AFTER), shares, evidence=(transfer,)
    )
    assert reading.significance_basis is not None
    assert reading.significance_basis.measure == "power"
    assert reading.significance_basis.share == pytest.approx(sum(POWER[key] for key in set(absorbed)))
    assert reading.significance_basis == telling.significance_basis
    assert reading.score == telling.score


def test_an_independence_takes_its_territory_from_the_region_events_it_cites() -> None:
    transfer = replace(scaled_event("region.nation_changed", region_ref("40")), id="region.nation_changed/region:40")
    independence = scaled_event("nation.independence", nation_ref(BIG), constituents=(transfer.id,))
    result = scored(independence, regions=REGIONS, evidence=(transfer,))
    assert result.significance_basis is not None and result.significance_basis.share == 0.2
    assert scored(independence, regions=REGIONS).significance_basis is None


def test_a_single_control_point_is_scaled_by_its_share_of_the_nations_power() -> None:
    event = scaled_event("control_point.controller_changed", ref(EntityDomain.CONTROL_POINT, "1"), nation_ref(BIG))
    result = scored(event, power=POWER, control_points={BIG: 2})
    assert result.significance_basis is not None and result.significance_basis.share == 0.15


def test_churn_and_movement_are_never_scaled() -> None:
    for event_type in (
        "fleet.orbit_changed",
        "councilor.location_changed",
        "nation.rank_changed",
        "nation.band_crossed",
    ):
        result = scored(scaled_event(event_type, nation_ref(BIG)), power=POWER)
        assert result.significance_basis is None
        assert result.score == significance_of(bare_event(event_type), empty_lookup()).base


def test_movement_and_churn_have_no_share() -> None:
    assert all(
        KINDS[t].share is None for t in ("fleet.orbit_changed", "nation.rank_changed", "nation.population_changed")
    )


def test_the_basis_is_in_the_event_json() -> None:
    result = scored(scaled_event("nation.appeared", nation_ref(MICRO)), power=POWER)
    basis = result.to_dict()["significance_basis"]
    assert {key: basis[key] for key in ("base", "measure", "share", "scale")} == {
        "base": Significance.CAMPAIGN_DEFINING.base,
        "measure": "power",
        "share": 0.001,
        "scale": -10,
    }
    assert "significance_basis" not in bare_event("nation.rank_changed").to_dict()


def test_the_basis_keeps_the_unrounded_share_and_the_json_rounds_it() -> None:
    basis = SignificanceBasis(base=0, measure=Measure.POWER, share=0.123456789, scale=0, entities=())

    assert basis.share == 0.123456789
    assert basis.to_dict()["share"] == 0.123457


def narrative_level(event_type: str, **attributes: Observed) -> Significance:
    kind = KINDS[event_type]
    event = bare_event(event_type, **attributes)
    return Significance.of(score_event(kind, event).score)


@pytest.mark.parametrize(
    ("statistic", "before", "after", "expected"),
    [
        ("democracy", 1.0, 2.5, Significance.MAJOR),
        ("unrest", 4.0, 5.0, Significance.MAJOR),  # into severe unrest
        ("unrest", 0.5, 2.0, Significance.MINOR),
        ("unrest", 0.5, 3.5, Significance.MAJOR),  # two bands
        ("cohesion", 0.5, 1.5, Significance.MAJOR),  # a cohesion extreme
        ("cohesion", 4.5, 5.5, Significance.MINOR),
        ("inequality", 1.5, 2.5, Significance.MINOR),
        ("inequality", 1.5, 3.5, Significance.MAJOR),
    ],
)
def test_a_band_shift_reads_its_crossing_from_the_event(
    statistic: str, before: float, after: float, expected: Significance
) -> None:
    event_type = next(kind.event_type for key, kind in BAND_SHIFTS.items() if key == statistic)
    assert narrative_level(event_type, statistic=statistic, before=before, after=after, gdp_rank=None) is expected


def test_a_population_collapse_is_campaign_defining_after_nuked_regions_or_nuclear_strikes() -> None:
    kind = POPULATION_COLLAPSE.event_type
    assert narrative_level(kind, nuked_regions=(), nuclear_strikes=False) is Significance.MAJOR
    assert (
        narrative_level(kind, nuked_regions=(ref(EntityDomain.REGION, "r"),), nuclear_strikes=False)
        is Significance.CAMPAIGN_DEFINING
    )
    assert narrative_level(kind, nuked_regions=(), nuclear_strikes=True) is Significance.CAMPAIGN_DEFINING


def test_a_given_base_applies_only_where_the_context_rule_defers() -> None:
    kind = KINDS[POPULATION_COLLAPSE.event_type]
    calm = bare_event(kind.event_type, nuked_regions=(), nuclear_strikes=False)
    struck = bare_event(kind.event_type, nuked_regions=(), nuclear_strikes=True)

    deferred = score_event(kind, calm, base=Significance.TRIVIAL)
    ruled = score_event(kind, struck, base=Significance.TRIVIAL)

    assert (deferred.level, deferred.score, deferred.ruled) == (Significance.TRIVIAL, Significance.TRIVIAL.base, False)
    assert (ruled.level, ruled.ruled) == (Significance.CAMPAIGN_DEFINING, True)
    assert ruled.score == Significance.CAMPAIGN_DEFINING.base


def test_an_event_scores_never_below_the_highest_cited_score() -> None:
    kind = KINDS[POPULATION_COLLAPSE.event_type]
    event = bare_event(kind.event_type, nuked_regions=(), nuclear_strikes=False)
    top = Significance.CAMPAIGN_DEFINING
    cited = replace(bare_event("nation.rank_changed"), significance=top, score=top.band[1])

    scored = score_event(kind, event, (cited,))

    assert scored.score == cited.score
    assert scored.level is kind.base


def test_an_atomic_score_is_not_lifted_by_the_evidence_it_cites() -> None:
    transfer = replace(scaled_event("region.nation_changed", region_ref("41")), id="region.nation_changed/region:41")
    top = Significance.CAMPAIGN_DEFINING
    evidence = replace(transfer, significance=top, score=top.band[1])
    independence = scaled_event("nation.independence", nation_ref(BIG), constituents=(evidence.id,))

    lifted = scored(independence, regions=REGIONS, evidence=(evidence,))

    assert lifted.score < evidence.score


def test_a_given_reading_replaces_the_kinds_own_share() -> None:
    kind = KINDS["nation.disappeared"]
    event = scaled_event(kind.event_type, nation_ref(BIG))
    interval = IntervalShares(saved(power=POWER), saved(power=POWER))

    own = score_event(kind, event, shares=interval)
    given = score_event(kind, event, shares=interval, reading=SHARE_IMPLEMENTATIONS[ShareOf.TARGETS])

    assert own.basis is not None and own.basis.share == 0.3
    assert given.basis is None and given.score == kind.base.base


def contested_power(attackers: tuple[str, ...], defenders: tuple[str, ...], power: dict[str, float]) -> float | None:
    """The contested power of a war between the nations, by the kind's own share."""
    kind = KINDS["war.arc"]
    event = scaled_event(
        kind.event_type,
        attackers=tuple(nation_ref(key) for key in attackers),
        defenders=tuple(nation_ref(key) for key in defenders),
    )
    saves = IntervalShares(saved(power=power), saved(power=power))
    basis = score_event(kind, event, shares=saves).basis
    if basis is not None:
        assert {ref.entity_id.key for ref in basis.entities} == {*attackers, *defenders}
    return None if basis is None else basis.share


def test_contested_power_caps_the_stronger_side_at_a_multiple_of_the_weaker_whichever_attacks() -> None:
    capped = POWER[MICRO] * (1 + CONTEST_RATIO)
    assert contested_power((BIG,), (MICRO,), POWER) == pytest.approx(capped)
    assert contested_power((MICRO,), (BIG,), POWER) == pytest.approx(capped)
    assert contested_power((BIG, OTHER), (MICRO,), POWER) == pytest.approx(capped)


def test_evenly_matched_sides_contest_all_their_power() -> None:
    assert contested_power((BIG,), (OTHER, "23"), {BIG: 0.3, OTHER: 0.1, "23": 0.15}) == pytest.approx(0.55)


def test_a_war_with_a_side_of_unknown_power_has_no_contested_power() -> None:
    assert contested_power((BIG,), ("unmeasured",), POWER) is None
    assert contested_power((BIG,), (), POWER) is None


def test_the_share_is_the_size_contribution_and_a_cited_score_only_raises_the_settled_score() -> None:
    kind = KINDS["nation.disappeared"]
    interval = IntervalShares(saved(power=POWER), saved(power=POWER))
    event = scaled_event(kind.event_type, nation_ref(MICRO))
    micro = score_event(kind, event, shares=interval)
    assert micro.basis is not None and micro.score == micro.own
    assert micro.contributions == (Contribution(Source.SIZE, micro.basis.share, micro.basis.scale),)
    defining = replace(event, id="cited", significance=Significance.CAMPAIGN_DEFINING, score=SCORE_MAX)
    raised = score_event(kind, event, (defining,), shares=interval)
    assert (raised.score, raised.own, raised.raised_own) == (SCORE_MAX, micro.own, micro.own)
    assert score_event(kind, event).score == kind.base.base
    applied = raised.applied_to(event)
    assert (applied.score, applied.significance, applied.own) == (SCORE_MAX, Significance.of(SCORE_MAX), micro.own)
    assert (applied.significance_basis, applied.context_rule) == (raised.basis, raised.rule)
    assert applied.contributions == raised.contributions


def test_a_narrative_score_names_the_context_rule_only_where_it_decided_the_level() -> None:
    kind = next(kind for kind in KINDS.values() if kind.rule is Rule.COLLAPSE_AFTER_STRIKES)

    def rule(nuclear_strikes: bool) -> Rule | None:
        return score_event(kind, replace(bare_event("x"), attributes=(("nuclear_strikes", nuclear_strikes),))).rule

    assert rule(True) is Rule.COLLAPSE_AFTER_STRIKES
    assert rule(False) is None


def test_a_technology_milestone_takes_its_curated_tier() -> None:
    defining = next(
        name
        for name, milestone in MILESTONE_TEMPLATES.items()
        if milestone.significance is Significance.CAMPAIGN_DEFINING
    )
    assert narrative_level("technology.milestone", template=defining, rationale="r") is Significance.CAMPAIGN_DEFINING
    assert (
        narrative_level("technology.milestone", template="".join(MILESTONE_TEMPLATES) + "Unlisted", rationale="r")
        is Significance.MINOR
    )


def test_the_plain_number_steps_scale_a_share_and_take_the_highest_score() -> None:
    # Public because the calibration replay scores table rows, not events, through the same steps.
    rise = 10**1.25
    assert scale(0.0, rise) == -SCORE_MAX
    assert scale(1.0, rise) == 0
    assert scale(10.0**5, rise) == 50
    assert settled_score(45, (30, 61)) == 61
    assert settled_score(45, (30,)) == 45
