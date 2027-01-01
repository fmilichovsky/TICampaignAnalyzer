"""The kind registry: one declaration per type, a checked attribute contract, and a home for every emitted type."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from typing import Any

import pytest

from tests.analyzers.support import AFTER, BEFORE, snapshot
from tests.fixtures import FIXTURES_ROOT
from tinarrative.analyzers.common import EventBuilder
from tinarrative.config import DEFAULT_SETTINGS, GeopoliticsSettings
from tinarrative.kinds import KINDS, attributes, describe_event, kind_for, known_event_types
from tinarrative.kinds.campaign import INTERSTATE_WARS_CHANGED, NOTIFICATION_ENTRY, NOTIFICATION_UNKNOWN_TEMPLATE
from tinarrative.kinds.nations import BAND_SHIFTS
from tinarrative.kinds.registry import FAMILIES, PREFIX_KINDS
from tinarrative.model.events import Role
from tinarrative.model.kinds import UNEXAMINED, EventKind, Reason, ReasonStatus, ShareOf, reason_status
from tinarrative.model.principles import Principle
from tinarrative.model.values import Unknown
from tinarrative.narrative.assets import asset_rules
from tinarrative.narrative.catalogue import NARRATIVE_RULES
from tinarrative.narrative.diplomacy import diplomacy_rules
from tinarrative.narrative.geopolitics import geopolitical_rules
from tinarrative.narrative.nation_metrics import nation_metric_rules
from tinarrative.narrative.scalings import SCALINGS
from tinarrative.narrative.space import space_rules
from tinarrative.sequence import narrative_events, plan_sequence, run_sequence, survey

FIXTURE_DIR = FIXTURES_ROOT / "io" / "terra_invicta_json_v1"
PAIRS = sorted(path.name.removesuffix("_before.json") for path in FIXTURE_DIR.glob("*_before.json"))
KIND = EventKind(
    "fixture.kind_checked",
    lambda event: event.id,
    required=frozenset({"before", "after"}),
    optional=frozenset({"note"}),
    base=None,
    reason=UNEXAMINED,
)


def test_every_declared_kind_has_exactly_one_entry() -> None:
    declared = Counter(kind.event_type for family in FAMILIES for kind in family)
    assert declared and all(count == 1 for count in declared.values()), declared.most_common(3)
    assert set(KINDS) == set(declared)
    assert all(KINDS[kind.event_type] is kind for family in FAMILIES for kind in family)


def test_a_narrative_event_kind_is_exactly_one_a_rule_emits() -> None:
    narrative = {event_type for rule in NARRATIVE_RULES for event_type in rule.emitted_types}
    assert {event_type for event_type, kind in KINDS.items() if kind.narrative} == narrative


def test_every_geopolitics_nation_nuclear_and_scaled_space_kind_declares_its_share_and_no_other_one() -> None:
    geopolitical = {
        event_type for rule in geopolitical_rules(GeopoliticsSettings()) for event_type in rule.emitted_types
    }
    assert all(KINDS[event_type].base is not None for event_type in geopolitical)
    # A consolidation changes no government, whatever the nation's size; the other two retell an independence.
    unscaled = {"faction.consolidation", "nation.release", "nation.breakaway"}
    assert all(KINDS[event_type].share is not None for event_type in geopolitical - unscaled)
    assert all(KINDS[event_type].share is None for event_type in unscaled)
    measured = {event_type for event_type, kind in KINDS.items() if kind.narrative and kind.share is not None}
    nation = {event_type for event_type, kind in KINDS.items() if kind.narrative and kind.share is ShareOf.ACTOR}
    assert nation == {
        *(kind.event_type for kind in BAND_SHIFTS.values()),
        "nation.economic_trajectory",
        "nation.pollution_decline",
        "nation.emissions_neutral",
        "nation.diplomatic_realignment",
        "nation.military_buildup",
        "nation.demobilization",
        "nation.navy_established",
    }
    nuclear = {"nation.nuclear_armament", "nation.nuclear_buildup", "nation.nuclear_disarmament"}
    assert measured == (geopolitical - unscaled) | nation | nuclear | {
        "nation.diplomatic_reversal",
        "faction.colonisation_wave",
        "faction.fleet_buildup",
        "faction.space_operation",
        "nation.space_program_growth",
    }


def test_every_nation_metric_and_diplomacy_kind_declares_its_base_level() -> None:
    rules = (*nation_metric_rules(DEFAULT_SETTINGS.narrative), *diplomacy_rules(GeopoliticsSettings()))
    assert all(KINDS[event_type].base is not None for rule in rules for event_type in rule.emitted_types)


def test_every_asset_and_space_kind_declares_its_base_level() -> None:
    emitted = {
        event_type
        for rule in (*asset_rules(DEFAULT_SETTINGS.narrative), *space_rules(DEFAULT_SETTINGS.narrative.space))
        for event_type in rule.emitted_types
    }
    assert emitted
    assert all(KINDS[event_type].base is not None for event_type in emitted)


def test_the_constructor_keeps_required_and_optional_attributes_in_order() -> None:
    built = attributes(KIND, (("before", 1),), after=Unknown(), note="x")
    assert built == (("before", 1), ("after", Unknown()), ("note", "x"))
    assert attributes(KIND, before=None, after=2) == (("before", None), ("after", 2))


@pytest.mark.parametrize(
    ("given", "problem"),
    [
        ({"before": 1}, "missing"),
        ({"before": 1, "after": 2, "extra": 3}, "undeclared"),
    ],
)
def test_the_constructor_raises_on_a_missing_or_undeclared_key(given: dict[str, int], problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        attributes(KIND, **given)


def test_the_constructor_raises_on_a_key_given_twice() -> None:
    with pytest.raises(ValueError, match="repeated"):
        attributes(KIND, (("before", 1), ("after", 2)), before=3)


def test_an_emitter_passing_a_kind_gets_its_attributes_checked() -> None:
    build = EventBuilder(snapshot(BEFORE), snapshot(AFTER))
    event = build.event(KIND, id_parts=("1",), sources=(), entities=(), attributes=(("before", 1), ("after", 2)))
    assert event.event_type == KIND.event_type and event.attribute("after") == 2
    with pytest.raises(ValueError, match="missing"):
        build.event(KIND, id_parts=("1",), sources=(), entities=(), attributes=(("before", 1),))


def test_a_type_resolves_to_its_exact_kind_before_a_prefix_kind() -> None:
    assert kind_for("notification.unknown_template") is NOTIFICATION_UNKNOWN_TEMPLATE
    assert kind_for("notification.LogHabDestroyed") is NOTIFICATION_ENTRY
    assert kind_for("campaign.nothing_like_this") is None
    assert PREFIX_KINDS == (NOTIFICATION_ENTRY,)
    assert "notification.*" not in known_event_types()


def _entry_attributes() -> tuple[tuple[str, Unknown], ...]:
    return tuple((key, Unknown()) for key in sorted(NOTIFICATION_ENTRY.required))


def test_a_prefix_kind_takes_the_concrete_type_the_save_supplied() -> None:
    build = EventBuilder(snapshot(BEFORE), snapshot(AFTER))
    event = build.event(
        NOTIFICATION_ENTRY,
        type_id="notification.LogHabDestroyed",
        id_parts=("1",),
        sources=(),
        entities=(),
        attributes=_entry_attributes(),
    )
    assert event.event_type == "notification.LogHabDestroyed"


@pytest.mark.parametrize("type_id", [None, "campaign.global_value_changed"])
def test_a_prefix_kind_raises_without_a_type_under_its_prefix(type_id: str | None) -> None:
    build = EventBuilder(snapshot(BEFORE), snapshot(AFTER))
    with pytest.raises(ValueError, match="prefix kind"):
        build.event(
            NOTIFICATION_ENTRY,
            type_id=type_id,
            id_parts=("1",),
            sources=(),
            entities=(),
            attributes=_entry_attributes(),
        )


def test_an_exact_kind_raises_when_given_a_type() -> None:
    build = EventBuilder(snapshot(BEFORE), snapshot(AFTER))
    with pytest.raises(ValueError, match="exact"):
        build.event(
            NOTIFICATION_UNKNOWN_TEMPLATE,
            type_id="notification.other",
            id_parts=("1",),
            sources=(),
            entities=(),
            attributes=_entry_attributes(),
        )


def test_interstate_wars_read_as_a_list_change() -> None:
    build = EventBuilder(snapshot(BEFORE), snapshot(AFTER))
    event = build.event(
        INTERSTATE_WARS_CHANGED,
        id_parts=("1",),
        sources=(),
        entities=(),
        attributes=(("transition", "added"), ("member", "war:1")),
    )
    assert describe_event(event).startswith('list list: +"war:1"')


@pytest.mark.parametrize("pair", PAIRS)
def test_every_emitted_type_matches_exactly_one_kind(pair: str) -> None:
    plan = plan_sequence([survey(FIXTURE_DIR / f"{pair}_before.json"), survey(FIXTURE_DIR / f"{pair}_after.json")])
    intervals = list(run_sequence(plan, inferred=True))
    emitted = {event.event_type for interval in intervals for event in interval.events()}
    emitted |= {event.event_type for event in narrative_events(intervals)}
    assert emitted
    for event_type in emitted:
        homes = [event_type in KINDS, event_type not in KINDS and kind_for(event_type) is not None]
        assert homes.count(True) == 1, (event_type, homes)


def test_only_the_listed_kinds_own_their_constituents() -> None:
    owners = sorted(event_type for event_type, kind in KINDS.items() if kind.exclusive_constituents)

    assert owners == [
        "federation.lifecycle",
        "nation.cession",
        "nation.conquest",
        "nation.expansion",
        "nation.merger",
        "region.alien_landing",
    ]


def test_every_stated_reason_names_a_principle_at_a_revision_it_has_and_says_what_applies_it() -> None:
    stated = [kind.reason for kind in KINDS.values() if kind.reason is not UNEXAMINED]
    stated += [kind.novelty.reason for kind in KINDS.values() if kind.novelty and kind.novelty.reason is not UNEXAMINED]
    stated += [
        kind.body_adjustment.reason
        for kind in KINDS.values()
        if kind.body_adjustment and kind.body_adjustment.reason is not UNEXAMINED
    ]
    stated += [spec.reason for spec in SCALINGS.values() if spec.reason is not UNEXAMINED]
    assert stated
    # A Reason checks its own text and revision when it is built, so a bad one fails at import.
    assert all(isinstance(reason, Reason) and reason.principle in Principle for reason in stated)


@pytest.mark.parametrize(
    "because",
    ["", " churn", "churn\nby nature", "churn, see #651", "churn every 3 months", "Trivial is a role: churn"],
    ids=["empty", "padded", "two lines", "issue number", "digit", "restated principle"],
)
def test_a_reason_rejects_what_does_not_say_what_applies_its_principle(because: str) -> None:
    with pytest.raises(ValueError):
        Reason(Principle.TRIVIAL_IS_A_ROLE, because, revision=1)


def test_a_reason_is_judged_at_a_revision_its_principle_has() -> None:
    reason = Reason(Principle.TRIVIAL_IS_A_ROLE, "organization churn", revision=1)
    assert not reason.stale and reason_status(reason) is ReasonStatus.EXAMINED
    assert reason_status(UNEXAMINED) is ReasonStatus.UNEXAMINED
    for revision in (0, Principle.TRIVIAL_IS_A_ROLE.revision + 1):
        with pytest.raises(ValueError, match="judged at"):
            Reason(Principle.TRIVIAL_IS_A_ROLE, "organization churn", revision=revision)


def test_the_kinds_declare_how_their_roles_with_several_holders_divide_into_statements() -> None:
    declared = {
        event_type: (
            sorted(role.value for role in kind.split_roles),
            sorted(role.value for role in kind.shared_roles),
        )
        for event_type, kind in KINDS.items()
        if kind.split_roles or kind.shared_roles
    }

    assert declared == {
        "war.arc": ([], ["actor", "target"]),
        "world.ranking_changed": ([], ["beneficiary", "loser"]),
        "faction.space_operation": ([], ["side"]),
        "federation.lifecycle": ([], ["side"]),
        "nation.diplomatic_reversal": ([], ["side"]),
        "nation.diplomatic_realignment": (["target"], []),
        "faction.takeover_wave": (["target"], []),
        "nation.claims_declared": (["target"], []),
        "nation.conquest": (["actor"], []),
        "nation.expansion": (["target"], []),
        "nation.breakaway": (["target"], []),
        "nation.merger": (["target"], []),
        "nation.alien_facilities_built": ([], ["target"]),
        "nation.alien_facilities_destroyed": ([], ["target"]),
        "nation.megafauna_spawned": ([], ["target"]),
        "nation.megafauna_killed": ([], ["target"]),
    }


@pytest.mark.parametrize(
    ("declared", "problem"),
    [
        (
            {"narrative": True, "split_roles": frozenset({Role.TARGET}), "shared_roles": frozenset({Role.TARGET})},
            "both",
        ),
        ({"split_roles": frozenset({Role.TARGET})}, "narrative-event kind"),
    ],
)
def test_a_role_is_split_or_shared_on_a_narrative_event_kind_only(declared: dict[str, Any], problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        replace(KIND, **declared)


@pytest.mark.parametrize("narrative", [True, False])
def test_a_kind_requiring_metric_shifts_allows_their_omission_count(narrative: bool) -> None:
    kind = EventKind(
        "fixture.shifts",
        lambda event: event.id,
        required=frozenset({"metric_shifts"}),
        optional=frozenset({"note"}),
        base=None,
        reason=UNEXAMINED,
        narrative=narrative,
    )
    assert kind.optional == {"note", "metric_shifts_omitted"}


def test_a_kind_without_metric_shifts_does_not_allow_their_omission_count() -> None:
    assert "metric_shifts_omitted" not in replace(KIND, optional=frozenset()).optional
