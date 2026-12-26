"""Trimming: what the narrator package leaves out of the report document, and a chapter out of the package."""

from __future__ import annotations

import copy
from datetime import datetime
from importlib import resources
from typing import Any

import pytest

from tests.narrative.support import declared_attributes
from tinarrative.kinds.control import TAKEOVER, TAKEOVER_WAVE
from tinarrative.model.entities import EntityDomain, EntityId, EntityRef, IdentityConfidence
from tinarrative.model.events import Confidence, DateBasis, Event, EventStatus, Role, Significance
from tinarrative.model.values import to_jsonable
from tinarrative.narrator.request import PROMPT_FILE
from tinarrative.rendering.trimming import (
    CREATED_KEYS,
    GDP_BN,
    member_digest,
    recalled_digest,
    referenced,
    references,
    trim_chapter,
    trim_package,
    trim_situations,
)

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


def test_the_narrator_prompt_names_every_key_trimming_creates() -> None:
    prompt = resources.files("tinarrative.narrator").joinpath(PROMPT_FILE).read_text(encoding="utf-8")

    assert [key for key in CREATED_KEYS if f"`{key}`" not in prompt] == []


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


def test_the_ref_walk_gives_each_reference_the_name_it_carries_in_document_order() -> None:
    node = [
        {"nation": {"ref": "nation:1", "name": "Fixture Nation"}, "shares": {"faction:2": 1}, "allies": ["nation:3"]},
        {"ref": "nation:1"},
    ]

    assert list(references(node)) == [
        ("nation:1", "Fixture Nation"),
        ("faction:2", None),
        ("nation:3", None),
        ("nation:1", None),
    ]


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
        "id", "event_type", "significance", "start", "start_basis", "end", "end_basis", "roles", "intervals",
        "member_of",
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


def test_the_narrator_package_states_a_date_basis_only_when_it_is_record() -> None:
    shift = {"statistic": "GDP", "date": "2030-01-15", "date_basis": "interval"}
    recorded = {**shift, "date_basis": "record"}
    event = {
        **_duplicating_event(),
        "start_basis": "record",
        "attributes": {"metric_shifts": [shift, recorded]},
        "standings": {"j": {"end_basis": "interval", "attributes": {"metric_shifts": [dict(shift)]}}},
    }

    trimmed = _package_of([event])["narrative"][0]

    assert trimmed["start_basis"] == "record"
    assert "end_basis" not in trimmed
    assert [entry.get("date_basis") for entry in trimmed["attributes"]["metric_shifts"]] == [None, "record"]
    assert trimmed["standings"]["j"] == {"attributes": {"metric_shifts": [{"statistic": "GDP", "date": "2030-01-15"}]}}


@pytest.mark.parametrize(("entry_basis", "event_basis"), [("interval", "record"), ("record", "interval")])
def test_a_metric_shift_keeps_its_date_beside_a_basis_that_differs_from_its_developments(
    entry_basis: str, event_basis: str
) -> None:
    shift = {"statistic": "GDP", "date": "2030-02-01", "date_basis": entry_basis}
    event = {
        **_duplicating_event(),
        "date_basis": event_basis,
        "end_basis": event_basis,
        "attributes": {"metric_shifts": [shift]},
    }

    trimmed = _package_of([event])["narrative"][0]

    assert trimmed["attributes"]["metric_shifts"][0]["date"] == "2030-02-01"
    assert trimmed["attributes"]["metric_shifts"][0].get("date_basis") == (
        "record" if entry_basis == "record" else None
    )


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


def _ranked(ref: str, gdp: float, regions: Any = 1, **fields: Any) -> dict[str, Any]:
    """A nation as the narrator package reports it."""
    return {"nation": {"ref": ref}, "regions": regions, "statistics": {GDP_BN: gdp}, **fields}


def _names(identifier: str, ref: str) -> dict[str, Any]:
    return {"id": identifier, "roles": [{"role": "target", "entity": {"ref": ref}}]}


def _chapter(
    *,
    narrative: list[dict[str, Any]] | None = None,
    continuing: list[dict[str, Any]] | None = None,
    earlier: list[dict[str, Any]] | None = None,
    nations: list[dict[str, Any]] | None = None,
    intervals: list[dict[str, Any]] | None = None,
    package: dict[str, Any] | None = None,
    top_economies: int = 0,
) -> dict[str, Any]:
    return trim_chapter(
        {"glossary": [], **(package or {})},
        saves=[{"situation": {"nations": nations or [], "world": {"nations": 9}}}],
        intervals=intervals or [],
        narrative=narrative or [],
        continuity={"continuing": continuing or [], "earlier": earlier or [], "earlier_omitted": 0},
        top_economies=top_economies,
    )


def _kept(chapter: dict[str, Any]) -> list[str]:
    return [nation["nation"]["ref"] for nation in chapter["saves"][0]["situation"]["nations"]]


