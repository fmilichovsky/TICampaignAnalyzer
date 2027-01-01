"""Coverage for tinarrative.narrator.chapters: the chapter plan, chapter packages and continuity.

The packages here are hand-built in the shape of ``events --narrative --format json``; sizes are set with padding
attributes so that each case falls on one step of the planner, with budgets measured against the system prompt.
"""

from __future__ import annotations

import copy
import json
from dataclasses import replace
from typing import Any

import pytest

from tinarrative.config import NarratorSettings
from tinarrative.narrator.chapters import (
    COST_PARTS,
    STANDING_KEYS,
    VIEW_KEYS,
    WORDS_PER_WEIGHT,
    ChapterPlan,
    OverBudget,
    base_options,
    chapter_costs,
    estimate,
    glossary_for,
    minimum_interval_costs,
    narrative_weight,
    plan_chapters,
    validate,
)
from tinarrative.narrator.request import system_prompt
from tinarrative.rendering.glossary import build_glossary
from tinarrative.rendering.trimming import trim_package

QUARTERS = ["2032-01-01T00:00:00", "2032-04-01T00:00:00", "2032-07-01T00:00:00", "2032-10-01T00:00:00"]
QUARTERS.append("2033-01-01T00:00:00")
MONTHS = ["2031-12-01T00:00:00", "2032-01-01T00:00:00", "2032-02-01T00:00:00", "2032-03-01T00:00:00"]
NATIONS = [("nation:1", "Northland", 900.0), ("nation:2", "Southland", 100.0), ("nation:3", "Eastland", None)]
RESISTANCE = {"ref": "faction:15", "name": "Fixture Resistance"}
GLOSSARY = [
    {"ref": "faction:15", "domain": "faction", "name": "Fixture Resistance"},
    {"ref": "faction:16", "domain": "faction", "name": "Fixture Servants"},
    {"ref": "nation:1", "domain": "nation", "name": "Northland"},
    {"ref": "nation:2", "domain": "nation", "name": "Southland"},
    {"ref": "nation:3", "domain": "nation", "name": "Eastland"},
]


def _situation(date: str) -> dict[str, Any]:
    return {
        "date": date,
        "player_faction_name": "Fixture Resistance",
        "nations": [
            {
                "nation": {"ref": ref, "name": name},
                "shares": {},
                "regions": 1,
                "statistics": {"GDP_bn": {"unknown": "missing"} if gdp is None else gdp},
            }
            for ref, name, gdp in NATIONS
        ],
        "world": {"nations": len(NATIONS)},
    }


def _package(
    dates: list[str], narrative: list[dict[str, Any]], atomic: dict[int, list[dict[str, Any]]] | None = None
) -> dict[str, Any]:
    atomic = atomic or {}
    return {
        "campaign": {"key": "fixture"},
        "saves": [{"key": date, "sha256": "0" * 64, "date": date, "situation": _situation(date)} for date in dates],
        "min_significance": "major",
        "constituents": "none",
        "settings": {"narrative": {}},
        "narrative": narrative,
        "narrative_omitted": 0,
        "intervals": [
            {
                "index": position,
                "key": dates[position + 1],
                "not_before": dates[position],
                "date": dates[position + 1],
                "events": atomic.get(position, []),
                "inferred": [],
                "omitted": {"objective": 0, "inferred": 0},
            }
            for position in range(len(dates) - 1)
        ],
        "glossary": GLOSSARY,
    }


def _narrative_event(
    identifier: str,
    start: Any,
    end: Any,
    *,
    start_basis: str = "record",
    significance: str = "major",
    open: bool = False,
    intervals: tuple[str, ...] = (),
    constituents: tuple[str, ...] = (),
    roles: list[dict[str, Any]] | None = None,
    padding: int = 0,
) -> dict[str, Any]:
    return {
        "id": identifier,
        "event_type": "faction.takeover",
        "significance": significance,
        "start": start,
        "start_basis": start_basis,
        "end": end,
        "open": open,
        "intervals": list(intervals),
        "roles": roles if roles is not None else [{"role": "actor", "entity": RESISTANCE}],
        "attributes": {"note": "x" * padding},
        **({"constituents": list(constituents)} if constituents else {}),
    }


def _atomic(identifier: str, *, padding: int = 0, constituents: tuple[str, ...] = ()) -> dict[str, Any]:
    return {
        "id": identifier,
        "event_type": "nation.control_changed",
        "entities": [],
        "attributes": {"note": "y" * padding},
        "constituents": list(constituents),
    }


def _budget(extra: int, **changes: int) -> NarratorSettings:
    """Character-counted settings: the system prompt plus ``extra`` characters."""
    return replace(NarratorSettings(), max_input_tokens=len(system_prompt()) + extra, chars_per_token=1, **changes)


def _plan(package: dict[str, Any], settings: NarratorSettings, **options: str) -> ChapterPlan:
    plan = plan_chapters(package, base_options(**options), settings)
    assert isinstance(plan, ChapterPlan)
    return plan


def _embedded(plan: ChapterPlan, index: int) -> dict[str, Any]:
    content = plan.chapters[index].request["messages"][0]["content"]
    return json.loads(content.partition("```json\n")[2].rpartition("\n```")[0])  # type: ignore[no-any-return]


def _block(plan: ChapterPlan, index: int) -> str:
    return str(plan.chapters[index].request["messages"][0]["content"]).partition("\n\n")[0]


def _quarterly(padding: dict[int, int] | None = None) -> dict[str, Any]:
    """One narrative event per quarter, of ``padding`` characters."""
    padding = padding or {}
    narrative = [
        _narrative_event(
            f"ne{position}@{QUARTERS[position + 1]}",
            QUARTERS[position],
            QUARTERS[position + 1],
            intervals=(QUARTERS[position + 1],),
            padding=padding.get(position, 0),
        )
        for position in range(4)
    ]
    return _package(QUARTERS, narrative)


def test_only_the_mergers_in_the_expansion_are_told_inside_it() -> None:
    def gain(key: str, kind: str, actor: int, target: int, *children: str) -> dict[str, Any]:
        roles = [
            {"role": role, "entity": {"ref": f"nation:{number}"}}
            for role, number in (("actor", actor), ("target", target))
        ]
        event = _narrative_event(
            key, QUARTERS[0], QUARTERS[1], roles=roles, intervals=(QUARTERS[1],), constituents=children
        )
        return {**event, "event_type": kind, "attributes": {"method": kind}}

    direct = gain("direct", "nation.merger", 1, 2)
    via = gain("via", "nation.merger", 1, 3)
    bloc = gain("bloc", "federation.lifecycle", 1, 3, "via")
    run = gain("run", "nation.expansion", 1, 2, "direct", "bloc", "cession")
    separate = [
        gain("reverse", "nation.merger", 2, 1),
        gain("later", "nation.merger", 1, 4),
        gain("cession", "nation.cession", 1, 5),
        gain("open", "federation.lifecycle", 1, 2),
    ]
    doc = {
        "campaign": {},
        "skipped": [],
        "saves": [],
        "intervals": [],
        "narrative": [run, bloc, direct, via, *separate],
    }
    events = trim_package(doc, top_economies=0)["narrative"]
    package = _package(QUARTERS, events)
    chapter = _embedded(_plan(package, NarratorSettings()), 0)
    roots = {item["id"]: item for item in chapter["narrative"]}
    assert set(roots) == {"run", "reverse", "later", "cession", "open"}
    assert narrative_weight(events) == narrative_weight(roots.values())
    steps = {item["id"]: item for item in roots["run"]["unifications"]}
    assert set(steps) == {"direct", "bloc"}
    (nested,) = steps["bloc"]["unifications"]
    for original, step in [(direct, steps["direct"]), (via, nested)]:
        assert all(step[key] == original[key] for key in ("id", "roles", "end", "attributes"))


