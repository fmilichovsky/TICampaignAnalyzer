"""The place view: per campaign, the events of a type with a body adjustment at each tier of their theatres, and the
levels they reach."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

from tests.benchmarking.calibration_support import calibration_document, hand_built_index, row, synthetic_kinds
from tests.fixtures import FIXTURES_ROOT
from tests.golden import AssertGolden
from tinarrative.benchmarking.calibration.place_view import place_changes
from tinarrative.benchmarking.calibration.replay import TIER_NAMES, default_state
from tinarrative.benchmarking.calibration.views import render_views

GOLDEN = FIXTURES_ROOT / "benchmarking" / "calibration_place"
PLACED = "atomic.placed"
FRONTIER = {"frontier": 1}


def rows(tiers: tuple[str | None, ...]) -> list[dict[str, Any]]:
    """One major row of ``PLACED`` per tier, ``None`` for a row no theatre places, and a row of another type."""
    return [
        *(row(f"p{n}", PLACED, level="major", theatre_tier=tier) for n, tier in enumerate(tiers)),
        row("other", "atomic.thing"),
    ]


def build(
    tables: dict[str, list[dict[str, Any]]], adjustment: dict[str, int] | None
) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]:
    index = hand_built_index(list(tables), key="", extracted_at="", kinds=synthetic_kinds(tables))
    index["kinds"][PLACED] = {**index["kinds"][PLACED], "place": "theatres", "body_adjustment": adjustment}
    return index, tables


def view(index: dict[str, Any], tables: dict[str, Any], **changes: Any) -> dict[str, Any]:
    state = replace(default_state(index), **changes)
    document = calibration_document(index, tables, None, state, views=("place",), state_hash="place")
    found: dict[str, Any] = document["views"]["place"]
    return found


def text(document: dict[str, Any]) -> str:
    return render_views({"code_state": True, "hash": "", "views": {"place": document}, "periods": []})


def test_each_campaign_counts_its_events_by_tier_and_apart_the_unplaced() -> None:
    index, tables = build(
        {"one": rows(("frontier", "notable", "frontier", None)), "two": rows(("ordinary",))}, FRONTIER
    )

    found = view(index, tables)["types"][PLACED]

    assert found["adjustment"] == FRONTIER and found["code"] == FRONTIER
    one = found["campaigns"]["one"]
    assert [tier["tier"] for tier in one["tiers"]] == [tier for tier in TIER_NAMES if tier in {"frontier", "notable"}]
    assert {tier["tier"]: tier["count"] for tier in one["tiers"]} == {"frontier": 2, "notable": 1}
    assert {tier["tier"]: tier["levels"] for tier in one["tiers"]} == {"frontier": 1, "notable": 0}
    assert one["unplaced"] == 1
    assert [tier["tier"] for tier in found["campaigns"]["two"]["tiers"]] == ["ordinary"]
    assert not found["moves_every_event"]


def test_a_tried_adjustment_shows_beside_the_code_and_moves_the_levels_of_its_tiers() -> None:
    index, tables = build({"one": rows(("frontier", "notable"))}, FRONTIER)

    tried = view(index, tables, body_adjustments={PLACED: {"notable": -1}})["types"][PLACED]
    none = view(index, tables, body_adjustments={PLACED: None})["types"][PLACED]

    assert tried["adjustment"] == {"notable": -1} and tried["code"] == FRONTIER
    notable = next(tier for tier in tried["campaigns"]["one"]["tiers"] if tier["tier"] == "notable")
    assert notable["replay"] != notable["code"]
    assert none["adjustment"] is None and all(tier["levels"] == 0 for tier in none["campaigns"]["one"]["tiers"])
    assert "(code frontier+1)" in text(view(index, tables, body_adjustments={PLACED: None}))


def test_an_adjustment_that_moves_every_placed_event_marks_its_type() -> None:
    index, tables = build({"one": rows(("frontier", None)), "two": rows(("frontier",))}, FRONTIER)

    document = view(index, tables)

    assert document["types"][PLACED]["moves_every_event"]
    assert "a base level under another name" in text(document)


def test_without_a_declared_or_tried_adjustment_the_view_says_so() -> None:
    index, tables = build({"one": rows(("frontier",))}, None)

    document = view(index, tables)

    assert document["types"] == {}
    assert "no event type has a body adjustment, declared or tried" in text(document)


def test_the_type_filter_narrows_the_view() -> None:
    index, tables = build({"one": rows(("frontier",))}, FRONTIER)

    assert view(index, tables, types=("atomic.thing",))["types"] == {}


def test_the_text_and_json_views_are_current(assert_golden: AssertGolden) -> None:
    index, tables = build(
        {"one": rows(("frontier", "notable", "ordinary", None)), "two": rows(("frontier",))}, FRONTIER
    )
    state = replace(default_state(index), body_adjustments={PLACED: {"ordinary": -1, "frontier": 1}})
    document = calibration_document(index, tables, None, state, views=("place",), state_hash="place")

    assert_golden(render_views(document), GOLDEN / "tried.txt")
    assert_golden(json.dumps(document, indent=2) + "\n", GOLDEN / "tried.json")


def test_the_comparison_names_an_adjustment_that_moved_a_level_and_one_that_is_gone() -> None:
    tables = {"one": rows(("frontier", "notable"))}
    old_index, _ = build(tables, FRONTIER)
    new_index, _ = build(tables, {"frontier": 1, "notable": 1})
    old, new = view(old_index, tables), view(new_index, tables)

    moved = place_changes(old, new)
    assert len(moved) == 1 and PLACED in moved[0] and "→" in moved[0]
    assert place_changes(old, old) == []
    assert "gone at head" in place_changes(old, {"types": {}})[0]
    assert "new body adjustment" in place_changes({"types": {}}, new)[0]
