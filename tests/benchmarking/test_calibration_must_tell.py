"""Must-tell lists: the file format, the name resolver, the matcher and the ``must-tell`` view."""

from __future__ import annotations

import json
from dataclasses import fields, replace
from pathlib import Path
from typing import Any

import pytest

from tests.benchmarking.calibration_support import (
    FIRST,
    GROUP,
    MEMBER,
    SECOND,
    THIRD,
    assert_view_goldens,
    calibration_document,
    declared_roles,
    hand_built_index,
    holders,
    row,
    synthetic_kinds,
)
from tests.fixtures import FIXTURES_ROOT
from tests.golden import AssertGolden
from tinarrative.benchmarking.calibration.must_tell import (
    CampaignNames,
    Concern,
    MustTellError,
    MustTellInputs,
    load_inputs,
    parse_list,
)
from tinarrative.benchmarking.calibration.report_settings import REPORT_SETTINGS, UNEXAMINED_SETTINGS, ReportSettings
from tinarrative.benchmarking.calibration.state import StateFlags, default_state, report_state
from tinarrative.benchmarking.calibration.views import TIERS, ViewError, render_views

GOLDEN = FIXTURES_ROOT / "benchmarking" / "calibration_must_tell"
SAVES = [
    "2030-01-01T00:00:00",
    "2030-04-01T00:00:00",
    "2030-07-01T00:00:00",
    "2030-10-01T00:00:00",
    "2031-01-01T00:00:00",
    "2032-01-01T00:00:00",
    "2033-01-01T00:00:00",
]
HISTORY = {
    "nation:1": [
        {"name": "Germany", "first": SAVES[0], "last": SAVES[1]},
        {"name": "Greater Germany", "first": SAVES[2], "last": SAVES[6]},
    ]
}
RESISTANCE = ("faction:1", "the Resistance", "actor")


def event(
    identifier: str,
    event_type: str,
    level: str,
    at: int,
    *entities: tuple[str, str, str],
    cited: tuple[str, ...] = (),
) -> dict[str, Any]:
    """A narrative row in the interval closing at save ``at``, its entities as (id, name, role)."""
    item = row(identifier, event_type, tier="narrative", level=level, cited=cited)
    return {
        **item,
        "interval": SAVES[at],
        "intervals": [{"key": SAVES[at], "start": SAVES[at - 1], "end": SAVES[at]}],
        "entities": [{"id": entity, "name": name, "role": role} for entity, name, role in entities],
        "roles": holders([(role, entity) for entity, _, role in entities]),
        "declared_roles": declared_roles(event_type),
    }


def table() -> list[dict[str, Any]]:
    """One event per verdict, a takeover wave over four nations, the events that crowd or do not crowd, and an
    atomic row closing the one interval no event falls in."""
    takeovers = [
        event(f"take-{n}", MEMBER, "major", 3, RESISTANCE, (f"nation:{n}", name, "target"))
        for n, name in ((3, "Japan"), (10, "Korea"), (11, "Taiwan"), (12, "Philippines"))
    ]
    nations = [(item["entities"][1]["id"], item["entities"][1]["name"], "target") for item in takeovers]
    return [
        event("unites", FIRST, "major", 1, ("nation:1", "Germany", "actor")),
        event("late", FIRST, "trivial", 6, ("nation:1", "Greater Germany", "actor")),
        event("past", SECOND, "major", 6, ("nation:1", "Greater Germany", "actor")),
        event("reform", FIRST, "minor", 2, ("nation:2", "France", "actor")),
        event("cover", SECOND, "major", 2, ("nation:4", "Spain", "actor"), cited=("reform",)),
        event("wider", THIRD, "major", 2, ("nation:4", "Spain", "actor"), cited=("reform",)),
        *takeovers,
        event("wave", GROUP, "major", 3, RESISTANCE, *nations, cited=tuple(item["id"] for item in takeovers)),
        event("academy", MEMBER, "major", 3, ("faction:2", "the Academy", "actor"), ("nation:3", "Japan", "target")),
        event("summit", SECOND, "major", 3, ("nation:5", "Korea", "actor"), ("region:3", "Kanto", "location")),
        event("milestone", THIRD, "major", 3, RESISTANCE),
        {**event("quiet", "atomic.thing", "minor", 4), "tier": "atomic", "roles": None, "declared_roles": None},
    ]


LIST = f"""
cutoff = 2031-01-01

[[entries]]
title = "Germany unites"
period = [2030-04-01, 2030-04-01]
concerns = ["Germany"]
source = "recalled"
note = "The first union."

[[entries]]
title = "Spain fights on"
period = [2030-07-01, 2030-07-01]
concerns = ["Spain"]
floor = "campaign_defining"
types = ["nation.expansion"]
source = "added"
note = "World-shaking, the dev says."

[[entries]]
title = "The Resistance takes Japan"
period = [2030-10-01, 2030-10-01]
concerns = ["Resistance", "Japan"]
types = ["{MEMBER}"]
source = "recalled"
note = "Japan becomes the bloc's arm."

[[entries]]
title = "France reforms"
period = [2030-07-01, 2030-07-01]
concerns = ["France"]
source = "pending"
note = "Proposed by an agent."

[[entries]]
title = "Germany after the war"
period = [2032-01-01, 2033-01-01]
concerns = ["Germany"]
types = ["nation.cession"]
source = "recalled"
note = "Written under its old name."

[[entries]]
title = "The Resistance's first milestone"
period = [2030-10-01, 2030-10-01]
concerns = ["the Resistance"]
types = ["campaign.first_milestone"]
source = "recalled"
note = "A first."
"""


