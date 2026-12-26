"""``benchmark calibrate compare``: the effect of a pull request, from the report's views at base and at head, each
side's events matched by their stable key."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import tinarrative.benchmarking.calibration.compare as compare_module
from tests.benchmarking.calibration_support import (
    FIRST,
    SECOND,
    THIRD,
    calibration_document,
    hand_built_index,
    power,
    row,
    synthetic_kinds,
)
from tests.benchmarking.test_calibration_crowding import FRANCE, LIST, TRIED, rows
from tests.benchmarking.test_calibration_must_tell import event, index_of, inputs
from tests.fixtures import FIXTURES_ROOT
from tests.golden import AssertGolden
from tinarrative.benchmarking.calibration.compare import (
    COMPARED_VIEWS,
    MARKER,
    CompareError,
    compare,
    crossings,
    match_events,
)
from tinarrative.benchmarking.calibration.must_tell import shift_months
from tinarrative.benchmarking.calibration.state import LEVELS, StateFlags, default_state, report_state
from tinarrative.cli import main

GOLDEN = FIXTURES_ROOT / "benchmarking" / "calibration_compare"
MAJOR = LEVELS.index("major")


def report(found: list[dict[str, Any]], bases: tuple[str, ...] = ()) -> dict[str, Any]:
    """One side's report of the compared views: ``bases`` stand in for that side's code."""
    index = index_of(found)
    state = report_state(None, StateFlags(type_bases=list(bases)), index)
    return calibration_document(
        index, {"c": found}, None, state, views=COMPARED_VIEWS, period="year", must_tell=inputs(LIST)
    )


def events(document: dict[str, Any]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = document["views"]["narrative"]["campaigns"]["c"]["events"]
    return found


def categories(base: dict[str, Any], head: dict[str, Any]) -> dict[str, dict[str, list[str]]]:
    """Per period, the labels in each crowding category."""
    found = crossings(events(base), events(head), base_package=MAJOR, head_package=MAJOR)
    return {
        key: {category: [item["label"] for item in items] for category, items in lists.items() if items}
        for key, lists in found.items()
    }


def head_only_distribution() -> dict[str, Any]:
    """A distribution view with a power scaling, which the fixture campaign's view has none of: a new measure."""
    shares = [
        {
            **row(f"r{n}", FIRST if n % 2 else SECOND, tier="narrative", shares=power(scale)),
            "interval": "2031-06-01",
            "intervals": [{"key": "2031-06-01", "start": "2030-06-01", "end": "2031-06-01"}],
        }
        for n, scale in enumerate([-10, -5, 0, 5, 10, 15])
    ]
    tables = {"c": shares}
    index = hand_built_index(["c"], key="d", extracted_at="", kinds=synthetic_kinds(tables))
    found: dict[str, Any] = calibration_document(index, tables, None, default_state(index), views=("distribution",))
    return found["views"]["distribution"]


# --- Matching -----------------------------------------------------------------------------------------------------


def keyed(identifier: str, span: tuple[str, str] | None, *concerns: str, kind: str = FIRST) -> dict[str, Any]:
    """An event of the narrative view, its window ``span`` widened by three months."""
    window = None if span is None else [shift_months(span[0], -3), shift_months(span[1], 3)]
    return {
        "id": identifier,
        "type": kind,
        "concerns": sorted(concerns),
        "span": None if span is None else list(span),
        "window": window,
    }


def test_events_match_by_type_concerns_and_a_span_within_the_others_window_the_same_id_first() -> None:
    base = [
        keyed("a", ("2030-01-01", "2030-06-01"), "nation:1"),
        keyed("b", ("2030-01-01", "2030-06-01"), "nation:1"),
        keyed("c", ("2030-01-01", "2030-06-01"), "nation:2"),
        keyed("d", ("2030-01-01", "2030-06-01"), "nation:3"),
        keyed("e", ("2030-01-01", "2030-06-01"), "nation:4"),
        keyed("f", None, "nation:5"),
    ]
    head = [
        # Renamed, but the same key: the closest span wins.
        keyed("x", ("2030-02-01", "2030-06-01"), "nation:1"),
        keyed("b", ("2030-03-01", "2030-09-01"), "nation:1"),
        # Another type; a span past base's window; a span within the window but not the span.
        keyed("c", ("2030-01-01", "2030-06-01"), "nation:2", kind=SECOND),
        keyed("d", ("2030-11-01", "2031-06-01"), "nation:3"),
        keyed("e", ("2030-08-01", "2030-09-01"), "nation:4"),
        # An event without dates matches none.
        keyed("f", None, "nation:5"),
    ]

    paired, gone, new = match_events(base, head)

    assert sorted((then["id"], now["id"]) for then, now in paired) == [("a", "x"), ("b", "b"), ("e", "e")]
    assert [item["id"] for item in gone] == ["c", "d", "f"]
    assert [item["id"] for item in new] == ["c", "d", "f"]


