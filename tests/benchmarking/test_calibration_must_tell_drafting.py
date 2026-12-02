"""The must-tell drafting tools: draft entries in the ``must-tell`` view, the ``names`` view and the ``blind-spots``
view."""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

import pytest

from tests.benchmarking.calibration_support import SECOND
from tests.benchmarking.test_calibration_must_tell import LIST, SAVES, event, index_of, table
from tests.fixtures import FIXTURES_ROOT
from tests.golden import AssertGolden
from tinarrative.benchmarking.calibration.must_tell import (
    FAR_DAYS,
    MustTellError,
    MustTellInputs,
    parse_list,
    shift_months,
)
from tinarrative.benchmarking.calibration.readout import override_state
from tinarrative.benchmarking.calibration.replay import default_state
from tinarrative.benchmarking.calibration.report_settings import REPORT_SETTINGS
from tinarrative.benchmarking.calibration.views import ViewError, render_views, views_document

GOLDEN = FIXTURES_ROOT / "benchmarking" / "calibration_must_tell_drafting"

DRAFTS = """
[[entries]]
title = "The Resistance takes Japan, recalled"
recalled_dates = 2031-06-01
concerns = ["Resistance", "Japan"]
source = "recalled"
note = "Recalled for mid-2031."

[[entries]]
title = "France and Spain make peace"
recalled_dates = [2031-06-01, 2031-09-01]
concerns = ["France", "Spain"]
source = "recalled"
note = "No event names both."

[[entries]]
title = "Germany grows late"
recalled_dates = 2034-06-01
concerns = ["Germany", "Atlantis"]
source = "recalled"
note = "One name the campaign never had."
"""
DAYS = [save[:10] for save in SAVES]
THEMES = {"nation.expansion": ("Blocs",), "faction.takeover": ("Blocs", "Factions")}


def inputs(text: str) -> MustTellInputs:
    return MustTellInputs(
        lists={"c": parse_list(text, "c")}, theme_types={}, players={"c": "the Resistance"}, type_themes=THEMES
    )


def document(
    text: str = LIST + DRAFTS,
    views: tuple[str, ...] = ("must-tell",),
    *,
    names: tuple[str, ...] = (),
    bases: tuple[str, ...] = (),
) -> dict[str, Any]:
    rows = table()
    index = index_of(rows)
    state = override_state(default_state(index), index, bases=list(bases))
    return views_document(index, {"c": rows}, None, state, views=views, must_tell=inputs(text), names=names)


def drafts(found: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {draft["title"]: draft for draft in found["views"]["must-tell"]["campaigns"]["c"]["drafts"]}


def judged(title: str, ids: str) -> str:
    """The list with ``judged = [ids]`` added to the draft ``title``."""
    marker = f'title = "{title}"\n'
    return (LIST + DRAFTS).replace(marker, f"{marker}judged = [{ids}]\n")


# --- The file -----------------------------------------------------------------------------------------------------


def test_a_draft_entry_carries_recalled_dates_in_place_of_a_period() -> None:
    found = parse_list(LIST + DRAFTS, "c")

    assert all(entry.title in LIST for entry in found.entries)
    single, ranged, _ = found.drafts
    assert (single.recalled, single.judged) == (("2031-06-01", "2031-06-01"), None)
    assert ranged.recalled == ("2031-06-01", "2031-09-01")


def _add(title: str, line: str) -> Any:
    marker = f'title = "{title}"\n'
    return lambda text: text.replace(marker, f"{marker}{line}\n")


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (
            _add("The Resistance takes Japan, recalled", "period = [2030-10-01, 2030-10-01]"),
            "Japan, recalled.*not both",
        ),
        (lambda text: text.replace("recalled_dates = 2031-06-01\n", ""), "Japan, recalled.*period or recalled_dates"),
        (_add("Germany unites", 'judged = ["unites"]'), "Germany unites.*judged"),
        (lambda text: text.replace("[2031-06-01, 2031-09-01]", "[2031-09-01, 2031-06-01]"), "France and Spain"),
        (_add("France and Spain make peace", 'judged = "x"'), "France and Spain.*judged"),
    ],
)
def test_an_invalid_draft_entry_names_the_entry(edit: Any, message: str) -> None:
    with pytest.raises(MustTellError, match=message):
        parse_list(edit(LIST + DRAFTS), "c")