def index_of(rows: list[dict[str, Any]]) -> dict[str, Any]:
    tables = {"c": rows}
    return hand_built_index(
        ["c"], key="must-tell", extracted_at="", kinds=synthetic_kinds(tables), names={"c": HISTORY}
    )


def inputs(text: str = LIST, player: str | None = "the Resistance") -> MustTellInputs:
    return MustTellInputs(lists={"c": parse_list(text, "c")}, theme_types={}, players={"c": player})


def view(text: str = LIST, *, bases: tuple[str, ...] = (), rows: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    chosen = table() if rows is None else rows
    index = index_of(chosen)
    state = report_state(None, StateFlags(type_bases=list(bases)), index)
    document = calibration_document(index, {"c": chosen}, None, state, views=("must-tell",), must_tell=inputs(text))
    return document


def entries(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    campaign = document["views"]["must-tell"]["campaigns"]["c"]
    return {entry["title"]: entry for entry in campaign["entries"]}


# --- The file -----------------------------------------------------------------------------------------------------


def test_a_named_merger_matches_at_its_own_date_and_is_judged_once_through_its_federation() -> None:
    actor = ("nation:1", "Germany", "actor")
    target = ("nation:2", "France", "target")
    rows = [
        event("gain", "nation.merger", "major", 1, actor, target),
        event("bloc", "federation.lifecycle", "minor", 1, actor, target, cited=("gain",)),
        event("run", "nation.expansion", "campaign_defining", 2, actor, target, cited=("bloc",)),
        event(
            "reverse", "nation.merger", "major", 3, ("nation:2", "France", "actor"), ("nation:1", "Germany", "target")
        ),
    ]
    text = """
cutoff = 2030-10-01

[[entries]]
title = "Union"
period = [2030-04-01, 2030-04-01]
concerns = [{name = "Germany", role = "actor"}, {name = "France", role = "target"}]
types = ["nation.merger"]
floor = "campaign_defining"
source = "recalled"
note = "France joined Germany."
"""
    entry = entries(view(text, rows=rows))["Union"]
    assert entry["best"]["id"] == "gain"
    assert entry["best"]["told_by"] == "run"
    assert entry["best"]["tier"] == "member"
    assert entry["fragmentation"]["replay"] == 1
    assert entry["verdict"] == "stated"


def test_a_list_parses_with_its_defaults() -> None:
    found = parse_list(LIST, "c")

    assert found.cutoff == "2031-01-01"
    first = found.entries[0]
    assert (first.title, first.period, first.concerns, first.floor, first.source) == (
        "Germany unites",
        ("2030-04-01", "2030-04-01"),
        (Concern("Germany"),),
        "major",
        "recalled",
    )
    assert first.types == () and first.theme is None and first.series == ()
    assert found.entries[1].floor == "campaign_defining"


def test_a_concern_and_a_part_are_a_name_or_a_name_with_a_role() -> None:
    text = LIST.replace(
        JAPAN,
        'concerns = [{ name = "Resistance", role = "actor" }]\n'
        'series = ["Japan", { name = "Korea", role = "target" }]\n'
        f'types = ["{MEMBER}"]',
    )

    japan = parse_list(text, "c").entries[2]

    assert japan.concerns == (Concern("Resistance", "actor"),)
    assert japan.series == (Concern("Japan"), Concern("Korea", "target"))


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (lambda text: text.replace('source = "pending"', 'source = "guessed"'), "France reforms"),
        (lambda text: text.replace("[2030-04-01, 2030-04-01]", "[2030-05-01, 2030-04-01]"), "Germany unites"),
        (lambda text: text.replace('floor = "campaign_defining"', 'floor = "minor"'), "Spain fights on"),
        (lambda text: text.replace('note = "A first."', 'thread = true\nnote = "A first."'), "first milestone"),
        (lambda text: text.replace('types = ["nation.expansion"]', 'types = ["nation.nothing"]'), "Spain fights on"),
        (lambda text: text.replace('concerns = ["France"]', "concerns = []"), "France reforms"),
        (lambda text: text.replace('types = ["nation.cession"]', 'types = ["nation.cession"]\ntheme = "X"'), "after"),
        (lambda text: text.replace("cutoff = 2031-01-01", ""), "cutoff"),
        (lambda text: text + "\n[oops", "c"),
        (lambda text: text.replace('["Spain"]', '[{ name = "Spain", role = "victor" }]'), "Spain fights on.*victor"),
        (lambda text: text.replace('["Spain"]', '[{ name = "Spain" }]'), "Spain fights on"),
        (lambda text: text.replace('["France"]', '[]\nseries = ["France", "Spain"]'), "France reforms.*a concern"),
        (lambda text: text.replace('["France"]', '["France"]\nseries = ["Spain"]'), "France reforms.*two parts"),
    ],
)
def test_an_invalid_list_names_the_entry(edit: Any, message: str) -> None:
    with pytest.raises(MustTellError, match=message):
        parse_list(edit(LIST), "c")


def write_samples(root: Path, lists: dict[str, str], prefix: str | None = None) -> Path:
    samples = root / "samples"
    campaigns: dict[str, Any] = {"c": {"profile": {"player_faction": "ResistCouncil"}, "files": {}}}
    if prefix is not None:
        campaigns[prefix] = {"prefix_of": "c", "files": {}}
    samples.mkdir(parents=True)
    (samples / "samples.json").write_text(json.dumps({"campaigns": campaigns}), encoding="utf-8")
    for name, text in lists.items():
        (samples / name).mkdir()
        (samples / name / "must-tell.toml").write_text(text, encoding="utf-8")
    (root / "themes.toml").write_text(
        '[[themes]]\nname = "Blocs"\ndescription = "Blocs."\nevent_types = ["nation.expansion"]\n'
        "[unthemed]\nevent_types = []\n",
        encoding="utf-8",
    )
    return samples


