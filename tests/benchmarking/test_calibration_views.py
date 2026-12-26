"""The package-shape views of the calibration report: periods, the tier rule, the deltas and the two count grids."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

import pytest

from tests.benchmarking.calibration_support import (
    CONSTANTS,
    FIRST,
    GATE,
    GROUP,
    MEMBER,
    SECOND,
    assert_view_goldens,
    base,
    calibration_document,
    hand_built_index,
    members,
    power,
    row,
    synthetic_kinds,
    with_oracle,
)
from tests.benchmarking.calibration_support import INDEX as SUPPORT_INDEX
from tests.fixtures import FIXTURES_ROOT
from tests.golden import AssertGolden
from tinarrative.benchmarking.calibration.counting import campaign_periods, row_tiers
from tinarrative.benchmarking.calibration.events_view import EVENTS_CAP
from tinarrative.benchmarking.calibration.periods import SpanSettings
from tinarrative.benchmarking.calibration.replay import CalibrationTable, replay
from tinarrative.benchmarking.calibration.state import StateFlags, Tried, build_state, default_state, report_state
from tinarrative.benchmarking.calibration.themes import Theme, ThemeFile, ThemesError
from tinarrative.benchmarking.calibration.views import (
    TIERS,
    Flags,
    Sources,
    ViewError,
    parse_request,
    parse_tiers,
    parse_views,
    refuse_atomic,
    refuse_type_filter,
    render_views,
)


def dated(item: dict[str, Any], start: str, end: str) -> dict[str, Any]:
    """``item`` in the interval from ``start`` to ``end``, keyed by its closing save."""
    return {**item, "interval": end, "intervals": [{"key": end, "start": start, "end": end}]}


GOLDEN = FIXTURES_ROOT / "benchmarking" / "calibration_views"
POWER_RISE = SUPPORT_INDEX["scalings"]["power"]["rise"]
SETTINGS = SpanSettings(half_span_days=365)
"""Year periods for the short hand-built campaign."""
SAVES = ["2030-01-01T00:00:00", "2030-06-01T00:00:00", "2032-03-01T00:00:00", "2032-09-01T00:00:00"]


def spaced(rows: list[dict[str, Any]], positions: list[int]) -> list[dict[str, Any]]:
    return [dated(item, SAVES[at - 1], SAVES[at]) for item, at in zip(rows, positions, strict=True)]


def table() -> list[dict[str, Any]]:
    """A group in the package with its members, a top-level event citing a narrative and an atomic row, an explained
    row, a narrative row below the package and an atomic row nothing uses."""
    group = members("kept", [0.0] * GATE["minimum"])
    rows = [
        row("evidence", "atomic.thing"),
        row("unused", "atomic.thing"),
        row("explained", "atomic.band"),
        row("step", FIRST, tier="narrative", level="minor", cited=("evidence",)),
        row("quiet", FIRST, tier="narrative", level="trivial"),
        *group,
        row("headline", SECOND, tier="narrative", level="major", shares=power(0), cited=("step",)),
    ]
    rows[2] = {**rows[2], "explained_by": "headline"}
    positions = [1, 1, 1, 1, 3, *([3] * len(group)), 3]
    return spaced(rows, positions)


def index_of(tables: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    return hand_built_index(list(tables), key="views", extracted_at="", kinds=synthetic_kinds(tables))


def tiers_of(rows: list[dict[str, Any]], **state: Any) -> dict[str, tuple[str, str] | None]:
    index = index_of({"c": rows})
    result = replay(index, {"c": rows}, replace(default_state(index), **state))
    return {
        item["id"]: tier
        for item, tier in zip(
            rows, row_tiers(CalibrationTable(index, {"c": rows}), "c", result["campaigns"]["c"]), strict=True
        )
    }


def test_each_row_takes_the_first_tier_that_holds_and_unused_atomic_rows_are_not_counted() -> None:
    found = tiers_of(table())

    assert found["headline"] == ("major", "top-level")
    assert found["kept-group"] == ("major", "top-level")
    assert {found[f"kept-{n}"] for n in range(GATE["minimum"])} == {("major", "member")}
    assert found["step"] == ("minor", "cited only")
    assert found["evidence"] == ("minor", "cited only")
    assert found["explained"] == ("minor", "explained")
    assert found["quiet"] == ("trivial", "below")
    assert found["unused"] is None


def test_a_group_that_falls_apart_is_not_counted_and_keeps_no_members() -> None:
    top = (CONSTANTS["level_bands"]["campaign_defining"][0] - base("major")) - 1
    rows = spaced(with_oracle(members("gone", [top, *([0.0] * (GATE["minimum"] - 1))])), [1] * (GATE["minimum"] + 1))
    index = index_of({"c": rows})
    state = replace(default_state(index), rises={**default_state(index).rises, "power": POWER_RISE / 10**0.2})
    result = replay(index, {"c": rows}, state)
    found = dict(
        zip(
            (item["id"] for item in rows),
            row_tiers(CalibrationTable(index, {"c": rows}), "c", result["campaigns"]["c"]),
            strict=True,
        )
    )

    assert [member["verdict"] for member in result["campaigns"]["c"]["members"]] == ["falls_apart"]
    assert found["gone-group"] is None
    # Its members stand on their own: none is a member any more.
    assert all(tier is not None and tier[1] != "member" for name, tier in found.items() if name != "gone-group")


def of_interval(found: Any) -> dict[str, str]:
    return {interval["key"]: label for interval, label in zip(found.intervals, found.labels, strict=True)}


def test_periods_follow_the_closing_save_fill_empty_years_and_mark_long_gaps_low_resolution() -> None:
    found = campaign_periods(table(), settings=SETTINGS)

    assert found.period == "year"
    assert found.keys == ("2030", "2031", "2032")
    assert of_interval(found) == {SAVES[1]: "2030", SAVES[2]: "2032", SAVES[3]: "2032"}
    # The 2030-06 to 2032-03 gap is 639 days and touches every year; the last interval is short but closes in 2032.
    assert dict(found.low_resolution) == {"2030": 639, "2031": 639, "2032": 639}


def test_a_requested_period_is_kept_and_a_derived_one_is_coarsened_where_saves_are_sparse() -> None:
    rows = [
        dated(row(f"r{n}", "atomic.thing"), start, end)
        for n, (start, end) in enumerate(zip(SAVES, SAVES[1:], strict=False))
    ]

    requested = campaign_periods(rows, "quarter")
    derived = campaign_periods(rows, settings=SpanSettings(quarter_span_days=10_000))

    assert requested.requested and requested.coarsened == ()
    assert requested.keys[0] == "2030-Q2" and requested.keys[-1] == "2032-Q3" and len(requested.keys) == 10
    assert derived.period == "quarter" and not derived.requested
    assert derived.coarsened
    assert set(derived.labels) <= set(derived.keys)


def test_the_period_view_counts_every_period_with_deltas_only_away_from_the_codes_state() -> None:
    rows = table()
    tables = {"c": rows}
    index = index_of(tables)
    code = calibration_document(index, tables, None, default_state(index), views=("period",), settings=SETTINGS)
    lowered = report_state(None, StateFlags(type_bases=[f"{SECOND}=minor"]), index)
    tried = calibration_document(index, tables, None, lowered, views=("period",), state_hash="h", settings=SETTINGS)

    campaign = code["views"]["period"]["campaigns"]["c"]
    assert code["code_state"] and [entry["key"] for entry in campaign["periods"]] == ["2030", "2031", "2032"]
    assert campaign["periods"][1]["grid"] == {}
    assert campaign["top_level"] == {"replay": 2, "code": 2}
    moved = tried["views"]["period"]["campaigns"]["c"]
    assert not tried["code_state"]
    assert moved["top_level"]["code"] == 2 and moved["top_level"]["replay"] < 2
    cells = [cell for entry in campaign["periods"] for cells in entry["grid"].values() for cell in cells.values()]
    assert all(cell["replay"] == cell["code"] for cell in cells)


@pytest.mark.parametrize("name", ["code", "lowered"])
def test_the_text_views_are_current(name: str, assert_golden: AssertGolden) -> None:
    tables = {"c": table()}
    index = index_of(tables)
    state = default_state(index)
    if name == "lowered":
        state = build_state(state, index, Tried(type_bases={SECOND: "minor"}))
    document = calibration_document(
        index, tables, None, state, views=("period", "tiers"), state_hash=name, settings=SETTINGS
    )

    assert_view_goldens(assert_golden, document, GOLDEN / name)


def test_the_whole_document_of_a_view_is_current(assert_golden: AssertGolden) -> None:
    """The one golden of what a document holds around its views; the request fills its periods and atomic types."""
    tables = {"c": table()}
    index = index_of(tables)
    state = build_state(default_state(index), index, Tried(type_bases={SECOND: "minor"}))
    state = replace(state, types=("atomic.thing", FIRST, SECOND))
    document = calibration_document(
        index, tables, None, state, views=("events",), periods=("2032",), state_hash="events", settings=SETTINGS
    )

    assert not document["code_state"] and document["periods"] and document["atomic_types"]
    assert_golden(render_views(document), GOLDEN / "events.txt")
    assert_golden(json.dumps(document, indent=2) + "\n", GOLDEN / "events.json")


def test_a_period_filter_prints_only_its_periods_and_the_campaign_line_counts_the_full_window() -> None:
    tables = {"c": table()}
    index = index_of(tables)
    whole = calibration_document(
        index, tables, None, default_state(index), views=("period", "tiers"), settings=SETTINGS
    )
    only = calibration_document(
        index, tables, None, default_state(index), views=("period", "tiers"), periods=["2030"], settings=SETTINGS
    )

    campaign = only["views"]["period"]["campaigns"]["c"]
    assert [entry["key"] for entry in campaign["periods"]] == ["2030"]
    assert campaign["top_level"] == whole["views"]["period"]["campaigns"]["c"]["top_level"]
    assert set(only["views"]["tiers"]["types"]) < set(whole["views"]["tiers"]["types"])
    with pytest.raises(ViewError, match="unknown period"):
        calibration_document(
            index, tables, None, default_state(index), views=("period",), periods=["1999"], settings=SETTINGS
        )


def test_the_tiers_view_agrees_with_the_period_view_and_follows_the_type_filter() -> None:
    tables = {"c": table()}
    index = index_of(tables)
    every = replace(default_state(index), atomic=True)
    document = calibration_document(index, tables, None, every, views=("period", "tiers"), settings=SETTINGS)

    def total(grids: list[dict[str, Any]]) -> dict[tuple[str, str], int]:
        summed: dict[tuple[str, str], int] = {}
        for grid in grids:
            for level, cells in grid.items():
                for tier, cell in cells.items():
                    summed[level, tier] = summed.get((level, tier), 0) + cell["replay"]
        return summed

    periods = [entry["grid"] for entry in document["views"]["period"]["campaigns"]["c"]["periods"]]
    types = [entry["grid"] for entry in document["views"]["tiers"]["types"].values()]
    assert total(periods) == total(types)
    assert {tier for _, tier in total(types)} == set(TIERS)
    filtered = calibration_document(
        index, tables, None, replace(default_state(index), types=(GROUP,)), views=("period", "tiers")
    )
    assert list(filtered["views"]["tiers"]["types"]) == [GROUP]
    assert filtered["views"]["period"]["campaigns"]["c"]["rows"] == sum(1 for item in table() if item["type"] == GROUP)


def test_views_parse_comma_separated_and_repeated_flags_and_reject_unknown_ones() -> None:
    assert parse_views(["tiers", "period"]) == ("period", "tiers")
    assert parse_views(["period,tiers"]) == ("period", "tiers")
    with pytest.raises(ViewError, match="unknown view"):
        parse_views(["shape"])
    with pytest.raises(ViewError, match="twice"):
        parse_views(["period", "period"])


def events_table() -> list[dict[str, Any]]:
    """A top-level event its own power share decides, one a cited event decides, one a context rule decides and a
    group whose members fall in another period than it."""
    group = members("kept", [0.0] * GATE["minimum"])
    rows = [
        row("evidence", "atomic.thing"),
        row("own", FIRST, tier="narrative", level="major", shares=power(0)),
        row("strong", FIRST, tier="narrative", level="campaign_defining"),
        row("lifted", SECOND, tier="narrative", level="major", cited=("strong",)),
        row("ruled", FIRST, tier="narrative", level="trivial", rule="actor_is_player"),
        *group,
    ]
    return spaced(rows, [1, 3, 3, 3, 3, *([1] * (len(group) - 1)), 3])


def events_of(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        event["id"]: event
        for campaign in document["views"]["events"]["campaigns"].values()
        for entry in campaign["periods"]
        for event in entry["events"]
    }


def test_the_events_view_says_what_set_each_events_level_and_dates_what_falls_outside_the_period() -> None:
    tables = {"c": events_table()}
    index = index_of(tables)
    document = calibration_document(index, tables, None, default_state(index), views=("events",), settings=SETTINGS)
    found = events_of(document)

    assert found["own"]["decided_by"]["kind"] == "share"
    assert found["own"]["decided_by"]["scaling"] == "power"
    assert found["lifted"]["decided_by"] == {"kind": "cited", "id": "strong", "label": "strong"}
    assert found["lifted"]["cited"] == 1
    group = found["kept-group"]
    assert len(group["members"]["kept"]) == GATE["minimum"]
    # The members closed in the first period; the group is told in the third.
    assert all(item["at"] == SAVES[1][:10] for item in group["members"]["kept"])
    text = render_views(document)
    assert f"@{SAVES[1][:10]}" in text and "decided by cited event strong" in text


def test_a_top_level_event_a_context_rule_decides_names_the_rule() -> None:
    rows = [row("ruled", SECOND, tier="narrative", level="major", rule="rule.named")]
    tables = {"c": spaced(rows, [3])}
    index = index_of(tables)
    document = calibration_document(index, tables, None, default_state(index), views=("events",), settings=SETTINGS)

    assert events_of(document)["ruled"]["decided_by"] == {"kind": "rule", "rule": "rule.named"}
    assert "decided by context rule rule.named" in render_views(document)


def test_the_events_view_gives_each_events_own_share_whatever_decided_its_level() -> None:
    outright = row("outright", FIRST, tier="narrative", level="trivial", rule="rule.named", kind_shares=power(3))
    rows = [
        row("strong", FIRST, tier="narrative", level="campaign_defining"),
        row("lifted", SECOND, tier="narrative", level="major", shares=power(1), cited=("strong",)),
        row("ruled", FIRST, tier="narrative", level="major", shares=power(2), rule="rule.named"),
        outright,
    ]
    tables = {"c": spaced(rows, [3] * len(rows))}
    index = index_of(tables)

    def listed(state: Any) -> dict[str, dict[str, Any]]:
        document = calibration_document(
            index, tables, None, state, views=("events",), settings=SETTINGS, tiers=("all",)
        )
        return events_of(document)

    def own(scale: float, rise: float, drop: float | None = None) -> dict[str, Any]:
        shares = [{"measure": measure, "share": share} for measure, share in power(scale)]
        return {"scaling": "power", "shares": shares, "rise": rise, "drop": drop}

    found = listed(default_state(index))
    assert found["lifted"]["decided_by"] == {"kind": "cited", "id": "strong", "label": "strong"}
    assert found["lifted"]["own_share"] == own(1, POWER_RISE)
    assert found["ruled"]["own_share"] == own(2, POWER_RISE)
    assert found["outright"]["decided_by"] == {"kind": "rule", "rule": "rule.named"}
    assert found["outright"]["own_share"] == own(3, POWER_RISE)
    assert found["strong"]["own_share"] is None

    flags = StateFlags(rises=[f"power={POWER_RISE * 2}"], drops=[f"power={POWER_RISE / 2}"])
    tried = report_state(None, flags, index)
    assert listed(tried)["lifted"]["own_share"] == own(1, POWER_RISE * 2, POWER_RISE / 2)


def test_the_events_view_shows_the_code_level_beside_the_tried_one_and_filters() -> None:
    tables = {"c": events_table()}
    index = index_of(tables)
    lowered = report_state(None, StateFlags(type_bases=[f"{FIRST}=minor"]), index)
    document = calibration_document(index, tables, None, lowered, views=("events",), settings=SETTINGS)
    found = events_of(document)

    assert (found["own"]["level"], found["own"]["code_level"]) == ("minor", "major")
    assert found["own"]["tier"] == {"replay": "below", "code": "top-level"}
    assert "(code: major)" in render_views(document) and "(code: top-level)" in render_views(document)
    only = calibration_document(
        index, tables, None, replace(default_state(index), types=(FIRST,)), views=("events",), settings=SETTINGS
    )
    assert {event["type"] for event in events_of(only).values()} == {FIRST}
    only_2030 = calibration_document(
        index, tables, None, default_state(index), views=("events",), periods=["2030"], settings=SETTINGS
    )
    assert all(entry["key"] == "2030" for entry in only_2030["views"]["events"]["campaigns"]["c"]["periods"])


def test_the_events_view_cuts_long_lists_in_text_and_not_in_json() -> None:
    total = EVENTS_CAP + 5
    rows = [row(f"e{n}", FIRST, tier="narrative", level="major", shares=power(n)) for n in range(total)]
    tables = {"c": spaced(rows, [3] * total)}
    index = index_of(tables)
    document = calibration_document(index, tables, None, default_state(index), views=("events",), settings=SETTINGS)

    text = render_views(document)
    assert len(events_of(document)) == total
    assert sum(1 for line in text.splitlines() if line.startswith("    decided by")) == EVENTS_CAP
    assert "5 more cut" in text


@pytest.mark.parametrize("status", ["examined", "stale", "unexamined"])
def test_the_events_view_reads_each_types_reason_from_the_index(status: str) -> None:
    tables = {"c": events_table()}
    index = index_of(tables)
    principle = next(iter(index["principles"]))
    reason = {"principle": principle, "because": "a role", "revision": index["principles"][principle]["revision"]}
    if status == "stale":
        reason["revision"] -= 1
    kind = {**index["kinds"][FIRST], "reason": {**reason, "status": "examined"}}
    if status == "unexamined":
        kind["reason"] = {"principle": None, "because": None, "revision": None, "status": "unexamined"}
    index = {**index, "kinds": {**index["kinds"], FIRST: kind}}
    document = calibration_document(index, tables, None, default_state(index), views=("events",), settings=SETTINGS)

    found = document["views"]["events"]["reasons"][FIRST]
    assert found["status"] == status
    title = index["principles"][principle]["title"]
    if status == "unexamined":
        assert found["text"] == "unexamined"
    else:
        assert found["text"].startswith(f"{title} — a role")
        assert ("(stale r" in found["text"]) is (status == "stale")


def test_the_events_view_lists_the_events_of_the_tiers_asked_for_as_the_tiers_view_counts_them() -> None:
    tables = {"c": table()}
    index = index_of(tables)
    state = replace(default_state(index), atomic=True)
    top = calibration_document(index, tables, None, state, views=("events",), settings=SETTINGS)
    every = calibration_document(index, tables, None, state, views=("events", "tiers"), tiers=TIERS, settings=SETTINGS)
    cited = calibration_document(
        index, tables, None, state, views=("events",), tiers=("cited only",), settings=SETTINGS
    )

    assert set(events_of(top)) == {"headline", "kept-group"}
    # Every counted row, atomic evidence and trivial narrative rows alike; the unused atomic row is counted nowhere.
    listed = events_of(every)
    assert set(listed) == {item["id"] for item in table()} - {"unused"}
    counted = sum(
        cell["replay"]
        for entry in every["views"]["tiers"]["types"].values()
        for cells in entry["grid"].values()
        for cell in cells.values()
    )
    assert len(listed) == counted
    assert set(events_of(cited)) == {"step", "evidence"}
    assert events_of(cited)["evidence"]["tier"] == {"replay": "cited only", "code": "cited only"}
    assert cited["views"]["events"]["tiers"] == ["cited only"]


ATOMIC = frozenset({"evidence", "explained"})
"""The atomic rows of ``table`` the package uses."""


def listing(state_changes: dict[str, Any], *, types: tuple[str, ...] = ()) -> dict[str, Any]:
    tables = {"c": table()}
    index = index_of(tables)
    state = replace(default_state(index), types=types, **state_changes)
    return calibration_document(
        index, tables, None, state, views=("period", "tiers", "events"), tiers=TIERS, settings=SETTINGS
    )


def test_the_period_tiers_and_events_views_list_narrative_rows_unless_atomic_ones_are_asked_for() -> None:
    narrative = listing({})
    every = listing({"atomic": True})

    assert not set(events_of(narrative)) & ATOMIC
    assert set(events_of(every)) - set(events_of(narrative)) == ATOMIC
    assert not {"atomic.thing", "atomic.band"} & set(narrative["views"]["tiers"]["types"])
    assert {"atomic.thing", "atomic.band"} <= set(every["views"]["tiers"]["types"])
    # A cited-only or explained narrative row still counts in its tier.
    assert narrative["views"]["tiers"]["types"][FIRST]["grid"]["minor"]["cited only"] == {"replay": 1, "code": 1}
    campaign = narrative["views"]["period"]["campaigns"]["c"]
    assert campaign["rows"] == sum(1 for item in table() if item["tier"] == "narrative")
    assert every["views"]["period"]["campaigns"]["c"]["rows"] == len(table())
    assert narrative["state"]["atomic"] is False and every["state"]["atomic"] is True
    assert every["code_state"]


def test_an_atomic_type_filtered_in_a_narrative_only_view_is_named_with_where_to_find_it() -> None:
    narrative = listing({}, types=("atomic.thing", FIRST))

    assert narrative["atomic_types"] == ["atomic.thing"]
    # One line under the state line names it.
    assert render_views(narrative).splitlines()[1].startswith("atomic.thing ")
    assert listing({"atomic": True}, types=("atomic.thing",))["atomic_types"] == []
    assert listing({}, types=(FIRST,))["atomic_types"] == []


@pytest.mark.parametrize(
    "views",
    [
        ("deciders",),
        ("distribution",),
        ("smells",),
        ("must-tell",),
        ("blind-spots",),
        ("crowding",),
        ("narrative",),
        ("period", "deciders"),
    ],
)
def test_asking_for_atomic_rows_is_refused_by_a_view_that_does_not_list_them(views: tuple[str, ...]) -> None:
    with pytest.raises(ViewError, match="--include-atomic belongs to"):
        refuse_atomic(views)


def test_asking_for_atomic_rows_is_taken_by_the_listing_views_and_the_readout() -> None:
    refuse_atomic(("period", "tiers", "theme", "events"))
    refuse_atomic(())


def test_tiers_parse_from_the_command_line_spelling_and_belong_to_the_events_view() -> None:
    assert parse_tiers([]) == ("top-level",)
    assert parse_tiers(["member,cited-only"]) == ("member", "cited only")
    assert parse_tiers(["all"]) == parse_tiers(["below,all"]) == TIERS
    with pytest.raises(ViewError, match="unknown tier"):
        parse_tiers(["hidden"])
    with pytest.raises(ViewError, match="twice"):
        parse_tiers(["below", "below"])
    tables = {"c": table()}
    index = index_of(tables)
    with pytest.raises(ViewError, match="--tier"):
        calibration_document(index, tables, None, default_state(index), views=("tiers",), tiers=("below",))


@pytest.mark.parametrize("view", ["must-tell", "blind-spots", "names", "narrative"])
def test_a_view_that_cannot_filter_by_type_refuses_a_type_filter(view: str) -> None:
    tables = {"c": table()}
    index = index_of(tables)

    refuse_type_filter(("events", "tiers"), replace(default_state(index), types=(FIRST,)))
    refuse_type_filter((view,), default_state(index))
    with pytest.raises(ViewError, match=view):
        refuse_type_filter(("events", view), replace(default_state(index), types=(FIRST,)))


@pytest.mark.parametrize(
    ("option", "owners"),
    [
        ({"names": ("Japan",)}, "--name belongs to the names and nation-field views"),
        ({"group": True}, "--group belongs to the blind-spots view"),
        ({"include_non_standard": True}, "--include-non-standard belongs to the distribution view"),
    ],
)
def test_a_view_flag_without_a_view_that_owns_it_is_refused_naming_its_owners(
    option: dict[str, Any], owners: str
) -> None:
    tables = {"c": table()}
    index = index_of(tables)
    with pytest.raises(ViewError, match=f"^{owners}$"):
        calibration_document(index, tables, None, default_state(index), views=("period",), **option)


def member_evidence_table() -> list[dict[str, Any]]:
    """A group in the package whose first member cites a strong atomic event: the evidence is reached only through a
    member, so the tiers view never counts it, yet it decides the member's level and, through it, the group's."""
    group = members("kept", [-5.0] * GATE["minimum"])
    group[0] = {**group[0], "cited": ["strong"]}
    rows = [row("strong", "atomic.strong", level="major", shares=power(2)), *group]
    return spaced(rows, [1, *([3] * len(group))])


def test_the_deciders_view_counts_evidence_cited_only_by_a_member() -> None:
    tables = {"c": member_evidence_table()}
    index = index_of(tables)
    state = default_state(index)
    document = calibration_document(index, tables, None, state, views=("tiers", "deciders"), settings=SETTINGS)

    assert "atomic.strong" not in document["views"]["tiers"]["types"]
    found = document["views"]["deciders"]["types"]
    assert found["atomic.strong"]["campaigns"]["c"] == {
        "own": {"replay": 1, "code": 1},
        "cited": {"replay": 2, "code": 2},
        "by_decider": {"own": {"replay": 1, "code": 1}},
    }
    others = GATE["minimum"] - 1
    assert found[MEMBER]["campaigns"]["c"]["own"] == {"replay": others, "code": others}
    assert found[MEMBER]["campaigns"]["c"]["by_decider"] == {
        "own": {"replay": others, "code": others},
        "atomic.strong": {"replay": 1, "code": 1},
    }
    assert found[GROUP]["campaigns"]["c"]["by_decider"] == {"atomic.strong": {"replay": 1, "code": 1}}


def test_the_deciders_view_follows_the_type_filter_and_shows_deltas(assert_golden: AssertGolden) -> None:
    tables = {"c": member_evidence_table()}
    index = index_of(tables)
    lowered = report_state(None, StateFlags(type_bases=["atomic.strong=minor"]), index)
    every = calibration_document(
        index, tables, None, lowered, views=("deciders",), state_hash="lowered", settings=SETTINGS
    )
    filtered = calibration_document(
        index, tables, None, replace(lowered, types=("atomic.strong",)), views=("deciders",), settings=SETTINGS
    )

    found = filtered["views"]["deciders"]["types"]
    assert list(found) == ["atomic.strong"]
    assert found["atomic.strong"]["campaigns"]["c"]["cited"] == {"replay": 0, "code": 2}
    assert_golden(render_views(every), GOLDEN / "deciders.txt")


def test_text_matches_reads_the_label_and_every_entity_name_case_insensitively() -> None:
    from tinarrative.benchmarking.calibration.events_view import text_matches

    row = {
        "label": "Alien Administration annexed 1 region of Türkiye",
        "entities": [{"id": "region:3212", "name": "Istanbul"}, {"id": "nation:1", "name": None}],
    }

    assert text_matches(row, ["ISTANBUL"])
    assert text_matches(row, ["nowhere", "annexed"])
    assert not text_matches(row, ["ankara"])


# --- The request step -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("flags", "message"),
    [
        ({"views": ["shape"]}, "unknown view"),
        ({"period": "year"}, "--period and --in-period choose the periods of a --view"),
        ({"periods": ["2030"]}, "--period and --in-period choose the periods of a --view"),
        ({"views": ["period"], "periods": ["1999"]}, "unknown period"),
        ({"views": ["distribution"], "periods": ["2030"]}, "the other views have no periods"),
        ({"views": ["period"], "include_non_standard": True}, "--include-non-standard belongs to the distribution"),
        ({"views": ["deciders"], "include_atomic": True}, "--include-atomic belongs to"),
        ({"views": ["tiers"], "concerns": ["Nowhere"]}, "--concern belongs to the events view"),
        ({"views": ["tiers"], "one_line": True}, "--one-line belongs to the events view"),
        ({"views": ["tiers"], "text": ["GDP"]}, "--text belongs to the events view"),
        ({"views": ["tiers"], "group": True}, "--group belongs to the blind-spots view"),
        ({"views": ["tiers"], "tiers": ["member"]}, "--tier belongs to the events view"),
        ({"tiers": ["all"]}, "--tier belongs to the events view"),
        ({"views": ["tiers"], "tiers": ["hidden"]}, "unknown tier"),
        ({"entry": "Germany unites"}, "--entry belongs to the must-tell view"),
        ({"field": "armies"}, "--field belongs to the nation-field view"),
        ({"views": ["period"], "names": ["Japan"]}, "--name belongs to the names and nation-field views"),
        ({"views": ["nation-field"], "names": ["Japan"]}, "needs --field and --name"),
        ({"views": ["theme"]}, "needs --theme"),
        ({"views": ["events"], "text": ["GDP,"]}, "--text"),
    ],
)
def test_the_request_step_refuses_flags_its_views_cannot_take(flags: dict[str, Any], message: str) -> None:
    tables = {"c": table()}
    index = index_of(tables)

    with pytest.raises(ViewError, match=message):
        parse_request(Flags(**flags), CalibrationTable(index, tables), default_state(index), settings=SETTINGS)


def test_the_request_step_filters_the_state_by_theme_and_asks_it_for_atomic_rows() -> None:
    tables = {"c": table()}
    index = index_of(tables)
    present = sorted({row["type"] for row in tables["c"]})
    themes = ThemeFile((Theme("Blocs", "Blocs.", (present[0], "nation.nothing")), Theme("Empty", "", ("x.y",))), ())
    sources = Sources(themes=lambda: themes)

    def parse(**flags: Any) -> Any:
        return parse_request(Flags(**flags), CalibrationTable(index, tables), default_state(index), sources=sources)

    request = parse(themes=["Blocs"], include_atomic=True)
    assert (request.state.types, request.state.atomic, request.views) == ((present[0],), True, ())
    with pytest.raises(ThemesError, match="unknown theme"):
        parse(themes=["Nowhere"])
    with pytest.raises(ThemesError, match="given twice"):
        parse(themes=["Blocs,Blocs"])
    with pytest.raises(ViewError, match="no event of the theme"):
        parse(themes=["Empty"])
    with pytest.raises(ViewError, match="narrative view"):
        parse(views=["narrative"], themes=["Blocs"])