def test_a_chapter_drops_atomic_events_and_the_packages_constituents_setting() -> None:
    interval = {"key": "k", "events": [{"id": "a"}], "inferred": [{"id": "i"}]}

    chapter = _chapter(intervals=[interval], package={"constituents": "all", "campaign": {"key": "c"}})

    assert chapter["intervals"] == [{"key": "k"}]
    assert "constituents" not in chapter
    assert chapter["campaign"] == {"key": "c"}


def test_a_chapter_keeps_only_the_constituents_it_lists_and_drops_an_emptied_list() -> None:
    chapter = _chapter(
        narrative=[
            {"id": "told", "constituents": ["continuing", "recalled", "elsewhere"]},
            {"id": "emptied", "constituents": ["elsewhere"]},
        ],
        continuing=[{"id": "continuing", "constituents": ["told", "elsewhere"]}],
        earlier=[{"id": "recalled"}],
    )

    assert chapter["narrative"] == [{"id": "told", "constituents": ["continuing", "recalled"]}, {"id": "emptied"}]
    assert chapter["continuity"]["continuing"] == [{"id": "continuing", "constituents": ["told"]}]


def test_a_carried_event_leaves_out_its_intervals_and_standings() -> None:
    event = {"id": "a", "intervals": ["k"], "standings": {"k": {}}, "start": "2030-01-01"}

    chapter = _chapter(narrative=[event], continuing=[{**event, "id": "b"}])

    assert chapter["narrative"] == [{"id": "a", "start": "2030-01-01"}]
    assert chapter["continuity"]["continuing"] == [{"id": "b", "start": "2030-01-01"}]


def test_a_carried_event_lists_its_constituents_last() -> None:
    event = {"id": "a", "constituents": ["a"], "start": "2030-01-01"}

    (carried,) = _chapter(narrative=[event])["narrative"]

    assert list(carried) == ["id", "start", "constituents"]


def test_trimming_a_chapter_leaves_the_package_as_it_was() -> None:
    event = {"id": "a", "intervals": ["k"], "constituents": ["elsewhere"]}
    package = {"constituents": "all", "narrative": [event], "glossary": [{"ref": "nation:1"}]}
    before = copy.deepcopy(package)

    _chapter(narrative=[event], package=package)

    assert package == before


def test_a_chapter_situation_keeps_the_referenced_nations_and_the_largest_economies() -> None:
    nations = [_ranked(f"nation:{number}", 100.0 - number) for number in range(1, 6)]

    chapter = _chapter(
        narrative=[_names("told", "nation:3")],
        earlier=[_names("recalled", "nation:4")],
        nations=nations,
        top_economies=1,
    )

    assert _kept(chapter) == ["nation:1", "nation:3", "nation:4"]
    assert chapter["saves"][0]["situation"]["world"] == {"nations": 9}


def test_only_a_nation_known_to_hold_regions_takes_an_economy_slot() -> None:
    nations = [
        _ranked("nation:1", 900.0, regions=0),
        _ranked("nation:2", 800.0, regions={"unknown": "missing"}),
        _ranked("nation:3", 100.0),
    ]

    assert _kept(_chapter(nations=nations, top_economies=1)) == ["nation:3"]


def test_a_landless_nation_stays_only_when_the_chapter_tells_it() -> None:
    nations = [_ranked("nation:1", 900.0, regions=0)]
    event = _names("a", "nation:1")

    assert _kept(_chapter(narrative=[event], nations=nations)) == ["nation:1"]
    assert _kept(_chapter(continuing=[event], nations=nations)) == ["nation:1"]
    assert _kept(_chapter(earlier=[event], nations=nations)) == []


def test_a_chapter_glossary_keeps_only_what_the_chapter_references() -> None:
    glossary = [{"ref": f"nation:{number}", "name": f"Fixture {number}"} for number in range(1, 5)]

    chapter = _chapter(
        earlier=[_names("recalled", "nation:1")],
        nations=[_ranked("nation:2", 2.0, allies=["nation:3"]), _ranked("nation:3", 1.0)],
        package={"glossary": glossary},
        top_economies=1,
    )

    assert _kept(chapter) == ["nation:2"]  # an ally is named in the glossary, not reported on
    assert chapter["glossary"] == glossary[:3]


def test_a_recalled_digest_names_who_it_concerns_by_id_alone() -> None:
    entity = {"ref": "nation:1", "name": "Fixture"}
    entry = {
        "id": "a",
        "event_type": "t",
        "significance": "major",
        "start": "2030-01-01",
        "start_basis": "record",
        "end": "2030-02-01",
        "roles": [{"role": "target", "entity": entity}],
        "attributes": {},
    }

    assert recalled_digest(entry) == {
        "id": "a",
        "event_type": "t",
        "significance": "major",
        "start": "2030-01-01",
        "start_basis": "record",
        "end": "2030-02-01",
        "roles": [{"role": "target", "entity": {"ref": "nation:1"}}],
    }
    assert recalled_digest({**entry, "roles": None})["roles"] is None