# --- Crowding -----------------------------------------------------------------------------------------------------


def test_entered_and_left_are_matched_events_that_crossed_the_package_level() -> None:
    found = categories(report(rows()), report(rows(), TRIED))

    assert found["2030"] == {"entered": ["reform"], "left": ["drift", "drift-2", "milestone"]}
    assert found["2033"] == {"entered": ["late"]}


def test_new_and_gone_at_head_are_unmatched_events_at_the_package_level() -> None:
    base_rows = [*rows(), event("old", SECOND, "major", 2, ("nation:30", "Peru", "actor"))]
    head_rows = [*rows(), event("fresh", SECOND, "major", 2, ("nation:31", "Chile", "actor"))]
    # Below the package level an unmatched event is neither.
    head_rows.append(event("small", SECOND, "minor", 2, ("nation:32", "Cuba", "actor")))

    found = categories(report(base_rows), report(head_rows))

    assert found == {"2030": {"new": ["fresh"], "gone": ["old"]}}


def test_a_rule_that_regroups_events_shows_as_some_gone_and_some_new_in_one_period() -> None:
    members = [event(f"m{n}", SECOND, "minor", 2, FRANCE) for n in range(2)]
    base_rows = [*rows(), *members, event("group", THIRD, "major", 2, FRANCE, cited=("m0", "m1"))]
    head_rows = [
        *rows(),
        *members,
        event("g0", THIRD, "major", 2, ("nation:40", "Iran", "actor"), cited=("m0",)),
        event("g1", THIRD, "major", 2, ("nation:41", "Iraq", "actor"), cited=("m1",)),
    ]

    found = categories(report(base_rows), report(head_rows))

    assert found["2030"]["gone"] == ["group"]
    assert sorted(found["2030"]["new"]) == ["g0", "g1"]


def test_each_moved_event_carries_the_crowd_of_its_own_side() -> None:
    base, head = report(rows()), report(rows(), TRIED)
    lists = crossings(events(base), events(head), base_package=MAJOR, head_package=MAJOR)["2030"]

    reform = lists["entered"][0]
    assert reform["crowds"] == next(item["crowds"] for item in events(head) if item["id"] == "reform")
    assert (reform["base"]["level"], reform["head"]["level"]) == ("minor", "campaign_defining")
    milestone = next(item for item in lists["left"] if item["label"] == "milestone")
    # A left event's crowd is the one it had at base, where it was at the package level.
    assert milestone["crowds"] == next(item["crowds"] for item in events(base) if item["id"] == "milestone")
    assert milestone["crowds"]


def test_each_side_is_judged_at_its_own_package_level() -> None:
    base, head = report(rows()), report(rows())

    # The same events, but head's package level is campaign-defining: its majors leave.
    found = crossings(events(base), events(head), base_package=MAJOR, head_package=LEVELS.index("campaign_defining"))

    left = {item["label"] for lists in found.values() for item in lists["left"]}
    assert left == {item["label"] for item in events(base) if item["level"] == "major"}
    assert not any(lists["entered"] or lists["new"] or lists["gone"] for lists in found.values())


# --- The comment --------------------------------------------------------------------------------------------------


