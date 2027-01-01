"""The calibration readout over the golden table: the text and JSON goldens of the golden states, and its shape."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from copy import deepcopy
from dataclasses import replace
from typing import Any

import pytest

from tests.benchmarking.calibration_golden import GOLDEN
from tests.golden import AssertGolden
from tinarrative.benchmarking.calibration.readout import (
    render_json,
    render_text,
    shared_paragraph,
    snippet,
)
from tinarrative.benchmarking.calibration.replay import CalibrationTable, replay, replayed_reason
from tinarrative.benchmarking.calibration.state import (
    CalibrationState,
    default_state,
    encode_state,
    with_scalings,
)
from tinarrative.benchmarking.calibration.table import reason_entry
from tinarrative.model.kinds import UNEXAMINED, Scaling

READOUT = GOLDEN.parent / "readout"

StateOf = Callable[[CalibrationState, dict[str, Any]], CalibrationState]


def _lower(atomic: CalibrationState, _: dict[str, Any]) -> CalibrationState:
    return replace(atomic, rises={**atomic.rises, "power": atomic.rises["power"] * 10**-0.2, "faction": 1e-7})


def _split(atomic: CalibrationState, index: dict[str, Any]) -> CalibrationState:
    power = atomic.rises["power"]
    return replace(
        with_scalings(atomic, index, {"atomic.near": "atomic.near", "atomic.far": "atomic.near"}),
        rises={**atomic.rises, "atomic.near": power * 10**0.5},
        drops={"atomic.near": power / 10},
    )


STATES: dict[str, StateOf] = {
    "code": lambda atomic, _: atomic,
    "lower": _lower,
    "free": lambda atomic, _: replace(atomic, campaigns=("beta",), types=("atomic.thing",)),
    "switched": lambda atomic, _: replace(atomic, type_bases={"atomic.thing": "major", "atomic.far": "trivial"}),
    "novel": lambda atomic, _: replace(atomic, novelties={"atomic.thing": 2}),
    "split": _split,
    "narrative": lambda atomic, _: replace(atomic, atomic=False),
}
"""The golden states: the code's, members falling apart under a lower power rise share, a campaign and type
filter, two switched base levels, a novelty tried on a type without one, and a split-off scaling that a second type
joins, each with the atomic rows asked for, as the table's rows are mostly atomic; and the code's with narrative rows
only."""


SHARED_KEYS = frozenset({"schema_version", "key", "hash", "state", "coverage"})
"""What a JSON readout holds besides the replay's outcome."""
JSON_STATES: dict[str, frozenset[str]] = {"code": frozenset(), "lower": SHARED_KEYS, "free": SHARED_KEYS}
"""The golden states with a JSON golden, each with the keys it leaves out: ``code`` pins the whole document, ``lower``
the moved events and changed members, ``free`` the filters. The JSON treats the other states no differently."""


def golden_state(name: str, index: dict[str, Any]) -> CalibrationState:
    """The golden state ``name`` over ``index``."""
    return STATES[name](replace(default_state(index), atomic=True), index)


SECTIONS = [
    "Calibration state",
    "Summary",
    "Level counts",
    "Coverage",
    "What moves",
    "Member verdicts",
    "Cut-offs",
    "Draft shares",
    "Snippet",
]


@pytest.mark.parametrize("name", list(STATES))
def test_the_readouts_of_the_golden_states_are_current(
    name: str, assert_golden: AssertGolden, golden_table: CalibrationTable
) -> None:
    index = golden_table.index
    state = golden_state(name, index)
    result = replay(index, golden_table.rows, state, golden_table.drafts)
    state_hash = encode_state(state, index)

    assert_golden(render_text(golden_table, result, state_hash=state_hash), READOUT / f"{name}.md")
    if name in JSON_STATES:
        document = render_json(golden_table, result, state_hash=state_hash)
        pinned = {key: value for key, value in document.items() if key not in JSON_STATES[name]}
        assert_golden(json.dumps(pinned, indent=2) + "\n", READOUT / f"{name}.json")


