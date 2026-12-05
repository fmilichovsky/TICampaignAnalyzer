from __future__ import annotations

from dataclasses import replace
from typing import Any

from tests.benchmarking.calibration_support import holders, row
from tinarrative.benchmarking.calibration.concerns import Holding, concerned, concerns_match, holdings
from tinarrative.benchmarking.calibration.report_settings import REPORT_SETTINGS

CAP = REPORT_SETTINGS.few_holders


def narrative(*held: tuple[str, str]) -> dict[str, Any]:
    """A narrative row holding each (role, entity id)."""
    found = row("event", "faction.takeover", tier="narrative", entities=tuple(dict.fromkeys(e for _, e in held)))
    return {**found, "roles": holders(held)}


def nations(count: int, start: int = 10) -> list[str]:
    return [f"nation:{n}" for n in range(start, start + count)]


def test_every_role_counts_its_nations_and_factions_while_it_has_no_more_holders_than_the_cap() -> None:
    released = narrative(("actor", "nation:1"), ("beneficiary", "nation:2"))
    takeover = narrative(("actor", "faction:1"), ("target", "nation:3"), ("loser", "faction:2"))
    campaign = narrative(("side", "faction:1"), ("side", "faction:3"), ("body", "space body:4"))

    assert concerned(released, REPORT_SETTINGS) == {"nation:1", "nation:2"}
    assert concerned(takeover, REPORT_SETTINGS) == {"faction:1", "nation:3", "faction:2"}
    # A body is no nation or faction: it never counts.
    assert concerned(campaign, REPORT_SETTINGS) == {"faction:1", "faction:3"}


def test_a_role_past_the_cap_counts_none_of_its_holders_and_the_actor_counts_because_it_is_held_alone() -> None:
    wave = narrative(("actor", "faction:1"), *(("target", entity) for entity in nations(CAP + 1)))
    ranking = narrative(*(("beneficiary", entity) for entity in nations(CAP + 3)), ("loser", "nation:1"))

    assert concerned(wave, REPORT_SETTINGS) == {"faction:1"}
    assert concerned(ranking, REPORT_SETTINGS) == {"nation:1"}
    # At the cap a role still counts; the cap is the setting's.
    at_cap = narrative(*(("target", entity) for entity in nations(CAP)))
    assert concerned(at_cap, REPORT_SETTINGS) == set(nations(CAP))
    assert concerned(wave, replace(REPORT_SETTINGS, few_holders=CAP + 1)) == {"faction:1", *nations(CAP + 1)}


def test_an_entity_counts_through_its_role_with_the_fewest_holders() -> None:
    both = narrative(*(("target", entity) for entity in nations(CAP + 1)), ("loser", "nation:10"))

    assert concerned(both, REPORT_SETTINGS) == {"nation:10"}
    assert holdings(both)["nation:10"] == Holding("nation:10", "loser", 1)
    assert holdings(both)["nation:11"] == Holding("nation:11", "target", CAP + 1)


def test_a_roleless_row_is_one_more_role_over_its_nations_and_factions() -> None:
    losses = row("losses", entities=("faction:1", "faction:2", "ship:1", "ship:2", "space object:3", "ship:4"))
    crowded = row("crowded", entities=tuple(nations(CAP + 1)))

    # The ships and habs are no concern and do not count against the cap.
    assert concerned(losses, REPORT_SETTINGS) == {"faction:1", "faction:2"}
    assert holdings(losses)["faction:1"] == Holding("faction:1", None, 2)
    assert concerned(crowded, REPORT_SETTINGS) == set()


def test_an_entry_with_concerns_matches_an_event_concerning_each_of_them() -> None:
    released = narrative(("actor", "nation:1"), ("beneficiary", "nation:2"))

    assert concerns_match(released, (("Saudi Arabia", ("nation:1",)), ("Caliphate", ("nation:2", "nation:9"))))
    assert not concerns_match(released, (("Iran", ("nation:3",)),))


def test_a_federation_is_a_concern_as_lists_name_blocs() -> None:
    founded = narrative(("actor", "federation:1"))

    assert concerned(founded, REPORT_SETTINGS) == {"federation:1"}
    assert concerns_match(founded, (("Akhand Bharat", ("federation:1",)),))


def test_an_entry_about_the_world_matches_only_events_naming_no_concern_entity_in_any_role() -> None:
    milestone = narrative()
    colonised = narrative(("body", "space body:1"))
    ranking = narrative(*(("beneficiary", entity) for entity in nations(CAP + 3)))

    assert concerns_match(milestone, ())
    assert concerns_match(colonised, ())
    # The entrants are past the cap, yet a ranking change names nations: it is no world event.
    assert not concerns_match(ranking, ())
    assert not concerns_match(row("atomic", entities=("nation:1",)), ())