# --- Draft entries ------------------------------------------------------------------------------------------------


def test_a_draft_lists_its_candidates_in_the_widened_window_and_waits_for_judgement() -> None:
    japan = drafts(document())["The Resistance takes Japan, recalled"]

    # Two years either side of mid-2031 runs past both ends of the campaign: the window is every save.
    assert japan["window"] == ["2030-01-01", "2033-01-01"]
    assert [(item["id"], item["first"], item["last"]) for item in japan["candidates"]] == [
        ("take-3", "2030-10-01", "2030-10-01")
    ]
    assert (japan["status"], japan["period"], japan["flags"]) == ("unjudged", None, [])


def test_the_window_snaps_outward_to_the_saves() -> None:
    late = drafts(document())["Germany grows late"]

    # The window opens at the last save by the widened recalled date, and runs past the last save to it.
    opens = shift_months("2034-06-01", -REPORT_SETTINGS.draft_window_months)
    assert late["window"] == [max(day for day in DAYS if day <= opens), DAYS[-1]]


def test_the_judged_candidates_give_the_period_they_span() -> None:
    japan = drafts(document(judged("The Resistance takes Japan, recalled", '"take-3"')))[
        "The Resistance takes Japan, recalled"
    ]

    assert (japan["status"], japan["period"], japan["flags"]) == ("judged", ["2030-10-01", "2030-10-01"], [])
    assert [item["judged"] for item in japan["candidates"]] == [True]


@pytest.mark.parametrize(("days", "flags"), [(FAR_DAYS, []), (FAR_DAYS + 1, ["far from recalled"])])
def test_a_period_too_far_from_the_recalled_dates_is_flagged(days: int, flags: list[str]) -> None:
    # The judged takeover is at the 2030-10-01 save.
    recalled = (date(2030, 10, 1) + timedelta(days=days)).isoformat()
    text = judged("The Resistance takes Japan, recalled", '"take-3"').replace(
        'recalled_dates = 2031-06-01\nconcerns = ["Resistance"',
        f'recalled_dates = {recalled}\nconcerns = ["Resistance"',
    )
    japan = drafts(document(text))["The Resistance takes Japan, recalled"]

    assert japan["flags"] == flags


def test_a_draft_without_a_candidate_takes_its_snapped_recalled_dates_flagged() -> None:
    peace = drafts(document())["France and Spain make peace"]

    assert peace["candidates"] == []
    assert (peace["status"], peace["period"], peace["flags"]) == (
        "no candidate",
        ["2031-01-01", "2032-01-01"],
        ["no candidate"],
    )
    # Judging none of the candidates is the same.
    japan = drafts(document(judged("The Resistance takes Japan, recalled", "")))["The Resistance takes Japan, recalled"]
    assert (japan["status"], japan["period"]) == ("no candidate", ["2031-01-01", "2032-01-01"])


def test_a_judged_event_that_is_no_candidate_is_an_error() -> None:
    with pytest.raises(MustTellError, match="Japan, recalled.*academy"):
        document(judged("The Resistance takes Japan, recalled", '"academy"'))


def test_an_unresolved_name_in_a_draft_is_flagged_not_an_error() -> None:
    late = drafts(document())["Germany grows late"]

    assert late["unresolved"] == ["Atlantis"]
    assert "unresolved name" in late["flags"]
    assert [concern["ids"] for concern in late["concerns"]] == [["nation:1"]]
    # Matched on the concerns that resolve: Greater Germany's events within the window.
    assert [item["id"] for item in late["candidates"]] == ["past", "late"]