@pytest.mark.parametrize("name", list(STATES))
def test_the_text_readout_has_its_nine_sections_in_order(name: str, golden_table: CalibrationTable) -> None:
    index = golden_table.index
    state = golden_state(name, index)
    result = replay(index, golden_table.rows, state, golden_table.drafts)
    text = render_text(golden_table, result, state_hash=encode_state(state, index))
    drafted = [f"{draft['name']} on {name}" for draft in index["drafts"] for name in draft["scalings"].values()]

    assert re.findall(r"^## (.+)$", text, re.MULTILINE) == SECTIONS
    assert re.findall(r"^### (.+)$", text, re.MULTILINE) == [*result["state"]["rises"], *drafted]


def test_the_paragraph_and_the_snippet_are_ascii_and_name_only_changed_scalings(golden_table: CalibrationTable) -> None:
    index = golden_table.index
    tables = golden_table.rows
    result = replay(index, tables, golden_state("lower", index))

    for text in (shared_paragraph(index, result), snippet(index, result)):
        assert text.isascii()
    lines = snippet(index, result).splitlines()
    assert [line.split(":")[0] for line in lines] == ["Scaling.POWER", "Scaling.FACTION"]
    assert "every other scaling at the default" in shared_paragraph(index, result)
    assert "every scaling at the default" in shared_paragraph(index, replay(index, tables, default_state(index)))


def test_snippet_uses_declared_scaling_names_and_generates_a_name_for_a_split(golden_table: CalibrationTable) -> None:
    index = deepcopy(golden_table.index)
    source = Scaling.DIPLOMATIC_REVERSAL
    target = Scaling.FACTION_SPACE_OPERATION
    for scaling in (source, target):
        index["scalings"][scaling.value] = index["scalings"]["power"]
    for kind in ("atomic.near", "atomic.far"):
        index["kinds"][kind]["scaling"] = source.value

    state = with_scalings(default_state(index), index, {"atomic.near": target.value, "atomic.far": "atomic.far"})
    state = replace(state, rises={**state.rises, target.value: state.rises[target.value] / 2})
    entry, split, far, near = snippet(index, replay(index, golden_table.rows, state)).splitlines()

    assert entry.split(":")[0] == f"Scaling.{target.name}"
    assert near.endswith(f"scaling=Scaling.{source.name} -> Scaling.{target.name}")
    identifier = split.split(":")[0].removeprefix("Scaling.")
    assert identifier.isidentifier()
    assert far.endswith(f"scaling=Scaling.{source.name} -> Scaling.{identifier}")


def test_the_paragraph_and_the_snippet_state_the_switched_base_levels(golden_table: CalibrationTable) -> None:
    index = golden_table.index
    tables = golden_table.rows
    code = default_state(index)
    kinds = index["kinds"]
    none = replay(index, tables, code)
    one = replay(index, tables, replace(code, type_bases={"atomic.thing": "major"}))
    several = replay(index, tables, golden_state("switched", index))
    every = replay(
        index,
        tables,
        replace(code, type_bases={name: "trivial" if kinds[name]["base"] != "trivial" else "minor" for name in kinds}),
    )

    assert "Base levels: every type at the default. " in shared_paragraph(index, none)
    assert snippet(index, none) == "# Every scaling, kind's scaling and base level is the default."
    assert "Base levels: atomic.thing major (code minor); every other type at the default. " in shared_paragraph(
        index, one
    )
    assert snippet(index, one) == "# atomic.thing: base MINOR -> MAJOR"
    assert (
        "Base levels: atomic.far trivial (code minor), atomic.thing major (code minor); every other"
        in shared_paragraph(index, several)
    )
    assert snippet(index, several).splitlines() == [
        "# atomic.far: base MINOR -> TRIVIAL",
        "# atomic.thing: base MINOR -> MAJOR",
    ]
    assert "; every other type" not in shared_paragraph(index, every)


def test_the_snippet_lists_the_changed_scalings_before_the_switched_base_levels(golden_table: CalibrationTable) -> None:
    index = golden_table.index
    state = replace(golden_state("lower", index), type_bases={"atomic.thing": "major"})
    lines = snippet(index, replay(index, golden_table.rows, state)).splitlines()

    assert [line.split(":")[0] for line in lines] == ["Scaling.POWER", "Scaling.FACTION", "# atomic.thing"]


