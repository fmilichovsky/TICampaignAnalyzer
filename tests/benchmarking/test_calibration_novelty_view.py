"""The novelty view: the level of each lifted occurrence per campaign beside the campaign's count of occurrences."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

from tests.benchmarking.calibration_support import calibration_document, hand_built_index, row, synthetic_kinds
from tests.fixtures import FIXTURES_ROOT
from tests.golden import AssertGolden
from tinarrative.benchmarking.calibration.readout import override_state
from tinarrative.benchmarking.calibration.replay import default_state
from tinarrative.benchmarking.calibration.views import render_views

GOLDEN = FIXTURES_ROOT / "benchmarking" / "calibration_novelty"
NOVEL = "atomic.novel"


def rows(count: int) -> list[dict[str, Any]]:
    """``count`` non-trivial rows of ``NOVEL`` in occurrence order, then a trivial one that takes no occurrence."""
    return [
        *(row(f"n{n}", NOVEL, occurrence=n) for n in range(1, count + 1)),
        row("quiet", NOVEL, level="trivial"),
    ]


def build(counts: dict[str, int], lasts: int | None) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]:
    tables = {name: rows(count) for name, count in counts.items()}
    index = hand_built_index(list(tables), key="", extracted_at="", kinds=synthetic_kinds(tables))
    index["kinds"][NOVEL] = {**index["kinds"][NOVEL], "novelty": lasts}
    return index, tables


def view(index: dict[str, Any], tables: dict[str, Any], **changes: Any) -> dict[str, Any]:
    state = replace(default_state(index), **changes)
    document = calibration_document(index, tables, None, state, views=("novelty",), state_hash="novelty")
    found: dict[str, Any] = document["views"]["novelty"]
    return found


def test_each_campaign_lists_its_count_and_the_level_of_every_lifted_occurrence() -> None:
    index, tables = build({"one": 5, "two": 2}, 3)

    found = view(index, tables)["types"][NOVEL]

    assert found["novelty"] == 3 and found["code"] == 3
    assert found["campaigns"]["one"]["count"] == 5
    assert [item["occurrence"] for item in found["campaigns"]["one"]["lifted"]] == [1, 2, 3]
    assert [item["occurrence"] for item in found["campaigns"]["two"]["lifted"]] == [1, 2]
    assert found["campaigns"]["two"]["count"] == 2
    assert not found["outlasting"]


def test_a_novelty_that_outlasts_every_campaign_marks_its_type() -> None:
    index, tables = build({"one": 3, "two": 2}, 4)

    document = view(index, tables)

    assert document["types"][NOVEL]["outlasting"]
    assert "every event of it is lifted" in "\n".join(
        render_views({"code_state": True, "hash": "", "views": {"novelty": document}, "periods": []}).splitlines()
    )


def test_a_tried_novelty_shows_beside_the_code_and_a_tried_none_lifts_nothing() -> None:
    index, tables = build({"one": 4}, 2)

    tried = view(index, tables, novelties={NOVEL: 4})["types"][NOVEL]
    none = view(index, tables, novelties={NOVEL: None})["types"][NOVEL]

    assert tried["novelty"] == 4 and tried["code"] == 2
    assert len(tried["campaigns"]["one"]["lifted"]) == 4
    assert none["novelty"] is None and none["campaigns"]["one"]["lifted"] == []
    assert none["campaigns"]["one"]["count"] == 4


def test_without_a_declared_or_tried_novelty_the_view_says_so() -> None:
    index, tables = build({"one": 3}, None)

    document = view(index, tables)

    assert document["types"] == {}
    text = render_views({"code_state": True, "hash": "", "views": {"novelty": document}, "periods": []})
    assert "no event type has a novelty, declared or tried" in text


def test_the_type_filter_narrows_the_view() -> None:
    index, tables = build({"one": 3}, 2)

    assert view(index, tables, types=("atomic.thing",))["types"] == {}


def test_the_text_and_json_views_are_current(assert_golden: AssertGolden) -> None:
    index, tables = build({"one": 5, "two": 2}, 3)
    state = override_state(default_state(index), index, novelties=[f"{NOVEL}=6"])
    document = calibration_document(index, tables, None, state, views=("novelty",), state_hash="novelty")

    assert_golden(render_views(document), GOLDEN / "tried.txt")
    assert_golden(json.dumps(document, indent=2) + "\n", GOLDEN / "tried.json")


def test_the_comparison_names_a_novelty_that_moved_a_level_and_one_that_is_gone() -> None:
    from tinarrative.benchmarking.calibration.novelty_view import novelty_changes

    old_index, tables = build({"one": 4}, 2)
    new_index, _ = build({"one": 4}, 3)
    old, new = view(old_index, tables), view(new_index, tables)

    moved = novelty_changes(old, new)
    assert len(moved) == 1 and NOVEL in moved[0] and "→" in moved[0]
    assert novelty_changes(old, old) == []
    assert "gone at head" in novelty_changes(old, {"types": {}})[0]