def test_the_inputs_read_each_list_the_themes_it_names_and_the_player_faction(tmp_path: Path) -> None:
    text = LIST.replace('types = ["nation.expansion"]', 'theme = "Blocs"')
    samples = write_samples(tmp_path, {"c": text})

    found = load_inputs(samples, ["c", "d"])

    assert found.lists["c"] is not None and found.lists["d"] is None
    assert found.theme_types == {"Blocs": ("nation.expansion",)}
    assert found.players == {"c": "the Resistance", "d": None}


def test_an_unknown_theme_and_a_list_on_a_prefix_campaign_are_errors(tmp_path: Path) -> None:
    with pytest.raises(MustTellError, match="Spain fights on.*Nowhere"):
        load_inputs(
            write_samples(tmp_path / "a", {"c": LIST.replace('types = ["nation.expansion"]', 'theme = "Nowhere"')}),
            ["c"],
        )
    with pytest.raises(MustTellError, match="short.*prefix_of"):
        load_inputs(write_samples(tmp_path / "b", {"short": LIST}, prefix="short"), ["c"])


# --- The resolver -------------------------------------------------------------------------------------------------


def test_a_name_resolves_through_renames_and_an_unknown_one_is_an_error() -> None:
    names = CampaignNames.of(table(), HISTORY)

    assert names.resolve("Germany", "2030-01-01", "2030-04-01") == ("nation:1",)
    # Written under the old name for a later period: the entity it named, still about then.
    assert names.resolve("germany", "2032-01-01", "2033-01-01") == ("nation:1",)
    assert names.resolve("Resistance", "2030-01-01", "2033-01-01") == ("faction:1",)
    with pytest.raises(MustTellError, match="Atlantis"):
        names.resolve("Atlantis", "2030-01-01", "2033-01-01")
    with pytest.raises(MustTellError, match="France.*nation:2"):
        names.resolve("France", "2032-01-01", "2033-01-01")


# --- The view -----------------------------------------------------------------------------------------------------


def test_each_verdict_and_its_best_candidate() -> None:
    found = entries(view())

    assert {title: entry["verdict"] for title, entry in found.items()} == {
        "Germany unites": "stated",
        "Spain fights on": "low",
        "The Resistance takes Japan": "member",
        "France reforms": "buried",
        "Germany after the war": "missing",
        "The Resistance's first milestone": "stated",
    }
    assert found["Germany unites"]["best"]["id"] == "unites"
    assert found["Spain fights on"]["best"]["tier"] == "top-level"
    assert found["The Resistance takes Japan"]["best"]["id"] == "take-3"
    assert found["France reforms"]["best"]["tier"] == "cited only"
    # Missing still shows the nearest event, below the package.
    assert (found["Germany after the war"]["best"]["id"], found["Germany after the war"]["best"]["tier"]) == (
        "late",
        "below",
    )


JAPAN = f'concerns = ["Resistance", "Japan"]\ntypes = ["{MEMBER}"]'


def test_the_role_rule_reads_the_statements_an_event_makes() -> None:
    japan = entries(view())["The Resistance takes Japan"]

    # Of the entry's type, only the matched takeover links the Resistance and Japan.
    assert [candidate["id"] for candidate in japan["candidates"]] == ["take-3"]
    # The summit's location is a region, no nation or faction: it shares no concern under the rule.
    assert "summit" not in [event["id"] for event in japan["crowd"]]
    # A candidate stands: nothing to explain.
    assert japan["unlinked"] is None
    # The wave splits its targets: each statement links the Resistance to one nation taken, Japan among them.
    any_type = entries(view(LIST.replace(JAPAN, 'concerns = ["Resistance", "Japan"]')))["The Resistance takes Japan"]
    assert any_type["verdict"] == "stated" and any_type["best"]["id"] == "wave"


def test_candidates_that_center_on_every_concern_rank_first_within_a_verdict() -> None:
    text = LIST.replace(JAPAN, 'concerns = ["Japan"]')
    japan = entries(view(text, bases=(f"{GROUP}=campaign_defining",)))["The Resistance takes Japan"]

    # The wave outscores the Academy's takeover, but names Japan in one of its statements only.
    ranked = [candidate["id"] for candidate in japan["candidates"]]
    assert ranked.index("academy") < ranked.index("wave")
    assert japan["best"]["id"] == "academy"


def test_the_crowd_holds_unlisted_top_level_events_on_a_concern_within_the_window_up_to_the_cutoff() -> None:
    found = entries(view())

    # The Academy's takeover shares Japan. The wave keeps the matched takeover as a member, so it holds the entry,
    # and the milestone matches an entry of its own: neither crowds.
    assert [event["id"] for event in found["The Resistance takes Japan"]["crowd"]] == ["academy"]
    # Holding one entry, the wave matches an entry: it crowds no other entry on the Resistance either.
    assert found["The Resistance's first milestone"]["crowd"] == []
    # Past the cut-off, an unlisted event is unknown, not crowd.
    assert found["Germany after the war"]["crowd"] == []