def test_a_draft_about_the_whole_world_lists_the_events_of_its_types_that_concern_nobody() -> None:
    world = f"""
[[entries]]
title = "A global first"
recalled_dates = 2031-06-01
concerns = []
types = ["{SECOND}"]
source = "recalled"
note = "A global technology."
"""
    found = drafts(document(LIST + DRAFTS + world))["A global first"]

    # Every SECOND event of the table has an actor: none concerns nobody.
    assert found["candidates"] == []
    # Concerns that all fail to resolve are no world draft: it still finds nothing.
    lost = drafts(document(LIST + DRAFTS + world.replace("concerns = []", 'concerns = ["Atlantis"]')))
    assert lost["A global first"]["candidates"] == []


def test_drafts_take_no_verdict_and_stay_out_of_the_campaign_lines() -> None:
    campaign = document()["views"]["must-tell"]["campaigns"]["c"]

    assert len(campaign["entries"]) == 6
    assert campaign["ratio"]["entries"] == 6
    assert campaign["balance"]["player"]["entries"] + campaign["balance"]["rest"]["entries"] == 6


def test_a_judged_draft_holds_its_events_out_of_every_crowd() -> None:
    text = (
        judged("The Resistance takes Japan, recalled", '"take-3"')
        .replace(
            'concerns = ["Resistance", "Japan"]\nsource = "recalled"\nnote = "Recalled',
            'concerns = ["Academy"]\nsource = "recalled"\nnote = "Recalled',
        )
        .replace('judged = ["take-3"]', 'judged = ["academy"]')
    )
    entries = {entry["title"]: entry for entry in document(text)["views"]["must-tell"]["campaigns"]["c"]["entries"]}

    assert entries["The Resistance takes Japan"]["crowd"] == []


def test_a_list_of_drafts_only_prints() -> None:
    found = document("cutoff = 2031-01-01\n" + DRAFTS)

    assert found["views"]["must-tell"]["campaigns"]["c"]["entries"] == []
    render_views(found)


# --- The names view -----------------------------------------------------------------------------------------------


def test_a_name_finds_each_entity_with_every_name_it_held_and_when() -> None:
    found = document(views=("names",), names=("Germany", "Greater Germany", "korea"))["views"]["names"]

    germany = {
        "id": "nation:1",
        "exact": True,
        "names": [
            {"name": "Germany", "first": "2030-01-01", "last": "2030-04-01"},
            {"name": "Greater Germany", "first": "2030-07-01", "last": "2033-01-01"},
        ],
    }
    lookups = found["campaigns"]["c"]["lookups"]
    assert lookups[0] == {"name": "Germany", "entities": [germany]}
    assert lookups[1]["entities"] == [germany]
    assert [entity["id"] for entity in lookups[2]["entities"]] == ["nation:10", "nation:5"]


def test_a_partial_name_is_marked_inexact_and_an_unknown_one_finds_nothing() -> None:
    lookups = document(views=("names",), names=("Phil", "Atlantis"))["views"]["names"]["campaigns"]["c"]["lookups"]

    assert [(entity["id"], entity["exact"]) for entity in lookups[0]["entities"]] == [("nation:12", False)]
    assert lookups[1]["entities"] == []


def test_without_a_name_the_names_view_lists_the_renamed_entities() -> None:
    found = document(views=("names",))["views"]["names"]["campaigns"]["c"]

    assert found["lookups"] == []
    assert [entity["id"] for entity in found["renamed"]] == ["nation:1"]


def test_a_name_without_the_names_view_is_an_error() -> None:
    with pytest.raises(ViewError, match="names"):
        document(views=("must-tell",), names=("Germany",))


# --- The blind-spots view -----------------------------------------------------------------------------------------