def test_the_reports_carry_the_switched_base_levels_of_the_state(golden_table: CalibrationTable) -> None:
    index = golden_table.index
    state = golden_state("switched", index)
    result = replay(index, golden_table.rows, state, golden_table.drafts)
    state_hash = encode_state(state, index)
    document = render_json(golden_table, result, state_hash=state_hash)
    text = render_text(golden_table, result, state_hash=state_hash)

    assert document["state"]["type_bases"] == {"atomic.far": "trivial", "atomic.thing": "major"}
    assert "| atomic.thing | major (changed) | minor |" in text


def test_the_json_readout_holds_only_the_edges(golden_table: CalibrationTable) -> None:
    index = golden_table.index
    tables = golden_table.rows
    state = golden_state("lower", index)
    result = replay(index, tables, state, golden_table.drafts)
    document = render_json(CalibrationTable(index, tables), result, state_hash=encode_state(state, index))
    fallen = {
        (name, member["id"])
        for name, campaign in result["campaigns"].items()
        for member in campaign["members"]
        if member["verdict"] == "falls_apart"
    }
    oracle = {(name, row["id"]): row["level"] for name, rows in tables.items() for row in rows}
    changed = {
        (name, event["id"])
        for name, campaign in result["campaigns"].items()
        for event in campaign["events"]
        if event["level"] != oracle[name, event["id"]]
    } - fallen
    neighbours = [
        item
        for cutoffs in document["cutoffs"].values()
        for cutoff in cutoffs
        for item in [*cutoff["below"], *cutoff["above"]]
    ]

    assert changed
    assert {(item["campaign"], item["id"]) for item in document["moved"]} == changed
    assert all(item["level"] != item["code_level"] for item in document["moved"])
    assert set(document) == {
        "schema_version",
        "key",
        "hash",
        "state",
        "totals",
        "moves",
        "level_counts",
        "coverage",
        "members",
        "moved",
        "cutoffs",
        "drafts",
    }
    edges = changed | {(item["campaign"], item["id"]) for item in neighbours}
    assert set(oracle) - edges, "an event that neither moved nor sits by a cut-off stays out"
    assert all(member["verdict"] != "keeps_members" for member in document["members"])
    assert {"falls_apart", "loses_members"} <= {member["verdict"] for member in document["members"]}


def test_the_draft_section_names_every_draft_and_its_own_rows_only(golden_table: CalibrationTable) -> None:
    index = golden_table.index
    tables = golden_table.rows
    drafts = golden_table.drafts
    code = default_state(index)
    state = replace(code, bases={**code.bases, "held": "major"})
    result = replay(index, tables, state, drafts)
    document = render_json(golden_table, result, state_hash=encode_state(state, index))
    paragraph = shared_paragraph(index, result)
    held, moved = document["drafts"]
    rows = {row["id"]: row for row in drafts["alpha"]}

    assert [(item["name"], item["issue"]) for item in document["drafts"]] == [("held", 1), ("moved", 2)]
    assert "Drafts: held (#1) at base major instead of minor: 3 events" in paragraph
    assert "moved (#2) at base trivial: 1 event" in paragraph
    assert (held["base"], held["own_base"], moved["base"]) == ("major", "minor", "trivial")
    assert held["events"] == sum(held["level_counts"]["baseline"].values()) == 3
    assert held["ruled"] == sum(1 for row in rows.values() if row["ruled"] and row["id"].startswith("draft:held:"))
    assert held["level_counts"] != replay(index, tables, code, drafts)["drafts"]["held"]["level_counts"]
    for item in document["drafts"]:
        assert list(item["cutoffs"]) == item["measures"]
        entries = [
            entry
            for cutoffs in item["cutoffs"].values()
            for cutoff in cutoffs
            for entry in [*cutoff["below"], *cutoff["above"]]
        ]
        assert entries
        assert all(entry["id"].startswith(f"draft:{item['name']}:") for entry in entries)
        assert all(entry["ruled"] is rows[entry["id"]]["ruled"] for entry in entries)
    real = [entry for cutoffs in document["cutoffs"].values() for cutoff in cutoffs for entry in cutoff["below"]]
    assert not any(entry["id"].startswith("draft:") for entry in real)