def test_an_entry_no_event_names_every_concern_of_points_at_its_crowd() -> None:
    text = LIST.replace('concerns = ["Resistance", "Japan"]', 'concerns = ["Academy", "Korea"]')
    japan = entries(view(text))["The Resistance takes Japan"]

    assert japan["candidates"] == [] and japan["verdict"] == "missing"
    assert japan["no_candidate_hint"] is True
    # The Academy's takeover of Japan and Korea's summit each share one concern.
    assert [event["id"] for event in japan["crowd"]] == ["academy", "summit"]
    assert entries(view())["The Resistance takes Japan"]["no_candidate_hint"] is False


WORLD_ENTRY = f"""
[[entries]]
title = "The world's first milestone"
period = [2030-10-01, 2030-10-01]
concerns = []
types = ["{THIRD}"]
source = "recalled"
note = "A global first: no nation or faction holds it."
"""


def test_an_entry_about_the_whole_world_matches_only_events_that_name_no_nation_or_faction() -> None:
    entrants = [(f"nation:{n}", f"Nation {n}", "beneficiary") for n in (20, 21, 22, 23)]
    rows = [*table(), event("global", THIRD, "major", 3), event("ranking", THIRD, "major", 3, *entrants)]
    document = view(LIST + WORLD_ENTRY, rows=rows)
    world = entries(document)["The world's first milestone"]

    # The Resistance's milestone (an actor) and Spain's event (an actor) share the type but concern someone, and the
    # ranking mentions four nations: only the event mentioning no nation or faction is a candidate.
    # Nothing shares a concern, so no crowd.
    assert world["concerns"] == []
    assert [candidate["id"] for candidate in world["candidates"]] == ["global"]
    assert world["verdict"] == "stated" and world["crowd"] == []
    assert document["views"]["must-tell"]["campaigns"]["c"]["balance"]["rest"]["entries"] == 5
    assert "the world" in render_views(document)


def test_an_entry_about_the_whole_world_reads_missing_when_only_actor_events_state_it() -> None:
    world = entries(view(LIST + WORLD_ENTRY))["The world's first milestone"]

    assert world["candidates"] == [] and world["verdict"] == "missing"


def test_a_missing_entry_names_the_event_that_mentions_its_concerns_in_separate_statements() -> None:
    text = LIST.replace(JAPAN, f'concerns = ["Japan", "Philippines"]\ntypes = ["{GROUP}"]')
    document = view(text)
    pair = entries(document)["The Resistance takes Japan"]

    # The wave takes both, each in a statement of its own: it links neither to the other.
    assert pair["verdict"] == "missing" and pair["candidates"] == []
    assert pair["unlinked"] == {
        "event": {**pair["unlinked"]["event"], "id": "wave"},
        "concerns": ["Japan", "Philippines"],
    }
    assert "    wave mentions Japan and Philippines in separate statements" in render_views(document).splitlines()
    # An entry with a candidate, or one with a lone concern, has none.
    assert all(entry["unlinked"] is None for title, entry in entries(view()).items())


def test_fragmentation_counts_top_level_events_through_a_shared_constituent() -> None:
    france = entries(view())["France reforms"]

    assert france["fragmentation"] == {"replay": 2, "code": 2, "shared": 2}
    # The two events reaching the shared constituent decide the count: listed and marked for judgement.
    assert [(item["id"], item["judge"]) for item in france["shared"]] == [("cover", True), ("wider", True)]
    assert entries(view())["Germany unites"]["fragmentation"] == {"replay": 1, "code": 1, "shared": 0}


def test_the_marked_candidates_are_the_top_level_ones_else_those_of_the_best_tier() -> None:
    found = entries(view())

    assert [item["judge"] for item in found["Germany unites"]["candidates"]] == [True]
    assert [item["judge"] for item in found["France reforms"]["candidates"]] == [True]
    assert [item["judge"] for item in found["Germany after the war"]["candidates"]] == [False]


def test_the_campaign_lines_balance_and_ratio() -> None:
    campaign = view()["views"]["must-tell"]["campaigns"]["c"]

    assert campaign["cutoff"] == "2031-01-01"
    assert campaign["balance"]["player"] == {
        "faction": "the Resistance",
        "entries": 2,
        "verdicts": {"stated": 1, "low": 0, "member": 1, "missing": 0},
        "known_gaps": 0,
    }
    # France reforms is buried: the narrator never reads it, so the balance counts it missing.
    assert campaign["balance"]["rest"] == {
        "entries": 4,
        "verdicts": {"stated": 1, "low": 1, "member": 0, "missing": 2},
        "known_gaps": 0,
    }
    # Seven top-level events start up to the cut-off: the union, both Spanish events, the wave, the Academy's
    # takeover, the summit and the milestone.
    assert campaign["ratio"] == {"events": {"replay": 7, "code": 7}, "entries": 6}


def test_at_a_tried_state_each_verdict_carries_the_code_one() -> None:
    lowered = view(bases=(f"{FIRST}=minor",))
    found = entries(lowered)

    assert (found["Germany unites"]["verdict"], found["Germany unites"]["code_verdict"]) == ("missing", "stated")
    assert lowered["views"]["must-tell"]["campaigns"]["c"]["ratio"]["events"] == {"replay": 6, "code": 7}


def test_an_unresolved_concern_names_the_entry() -> None:
    with pytest.raises(MustTellError, match="France reforms.*Atlantis"):
        view(LIST.replace('concerns = ["France"]', 'concerns = ["Atlantis"]'))


