from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from tests.benchmarking.calibration_support import holders, row
from tinarrative.benchmarking.calibration.concerns import (
    centers_on,
    concerns_match,
    links,
    mentions,
    statements,
    undeclared_roles,
)

SHARED, SPLIT = "shared", "split"


def narrative(*held: tuple[str, str], declared: Mapping[str, str] | None = None) -> dict[str, Any]:
    """A narrative row holding each (role, entity id), its kind declaring ``declared``."""
    found = row("event", "faction.takeover", tier="narrative", entities=tuple(dict.fromkeys(e for _, e in held)))
    return {**found, "roles": holders(held), "declared_roles": dict(declared or {})}


def nations(count: int, start: int = 10) -> list[str]:
    return [f"nation:{n}" for n in range(start, start + count)]


def test_a_shared_role_puts_all_its_holders_in_one_statement() -> None:
    # A war arc with four attackers: one statement every belligerent shares.
    war = narrative(
        *(("actor", entity) for entity in nations(4)),
        ("target", "federation:1"),
        declared={"actor": SHARED, "target": SHARED},
    )

    assert statements(war) == (frozenset({*nations(4), "federation:1"}),)
    assert centers_on(war) == mentions(war) == {*nations(4), "federation:1"}
    assert links(war, [("nation:10",), ("nation:13",), ("federation:1",)])


def test_a_split_role_gives_each_holder_a_statement_with_the_other_roles() -> None:
    wave = narrative(
        ("actor", "faction:1"), *(("target", entity) for entity in nations(12)), declared={"target": SPLIT}
    )

    assert len(statements(wave)) == 12
    # The wave centers on its faction alone, whatever the number of nations taken.
    assert centers_on(wave) == {"faction:1"}
    assert mentions(wave) == {"faction:1", *nations(12)}
    # It links its faction to each nation taken, but no two of those nations.
    assert links(wave, [("faction:1",), ("nation:15",)])
    assert not links(wave, [("nation:10",), ("nation:11",)])


def test_a_realignment_with_several_partners_links_none_of_them_to_each_other() -> None:
    realigned = narrative(
        ("actor", "nation:1"), *(("target", entity) for entity in nations(5)), declared={"target": SPLIT}
    )

    assert links(realigned, [("nation:1",), ("nation:10",)])
    assert not links(realigned, [("nation:10",), ("nation:14",)])
    # A lone concern is linked wherever it is mentioned.
    assert links(realigned, [("nation:14",)])


def test_a_role_its_kind_declared_neither_way_reads_as_split_and_is_reported() -> None:
    undeclared = narrative(("actor", "nation:1"), ("target", "nation:2"), ("target", "nation:3"))
    single = narrative(("actor", "nation:1"), ("target", "nation:2"))

    assert centers_on(undeclared) == {"nation:1"}
    assert not links(undeclared, [("nation:2",), ("nation:3",)])
    assert undeclared_roles(undeclared) == ("target",)
    # A role with one holder makes the same statements either way and owes no declaration.
    assert undeclared_roles(single) == ()
    assert centers_on(single) == {"nation:1", "nation:2"}


def test_only_nations_factions_and_federations_are_in_a_statement() -> None:
    campaign = narrative(
        ("side", "faction:1"),
        ("side", "faction:3"),
        ("body", "space body:4"),
        ("body", "space body:5"),
        declared={"side": SHARED},
    )

    # A body is no concern: it neither makes statements nor owes a declaration.
    assert statements(campaign) == (frozenset({"faction:1", "faction:3"}),)
    assert undeclared_roles(campaign) == ()


def test_a_roleless_row_is_one_shared_statement_of_its_nations_factions_and_federations() -> None:
    losses = row("losses", entities=("faction:1", "faction:2", "ship:1", "ship:2", "space object:3"))
    crowded = row("crowded", entities=tuple(nations(5)))

    assert statements(losses) == (frozenset({"faction:1", "faction:2"}),)
    assert centers_on(crowded) == set(nations(5))
    assert undeclared_roles(crowded) == ()
    assert statements(row("ships", entities=("ship:1",))) == ()


def test_an_entry_with_concerns_matches_an_event_linking_them_all() -> None:
    released = narrative(("actor", "nation:1"), ("beneficiary", "nation:2"))

    assert concerns_match(released, (("Saudi Arabia", ("nation:1",)), ("Caliphate", ("nation:2", "nation:9"))))
    assert not concerns_match(released, (("Iran", ("nation:3",)),))


def test_a_federation_is_a_concern_as_lists_name_blocs() -> None:
    founded = narrative(("actor", "federation:1"))

    assert centers_on(founded) == {"federation:1"}
    assert concerns_match(founded, (("Akhand Bharat", ("federation:1",)),))


def test_an_entry_about_the_world_matches_only_events_mentioning_nobody() -> None:
    milestone = narrative()
    colonised = narrative(("body", "space body:1"))
    ranking = narrative(*(("beneficiary", entity) for entity in nations(6)), declared={"beneficiary": SHARED})

    assert concerns_match(milestone, ())
    assert concerns_match(colonised, ())
    assert not concerns_match(ranking, ())
    assert not concerns_match(row("atomic", entities=("nation:1",)), ())