def test_a_concluding_merger_appears_only_in_the_chapter_that_finishes_the_federation() -> None:
    bloc = _narrative_event("bloc", QUARTERS[0], QUARTERS[2], intervals=tuple(QUARTERS[1:3]), constituents=("gain",))
    bloc.update(event_type="federation.lifecycle", standings={QUARTERS[1]: {"attributes": {"formed": True}}})
    merger = _narrative_event("gain", QUARTERS[1], QUARTERS[2], intervals=(QUARTERS[2],))
    merger.update(event_type="nation.merger", told_by="bloc")
    package = _package(QUARTERS[:3], [bloc, merger, *_quarterly({0: 12000, 1: 12000})["narrative"][:2]])
    plan = _plan(package, _budget(20000))
    first, second = (_embedded(plan, index) for index in range(2))
    assert "nation.merger" not in json.dumps(first)
    assert all(item["id"] != "gain" for item in second["narrative"])
    (continuing,) = second["continuity"]["continuing"]
    (step,) = continuing["unifications"]
    assert step["id"] == "gain" and step["end"] == QUARTERS[2]


def _diplomacy(identifier: str, score: int, *steps: dict[str, Any]) -> dict[str, Any]:
    dates = sorted({step["date"] for step in steps})
    reversal = identifier == "reversal"
    start = QUARTERS[QUARTERS.index(dates[-1] if reversal else dates[0]) - 1]
    return {
        **_narrative_event(identifier, start, dates[-1], intervals=tuple(dates)),
        "event_type": "nation.diplomatic_reversal" if reversal else "nation.diplomatic_realignment",
        "score": score,
        "attributes": {"relation_changes": list(steps)},
    }


@pytest.mark.parametrize(
    ("scores", "primary"),
    [
        ({"north": 61}, "north"),
        ({"south": 62}, "south"),
        ({"north": 61, "south": 62}, "south"),
        ({"south": 61, "north": 61}, "north"),
        ({"north": 61, "south": 61}, "north"),
    ],
)
def test_only_the_strongest_selected_national_account_tells_a_shared_alliance(
    scores: dict[str, int], primary: str
) -> None:
    shared = {"event_id": "atomic-alliance", "date": QUARTERS[1], "relation": "allies", "transition": "added"}
    accounts = []
    for name, score in scores.items():
        partner = "south" if name == "north" else "north"
        other = {**shared, "event_id": f"atomic-{name}", "nation": "east"}
        account = _diplomacy(name, score, {**shared, "nation": partner}, other)
        account["attributes"].update(partner_count=2, allies_gained=[partner, "east"])
        accounts.append(account)
    package = _package(QUARTERS, accounts)
    original = copy.deepcopy(package)
    chapter = _embedded(_plan(package, NarratorSettings()), 0)
    assert package == original
    assert "atomic-" not in json.dumps(chapter)
    for account in chapter["narrative"]:
        attributes = account["attributes"]
        alliance, other = attributes["relation_changes"]
        assert alliance.get("context_only") is (None if account["id"] == primary else True)
        assert "context_only" not in other
        assert attributes["partner_count"] == len(attributes["allies_gained"]) == 2
        assert attributes["allies_gained"] == [alliance["nation"], other["nation"]]


def test_reversal_takes_only_its_two_steps_from_both_national_accounts() -> None:
    loss = {"event_id": "atomic-loss", "date": QUARTERS[1], "relation": "rivals", "transition": "removed"}
    gain = {"event_id": "atomic-gain", "date": QUARTERS[2], "relation": "allies", "transition": "added"}
    later = {**gain, "event_id": "atomic-later", "date": QUARTERS[4]}
    undo = {**gain, "event_id": "atomic-undo", "date": QUARTERS[3], "transition": "removed"}
    accounts = [
        _diplomacy("north", 70, loss, gain, undo, later),
        _diplomacy("south", 71, loss, gain),
        _diplomacy("reversal", 51, loss, gain),
    ]
    chapter = _embedded(_plan(_package(QUARTERS, accounts), NarratorSettings()), 0)
    assert "atomic-" not in json.dumps(chapter)
    north, south, reversal = [event["attributes"]["relation_changes"] for event in chapter["narrative"]]
    assert [step["date"] for step in reversal] == QUARTERS[1:3]
    assert all("context_only" not in step for step in reversal + north[2:])
    assert all(step["context_only"] for step in north[:2] + south)


def test_a_future_reversal_cannot_silence_a_standing_but_takes_priority_over_a_continuation() -> None:
    loss = {"event_id": "atomic-loss", "date": QUARTERS[1], "relation": "rivals", "transition": "removed"}
    gain = {"event_id": "atomic-gain", "date": QUARTERS[2], "relation": "allies", "transition": "added"}
    nation = _diplomacy("north", 70, loss, gain)
    nation["standings"] = {QUARTERS[1]: {"attributes": {"relation_changes": [loss]}}}
    package = _package(
        QUARTERS[:3],
        [nation, _diplomacy("reversal", 51, loss, gain), *_quarterly({0: 12000, 1: 12000})["narrative"][:2]],
    )
    plan = _plan(package, _budget(20000))
    first, second = (_embedded(plan, index) for index in range(2))
    assert "atomic-" not in json.dumps([first, second])
    assert "context_only" not in json.dumps(first)
    assert "context_only" not in json.dumps(second["narrative"])
    [continuing] = second["continuity"]["continuing"]
    assert all(step["context_only"] for step in continuing["attributes"]["relation_changes"])


def test_a_small_package_is_one_whole_chapter() -> None:
    package = _quarterly()

    plan = _plan(package, NarratorSettings())

    assert len(plan.chapters) == 1
    chapter = plan.chapters[0]
    assert (chapter.part, chapter.covers) == ("whole", (QUARTERS[0], QUARTERS[-1]))
    assert _block(plan, 0) == "chapter: 1 of 1\npart: whole\ncovers: 2032-01-01 to 2033-01-01\nlength: about 48 words"
    embedded = _embedded(plan, 0)
    assert embedded["narrative"] == [_unplaced(event) for event in package["narrative"]]
    assert all("intervals" in event for event in package["narrative"])  # the planner's input keeps them
    assert not any("intervals" in event for event in embedded["narrative"])
    assert embedded["chapter"] == {
        "index": 1,
        "count": 1,
        "part": "whole",
        "covers": {"from": QUARTERS[0], "to": QUARTERS[-1]},
    }
    assert embedded["continuity"] == {"continuing": [], "earlier": [], "earlier_omitted": 0}


def test_estimate_uses_fractional_chars_per_token_and_rounds_up() -> None:
    assert estimate({"system": "", "messages": [{"content": "abcdef"}]}, 2.4) == 3