def test_a_table_without_drafts_says_so(golden_table: CalibrationTable) -> None:
    index = golden_table.index
    tables = golden_table.rows
    bare = {**index, "drafts": []}
    result = replay(bare, tables, replace(default_state(index), bases={}))

    assert shared_paragraph(bare, result).endswith(" Drafts: none.")
    assert "No draft shares are declared." in render_text(CalibrationTable(bare, tables), result, state_hash="")
    assert render_json(CalibrationTable(bare, tables), result, state_hash="")["drafts"] == []


def test_the_level_counts_sum_the_enabled_campaigns(golden_table: CalibrationTable) -> None:
    index = golden_table.index
    tables = golden_table.rows
    document = render_json(CalibrationTable(index, tables), replay(index, tables, default_state(index)), state_hash="")

    for event_type, counts in document["level_counts"].items():
        rows = [row for rows in tables.values() for row in rows if row["type"] == event_type]
        assert sum(counts["baseline"].values()) == len(rows)


def test_the_readout_prints_each_types_reason_beside_its_level_counts(golden_table: CalibrationTable) -> None:
    index = golden_table.index
    tables = golden_table.rows
    result = replay(index, tables, replace(default_state(index), atomic=True))
    document = render_json(CalibrationTable(index, tables), result, state_hash="")
    text = render_text(CalibrationTable(index, tables), result, state_hash="")

    statuses = {event_type: counts["reason"]["status"] for event_type, counts in document["level_counts"].items()}
    assert "| Type | Reason | Level | Replay | Baseline | Change |" in text
    assert {statuses["atomic.other"], statuses["atomic.scatter"], statuses["atomic.plain"]} == {
        "examined",
        "stale",
        "unexamined",
    }


def test_a_reasons_status_is_computed_at_replay_against_the_indexs_principle_revisions(
    golden_table: CalibrationTable,
) -> None:
    index = golden_table.index
    stored = index["kinds"]["atomic.scatter"]["reason"]
    principle = stored["principle"]
    assert stored["status"] == "examined" and stored["revision"] < index["principles"][principle]["revision"]
    assert replayed_reason(index, "atomic.scatter")["status"] == "stale"
    current = {**index, "principles": {**index["principles"], principle: {"title": "", "revision": stored["revision"]}}}
    assert replayed_reason(current, "atomic.scatter")["status"] == "examined"
    assert replayed_reason(index, "no.such") == reason_entry(UNEXAMINED)