def test_a_period_off_the_saves_is_an_error() -> None:
    with pytest.raises(MustTellError, match="Germany unites.*2030-04-02.*2030-04-01"):
        view(LIST.replace("[2030-04-01, 2030-04-01]", "[2030-04-01, 2030-04-02]"))


def test_a_campaign_without_a_list_says_so() -> None:
    rows = table()
    index = index_of(rows)
    absent = MustTellInputs(lists={"c": None}, theme_types={}, players={"c": None})
    document = calibration_document(
        index, {"c": rows}, None, default_state(index), views=("must-tell",), must_tell=absent
    )

    assert document["views"]["must-tell"]["campaigns"]["c"] == {"list": False}
    assert "no must-tell list" in render_views(document)


def test_the_settings_are_carried() -> None:
    assert view()["views"]["must-tell"]["settings"] == {"span_margin_months": REPORT_SETTINGS.span_margin_months}


GAP = "https://github.com/fmilichovsky/TICampaignAnalyzer/issues/174"
GAP_ENTRY = f"""
[[entries]]
title = "Korea forms a bloc"
period = [2030-10-01, 2030-10-01]
concerns = ["Korea"]
known_gap = "{GAP}"
source = "recalled"
note = "No event tells a bloc forming."
"""
"""A known gap whose concern Korea's summit, at save 3 within its window, names."""


GAPS = (
    LIST
    + GAP_ENTRY
    + f"""
[[entries]]
title = "France forms a bloc"
recalled_dates = 2030-07-01
concerns = ["France"]
known_gap = "{GAP}"
source = "recalled"
note = "A draft no event can tell yet."
"""
)
"""A known gap entry and a known gap draft."""


@pytest.mark.parametrize(
    ("name", "bases", "text"),
    [("code", (), LIST), ("lowered", (f"{FIRST}=minor",), LIST), ("gaps", (f"{FIRST}=minor",), GAPS)],
)
def test_the_must_tell_view_is_current(
    name: str, bases: tuple[str, ...], text: str, assert_golden: AssertGolden
) -> None:
    document = view(text, bases=bases)
    document = {**document, "hash": name}

    assert_view_goldens(assert_golden, document, GOLDEN / name)


def test_the_command_page_documents_every_report_setting_with_its_default_and_status() -> None:
    page = (Path(__file__).parents[2] / "docs" / "commands" / "benchmark.md").read_text(encoding="utf-8")

    for setting in fields(ReportSettings):
        status = "unexamined" if setting.name in UNEXAMINED_SETTINGS else "decided"
        assert f"| `{setting.name}` | {getattr(REPORT_SETTINGS, setting.name)} | {status} |" in page


def events_listed(document: dict[str, Any]) -> set[str]:
    return {
        item["id"]
        for campaign in document["views"]["events"]["campaigns"].values()
        for entry in campaign["periods"]
        for item in entry["events"]
    }


def events_document(rows: list[dict[str, Any]], *, atomic: bool = True, **flags: Any) -> dict[str, Any]:
    """The events view of ``rows``, with the atomic rows asked for unless ``atomic`` is false."""
    index = index_of(rows)
    state = replace(report_state(None, StateFlags(type_bases=["nation.expansion=major"]), index), atomic=atomic)
    return calibration_document(index, {"c": rows}, None, state, views=("events",), **flags)


def test_the_events_concern_filter_keeps_the_events_linking_every_name_under_the_role_rule() -> None:
    rows = table()
    every = events_listed(events_document(rows))

    germany = events_listed(events_document(rows, concerns=["Germany"]))
    assert germany and germany < every
    # By any name the entity held: the old and the new name stand for the same nation.
    assert germany == events_listed(events_document(rows, concerns=["Greater Germany"]))
    assert {"unites", "past"} <= germany and not {"reform", "cover"} & germany
    # A lone name keeps every event that mentions it, as one target of a wave; a location never counts.
    japan = events_listed(events_document(rows, concerns=["Japan"]))
    assert japan == {"academy", "wave"}
    # Several names must share a statement, across repeated or comma-separated names alike.
    assert events_listed(events_document(rows, concerns=["the Academy", "Japan"])) == {"academy"}
    assert events_listed(events_document(rows, concerns=["the Academy", "Germany"])) == set()
    # The wave links its faction to each nation taken, but no two of those nations.
    assert "wave" in events_listed(events_document(rows, concerns=["the Resistance", "Philippines"]))
    assert "wave" not in events_listed(events_document(rows, concerns=["Japan", "Philippines"]))


def test_the_concern_filter_reads_an_atomic_row_s_nations_and_factions_as_one_shared_statement() -> None:
    def atomic(identifier: str, *entities: tuple[str, str]) -> dict[str, Any]:
        found = {
            **event(identifier, "atomic.thing", "minor", 1),
            "tier": "atomic",
            "roles": None,
            "declared_roles": None,
        }
        return {**found, "entities": [{"id": entity, "name": name, "role": None} for entity, name in entities]}

    losses = atomic("losses", ("nation:1", "Germany"), ("nation:2", "France"), ("ship:1", "a ship"), ("ship:2", "b"))
    crowded = atomic("crowded", *((f"nation:{n}", name) for n, name in ((1, "Germany"), (2, "France"), (4, "Spain"))))
    crowded["entities"].append({"id": "nation:5", "name": "Korea", "role": None})
    cited = ["losses", "crowded"]
    rows = [{**item, "cited": cited} if item["id"] == "unites" else item for item in table()] + [losses, crowded]

    # Its ships are no concern: Germany and France share its one statement.
    assert "losses" in events_listed(events_document(rows, concerns=["Germany", "France"], tiers=TIERS))
    # However many nations it names, they all share it.
    assert "crowded" in events_listed(events_document(rows, concerns=["Germany", "Korea"], tiers=TIERS))