def test_chapters_are_runs_of_whole_intervals_within_the_budget() -> None:
    package = _quarterly({position: 20_000 for position in range(4)})
    settings = _budget(30_000)

    plan = _plan(package, settings)

    assert [chapter.part for chapter in plan.chapters] == ["first", "middle", "middle", "last"]
    assert [chapter.covers for chapter in plan.chapters] == list(zip(QUARTERS, QUARTERS[1:], strict=False))
    assert all(chapter.estimate <= settings.max_input_tokens for chapter in plan.chapters)
    for position, chapter in enumerate(plan.chapters):
        assert estimate(chapter.request, 1) == chapter.estimate
        assert [event["id"] for event in _embedded(plan, position)["narrative"]] == [
            package["narrative"][position]["id"]
        ]
    assert _block(plan, 1).startswith("chapter: 2 of 4\npart: middle\ncovers: 2032-04-01 to 2032-07-01\n")


def test_intervals_that_fit_together_share_a_chapter() -> None:
    package = _quarterly({0: 10_000, 1: 10_000, 2: 20_000, 3: 5_000})

    plan = _plan(package, _budget(30_000))

    assert [chapter.covers for chapter in plan.chapters] == [(QUARTERS[0], QUARTERS[2]), (QUARTERS[2], QUARTERS[4])]


def test_the_fewest_chapters_are_cut_where_their_estimates_are_most_even() -> None:
    package = _quarterly({position: 6_000 for position in range(4)})
    settings = _budget(22_000)  # three intervals fit, four do not

    plan = _plan(package, settings)

    # Filling from the start would give three intervals and one.
    assert [chapter.covers for chapter in plan.chapters] == [(QUARTERS[0], QUARTERS[2]), (QUARTERS[2], QUARTERS[4])]
    assert all(chapter.estimate <= settings.max_input_tokens for chapter in plan.chapters)


def test_chapter_bounds_ignore_calendar_periods() -> None:
    package = _monthly(8_000)
    settings = _budget(22_000)  # two months fit, the quarter does not

    plan = _plan(package, settings)

    assert len(plan.chapters) == 2


def test_a_stretch_over_budget_is_split_at_saves() -> None:
    package = _quarterly({position: 12_000 for position in range(4)})
    settings = _budget(30_000)

    plan = _plan(package, settings)

    assert [chapter.covers for chapter in plan.chapters] == [(QUARTERS[0], QUARTERS[2]), (QUARTERS[2], QUARTERS[4])]
    assert all(chapter.estimate <= settings.max_input_tokens for chapter in plan.chapters)


def _monthly(padding: int) -> dict[str, Any]:
    """One quarter of three monthly intervals, each holding a narrative event of ``padding`` characters."""
    narrative = [
        _narrative_event(
            f"ne{position}@{MONTHS[position + 1]}", MONTHS[position], MONTHS[position + 1], padding=padding
        )
        for position in range(3)
    ]
    return _package(MONTHS, narrative)


def test_a_quarter_over_budget_is_split_at_saves() -> None:
    package = _monthly(12_000)
    settings = _budget(30_000)

    plan = _plan(package, settings)

    assert [chapter.covers for chapter in plan.chapters] == [(MONTHS[0], MONTHS[1]), (MONTHS[1], MONTHS[3])]
    assert sum(chapter.narrative_events for chapter in plan.chapters) == len(package["narrative"])
    assert all(chapter.estimate <= settings.max_input_tokens for chapter in plan.chapters)
    assert "covers: 2032-01-01 to 2032-03-01" in _block(plan, 1)


def _filed(plan: ChapterPlan) -> dict[str, int]:
    return {event["id"]: index for index in range(len(plan.chapters)) for event in _embedded(plan, index)["narrative"]}


def test_a_narrative_event_is_filed_at_the_interval_it_starts_in_whatever_its_start_basis() -> None:
    package = _quarterly({position: 20_000 for position in range(4)})
    start = "2032-05-15T00:00:00"
    package["narrative"][:0] = [
        _narrative_event("recorded", start, QUARTERS[3], start_basis="record"),
        _narrative_event("interval", start, QUARTERS[3], start_basis="interval"),
    ]
    settings = _budget(30_000)

    plan = _plan(package, settings)

    filed = _filed(plan)
    assert plan.chapters[filed["recorded"]].covers == (QUARTERS[1], QUARTERS[2])
    assert plan.chapters[filed["interval"]].covers == (QUARTERS[1], QUARTERS[2])


def test_an_episode_over_several_intervals_is_filed_where_it_starts_with_only_its_own_part() -> None:
    package = _arcs()
    plan = _plan(package, _budget(30_000))

    assert _filed(plan)["arc"] == 0
    arc = {event["id"]: event for event in _embedded(plan, 0)["narrative"]}["arc"]
    entry = next(event for event in package["narrative"] if event["id"] == "arc")
    assert arc == {key: entry[key] for key in VIEW_KEYS if key in entry}


def test_an_open_development_is_filed_where_it_starts_not_in_the_last_interval() -> None:
    package = _arcs()
    for event in package["narrative"][:3]:
        event["start_basis"] = "interval"
        event["end"] = QUARTERS[-1] if event["open"] else event["end"]
    plan = _plan(package, _budget(30_000))

    filed = _filed(plan)
    assert (filed["idle"], filed["running"]) == (0, 0)
    assert {"idle", "running"}.isdisjoint(event["id"] for event in _embedded(plan, 3)["narrative"])
    running = {event["id"]: event for event in _embedded(plan, 0)["narrative"]}["running"]
    assert "attributes" not in running and "constituents" not in running


def test_an_episode_inside_one_interval_is_filed_there_in_full() -> None:
    package = _quarterly({position: 20_000 for position in range(4)})
    package["narrative"][:0] = [
        _narrative_event(
            "inside",
            "2032-05-15T00:00:00",
            QUARTERS[2],
            start_basis="interval",
            intervals=(QUARTERS[2],),
            constituents=(f"ne1@{QUARTERS[2]}",),
            padding=10,
        ),
        _narrative_event("open", QUARTERS[3], QUARTERS[4], open=True, intervals=(QUARTERS[4],), padding=10),
    ]

    plan = _plan(package, _budget(30_000))

    told = {event["id"]: (index, event) for index in range(4) for event in _embedded(plan, index)["narrative"]}
    assert told["inside"] == (1, _unplaced(package["narrative"][0]))
    assert told["open"] == (3, _unplaced(package["narrative"][1]))


def test_an_interval_that_cannot_fit_stops_the_plan_with_the_budget_it_needs() -> None:
    package = _monthly(12_000)
    package["narrative"][1]["attributes"]["note"] = "x" * 40_000
    settings = _budget(30_000)

    result = plan_chapters(package, base_options(), settings)

    assert isinstance(result, OverBudget)
    assert result.interval == MONTHS[2]
    assert result.budget == settings.max_input_tokens
    assert result.needed > len(system_prompt()) + 40_000


def test_a_chapter_is_trimmed_to_what_the_planner_selected_and_the_settings_economies() -> None:
    roles = [{"role": "target", "entity": {"ref": "nation:3", "name": "Eastland"}}]
    package = _package(QUARTERS[:3], [_narrative_event("ne", QUARTERS[0], QUARTERS[1], roles=roles)])

    embedded = _embedded(_plan(package, replace(NarratorSettings(), top_economies=1)), 0)

    assert [save["key"] for save in embedded["saves"]] == [QUARTERS[0], QUARTERS[2]]
    for save, original in zip(embedded["saves"], (package["saves"][0], package["saves"][2]), strict=True):
        assert [nation["nation"]["ref"] for nation in save["situation"]["nations"]] == ["nation:1", "nation:3"]
        assert save["situation"]["world"] == original["situation"]["world"]
        assert save["situation"]["nations"][0] == original["situation"]["nations"][0]
    assert [entry["ref"] for entry in embedded["glossary"]] == ["nation:1", "nation:3"]