def test_the_comment_is_current(assert_golden: AssertGolden) -> None:
    """Every section with a change: top-level counts, a worsened verdict, the four crowding categories, a smell
    raised and one cleared, and a scaling only head has, printed in full."""
    base = report([*rows(), event("old", SECOND, "major", 2, ("nation:30", "Peru", "actor"))])
    head = report([*rows(), event("fresh", SECOND, "major", 2, ("nation:31", "Chile", "actor"))], TRIED)
    smells = base["views"]["smells"]["smells"]
    base["views"]["smells"]["smells"] = smells[1:]
    head["views"]["smells"]["smells"] = [item for item in head["views"]["smells"]["smells"] if item != smells[1]]
    head["views"]["distribution"] = head_only_distribution()

    text = compare(base, head, base_label="main abc1234", label="branch def5678", run_url="https://example.test/run")

    assert text.startswith(MARKER + "\n")
    assert_golden(text, GOLDEN / "comment.md")


def test_a_comment_over_the_limit_drops_its_last_subsections_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    base = report(rows())
    head = report(rows(), TRIED)
    whole = compare(base, head)
    monkeypatch.setattr(compare_module, "COMMENT_LIMIT", len(whole) - 1)

    text = compare(base, head)

    assert len(text) < len(whole)
    assert "subsection(s) cut at the comment limit" in text
    assert text.count("<details") == text.count("</details>")
    for title in ("Top-level events", "Must-tell verdicts", "Crowding", "Smells", "Distribution"):
        assert f"<strong>{title}</strong>" in text


def test_a_campaign_only_head_has_prints_without_a_base(assert_golden: AssertGolden) -> None:
    head = report(rows())
    base = json.loads(json.dumps(head))
    for view in ("narrative", "must-tell"):
        base["views"][view]["campaigns"] = {}

    assert_golden(compare(base, head), GOLDEN / "head-only-campaign.md")


def test_smells_are_matched_by_where_never_by_their_numbers() -> None:
    base = report(rows())
    head = json.loads(json.dumps(base))
    head["views"]["smells"]["smells"] = [
        {**item, "count": item["count"] + 1} if "count" in item else item for item in base["views"]["smells"]["smells"]
    ]

    assert compare(base, head) == compare(base, base)


def test_broad_matches_of_two_entries_are_two_smells() -> None:
    base = report(rows())
    head = json.loads(json.dumps(base))
    broad = {
        "smell": "broad match",
        "campaign": "c",
        "period": ["2030-07-01", "2030-07-01"],
        "window": ["2030-04-01", "2030-10-01"],
        "events": [{"label": "war", "span": ["2030-01-01", "2031-01-01"]}],
        "status": "standing",
    }
    base["views"]["smells"]["smells"].append({**broad, "entry": "One battle"})
    head["views"]["smells"]["smells"].append({**broad, "entry": "Another battle"})

    text = compare(base, head)

    assert "1 raised, 1 cleared" in text
    assert 'broad match - c - "Another battle"' in text and 'broad match - c - "One battle"' in text


def test_the_same_code_on_both_sides_shows_no_change() -> None:
    same = report(rows())
    text = compare(same, same)

    assert "→" not in text
    assert "(no base)" not in text
    assert "raised:" not in text and "cleared:" not in text


def test_a_base_that_predates_the_views_says_there_is_no_base(assert_golden: AssertGolden) -> None:
    head = report(rows())
    old = {"views": {"must-tell": head["views"]["must-tell"]}}

    assert compare(None, head) == compare(old, head)
    assert_golden(compare(None, head), GOLDEN / "no-base.md")


def test_a_head_without_the_views_is_an_error() -> None:
    with pytest.raises(CompareError, match="lacks the narrative"):
        compare(None, {"views": {}})


# --- The command --------------------------------------------------------------------------------------------------


def test_the_command_writes_the_comment_and_reads_a_missing_base_as_none(tmp_path: Path) -> None:
    head_report = report(rows())
    head = tmp_path / "head.json"
    head.write_text(json.dumps(head_report), encoding="utf-8")
    out = tmp_path / "comment.md"

    code = main(["benchmark", "calibrate", "compare", str(tmp_path / "absent.json"), str(head), "--out", str(out)])

    assert code == 0
    assert out.read_text(encoding="utf-8") == compare(None, head_report)
    assert main(["benchmark", "calibrate", "compare", str(head), str(tmp_path / "absent.json")]) == 4