def test_a_concern_that_stands_for_no_entity_stops_the_report() -> None:
    with pytest.raises(ViewError, match="Atlantis"):
        events_document(table(), concerns=["Atlantis"])


def test_the_concern_filter_belongs_to_the_events_view() -> None:
    rows = table()
    index = index_of(rows)
    with pytest.raises(ViewError, match="--concern"):
        calibration_document(index, {"c": rows}, None, default_state(index), views=("tiers",), concerns=["Germany"])


def test_the_one_line_layout_prints_one_line_per_event() -> None:
    document = events_document(table(), concerns=["Germany"])
    found = events_listed(document)
    text = render_views(document, one_line=True)
    lines = [line for line in text.splitlines() if line.startswith("  ")]

    assert len(lines) == len(found)


def test_the_events_view_lists_the_tiers_asked_for_beside_the_must_tell_views() -> None:
    rows = table()
    index = index_of(rows)
    absent = MustTellInputs(lists={"c": None}, theme_types={}, players={"c": None})

    def listed(*views: str) -> set[str]:
        state = default_state(index)
        return events_listed(
            calibration_document(index, {"c": rows}, None, state, views=views, must_tell=absent, tiers=TIERS)
        )

    assert "late" in listed("events")
    assert listed("must-tell", "events") == listed("events")


# --- Known gaps ---------------------------------------------------------------------------------------------------


def test_a_known_gap_parses_as_a_link_to_an_issue_and_names_no_types() -> None:
    found = parse_list(LIST + GAP_ENTRY, "c")

    assert found.entries[-1].known_gap == GAP
    assert found.entries[0].known_gap is None
    with pytest.raises(MustTellError, match="Korea forms a bloc.*types"):
        parse_list(LIST + GAP_ENTRY.replace("known_gap", f'types = ["{FIRST}"]\nknown_gap'), "c")
    with pytest.raises(MustTellError, match="Korea forms a bloc.*types"):
        parse_list(LIST + GAP_ENTRY.replace("known_gap", 'theme = "Blocs"\nknown_gap'), "c")
    with pytest.raises(MustTellError, match="Korea forms a bloc.*issue"):
        parse_list(LIST + GAP_ENTRY.replace(GAP, "#174"), "c")


def test_a_known_gap_about_the_whole_world_names_no_concerns() -> None:
    world = GAP_ENTRY.replace('concerns = ["Korea"]', "concerns = []")

    assert parse_list(LIST + world, "c").entries[-1].concerns == ()


def test_a_known_gap_matches_no_event_and_is_counted_apart() -> None:
    document = view(LIST + GAP_ENTRY)
    gap = entries(document)["Korea forms a bloc"]
    campaign = document["views"]["must-tell"]["campaigns"]["c"]

    # Korea's summit names Korea as its actor within the window, yet a placeholder matches nothing.
    assert (gap["verdict"], gap["code_verdict"], gap["known_gap"]) == ("missing", "missing", GAP)
    assert gap["candidates"] == [] and gap["best"] is None
    assert gap["crowd"] == [] and gap["unlinked"] is None and gap["no_candidate_hint"] is False
    # Counted apart: on no verdict count of the balance.
    rest = campaign["balance"]["rest"]
    assert (rest["entries"], rest["verdicts"]["missing"], rest["known_gaps"]) == (5, 2, 1)  # France reforms is buried


def test_an_event_naming_a_known_gap_s_concerns_stays_a_blind_spot() -> None:
    reading_views = ("must-tell", "blind-spots")
    chosen = table()
    index = index_of(chosen)
    document = calibration_document(
        index, {"c": chosen}, None, default_state(index), views=reading_views, must_tell=inputs(LIST + GAP_ENTRY)
    )

    # The summit is a blind spot of the list without the gap, and stays one beside it.
    blind = document["views"]["blind-spots"]["campaigns"]["c"]["within"]
    assert "summit" in [spot["id"] for spot in blind]


# --- Roles and series ---------------------------------------------------------------------------------------------

RESISTANCE_TAKES = f'concerns = [{{ name = "Resistance", role = "actor" }}, "Japan"]\ntypes = ["{MEMBER}"]'
REVERSED = event(
    "reversed",
    MEMBER,
    "major",
    3,
    ("faction:2", "the Academy", "actor"),
    ("nation:3", "Japan", "target"),
    ("faction:1", "the Resistance", "loser"),
)


def test_a_concern_naming_a_role_drops_the_takeover_running_the_other_way() -> None:
    rows = [*table(), REVERSED]
    plain = entries(view(rows=rows))["The Resistance takes Japan"]
    taker = entries(view(LIST.replace(JAPAN, RESISTANCE_TAKES), rows=rows))["The Resistance takes Japan"]

    # The Academy took Japan from the Resistance: a party to the takeover, but as its loser.
    assert {candidate["id"] for candidate in plain["candidates"]} == {"take-3", "reversed"}
    assert [candidate["id"] for candidate in taker["candidates"]] == ["take-3"]
    assert taker["concerns"][0] == {"name": "Resistance", "role": "actor", "ids": ["faction:1"]}