def test_a_later_chapter_opens_on_the_closing_save_of_the_one_before() -> None:
    plan = _plan(_quarterly({position: 20_000 for position in range(4)}), _budget(30_000))

    assert [save["key"] for save in _embedded(plan, 0)["saves"]] == QUARTERS[0:2]
    assert [save["key"] for save in _embedded(plan, 2)["saves"]] == QUARTERS[2:4]


def test_continuity_carries_active_developments_and_recalls_the_rest() -> None:
    package = _quarterly({position: 20_000 for position in range(4)})
    package["narrative"][:0] = [
        _narrative_event("open", QUARTERS[0], QUARTERS[-1], open=True, intervals=(QUARTERS[1],)),
        _narrative_event(
            "long",
            QUARTERS[0],
            QUARTERS[2],
            intervals=(QUARTERS[1], QUARTERS[2]),
        ),
        _narrative_event("defining", QUARTERS[0], QUARTERS[1], significance="campaign_defining"),
        _narrative_event("minor", QUARTERS[0], QUARTERS[1], significance="minor"),
    ]

    plan = _plan(package, _budget(30_000))

    second = _embedded(plan, 1)["continuity"]
    assert [event["id"] for event in second["continuing"]] == ["long"]
    assert [event["id"] for event in second["earlier"]] == ["open", "defining", f"ne0@{QUARTERS[1]}"]
    assert second["earlier"][1] == {
        "id": "defining",
        "event_type": "faction.takeover",
        "significance": "campaign_defining",
        "start": QUARTERS[0],
        "start_basis": "record",
        "end": QUARTERS[1],
        "roles": [{"role": "actor", "entity": {"ref": RESISTANCE["ref"]}}],
    }
    third = _embedded(plan, 2)["continuity"]
    assert third["continuing"] == []
    assert [event["id"] for event in third["earlier"]] == [
        "open",
        "long",
        "defining",
        f"ne0@{QUARTERS[1]}",
        f"ne1@{QUARTERS[2]}",
    ]
    assert (plan.chapters[2].continuing, plan.chapters[2].recalled) == (0, 5)


def _arcs() -> dict[str, Any]:
    """Four one-interval chapters and three developments that start in the first, placed by their intervals: an idle
    open one, one with a part in the third and fourth chapters that ends in the fourth, and an open one with a part in
    the third."""
    package = _quarterly({position: 20_000 for position in range(4)})
    keys = QUARTERS[1:]
    arcs = {"idle": (0,), "arc": (0, 2, 3), "running": (0, 2)}
    package["narrative"][:0] = [
        _narrative_event(
            name,
            QUARTERS[0],
            keys[max(places)],
            open=name != "arc",
            intervals=tuple(keys[position] for position in places),
            padding=10,
        )
        for name, places in arcs.items()
    ]
    return package


def _continuing(plan: ChapterPlan, index: int) -> dict[str, dict[str, Any]]:
    return {event["id"]: event for event in _embedded(plan, index)["continuity"]["continuing"]}


def test_an_open_development_with_nothing_in_a_chapter_is_recalled_not_continuing() -> None:
    plan = _plan(_standing_arcs(), _budget(30_000))

    for index in range(1, 4):
        continuity = _embedded(plan, index)["continuity"]
        assert "idle" not in _continuing(plan, index)
        assert "idle" in [event["id"] for event in continuity["earlier"]]


def test_a_development_continues_only_in_the_chapters_where_it_has_a_part() -> None:
    plan = _plan(_standing_arcs(), _budget(30_000))

    assert list(_continuing(plan, 1)) == []
    assert list(_continuing(plan, 2)) == ["arc", "running"]
    assert list(_continuing(plan, 3)) == ["arc"]
    assert [event["id"] for event in _embedded(plan, 1)["continuity"]["earlier"]][:3] == ["idle", "arc", "running"]
    assert (plan.chapters[2].continuing, plan.chapters[3].continuing) == (2, 1)


@pytest.mark.parametrize("basis", [None, "record"])
def test_a_recalled_running_development_takes_the_end_basis_of_its_standing(basis: str | None) -> None:
    package = _standing_arcs()
    arc = next(event for event in package["narrative"] if event["id"] == "arc")
    arc["end_basis"] = "record"  # the whole development's, which the standing's replaces
    for standing in arc["standings"].values():
        del standing["end_basis"]
        if basis is not None:
            standing["end_basis"] = basis

    plan = _plan(package, _budget(30_000))

    recalled = {event["id"]: event for event in _embedded(plan, 1)["continuity"]["earlier"]}["arc"]
    assert recalled.get("end_basis") == basis


def test_without_standings_a_development_continues_only_in_the_chapter_where_it_ends() -> None:
    package = _arcs()
    plan = _plan(package, _budget(30_000))

    # It runs past the third chapter without a standing, so that chapter has no figures of it to tell.
    assert "arc" not in _continuing(plan, 2)
    assert "arc" in _earlier(plan, 2)
    assert _continuing(plan, 3)["arc"]["attributes"] == package["narrative"][1]["attributes"]
    assert "constituents" not in _continuing(plan, 3)["arc"]


def test_an_open_development_carries_its_attributes_in_the_chapter_of_its_last_constituent() -> None:
    package = _arcs()
    plan = _plan(package, _budget(30_000))

    running = next(event for event in package["narrative"] if event["id"] == "running")
    assert _continuing(plan, 2)["running"]["attributes"] == running["attributes"]
    assert "running" not in _continuing(plan, 3)
    # An idle open one has its last constituent in the chapter it is filed in, so that chapter tells it in full.
    idle = next(event for event in package["narrative"] if event["id"] == "idle")
    assert {event["id"]: event for event in _embedded(plan, 0)["narrative"]}["idle"] == _unplaced(idle)


def test_an_open_development_active_at_the_last_save_carries_its_attributes_there() -> None:
    package = _arcs()
    package["narrative"][2]["intervals"].append(QUARTERS[4])

    running = _continuing(_plan(package, _budget(30_000)), 3)["running"]

    assert running["attributes"] == package["narrative"][2]["attributes"]
    assert "constituents" not in running


def _earlier(plan: ChapterPlan, index: int) -> list[str]:
    return [event["id"] for event in _embedded(plan, index)["continuity"]["earlier"]]


def _grouped() -> dict[str, Any]:
    """``_standing_arcs`` with three developments filed in the first chapter whose only part in the third is a
    development: one filed there, one continuing there, and a member of the group told in the first chapter."""
    package = _standing_arcs()
    keys = QUARTERS[1:]
    groups = {"filed_there": f"ne2@{keys[2]}", "via_arc": "arc", "via_member": "member"}
    member = _narrative_event("member", QUARTERS[0], keys[2], intervals=(keys[0], keys[2]))
    package["narrative"][:0] = [
        *(
            _narrative_event(name, QUARTERS[0], keys[2], intervals=(keys[0], keys[2]), constituents=(part,))
            for name, part in groups.items()
        ),
        {**member, "member_of": "via_member"},
    ]
    return package


