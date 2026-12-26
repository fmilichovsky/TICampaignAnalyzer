"""Trimming: what the narrator package leaves out of the report document."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from tests.narrative.support import declared_attributes
from tinarrative.kinds.control import TAKEOVER, TAKEOVER_WAVE
from tinarrative.model.entities import EntityDomain, EntityId, EntityRef, IdentityConfidence
from tinarrative.model.events import Confidence, DateBasis, Event, EventStatus, Role, Significance
from tinarrative.model.values import to_jsonable
from tinarrative.rendering.trimming import member_digest, referenced, trim_package, trim_situations

ALLY = {
    "ref": "nation:4",
    "state_type": "TINationState",
    "confidence": IdentityConfidence.IN_SAVE_ID.value,
    "name": "Fixture Ally",
}


def _saves(nation: dict[str, Any], faction: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"situation": None}, {"situation": {"nations": [nation], "factions": [faction]}}]


def _body(ref: str, habs: int) -> dict[str, Any]:
    return {"body": {"ref": ref, "name": ref}, "habs": habs}


def test_situation_reports_trim_bookkeeping_and_allies() -> None:
    nation = {
        "nation": {"ref": "nation:1"},
        "seat_basis": "executive_point",
        "unresolved_points": 0,
        "allies": [ALLY, {"unknown": "unresolved"}],
    }
    saves = _saves(nation, {"habs_by_body": []})

    trim_situations(saves, top_economies=0, cast=set())

    assert saves[1]["situation"]["nations"] == [{"nation": {"ref": "nation:1"}}]
    saves = _saves({"allies": {"unknown": "missing"}}, {"habs_by_body": []})

    trim_situations(saves, top_economies=0, cast=set())

    assert saves[1]["situation"]["nations"] == [{}]


def test_unresolved_points_stay_when_not_zero() -> None:
    for value in (2, {"unknown": "missing"}):
        saves = _saves({"unresolved_points": value}, {"habs_by_body": []})

        trim_situations(saves, top_economies=0, cast=set())

        assert saves[1]["situation"]["nations"] == [{"unresolved_points": value}]


def test_defaults_are_dropped_and_set_values_stay() -> None:
    defaults = {"alien": False, "wars": [], "federation": None}
    saves = _saves(dict(defaults), {"habs_by_body": []})

    trim_situations(saves, top_economies=0, cast=set())

    assert saves[1]["situation"]["nations"] == [{}]
    war = {"war": {"ref": "war:1"}, "side": "a"}
    federation = {"ref": "federation:2"}
    unknown = {"unknown": "missing"}
    for set_values in ({"alien": True}, {"wars": [war]}, {"federation": federation}, {"federation": unknown}):
        saves = _saves({**defaults, **set_values}, {"habs_by_body": []})

        trim_situations(saves, top_economies=0, cast=set())

        assert saves[1]["situation"]["nations"] == [set_values]


def test_shares_are_dropped_only_when_they_repeat_the_executive_and_control_points() -> None:
    executive = {"ref": "faction:1", "name": "Fixture"}
    repeated = {"executive": executive, "control_points": 4, "shares": {"faction:1": 4}}
    kept = [
        {**repeated, "shares": {"faction:1": 3}},
        {**repeated, "shares": {"faction:1": 3, "faction:2": 1}},
        {**repeated, "shares": {"faction:2": 4}},
        {**repeated, "shares": {"unknown": "missing"}},
        {**repeated, "executive": {"unknown": "missing"}},
        {**repeated, "shares": {}},
    ]
    saves = _saves(dict(repeated), {"habs_by_body": []})

    trim_situations(saves, top_economies=0, cast=set())

    assert saves[1]["situation"]["nations"] == [{"executive": executive, "control_points": 4}]
    for nation in kept:
        saves = _saves(dict(nation), {"habs_by_body": []})

        trim_situations(saves, top_economies=0, cast=set())

        assert saves[1]["situation"]["nations"] == [nation]


def test_single_hab_bodies_are_counted_not_listed() -> None:
    faction = {
        "faction": {"ref": "faction:15"},
        "habs": 6,
        "habs_by_body": [_body("space_body:1", 1), _body("space_body:2", 3), _body("space_body:3", 1)],
        "fleets": 0,
    }
    saves = _saves({}, faction)

    trim_situations(saves, top_economies=0, cast=set())

    trimmed = saves[1]["situation"]["factions"][0]
    assert list(trimmed) == ["faction", "habs", "habs_by_body", "other_bodies", "fleets"]
    assert trimmed["habs"] == 6
    assert trimmed["habs_by_body"] == [_body("space_body:2", 3)]
    assert trimmed["other_bodies"] == 2


def test_floats_keep_four_significant_digits() -> None:
    values = {"GDP": 263196806407.196, "democracy": 6.818421, "regions": 12, "flag": True, "small": 0.000123456}

    assert _package_of([{"id": "a", "attributes": values}])["narrative"][0]["attributes"] == {
        "GDP": 263200000000.0,
        "democracy": 6.818,
        "regions": 12,
        "flag": True,
        "small": 0.0001235,
    }


def test_a_state_reference_states_its_identity_confidence_only_when_it_is_not_the_in_save_id() -> None:
    nation = EntityId(EntityDomain.NATION, "1")
    certain, *others = [
        _package_of([{"id": "a", "nation": to_jsonable(EntityRef(nation, confidence, "TINationState"))}])["narrative"][
            0
        ]["nation"]
        for confidence in (
            IdentityConfidence.IN_SAVE_ID,
            *(c for c in IdentityConfidence if c is not IdentityConfidence.IN_SAVE_ID),
        )
    ]

    assert certain == {"ref": str(nation)}
    assert others and all(set(other) == {"ref", "confidence"} for other in others)


def test_refs_include_the_holders_of_shares_and_the_allies_named_by_id() -> None:
    node = {"nations": [{"nation": {"ref": "nation:1"}, "shares": {"faction:2": 1}, "allies": ["nation:3"]}]}

    assert referenced(node) == {"nation:1", "faction:2", "nation:3"}


def test_shift_entries_lose_their_event_ids_and_nothing_else() -> None:
    entry = {"nation": {"ref": "nation:1"}, "statistic": "GDP", "events": ["nation.statistic_shifted/nation:1@k"]}
    narrative = [
        {"id": "a", "attributes": {"metric_shifts": [entry], "metric_shifts_omitted": 3, "events": ["kept"]}},
        {"id": "b", "attributes": {"region_count": 2}},
    ]

    assert _package_of(narrative)["narrative"] == [
        {
            "id": "a",
            "attributes": {
                "metric_shifts": [{"nation": {"ref": "nation:1"}, "statistic": "GDP"}],
                "metric_shifts_omitted": 3,
                "events": ["kept"],
            },
        },
        {"id": "b", "attributes": {"region_count": 2}},
    ]


def test_the_narrator_package_drops_the_significance_basis_and_the_contributions_and_keeps_the_score() -> None:
    scaled = {
        "id": "a",
        "score": 70,
        "significance_basis": {"base": 62},
        "contributions": [{"source": "novelty", "input": 1, "points": 8}],
        "sources": [],
    }
    document = {
        "campaign": {},
        "skipped": [],
        "saves": [],
        "narrative": [dict(scaled)],
        "intervals": [{"before": {}, "after": {}, "events": [dict(scaled)], "inferred": [dict(scaled)]}],
    }

    package = trim_package(document, top_economies=10)

    assert package["narrative"] == [{"id": "a", "score": 70}]
    assert package["intervals"][0]["events"] == [{"id": "a", "score": 70}]
    assert package["intervals"][0]["inferred"] == [{"id": "a", "score": 70}]


def test_a_member_digest_keeps_its_headline_and_names_its_wave() -> None:
    nation = EntityRef(EntityId(EntityDomain.NATION, "1"), IdentityConfidence.IN_SAVE_ID)
    date = datetime(2030, 2, 1).isoformat()
    member = Event(
        id=f"{TAKEOVER.event_type}/nation:1@k",
        event_type=TAKEOVER.event_type,
        status=EventStatus.INFERRED,
        confidence=Confidence.MEDIUM,
        date=date,
        date_basis=DateBasis.INTERVAL,
        not_before=date,
        sources=(),
        entities=(nation,),
        attributes=declared_attributes(TAKEOVER.event_type, (("cause", "Politics"),)),
        significance=Significance.MAJOR,
        constituents=("faction.nation_control_changed/nation:1@k",),
        start=date,
        start_basis=DateBasis.INTERVAL,
        end=date,
        end_basis=DateBasis.INTERVAL,
        intervals=("k",),
        roles=((Role.TARGET, nation),),
    )

    wave_id = f"{TAKEOVER_WAVE.event_type}/faction:2@k"
    digest = member_digest(member.to_dict(), wave_id)

    assert set(digest) == {
        "id", "event_type", "significance", "start", "start_basis", "end", "roles", "intervals", "member_of"
    }  # fmt: skip
    assert digest["member_of"] == wave_id


def test_the_narrator_package_trims_constituents_it_does_not_list_and_drops_an_emptied_list() -> None:
    document = {
        "campaign": {},
        "skipped": [],
        "saves": [],
        "narrative": [
            {"id": "wave", "constituents": ["member", "listed", "bookkeeping"]},
            {"id": "member", "constituents": ["bookkeeping"]},
        ],
        "intervals": [{"before": {}, "after": {}, "events": [{"id": "listed"}], "inferred": None}],
    }

    package = trim_package(document, top_economies=10)

    assert package["narrative"] == [{"id": "wave", "constituents": ["member", "listed"]}, {"id": "member"}]


def _duplicating_event() -> dict[str, Any]:
    nation = {"ref": "nation:1"}
    shift = {
        "nation": nation,
        "statistic": "GDP",
        "date": "2030-02-01",
        "date_basis": "interval",
        "not_before": "2030-01-01",
    }
    return {
        "id": "a",
        "entities": [nation],
        "roles": [{"role": "target", "entity": nation}],
        "date": "2030-02-01",
        "date_basis": "interval",
        "not_before": "2030-01-01",
        "start": "2030-01-01",
        "start_basis": "interval",
        "end": "2030-02-01",
        "end_basis": "interval",
        "intervals": ["k"],
        "attributes": {"metric_shifts": [shift, {**shift, "date": "2030-01-15"}]},
    }


def _package_of(narrative: list[dict[str, Any]]) -> dict[str, Any]:
    document = {"campaign": {}, "skipped": [], "saves": [], "narrative": narrative, "intervals": []}
    return trim_package(document, top_economies=0)


def test_the_narrator_package_drops_what_a_narrative_event_states_twice() -> None:
    event = _package_of([_duplicating_event()])["narrative"][0]

    assert "entities" not in event
    assert not {"date", "date_basis", "not_before"} & set(event)
    assert event["intervals"] == ["k"]
    first, second = event["attributes"]["metric_shifts"]
    assert first == {"statistic": "GDP"}
    assert second == {"statistic": "GDP", "date": "2030-01-15"}


def test_a_narrative_event_keeps_a_date_that_differs_from_its_end() -> None:
    raw = {**_duplicating_event(), "end": "2030-03-01", "start": "2029-12-01"}

    event = _package_of([raw])["narrative"][0]

    assert event["date"] == "2030-02-01"
    assert event["not_before"] == "2030-01-01"


def test_shifts_keep_their_nation_when_the_event_has_several_roles() -> None:
    raw = _duplicating_event()
    raw["roles"].append({"role": "actor", "entity": {"ref": "nation:2"}})

    shift = _package_of([raw])["narrative"][0]["attributes"]["metric_shifts"][0]

    assert shift["nation"] == {"ref": "nation:1"}


def test_a_shift_keeps_a_nation_that_is_not_the_events_one_role() -> None:
    raw = _duplicating_event()
    raw["attributes"]["metric_shifts"][0]["nation"] = {"ref": "nation:9"}

    first, second = _package_of([raw])["narrative"][0]["attributes"]["metric_shifts"]

    assert first["nation"] == {"ref": "nation:9"}
    assert "nation" not in second


def _atomic(identifier: str, **fields: Any) -> dict[str, Any]:
    return {
        "id": identifier,
        "event_type": "faction.hab_established",
        "status": "objective",
        "confidence": "high",
        "significance": "minor",
        "score": 40,
        "date": "2030-02-01T00:00:00",
        "date_basis": "interval",
        "not_before": "2030-01-01T00:00:00",
        "entities": [],
        "attributes": {"faction_kinds": {"faction:2": "human"}, "side": "after", "cause": "Politics"},
        "sources": [],
        "constituents": [],
        **fields,
    }


def _one_interval(events: list[dict[str, Any]], inferred: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    interval = {
        "key": "k",
        "not_before": "2030-01-01T00:00:00",
        "date": "2030-02-01T00:00:00",
        "before": {},
        "after": {},
        "changes": {"x": 1},
        "omitted": {"objective": 0, "inferred": None},
        "events": events,
        "inferred": inferred,
    }
    return {"campaign": {}, "skipped": [], "saves": [], "narrative": [], "intervals": [interval]}


def test_an_atomic_event_keeps_its_fields_for_drill_down() -> None:
    recorded = _atomic("r", date="2030-01-15T00:00:00", date_basis="record", not_before="2029-12-01T00:00:00")

    package = trim_package(_one_interval([_atomic("a"), recorded], [_atomic("i")]), top_economies=10)

    kept, dated = package["intervals"][0]["events"]
    assert {"score", "significance", "constituents", "date", "date_basis", "not_before"} <= set(kept)
    assert kept["attributes"] == {"faction_kinds": {"faction:2": "human"}, "side": "after", "cause": "Politics"}
    assert (dated["date"], dated["date_basis"], dated["not_before"]) == (
        "2030-01-15T00:00:00",
        "record",
        "2029-12-01T00:00:00",
    )
    assert "sources" not in kept and "date" in package["intervals"][0]["inferred"][0]


def test_interval_entries_are_trimmed_of_their_audit_data() -> None:
    package = trim_package(_one_interval([_atomic("a")]), top_economies=10)

    assert "changes" not in package["intervals"][0]
    assert "omitted" not in package["intervals"][0]


def _economy(ref: str, gdp: float, regions: int = 3) -> dict[str, Any]:
    return {
        "nation": {"ref": ref},
        "executive": {"ref": "faction:1"},
        "control_points": 3,
        "regions": regions,
        "population": 1000,
        "statistics": {"democracy": 5.0, "militaryTechLevel": 2.5, "GDP": gdp, "spaceFunding_year": 3.0},
        "strength": 4.0,
        "armies": 2,
        "navies": 1,
        "boost": 1.5,
        "mission_control": 2,
    }


DETAIL = ("population", "statistics", "strength", "armies", "navies", "boost", "mission_control")


def test_only_the_top_economies_and_the_cast_keep_statistics_and_assets() -> None:
    nations = [
        _economy("nation:1", 3e12),
        _economy("nation:2", 2e12),
        _economy("nation:3", 1e12),
        _economy("nation:4", 9e12, regions=0),
    ]
    saves = [{"situation": {"nations": nations, "factions": []}}]

    trim_situations(saves, top_economies=1, cast={"nation:3"})

    largest, outside, cast, landless = saves[0]["situation"]["nations"]
    assert largest["statistics"] == {"democracy": 5.0, "GDP_bn": 3000.0}
    assert all(key in largest for key in DETAIL)
    assert cast["statistics"] == {"democracy": 5.0, "GDP_bn": 1000.0}
    assert outside == {
        "nation": {"ref": "nation:2"},
        "executive": {"ref": "faction:1"},
        "control_points": 3,
        "regions": 3,
    }
    assert not any(key in landless for key in DETAIL)


def test_a_nation_named_in_a_role_keeps_its_statistics() -> None:
    nations = [_economy("nation:1", 3e12), _economy("nation:2", 2e12)]
    document = {
        "campaign": {},
        "skipped": [],
        "saves": [{"situation": {"nations": nations, "factions": []}}],
        "narrative": [{"id": "a", "roles": {"target": {"ref": "nation:2"}}}],
        "intervals": [],
    }

    package = trim_package(document, top_economies=0)

    unnamed, named = package["saves"][0]["situation"]["nations"]
    assert "statistics" not in unnamed
    assert named["statistics"]["GDP_bn"] == 2000.0