def test_a_missing_entry_names_the_event_that_links_its_concerns_in_other_roles() -> None:
    text = LIST.replace(JAPAN, f'concerns = [{{ name = "Academy", role = "loser" }}, "Japan"]\ntypes = ["{MEMBER}"]')
    document = view(text)
    entry = entries(document)["The Resistance takes Japan"]

    assert entry["verdict"] == "missing" and entry["candidates"] == []
    assert entry["misroled"] == {
        "event": {**entry["misroled"]["event"], "id": "academy"},
        "roles": [{"name": "Academy", "role": "loser", "given": ["actor"]}],
    }
    assert "    academy links them with Academy as actor, not loser" in render_views(document).splitlines()
    assert "Academy as loser, Japan" in render_views(document)
    assert all(found["misroled"] is None for found in entries(view()).values())


SERIES = f"""
[[entries]]
title = "Spain takes its neighbours"
period = [2030-07-01, 2030-10-01]
concerns = [{{ name = "Spain", role = "actor" }}]
series = ["France", "Korea"]
types = ["{THIRD}"]
source = "recalled"
note = "One war per neighbour."
"""
WARS = [
    event("war-france", THIRD, "major", 2, ("nation:4", "Spain", "actor"), ("nation:2", "France", "target")),
    event("war-korea", THIRD, "major", 3, ("nation:4", "Spain", "actor"), ("nation:5", "Korea", "target")),
]


def test_a_series_told_by_separate_events_reads_stated_with_one_fragment_per_event() -> None:
    document = view(LIST + SERIES, rows=[*table(), *WARS])
    spain = entries(document)["Spain takes its neighbours"]

    assert spain["verdict"] == "stated"
    assert [(part["name"], part["verdict"], part["best"]["id"]) for part in spain["series"]] == [
        ("France", "stated", "war-france"),
        ("Korea", "stated", "war-korea"),
    ]
    assert {candidate["id"] for candidate in spain["candidates"]} == {"war-france", "war-korea"}
    # Two unconnected events tell it: the fragmentation smell's count.
    assert spain["fragmentation"]["replay"] == 2
    lines = render_views(document).splitlines()
    assert " - Spain as actor - series France, Korea - " in "\n".join(lines)
    assert "  series   2 of 2 parts stated" in lines
    assert "    France: stated - war-france" in lines


def test_a_series_reads_its_weakest_part_and_names_its_best() -> None:
    document = view(LIST + SERIES, rows=[*table(), WARS[0]])
    spain = entries(document)["Spain takes its neighbours"]

    assert [part["verdict"] for part in spain["series"]] == ["stated", "missing"]
    assert spain["verdict"] == "missing" and spain["best"] is None
    assert "  series   1 of 2 parts stated" in render_views(document).splitlines()


def test_one_event_with_a_split_role_tells_every_part_of_a_series() -> None:
    text = LIST + SERIES.replace('series = ["France", "Korea"]', 'series = ["Japan", "Philippines"]').replace(
        '"Spain", role = "actor"', '"Resistance", role = "actor"'
    ).replace(f'types = ["{THIRD}"]', f'types = ["{GROUP}"]')
    spain = entries(view(text))["Spain takes its neighbours"]

    assert [(part["verdict"], part["best"]["id"]) for part in spain["series"]] == [
        ("stated", "wave"),
        ("stated", "wave"),
    ]
    assert spain["verdict"] == "stated" and spain["fragmentation"]["replay"] == 1


def test_a_series_mixes_its_parts_verdicts_and_its_crowd_reads_its_concerns_only() -> None:
    text = LIST + SERIES.replace('series = ["France", "Korea"]', 'series = ["Japan", "Philippines"]').replace(
        '"Spain", role = "actor"', '"Resistance", role = "actor"'
    ).replace(f'types = ["{THIRD}"]', f'types = ["{MEMBER}"]')
    spain = entries(view(text))["Spain takes its neighbours"]

    assert [part["verdict"] for part in spain["series"]] == ["member", "member"]
    assert spain["verdict"] == "member"
    # The Academy's takeover of Japan shares a part, not the concern: no crowd.
    assert "academy" not in [item["id"] for item in spain["crowd"]]


# --- Places -------------------------------------------------------------------------------------------------------

SPAIN = ("nation:4", "Spain", "actor")
MARS = ("body:1", "Mars", "theatre")
CERES = ("body:2", "Ceres", "body")
IBERIA = ("region:9", "Iberia", "location")
SPACE_ENTRY = f"""
[[entries]]
title = "Spain wins in space"
period = [2030-07-01, 2030-10-01]
concerns = [{{ name = "Spain", role = "actor" }}]
where = ["Mars"]
types = ["{THIRD}"]
source = "recalled"
note = "Won there and nowhere else."
"""
BOTH_PLACES = SPACE_ENTRY.replace('["Mars"]', '["Mars", "Ceres"]')
AT_MARS = event("at-mars", THIRD, "major", 3, SPAIN, MARS)
AT_CERES = event("at-ceres", THIRD, "major", 3, SPAIN, CERES)
AT_IBERIA = event("at-iberia", THIRD, "major", 3, SPAIN, IBERIA)
CERES_ELSEWHERE = event("ceres-seen", SECOND, "major", 3, ("faction:2", "the Academy", "actor"), CERES)
MARS_ELSEWHERE = event("mars-seen", SECOND, "major", 3, ("faction:2", "the Academy", "actor"), MARS)
"""Events naming a place without Spain, so its name resolves where no event of Spain's holds it."""