def test_a_development_continues_through_a_development_only_where_the_chapter_lists_that_one() -> None:
    plan = _plan(_grouped(), _budget(30_000))

    continuing = _continuing(plan, 2)
    assert continuing["filed_there"]["constituents"] == [f"ne2@{QUARTERS[3]}"]
    assert continuing["via_arc"]["constituents"] == ["arc"]
    assert "via_member" not in continuing
    assert "via_member" in _earlier(plan, 2)


def test_no_continuing_view_is_left_with_neither_constituents_nor_attributes() -> None:
    plan = _plan(_grouped(), _budget(30_000))

    for index in range(len(plan.chapters)):
        for view in _embedded(plan, index)["continuity"]["continuing"]:
            assert view.get("constituents") or view.get("attributes"), (index, view["id"])


def _continuation(significance: str = "major") -> dict[str, Any]:
    dates = QUARTERS[:4]
    event = _narrative_event(
        "development",
        dates[0],
        dates[-1],
        significance=significance,
        intervals=tuple(dates[1:]),
        constituents=("atomic",),
    )
    changes = [{"date": date} for date in dates[1:]]
    event["standings"] = {
        date: {"attributes": {"count": i, "changes": changes[:i]}} for i, date in enumerate(dates[1:-1], 1)
    }
    event["attributes"] = {"count": len(changes), "changes": changes}
    # Padding the closing save as well forces an input split without adding weight.
    pad = _narrative_event("pad", dates[0], dates[1], significance="trivial", padding=20_000)
    return _package(dates, [event, pad], {2: [_atomic("atomic")]})