def test_moved_events_cutoff_and_draft_rows_carry_labels_and_the_text_prints_them_instead_of_ids(
    golden_table: CalibrationTable,
) -> None:
    index = golden_table.index

    def named(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [{**row, "label": f"Label of {row['id']}"} for row in rows]

    tables = {name: named(rows) for name, rows in golden_table.rows.items()}
    drafts = {name: named(rows) for name, rows in golden_table.drafts.items()}
    table = CalibrationTable(index, tables, drafts)
    result = table.replay(golden_state("lower", index))
    document = render_json(table, result, state_hash="")
    text = render_text(table, result, state_hash="")

    assert document["moved"]
    assert all(item["label"] == f"Label of {item['id']}" for item in document["moved"])
    assert all(item["decided_by_label"] == f"Label of {item['decided_by']}" for item in document["moved"])
    entries = [
        entry
        for item in document["drafts"]
        for cutoffs in item["cutoffs"].values()
        for cutoff in cutoffs
        for entry in [*cutoff["below"], *cutoff["above"]]
    ]
    assert entries and all(entry["label"] == f"Label of {entry['id']}" for entry in entries)
    assert f"| Label of {entries[0]['id']} |" in text
    assert f"`{entries[0]['id']}`" not in text.split("## Draft shares")[1]
    result = table.replay(golden_state("code", index))
    document = render_json(table, result, state_hash="")
    text = render_text(table, result, state_hash="")
    neighbours = [
        item
        for cutoffs in document["cutoffs"].values()
        for cutoff in cutoffs
        for item in [*cutoff["below"], *cutoff["above"]]
    ]
    assert any(not item["decisive"] for item in neighbours)
    assert all(item["label"] == f"Label of {item['id']}" for item in neighbours)
    assert all(item["decided_by_label"] == f"Label of {item['decided_by']}" for item in neighbours)
    section = text.split("## Cut-offs")[1].split("## Draft shares")[0]
    assert "`" not in section
    assert all(f"| Label of {item['id']} |" in section for item in neighbours)
    assert all(f"| Label of {item['decided_by']} |" in section for item in neighbours if not item["decisive"])


def declared_index(committed: dict[str, Any], lasts: int) -> dict[str, Any]:
    """The golden index with ``atomic.near`` declaring a novelty that lasts ``lasts``."""
    kinds = {**committed["kinds"], "atomic.near": {**committed["kinds"]["atomic.near"], "novelty": lasts}}
    return {**committed, "kinds": kinds}


def test_the_state_section_marks_each_novelty_declared_or_tried_beside_its_base_level(
    golden_table: CalibrationTable,
) -> None:
    committed = golden_table.index
    tables = golden_table.rows
    drafts = golden_table.drafts
    index = declared_index(committed, 3)
    state = replace(default_state(index), novelties={"atomic.thing": 2}, type_bases={"atomic.thing": "major"})
    text = render_text(CalibrationTable(index, tables, drafts), replay(index, tables, state, drafts), state_hash="")
    rows = {line.split(" | ")[0].strip("| "): line for line in section_of(text, "Calibration state").splitlines()}

    assert "declared" in rows["atomic.near"] and "tried" not in rows["atomic.near"]
    assert "tried" in rows["atomic.thing"] and "| major |" in rows["atomic.thing"]


def test_a_tried_novelty_moves_the_level_counts_and_what_moves_and_the_summary_and_snippet_name_it(
    golden_table: CalibrationTable,
) -> None:
    committed = golden_table.index
    tables = golden_table.rows
    drafts = golden_table.drafts
    committed_code = default_state(committed)
    index = declared_index(committed, 3)
    state = replace(committed_code, novelties={"atomic.thing": 2, "atomic.near": None}, atomic=True)
    result = replay(index, tables, state, drafts)
    code = replay(index, tables, replace(committed_code, atomic=True), drafts)

    assert any(move["type"] == "atomic.thing" for move in result["moves"])
    assert (
        result["campaigns"]["beta"]["level_counts"]["atomic.thing"]
        != code["campaigns"]["beta"]["level_counts"]["atomic.thing"]
    )
    assert shared_paragraph(index, result) != shared_paragraph(index, code)
    assert {line.split(":")[0] for line in snippet(index, result).splitlines()} == {"# atomic.near", "# atomic.thing"}


def placed_index(committed: dict[str, Any], declared: dict[str, int] | None) -> dict[str, Any]:
    """The golden index with ``atomic.near`` and ``atomic.thing`` given a place reading, ``atomic.near`` declaring
    the body adjustment ``declared``."""
    kinds = {
        name: {**kind, "place": "theatres"} if name in {"atomic.near", "atomic.thing"} else kind
        for name, kind in committed["kinds"].items()
    }
    kinds["atomic.near"] = {**kinds["atomic.near"], "body_adjustment": declared}
    return {**committed, "kinds": kinds}


def test_the_readout_names_each_body_adjustment_and_prints_the_declaration_to_paste(
    golden_table: CalibrationTable,
) -> None:
    committed = golden_table.index
    tables = golden_table.rows
    drafts = golden_table.drafts
    index = placed_index(committed, {"frontier": 1})
    state = replace(default_state(index), body_adjustments={"atomic.thing": {"frontier": 2}, "atomic.near": None})
    result = replay(index, tables, state, drafts)
    text = render_text(CalibrationTable(index, tables, drafts), result, state_hash="")
    rows = {line.split(" | ")[0].strip("| "): line for line in section_of(text, "Calibration state").splitlines()}

    assert "tried" in rows["atomic.thing"] and "frontier+2" in rows["atomic.thing"]
    assert "atomic.thing frontier+2 (code none)" in shared_paragraph(index, result)
    assert snippet(index, result).splitlines()[-2:] == [
        "# atomic.near: remove body_adjustment=BodyAdjustment(...) from the kind",
        "# atomic.thing: body_adjustment=BodyAdjustment(((BodySignificance.FRONTIER, 2),), ...)",
    ]


def section_of(text: str, heading: str) -> str:
    """The body of the ``## heading`` section of a text readout."""
    return text.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0]