def blind(found: dict[str, Any]) -> dict[str, Any]:
    return found["views"]["blind-spots"]["campaigns"]["c"]


def test_blind_spots_are_the_unmatched_top_level_events_over_the_whole_campaign() -> None:
    found = blind(document(views=("blind-spots",)))

    # Every other top-level event states an entry, counts in its fragmentation or is built from a candidate.
    assert [event["id"] for event in found["within"]] == ["academy", "summit"]
    # Past the cut-off, a block of its own.
    assert [event["id"] for event in found["past"]] == ["past"]
    assert found["cutoff"] == "2031-01-01"


def test_each_blind_spot_carries_its_themes_and_concerns() -> None:
    academy, summit = blind(document(views=("blind-spots",)))["within"]

    assert academy["themes"] == ["Blocs", "Factions"]
    assert academy["concerns"] == ["the Academy", "Japan"]
    assert summit["themes"] == ["Blocs"]
    assert summit["concerns"] == ["Korea"]


def test_blind_spots_list_campaign_defining_events_first() -> None:
    found = blind(document(views=("blind-spots",), bases=(f"{SECOND}=campaign_defining",)))

    assert [(event["id"], event["level"]) for event in found["within"]] == [
        ("summit", "campaign_defining"),
        ("academy", "major"),
    ]


def test_a_judged_draft_holds_its_events_out_of_the_blind_spots() -> None:
    text = LIST + DRAFTS.replace('concerns = ["Resistance", "Japan"]', 'concerns = ["Korea"]\njudged = ["summit"]')

    assert [event["id"] for event in blind(document(text, ("blind-spots",)))["within"]] == ["academy"]


def test_a_campaign_without_a_list_has_no_blind_spots() -> None:
    rows = table()
    index = index_of(rows)
    absent = MustTellInputs(lists={"c": None}, theme_types={}, players={"c": None})
    found = views_document(index, {"c": rows}, None, default_state(index), views=("blind-spots",), must_tell=absent)

    assert blind(found) == {"list": False}
    render_views(found)


# --- Goldens ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "views", "names"),
    [
        ("drafts", ("must-tell",), ()),
        ("blind_spots", ("blind-spots",), ()),
        ("names", ("names",), ("Germany", "Korea")),
    ],
)
def test_the_drafting_views_are_current(
    name: str, views: tuple[str, ...], names: tuple[str, ...], assert_golden: AssertGolden
) -> None:
    text = judged("The Resistance takes Japan, recalled", '"take-3"')
    found = {**document(text, views, names=names), "hash": name}

    assert_golden(render_views(found), GOLDEN / f"{name}.txt")
    assert_golden(json.dumps(found, indent=2) + "\n", GOLDEN / f"{name}.json")


def test_an_exact_name_lists_no_entity_that_only_contains_it() -> None:
    rows = [*table(), event("north", SECOND, "major", 3, ("nation:20", "North Korea", "actor"))]
    index = index_of(rows)
    found = views_document(
        index, {"c": rows}, None, default_state(index), views=("names",), must_tell=inputs(LIST), names=("Korea",)
    )
    lookups = found["views"]["names"]["campaigns"]["c"]["lookups"]

    assert [(entity["id"], entity["exact"]) for entity in lookups[0]["entities"]] == [
        ("nation:10", True),
        ("nation:5", True),
    ]


def test_every_must_tell_and_blind_spot_event_has_its_first_save() -> None:
    must_tell = document()["views"]["must-tell"]["campaigns"]["c"]
    spots = blind(document(views=("blind-spots",)))
    events = [spot for block in ("within", "past") for spot in spots[block]]
    for entry in must_tell["entries"]:
        events += [*entry["candidates"], *entry["shared"], *entry["crowd"]]
    for draft in must_tell["drafts"]:
        events += draft["candidates"]

    assert events and all("first" in item and item["first"] <= (item["at"] or item["first"]) for item in events)