@pytest.mark.parametrize("level", ["campaign_defining", "major", "minor", "trivial"])
def test_a_continuation_gets_half_weight_once_for_all_its_new_evidence(level: str) -> None:
    package = _continuation(level)
    plan = _plan(package, _budget(30_000, max_output_tokens=1000))
    full = narrative_weight(package["narrative"]) * WORDS_PER_WEIGHT
    assert plan.length == (full or None)  # all in one chapter
    assert len(plan.chapters) == 1

    package["saves"][-1]["situation"]["world"]["padding"] = "x" * 20_000
    plan = _plan(package, _budget(30_000))
    assert len(plan.chapters) == 2
    assert plan.chapters[1].narrative_events == 0
    assert plan.length == (full + full // 2 or None)
    if full:
        assert _block(plan, 0).endswith(f"about {full} words")
        assert _block(plan, 1).endswith(f"about {full // 2} words")
    view = _continuing(plan, 1)["development"]
    assert "constituents" not in view
    assert view["attributes"]["count"] == 3
    assert view["progress"]["count"] == {"delta": 2}
    assert view["progress"]["changes"]["positions"] == [2, 3]


def test_an_unchanged_standing_adds_no_length_or_future_evidence() -> None:
    package = _standing_arcs()
    arc = package["narrative"][1]
    arc["standings"][QUARTERS[3]]["attributes"] = arc["standings"][QUARTERS[1]]["attributes"]
    plan = _plan(package, _budget(30_000))
    view = _continuing(plan, 2)["arc"]
    assert "progress" not in view
    assert view["attributes"] == arc["standings"][QUARTERS[1]]["attributes"]
    assert _block(plan, 2).endswith("about 18 words")  # filed event and running, no extra for arc


def test_a_fixed_length_can_fit_only_by_sharing_with_a_continuation() -> None:
    package = _continuation("minor")
    settings = _budget(30_000, max_output_tokens=60)
    plan = plan_chapters(package, {}, settings, length=30)
    assert isinstance(plan, ChapterPlan)
    assert plan.length == 30
    assert _block(plan, 0).endswith("about 20 words")
    assert _block(plan, 1).endswith("about 10 words")
    assert all(chapter.estimate <= settings.max_input_tokens for chapter in plan.chapters)


def test_a_fixed_length_splits_only_as_often_as_the_final_shares_require() -> None:
    event = _narrative_event("development", QUARTERS[0], QUARTERS[-1], intervals=tuple(QUARTERS[1:]))
    event["standings"] = {date: {"attributes": {"count": i}} for i, date in enumerate(QUARTERS[1:-1], 1)}
    event["attributes"] = {"count": 4}
    # Two chapters would ask for 27 and 13 words. A third gives the opening room.
    plan = plan_chapters(_package(QUARTERS, [event]), {}, _budget(30_000, max_output_tokens=60), length=40)
    assert isinstance(plan, ChapterPlan)
    assert len(plan.chapters) == 3
    for i, words in enumerate((20, 10, 10)):
        assert _block(plan, i).endswith(f"about {words} words")


def test_a_continuation_only_interval_can_exceed_either_budget() -> None:
    events = []
    for i, date in enumerate(QUARTERS[1:-1]):
        event = _narrative_event(str(i), QUARTERS[i], QUARTERS[-1], intervals=(date, QUARTERS[-1]))
        event["standings"] = {date: {"attributes": {"count": 1}}}
        event["attributes"] = {"count": 2, "note": "x" * 10_000}
        events.append(event)
    package = _package(QUARTERS, events)
    # Each opening needs 12 words. The three continuations together need 18.
    assert plan_chapters(package, {}, _budget(50_000, max_output_tokens=36)) == OverBudget(
        QUARTERS[-1], 54, 36, kind="output"
    )
    settings = _budget(25_000)
    costs = minimum_interval_costs(package, {}, settings)
    needed = costs["intervals"][-1]["total"]
    assert plan_chapters(package, {}, settings) == OverBudget(QUARTERS[-1], needed, settings.max_input_tokens)


def test_dated_changes_identify_new_activity_even_without_opening_figures() -> None:
    package = _continuation()
    del package["narrative"][0]["standings"]
    package["saves"][-1]["situation"]["world"]["padding"] = "x" * 20_000
    plan = _plan(package, _budget(30_000))
    view = _continuing(plan, 1)["development"]
    positions = [
        i for i, change in enumerate(view["attributes"]["changes"], 1) if change["date"] > plan.chapters[1].covers[0]
    ]
    assert positions and 1 not in positions
    assert view["progress"] == {"changes": {"positions": positions, "added": len(positions)}}
    assert _block(plan, 1).endswith("about 6 words")


def test_a_wave_member_is_neither_continuing_nor_recalled() -> None:
    package = _quarterly({position: 20_000 for position in range(4)})
    member = _narrative_event("member", QUARTERS[0], QUARTERS[1], open=True, intervals=(QUARTERS[1], QUARTERS[2]))
    package["narrative"][:0] = [{**member, "member_of": "wave"}]

    plan = _plan(package, _budget(30_000))

    for index in range(1, len(plan.chapters)):
        continuity = _embedded(plan, index)["continuity"]
        assert "member" not in [event["id"] for event in (*continuity["continuing"], *continuity["earlier"])]


def test_the_recall_keeps_the_most_significant_then_the_latest() -> None:
    package = _quarterly({position: 20_000 for position in range(4)})
    package["narrative"][:0] = [
        _narrative_event("defining", QUARTERS[0], QUARTERS[1], significance="campaign_defining")
    ]

    plan = _plan(package, _budget(30_000, recalled_narrative_events=2))

    last = _embedded(plan, 3)["continuity"]
    assert [event["id"] for event in last["earlier"]] == ["defining", f"ne2@{QUARTERS[3]}"]
    assert last["earlier_omitted"] == 2
    off = _embedded(_plan(package, _budget(30_000, recalled_narrative_events=0)), 3)["continuity"]
    assert (off["earlier"], off["earlier_omitted"]) == ([], 4)


def test_an_undated_narrative_event_belongs_to_its_first_interval() -> None:
    package = _quarterly({position: 20_000 for position in range(4)})
    package["narrative"].append(_narrative_event("undated", {"unknown": "missing"}, None, intervals=(QUARTERS[3],)))

    plan = _plan(package, _budget(30_000))

    assert [event["id"] for event in _embedded(plan, 2)["narrative"]] == [f"ne2@{QUARTERS[3]}", "undated"]
    assert sum(chapter.narrative_events for chapter in plan.chapters) == len(package["narrative"])


def test_the_length_is_shared_by_significance_weighted_narrative_events() -> None:
    package = _quarterly({position: 20_000 for position in range(4)})
    package["narrative"][0]["significance"] = "campaign_defining"
    package["narrative"][3]["significance"] = "minor"
    settings = _budget(30_000)

    plan = plan_chapters(package, base_options(), settings, length=1000)

    assert isinstance(plan, ChapterPlan)
    lengths = [_block(plan, position).rpartition("length: about ")[2] for position in range(4)]
    assert lengths == ["445 words", "222 words", "222 words", "111 words"]
    assert plan.to_dict()["request"]["length"] == 1000


def test_narrative_weight_counts_top_level_narrative_events_by_significance() -> None:
    events = [
        _narrative_event("defining", QUARTERS[0], QUARTERS[1], significance="campaign_defining"),
        _narrative_event("major", QUARTERS[0], QUARTERS[1]),
        _narrative_event("minor", QUARTERS[0], QUARTERS[1], significance="minor"),
        _narrative_event("trivial", QUARTERS[0], QUARTERS[1], significance="trivial"),
        {**_narrative_event("member", QUARTERS[0], QUARTERS[1]), "member_of": "major"},
    ]

    assert narrative_weight(events) == 4 + 2 + 1


def test_without_a_length_each_point_of_narrative_weight_asks_for_six_words() -> None:
    package = _quarterly()
    package["narrative"][0]["significance"] = "campaign_defining"
    package["narrative"].append({**_narrative_event("member", QUARTERS[0], QUARTERS[1]), "member_of": "x"})

    plan = _plan(package, NarratorSettings())

    assert plan.to_dict()["request"]["length"] == (4 + 2 + 2 + 2) * 6
    assert _block(plan, 0).endswith("\nlength: about 60 words")


def test_a_package_of_trivial_narrative_events_asks_for_no_length() -> None:
    package = _quarterly()
    for event in package["narrative"]:
        event["significance"] = "trivial"

    plan = _plan(package, NarratorSettings())

    assert "length" not in plan.to_dict()["request"]
    assert "length:" not in _block(plan, 0)


def test_intervals_whose_length_needs_more_output_than_the_budget_go_to_separate_chapters() -> None:
    package = _quarterly()  # 12 words a quarter; 60 output tokens leave room for 20

    plan = _plan(package, replace(NarratorSettings(), max_output_tokens=60))

    assert [chapter.covers for chapter in plan.chapters] == list(zip(QUARTERS, QUARTERS[1:], strict=False))
    assert plan.to_dict()["settings"]["max_output_tokens"] == 60


def test_the_output_budget_splits_a_chapter_that_fits_the_input() -> None:
    package = _quarterly()  # 12 words a quarter; 72 output tokens leave room for 24

    plan = _plan(package, replace(NarratorSettings(), max_output_tokens=72))

    assert [chapter.covers for chapter in plan.chapters] == [(QUARTERS[0], QUARTERS[2]), (QUARTERS[2], QUARTERS[4])]


def test_an_interval_whose_length_cannot_fit_the_output_stops_the_plan_with_the_budget_it_needs() -> None:
    package = _monthly(0)  # 12 words a month; 30 output tokens leave room for 10
    settings = replace(NarratorSettings(), max_output_tokens=30)

    result = plan_chapters(package, base_options(), settings)

    assert result == OverBudget(MONTHS[1], 36, 30, kind="output")


def test_the_same_inputs_give_the_same_plan_and_requests() -> None:
    package = _quarterly({position: 20_000 for position in range(4)})
    settings = _budget(30_000)

    first = plan_chapters(package, base_options(), settings, length=800)
    second = plan_chapters(copy.deepcopy(package), base_options(), settings, length=800)

    assert isinstance(first, ChapterPlan) and isinstance(second, ChapterPlan)
    assert json.dumps(first.to_dict()) == json.dumps(second.to_dict())
    assert [chapter.request for chapter in first.chapters] == [chapter.request for chapter in second.chapters]


def test_a_document_that_is_not_a_package_is_a_value_error() -> None:
    with pytest.raises(ValueError, match="not a narrator package"):
        validate({"narrative": [], "glossary": []})
    with pytest.raises(ValueError, match="no key or dates"):
        validate({"saves": [], "intervals": [{"key": "k"}], "narrative": [], "glossary": []})
    with pytest.raises(ValueError, match="no interval"):
        plan_chapters(_package(QUARTERS[:1], []), {}, NarratorSettings())


def _unplaced(event: dict[str, Any]) -> dict[str, Any]:
    """A package entry as a chapter lists it: the planner's ``intervals`` are dropped."""
    return {key: value for key, value in event.items() if key != "intervals"}


def _compact(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def _costed(settings: NarratorSettings) -> tuple[dict[str, Any], dict[str, Any]]:
    """Events filed at the third interval of ``QUARTERS`` — one of each kind, and an open and a recalled earlier one."""
    narrative = [
        _narrative_event(
            "open",
            QUARTERS[0],
            None,
            open=True,
            intervals=(QUARTERS[1], QUARTERS[3]),
            constituents=(f"o@{QUARTERS[3]}",),
            padding=400,
        ),
        _narrative_event("defining", QUARTERS[0], QUARTERS[1], significance="campaign_defining"),
        _narrative_event("self", QUARTERS[2], QUARTERS[3], intervals=(QUARTERS[3],), padding=1000),
        _narrative_event("later", QUARTERS[2], QUARTERS[4], intervals=(QUARTERS[3], QUARTERS[4]), padding=2000),
        _narrative_event(
            "before",
            QUARTERS[0],
            QUARTERS[3],
            start_basis="inferred",
            intervals=(QUARTERS[1], QUARTERS[2], QUARTERS[3]),
            constituents=(f"b@{QUARTERS[3]}",),
            padding=3000,
        ),
    ]
    package = _package(QUARTERS, narrative, {2: [_atomic(f"o@{QUARTERS[3]}"), _atomic(f"b@{QUARTERS[3]}")]})
    return package, minimum_interval_costs(package, base_options(), settings)


def test_a_minimum_interval_cost_splits_into_parts_that_add_up_to_the_total() -> None:
    package, costs = _costed(_budget(30_000))

    assert [(each["key"], each["not_before"], each["date"]) for each in costs["intervals"]] == [
        (interval["key"], interval["not_before"], interval["date"]) for interval in package["intervals"]
    ]
    for each in costs["intervals"]:
        assert list(each["parts"]) == list(COST_PARTS)
        assert sum(each["parts"].values()) == each["total"]


def test_a_minimum_interval_cost_sorts_what_is_told_by_how_it_meets_the_span() -> None:
    package, costs = _costed(_budget(30_000))
    events = {event["id"]: event for event in package["narrative"]}
    parts = costs["intervals"][2]["parts"]

    def view(name: str, *, attributes: bool) -> dict[str, Any]:
        # The chapter lists none of the constituents: they are atomic.
        left_out = ("intervals", "constituents") if attributes else ("attributes", "intervals", "constituents")
        return {key: value for key, value in events[name].items() if key not in left_out}

    assert parts["told_here_self_contained"] == _compact([_unplaced(events["self"])]) - 2
    # Ends later, so the interval it starts in carries only its own part, without its attributes.
    assert parts["told_here_ends_later"] == _compact([view("later", attributes=False)]) - 2
    # Filed where it starts, so nothing told in an interval began before it.
    assert parts["told_here_began_before"] == 0
    # Both have their last constituent here, so both keep their attributes, open or not.
    assert parts["told_earlier"] == _compact([view("open", attributes=True), view("before", attributes=True)]) - 2
    digest = {
        key: events["defining"][key] for key in ("id", "event_type", "significance", "start", "start_basis", "end")
    }
    digest["roles"] = [{"role": "actor", "entity": {"ref": RESISTANCE["ref"]}}]
    assert parts["recalled_digest"] == _compact([digest]) - 2
    assert parts["situation_reports"] > 0
    first = costs["intervals"][0]["parts"]
    assert (first["told_earlier"], first["recalled_digest"]) == (0, 0)


def test_a_minimum_interval_cost_is_what_the_planner_asks_of_the_interval_alone() -> None:
    package = _monthly(12_000)
    package["narrative"][1]["attributes"]["note"] = "x" * 40_000
    settings = _budget(30_000)
    over = plan_chapters(package, base_options(), settings)
    assert isinstance(over, OverBudget)

    costs = minimum_interval_costs(package, base_options(), settings)

    assert {each["key"]: each["total"] for each in costs["intervals"]}[over.interval] == over.needed


def test_a_minimum_interval_cost_does_not_depend_on_the_budget() -> None:
    package = _monthly(12_000)
    tight, wide = _budget(30_000), _budget(300_000)

    assert minimum_interval_costs(package, base_options(), tight) == minimum_interval_costs(
        package, base_options(), wide
    )


def test_a_planned_chapter_cost_splits_its_request_into_parts_that_add_up_to_its_estimate() -> None:
    package = _monthly(12_000)
    plan = _plan(package, _budget(30_000))
    assert len(plan.chapters) > 1

    costs = chapter_costs(plan, package)

    planned = plan.to_dict()["chapters"]
    assert [(each["index"], each["covers"], each["intervals"]) for each in costs] == [
        (chapter["index"], chapter["covers"], chapter["intervals"]) for chapter in planned
    ]
    for each, chapter in zip(costs, planned, strict=True):
        assert list(each["parts"]) == list(COST_PARTS)
        assert sum(each["parts"].values()) == chapter["estimate"]


IDENTITY_KEYS = tuple(key for key in VIEW_KEYS if key not in STANDING_KEYS)
NORTHLAND = {"ref": "nation:1", "name": "Northland"}


def _standing(position: int, targets: int) -> dict[str, Any]:
    """The standing of an ``_arcs`` development at the save closing ``position``, naming ``targets`` targets."""
    return {
        "attributes": {"note": f"as of {position}"},
        "roles": [
            {"role": "actor", "entity": RESISTANCE},
            *({"role": "target", "entity": NORTHLAND} for _ in range(targets)),
        ],
        "end": QUARTERS[position + 1],
        "end_basis": "interval",
        "open": True,
    }


def _standing_arcs() -> dict[str, Any]:
    """``_arcs`` with a standing for ``arc`` and ``running`` at each of their intervals but the last."""
    package = _arcs()
    for event in package["narrative"]:
        if event["id"] in ("arc", "running"):
            event["end_basis"] = "interval"
            event["roles"] = [*event["roles"], {"role": "target", "entity": NORTHLAND}]
            event["standings"] = {key: _standing(QUARTERS.index(key) - 1, targets=0) for key in event["intervals"][:-1]}
    return package


def _filed_view(plan: ChapterPlan, index: int, identifier: str) -> dict[str, Any]:
    return {event["id"]: event for event in _embedded(plan, index)["narrative"]}[identifier]


def test_a_development_running_past_its_chapter_carries_its_standing_at_the_chapters_closing_save() -> None:
    package = _standing_arcs()
    plan = _plan(package, _budget(30_000))

    arc = _filed_view(plan, 0, "arc")
    entry = package["narrative"][1]
    assert arc == {
        **{key: entry[key] for key in IDENTITY_KEYS if key in entry},
        **entry["standings"][QUARTERS[1]],
        "as_of": QUARTERS[1],
    }
    assert arc["significance"] == entry["significance"] and arc["start"] == entry["start"]


def test_a_continuing_development_carries_its_standing_at_the_chapters_closing_save() -> None:
    package = _standing_arcs()
    plan = _plan(package, _budget(30_000))

    arc = _continuing(plan, 2)["arc"]
    assert arc["attributes"] == {"note": "as of 2"}
    assert arc["as_of"] == QUARTERS[3] and arc["end"] == QUARTERS[3]
    assert "constituents" not in arc and "standings" not in arc


def test_the_chapter_where_a_development_ends_carries_its_entry_without_as_of() -> None:
    package = _standing_arcs()
    plan = _plan(package, _budget(30_000))

    arc = _continuing(plan, 3)["arc"]
    entry = package["narrative"][1]
    assert "as_of" not in arc and "standings" not in arc
    assert arc["attributes"] == entry["attributes"] and arc["roles"] == entry["roles"]
    assert arc["end"] == entry["end"]


def test_a_digest_takes_its_end_and_roles_from_the_standing_at_the_chapters_closing_save() -> None:
    package = _standing_arcs()
    plan = _plan(package, _budget(30_000))

    earlier = {event["id"]: event for event in _embedded(plan, 1)["continuity"]["earlier"]}
    standing = package["narrative"][1]["standings"][QUARTERS[1]]
    refs = [{**role, "entity": {"ref": role["entity"]["ref"]}} for role in standing["roles"]]
    assert (earlier["arc"]["end"], earlier["arc"]["roles"]) == (standing["end"], refs)
    assert earlier["arc"]["start"] == package["narrative"][1]["start"]


def test_no_view_dates_past_its_chapter_or_names_a_role_its_standing_does_not() -> None:
    package = _standing_arcs()
    plan = _plan(package, _budget(30_000))
    ends = {event["id"]: event["end"] for event in package["narrative"] if "standings" in event}

    for index, planned in enumerate(plan.chapters):
        embedded = _embedded(plan, index)
        closing = planned.covers[1]
        views = [*embedded["narrative"], *embedded["continuity"]["continuing"], *embedded["continuity"]["earlier"]]
        for view in (view for view in views if view["id"] in ends and ends[view["id"]] > closing):
            assert view["end"] <= closing
            assert NORTHLAND not in [role["entity"] for role in view["roles"]]


def test_only_the_chapters_with_new_figures_gain_length_from_standings() -> None:
    package, plain = _standing_arcs(), _arcs()
    with_standings, without = _plan(package, _budget(30_000)), _plan(plain, _budget(30_000))

    assert narrative_weight(package["narrative"]) == narrative_weight(plain["narrative"])
    assert [planned.covers for planned in with_standings.chapters] == [planned.covers for planned in without.chapters]
    assert with_standings.length == (without.length or 0) + 3 * WORDS_PER_WEIGHT


def test_an_entry_told_in_full_leaves_its_standings_out() -> None:
    package = _standing_arcs()
    package["narrative"][2]["intervals"] = package["narrative"][2]["intervals"][:1]
    package["narrative"][2]["standings"] = {QUARTERS[1]: _standing(0, targets=0)}

    running = _filed_view(_plan(package, _budget(30_000)), 0, "running")

    assert "standings" not in running and "as_of" not in running


def test_a_development_with_no_standing_by_its_chapters_close_carries_only_what_never_changes() -> None:
    package = _standing_arcs()
    del package["narrative"][1]["standings"][QUARTERS[1]]
    plan = _plan(package, _budget(30_000))

    arc = _filed_view(plan, 0, "arc")
    assert arc["as_of"] == QUARTERS[1]
    assert set(STANDING_KEYS).isdisjoint(arc)
    assert arc["id"] == "arc" and arc["start"] == package["narrative"][1]["start"]


# The glossary_for tests call it directly: the narrator_prompt script shares it, and dating needs no planner.
FRANCE = {
    "ref": "nation:1",
    "domain": "nation",
    "name": "European Union",
    "since": QUARTERS[2],
    "former_names": [{"name": "France", "from": QUARTERS[0], "until": QUARTERS[1]}],
    "same_name_as": [{"ref": "federation:2", "from": QUARTERS[2]}],
}
UNION = {
    "ref": "federation:2",
    "domain": "federation",
    "name": "European Union",
    "same_name_as": [{"ref": "nation:1", "from": QUARTERS[2]}],
}


def test_a_chapter_before_a_rename_has_the_old_name_and_no_former_names() -> None:
    assert glossary_for([FRANCE], {"nation:1"}, QUARTERS[1]) == [
        {"ref": "nation:1", "domain": "nation", "name": "France"}
    ]


def test_a_chapter_after_a_rename_has_the_new_name_and_the_old_one_with_when_it_was_last_borne() -> None:
    (entry,) = glossary_for([FRANCE], {"nation:1"}, QUARTERS[3])

    assert entry["name"] == "European Union"
    assert entry["since"] == QUARTERS[2]
    assert entry["former_names"] == [{"name": "France", "from": QUARTERS[0], "until": QUARTERS[1]}]


def test_a_name_another_entity_bears_in_the_chapter_is_not_a_former_name_before_it_is_taken() -> None:
    australia = {
        "ref": "nation:3",
        "domain": "nation",
        "name": "Republic of the Southern Cross",
        "since": QUARTERS[3],
        "former_names": [{"name": "Australia", "from": QUARTERS[0], "until": QUARTERS[2]}],
        "same_name_as": [{"ref": "federation:4", "from": QUARTERS[3]}],
    }
    federation = {
        "ref": "federation:4",
        "domain": "federation",
        "name": "Republic of the Southern Cross",
        "same_name_as": [{"ref": "nation:3", "from": QUARTERS[3]}],
    }

    chapter = glossary_for([australia, federation], {"nation:3", "federation:4"}, QUARTERS[2])

    assert chapter == [
        {"ref": "nation:3", "domain": "nation", "name": "Australia"},
        {"ref": "federation:4", "domain": "federation", "name": "Republic of the Southern Cross"},
    ]


def test_a_shared_name_is_named_once_both_bear_it_and_both_are_referenced() -> None:
    both = {"nation:1", "federation:2"}

    assert [entry.get("same_name_as") for entry in glossary_for([FRANCE, UNION], both, QUARTERS[1])] == [None, None]
    assert [entry["same_name_as"] for entry in glossary_for([FRANCE, UNION], both, QUARTERS[2])] == [
        [{"ref": "federation:2", "from": QUARTERS[2]}],
        [{"ref": "nation:1", "from": QUARTERS[2]}],
    ]
    assert "same_name_as" not in glossary_for([FRANCE, UNION], {"nation:1"}, QUARTERS[3])[0]


def test_a_chapter_glossary_is_dated_to_its_closing_save() -> None:
    package = _quarterly({position: 20_000 for position in range(4)})
    renamed = {
        **FRANCE,
        "name": "Northland",
        "former_names": [{"name": "Westland", "from": QUARTERS[0], "until": QUARTERS[0]}],
    }
    package["glossary"] = [renamed if entry["ref"] == "nation:1" else entry for entry in GLOSSARY]
    plan = _plan(package, _budget(30_000))

    first, last = _embedded(plan, 0), _embedded(plan, len(plan.chapters) - 1)

    assert next(entry for entry in first["glossary"] if entry["ref"] == "nation:1")["name"] == "Westland"
    assert next(entry for entry in last["glossary"] if entry["ref"] == "nation:1")["name"] == "Northland"


def test_a_name_another_entity_bears_at_the_time_is_never_offered_from_saves_to_chapter() -> None:
    saves = [
        {"nation:3": "Australia"},
        {"nation:3": "Australia", "federation:4": "Republic of the Southern Cross"},
        {"nation:3": "Republic of the Southern Cross", "federation:4": "Republic of the Southern Cross"},
    ]
    document = {
        "narrative": [],
        "saves": [
            {
                "date": QUARTERS[position],
                "situation": {"nations": [{"nation": {"ref": ref, "name": name}} for ref, name in step.items()]},
            }
            for position, step in enumerate(saves)
        ],
    }

    chapter = glossary_for(build_glossary(document), {"nation:3", "federation:4"}, QUARTERS[1])

    assert {entry["ref"]: entry for entry in chapter}["nation:3"] == {
        "ref": "nation:3",
        "domain": "nation",
        "name": "Australia",
    }


def _standing_past(name: str, intervals: tuple[str, ...], constituents: tuple[str, ...] = ()) -> dict[str, Any]:
    """A development filed in the first quarter that runs to the last, with a standing at every interval it has."""
    event = _narrative_event(name, QUARTERS[0], QUARTERS[4], intervals=intervals, constituents=constituents, padding=10)
    event["standings"] = {key: {"attributes": {"note": f"as of {key}"}, "end": key} for key in intervals}
    return event


def test_a_development_continues_where_it_has_figures_and_a_part_of_its_own() -> None:
    package = _quarterly({position: 20_000 for position in range(4)})
    package["narrative"][:0] = [_standing_past("own", (QUARTERS[1], QUARTERS[3], QUARTERS[4]))]

    plan = _plan(package, _budget(30_000))

    assert "own" not in _continuing(plan, 1)
    assert "own" in _earlier(plan, 1)
    own = _continuing(plan, 2)["own"]
    assert own["attributes"] == {"note": f"as of {QUARTERS[3]}"} and "constituents" not in own
    assert "own" in _continuing(plan, 3)


def test_a_development_whose_part_in_a_chapter_is_an_untold_development_does_not_continue_there() -> None:
    package = _quarterly({position: 20_000 for position in range(4)})
    member = _narrative_event("member", QUARTERS[0], QUARTERS[3], intervals=(QUARTERS[1], QUARTERS[3]))
    package["narrative"][:0] = [
        _standing_past("via_member", (QUARTERS[1], QUARTERS[3]), constituents=("member",)),
        {**member, "member_of": "via_member"},
    ]

    plan = _plan(package, _budget(30_000))

    assert "via_member" not in _continuing(plan, 2)
    assert "via_member" in _earlier(plan, 2)
