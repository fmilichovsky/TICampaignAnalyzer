"""The must-tell drafting tools: draft entries in the ``must-tell`` view, the ``names`` view and the ``blind-spots``
view."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from typing import Any

import pytest

from tests.benchmarking.calibration_support import MEMBER, SECOND, assert_view_goldens, calibration_document
from tests.benchmarking.test_calibration_must_tell import (
    LIST,
    RESISTANCE,
    SAVES,
    event,
    events_listed,
    index_of,
    table,
)
from tests.fixtures import FIXTURES_ROOT
from tests.golden import AssertGolden
from tinarrative.benchmarking.calibration.must_tell import (
    CANDIDATES_CAP,
    DRAFT_CANDIDATES_CAP,
    FAR_DAYS,
    MustTellError,
    MustTellInputs,
    group_blind_spots,
    parse_list,
    shift_months,
)
from tinarrative.benchmarking.calibration.must_tell_finalize import finalize_list
from tinarrative.benchmarking.calibration.report_settings import REPORT_SETTINGS
from tinarrative.benchmarking.calibration.state import StateFlags, default_state, report_state
from tinarrative.benchmarking.calibration.views import TIERS, ViewError, render_views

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
    labels: dict[str, str] | None = None,
    entry: str | None = None,
    extra: list[dict[str, Any]] | None = None,
    group: bool = False,
) -> dict[str, Any]:
    """The views of ``text`` over the must-tell table and ``extra`` rows, relabelled by id with ``labels``."""
    rows = [{**row, "label": (labels or {}).get(row["id"], row["label"])} for row in [*table(), *(extra or [])]]
    index = index_of(rows)
    state = report_state(None, StateFlags(type_bases=list(bases)), index)
    return calibration_document(
        index,
        {"c": rows},
        None,
        state,
        views=views,
        must_tell=inputs(text),
        names=names,
        entry=entry,
        group=group,
    )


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
    # The wave links the Resistance to Japan in one of its statements, as the takeover it keeps does.
    assert [(item["id"], item["first"], item["last"]) for item in japan["candidates"]] == [
        ("wave", "2030-10-01", "2030-10-01"),
        ("take-3", "2030-10-01", "2030-10-01"),
    ]
    assert (japan["status"], japan["period"], japan["flags"]) == ("unjudged", None, [])


def test_a_draft_reads_narrative_rows_only_while_the_events_concern_filter_lists_the_others_when_asked() -> None:
    japan = ("nation:3", "Japan", "target")
    reconstructed = {**event("annexed", MEMBER, "major", 3, RESISTANCE, japan), "tier": "reconstructed"}
    atomic = {**event("seized", "atomic.thing", "minor", 3, RESISTANCE, japan), "tier": "atomic"}
    atomic["roles"] = atomic["declared_roles"] = None
    extra = [reconstructed, atomic]

    candidates = {
        item["id"] for item in drafts(document(extra=extra))["The Resistance takes Japan, recalled"]["candidates"]
    }
    assert {"annexed", "seized"}.isdisjoint(candidates)

    # Both rows link the draft's concerns inside its window; only narrative rows are candidates.
    assert candidates == {"wave", "take-3"}
    # The wave cites both, as an expansion cites the annexation behind it, so the events view reaches them.
    rows = [
        {**item, "cited": [*item["cited"], "annexed", "seized"]} if item["id"] == "wave" else item for item in table()
    ]
    rows += extra
    index = index_of(rows)
    state = report_state(None, StateFlags(type_bases=["nation.expansion=major"]), index)

    def listed(atomic: bool) -> set[str]:
        found = calibration_document(
            index,
            {"c": rows},
            None,
            replace(state, atomic=atomic),
            views=("events",),
            concerns=["the Resistance", "Japan"],
            tiers=TIERS,
        )
        return events_listed(found)

    assert {"annexed", "seized", "wave", "take-3"} <= listed(atomic=True)
    assert {"wave", "take-3"} <= listed(atomic=False) and not {"annexed", "seized"} & listed(atomic=False)


def test_a_cited_only_narrative_row_is_a_draft_candidate() -> None:
    cited = {item for row in table() for item in row["cited"]}

    # take-3 is cited by the wave and is a narrative row: drafts do not filter by package tier.
    assert "take-3" in cited
    found = drafts(document())["The Resistance takes Japan, recalled"]
    assert "take-3" in {item["id"] for item in found["candidates"]}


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
    assert [item["judged"] for item in japan["candidates"]] == [False, True]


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


def test_a_draft_may_be_judged_by_an_exact_label_among_its_candidates() -> None:
    labels = {"take-3": "Japan falls to the Resistance", "academy": "Japan falls to the Academy"}
    text = judged("The Resistance takes Japan, recalled", '"Japan falls to the Resistance"')
    japan = drafts(document(text, labels=labels))["The Resistance takes Japan, recalled"]

    assert (japan["status"], japan["period"]) == ("judged", ["2030-10-01", "2030-10-01"])
    assert [(item["id"], item["judged"]) for item in japan["candidates"]] == [("wave", False), ("take-3", True)]
    # A label resolves among the draft's own candidates only: the Academy's takeover is none of them.
    with pytest.raises(MustTellError, match="Japan, recalled.*Japan falls to the Academy"):
        document(judged("The Resistance takes Japan, recalled", '"Japan falls to the Academy"'), labels=labels)


def test_a_label_two_candidates_share_stops_with_their_ids() -> None:
    labels = {"past": "Greater Germany grows", "late": "Greater Germany grows"}
    text = (LIST + DRAFTS).replace(
        'title = "Germany grows late"\n', 'title = "Germany grows late"\njudged = ["Greater Germany grows"]\n'
    )

    with pytest.raises(MustTellError, match="Germany grows late.*Greater Germany grows.*late, past"):
        document(text, labels=labels)
    # The id still judges one of them.
    found = drafts(document(text.replace('"Greater Germany grows"]', '"past"]'), labels=labels))
    assert found["Germany grows late"]["status"] == "judged"


def test_a_draft_judged_by_label_holds_its_event_out_of_the_blind_spots() -> None:
    text = LIST + DRAFTS.replace('concerns = ["Resistance", "Japan"]', 'concerns = ["Korea"]\njudged = ["Summit"]')

    found = blind(document(text, ("blind-spots",), labels={"summit": "Summit"}))
    assert [event["id"] for event in found["within"]] == ["academy"]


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


# --- One entry ------------------------------------------------------------------------------------------------------


def test_entry_keeps_only_the_entry_or_draft_of_that_title() -> None:
    whole = document()["views"]["must-tell"]["campaigns"]["c"]
    entry = document(entry="Germany unites")["views"]["must-tell"]
    draft = document(entry="France and Spain make peace")["views"]["must-tell"]

    assert [item["title"] for item in entry["campaigns"]["c"]["entries"]] == ["Germany unites"]
    assert entry["campaigns"]["c"]["drafts"] == []
    assert entry["settings"]["entry"] == "Germany unites"
    assert [item["title"] for item in draft["campaigns"]["c"]["drafts"]] == ["France and Spain make peace"]
    assert draft["campaigns"]["c"]["entries"] == []
    # The campaign's lines still read the whole list.
    assert entry["campaigns"]["c"]["ratio"] == whole["ratio"]
    assert entry["campaigns"]["c"]["balance"] == whole["balance"]


def test_entry_lifts_the_text_caps() -> None:
    servants = ("faction:9", "the Servants", "actor")
    wide = [
        event(f"wide-{n:02}", MEMBER, "major", 3, servants)
        for n in range(max(CANDIDATES_CAP, DRAFT_CANDIDATES_CAP) + 1)
    ]
    text = (
        LIST
        + DRAFTS
        + """