def space(text: str, *rows: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """The space entry of ``text`` read over ``rows``, and the report's text lines."""
    document = view(LIST + text, rows=[*table(), *rows])
    return entries(document)["Spain wins in space"], render_views(document).splitlines()


def test_an_entry_may_name_the_places_it_happened_at() -> None:
    found = parse_list(LIST + BOTH_PLACES, "c")

    assert found.entries[-1].where == ("Mars", "Ceres")
    assert found.entries[0].where == ()


@pytest.mark.parametrize("value", ['"Mars"', "[]", '[" "]', '[{ name = "Mars", role = "body" }]'])
def test_a_place_is_a_name_without_a_role(value: str) -> None:
    with pytest.raises(MustTellError, match="Spain wins in space.*where"):
        parse_list(LIST + SPACE_ENTRY.replace('["Mars"]', value), "c")


@pytest.mark.parametrize(
    ("place", "stating"), [("Mars", "at-mars"), ("Ceres", "at-ceres"), ("the iberia", "at-iberia")]
)
def test_only_an_event_holding_the_place_in_a_place_role_states_the_entry(place: str, stating: str) -> None:
    entry, lines = space(SPACE_ENTRY.replace("Mars", place), AT_MARS, AT_CERES, AT_IBERIA)

    assert entry["verdict"] == "stated"
    assert [candidate["id"] for candidate in entry["candidates"]] == [stating]
    assert entry["misplaced"] is None
    assert any(f" - Spain as actor - where {place} - types " in line for line in lines)


def test_an_unmet_place_leaves_the_entry_missing_and_names_the_event_that_happened_elsewhere() -> None:
    entry, lines = space(SPACE_ENTRY, AT_CERES, MARS_ELSEWHERE)

    assert entry["verdict"] == "missing" and entry["candidates"] == []
    assert entry["misplaced"] == {"event": {**entry["misplaced"]["event"], "id": "at-ceres"}, "places": ["Ceres"]}
    assert "    at-ceres fits the concerns but happened at Ceres, not Mars" in lines
    # An event does link the concern: only its place is off.
    assert entry["no_candidate_hint"] is False


def test_a_misplaced_event_that_names_no_place_says_so() -> None:
    entry, lines = space(SPACE_ENTRY, event("nowhere", THIRD, "major", 3, SPAIN), MARS_ELSEWHERE)

    assert entry["misplaced"]["places"] == []
    assert "    nowhere fits the concerns but names no place, not Mars" in lines


def test_several_places_may_be_met_across_events_or_by_one() -> None:
    apart, lines = space(BOTH_PLACES, AT_MARS, AT_CERES)
    whole, _ = space(BOTH_PLACES, event("at-both", THIRD, "major", 3, SPAIN, MARS, CERES))

    assert apart["verdict"] == "stated" and apart["fragmentation"]["replay"] == 2
    assert [(place["name"], place["best"]["id"]) for place in apart["where"]] == [
        ("Mars", "at-mars"),
        ("Ceres", "at-ceres"),
    ]
    assert "  where    2 of 2 places stated" in lines
    assert whole["verdict"] == "stated" and whole["fragmentation"]["replay"] == 1


def test_the_weakest_place_decides_the_verdict() -> None:
    entry, lines = space(BOTH_PLACES, AT_MARS, CERES_ELSEWHERE)

    assert [place["verdict"] for place in entry["where"]] == ["stated", "missing"]
    assert entry["verdict"] == "missing" and entry["best"] is None
    assert [candidate["id"] for candidate in entry["candidates"]] == ["at-mars"]
    assert "    Ceres: missing" in lines


def test_the_hint_of_an_event_elsewhere_names_only_the_unmet_places() -> None:
    _, lines = space(BOTH_PLACES, AT_MARS, AT_IBERIA, CERES_ELSEWHERE)

    assert "    at-iberia fits the concerns but happened at Iberia, not Ceres" in lines


def test_an_event_in_another_role_and_elsewhere_still_explains_its_role() -> None:
    entry, _ = space(SPACE_ENTRY, event("lost", THIRD, "major", 3, (*SPAIN[:2], "loser"), CERES), MARS_ELSEWHERE)

    assert entry["misroled"]["event"]["id"] == "lost"


def test_a_series_needs_every_part_and_every_place_but_no_part_at_every_place() -> None:
    text = LIST + SERIES.replace("types =", 'where = ["Mars", "Ceres"]\ntypes =')
    france = {**WARS[0], "roles": {**WARS[0]["roles"], "theatre": ["body:1"]}}
    france["entities"] = [*france["entities"], {"id": "body:1", "name": "Mars", "role": "theatre"}]
    korea = {**WARS[1], "roles": {**WARS[1]["roles"], "body": ["body:2"]}}
    korea["entities"] = [*korea["entities"], {"id": "body:2", "name": "Ceres", "role": "body"}]

    told = entries(view(text, rows=[*table(), france, korea]))["Spain takes its neighbours"]
    # Korea's war names no place: neither its part nor Ceres is told.
    half = entries(view(text, rows=[*table(), france, WARS[1], CERES_ELSEWHERE]))["Spain takes its neighbours"]

    assert told["verdict"] == "stated"
    assert [part["verdict"] for part in half["series"]] == ["stated", "missing"]
    assert half["verdict"] == "missing" and half["misplaced"]["event"]["id"] == "war-korea"


@pytest.mark.parametrize("name", ["Atlantis", "France"])
def test_a_name_no_event_holds_as_a_place_names_the_entry(name: str) -> None:
    # France is a nation: no event ever holds it as a place.
    with pytest.raises(MustTellError, match=f"Spain wins in space.*place.*{name}"):
        space(SPACE_ENTRY.replace("Mars", name), AT_MARS)