[[entries]]
title = "The Servants spread"
period = [2030-10-01, 2030-10-01]
concerns = ["Servants"]
source = "recalled"
note = "Everywhere at once."

[[entries]]
title = "The Servants spread, recalled"
recalled_dates = 2030-10-01
concerns = ["Servants"]
source = "recalled"
note = "Everywhere at once."
"""
    )

    capped = render_views(document(text, extra=wide))

    assert capped.count("more cut") >= 2
    for title in ("The Servants spread", "The Servants spread, recalled"):
        uncapped = render_views(document(text, extra=wide, entry=title))
        assert "more cut" not in uncapped
        assert all(item["label"] in uncapped for item in wide)


def test_an_entry_no_campaign_lists_is_an_error() -> None:
    with pytest.raises(MustTellError, match="Atlantis rises"):
        document(entry="Atlantis rises")


def test_entry_belongs_to_the_must_tell_view() -> None:
    with pytest.raises(ViewError, match="--entry"):
        document(views=("blind-spots",), entry="Germany unites")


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
    found = calibration_document(
        index, {"c": rows}, None, default_state(index), views=("blind-spots",), must_tell=absent
    )

    assert blind(found) == {"list": False}
    render_views(found)


def spot(identifier: str, event_type: str, *concerns: str) -> dict[str, Any]:
    return {"id": identifier, "label": identifier.title(), "type": event_type, "concerns": list(concerns)}


def test_grouping_counts_events_by_type_then_by_each_party_they_center_on() -> None:
    spots = [
        spot("a", "x.one", "France", "Spain"),
        spot("b", "x.one"),
        spot("c", "x.one", "France"),
        spot("d", "y.two", "Spain"),
    ]

    grouped = group_blind_spots(spots)

    assert [(found["type"], found["count"]) for found in grouped] == [("x.one", 3), ("y.two", 1)]
    parties = [(party["name"], party["count"]) for party in grouped[0]["parties"]]
    # An event on two parties counts under both, so the parties add up to more than the type; none goes to nobody.
    assert parties == [("France", 2), ("Spain", 1), ("nobody", 1)]
    assert [event["id"] for event in grouped[0]["parties"][0]["events"]] == ["a", "c"]
    assert grouped[0]["parties"][0]["events"][0]["label"] == "A"


def test_grouping_breaks_ties_by_name() -> None:
    grouped = group_blind_spots([spot("a", "b.type", "Zed"), spot("b", "a.type", "Zed", "Amy")])

    assert [found["type"] for found in grouped] == ["a.type", "b.type"]
    assert [party["name"] for party in grouped[0]["parties"]] == ["Amy", "Zed"]


def test_group_adds_types_and_parties_per_block_and_leaves_the_flat_lists() -> None:
    plain = blind(document(views=("blind-spots",)))
    found = blind(document(views=("blind-spots",), group=True))

    assert "grouped" not in plain
    assert found["within"] == plain["within"]
    assert found["past"] == plain["past"]
    within = found["grouped"]["within"]
    assert [(entry["type"], entry["count"]) for entry in within] == [("faction.takeover", 1), ("nation.expansion", 1)]
    assert [(party["name"], party["count"]) for party in within[0]["parties"]] == [("Japan", 1), ("the Academy", 1)]
    assert [[event["id"] for event in party["events"]] for party in within[0]["parties"]] == [["academy"], ["academy"]]
    # The blocks group apart.
    assert [(entry["type"], entry["count"]) for entry in found["grouped"]["past"]] == [("nation.expansion", 1)]
    assert [party["name"] for party in found["grouped"]["past"][0]["parties"]] == ["Greater Germany"]


def test_group_prints_types_and_parties_in_place_of_the_flat_list() -> None:
    plain = render_views(document(views=("blind-spots",)))
    text = render_views(document(views=("blind-spots",), group=True))

    assert "    academy academy" in plain
    assert "    academy academy" not in text
    assert "  up to the cut-off: 2 (defining 0, major 2)" in text
    assert "    faction.takeover 1\n      Japan 1\n      the Academy 1\n" in text
    assert "    nation.expansion 1\n      Korea 1\n" in text


def test_group_belongs_to_the_blind_spots_view() -> None:
    with pytest.raises(ViewError, match="--group"):
        document(views=("must-tell",), group=True)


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

    assert_view_goldens(assert_golden, found, GOLDEN / name)


def test_an_exact_name_lists_no_entity_that_only_contains_it() -> None:
    rows = [*table(), event("north", SECOND, "major", 3, ("nation:20", "North Korea", "actor"))]
    index = index_of(rows)
    found = calibration_document(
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


GAP = "https://github.com/fmilichovsky/TICampaignAnalyzer/issues/174"


def test_a_draft_carries_its_known_gap_and_matches_no_event() -> None:
    marker = 'title = "France and Spain make peace"\n'
    text = (LIST + DRAFTS).replace(marker, f'{marker}known_gap = "{GAP}"\n')
    found = document(text)

    peace = drafts(found)["France and Spain make peace"]
    assert (peace["known_gap"], peace["candidates"], peace["status"]) == (GAP, [], "no candidate")
    with pytest.raises(MustTellError, match="make peace.*judged"):
        parse_list(text.replace(marker, f'{marker}judged = ["reform"]\n'), "c")


# --- Places -------------------------------------------------------------------------------------------------------

SUMMIT = """
[[entries]]
title = "Korea hosts a summit"
recalled_dates = 2030-10-01
concerns = ["Korea"]
where = ["Kanto"]
source = "recalled"
note = "Held in Kanto."
"""


def test_a_draft_lists_only_the_candidates_at_its_places() -> None:
    elsewhere = event("elsewhere", SECOND, "major", 3, ("nation:5", "Korea", "actor"))
    found = document(LIST + SUMMIT, extra=[elsewhere])
    summit = drafts(found)["Korea hosts a summit"]

    assert [item["id"] for item in summit["candidates"]] == ["summit"]
    assert " - Korea - where Kanto" in render_views(found)


def test_a_draft_flags_a_place_that_resolves_to_nothing_and_finalizing_refuses_it() -> None:
    found = document(LIST + SUMMIT.replace('"Kanto"', '"Kanto", "Atlantis"'))
    summit = drafts(found)["Korea hosts a summit"]

    # It matches on the place that resolves, as it does on the concerns that do.
    assert [item["id"] for item in summit["candidates"]] == ["summit"]
    assert summit["unresolved_places"] == ["Atlantis"] and "unresolved name" in summit["flags"]
    assert "where Kanto, Atlantis (unresolved)" in render_views(found)
    lost = drafts(document(LIST + SUMMIT.replace('Kanto"]', 'Atlantis"]')))["Korea hosts a summit"]
    assert lost["candidates"] == [] and lost["status"] == "no candidate"
    with pytest.raises(MustTellError, match="Korea hosts a summit.*Atlantis"):
        finalize_list(LIST + SUMMIT, [lost])
