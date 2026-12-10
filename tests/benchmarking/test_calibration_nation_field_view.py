"""The nation-field view: values per save and nation, absent and unknown cells, and the errors."""

from __future__ import annotations

from typing import Any

import pytest

from tests.benchmarking.calibration_support import base, synthetic_kinds
from tinarrative.benchmarking.calibration.readout import override_state
from tinarrative.benchmarking.calibration.replay import default_state
from tinarrative.benchmarking.calibration.table import build_index
from tinarrative.benchmarking.calibration.views import ViewError, render_views, views_document


def _row(entity: str, name: str) -> dict[str, Any]:
    return {
        "id": f"e-{entity}",
        "type": "atomic.thing",
        "tier": "atomic",
        "interval": "i1",
        "date": "2030-01-01",
        "label": "x",
        "base": base("minor"),
        "rule": None,
        "shares": [],
        "entities": [{"id": entity, "name": name, "role": None}],
        "targets": None,
        "explained_by": None,
        "intervals": [{"key": "i1", "start": "2030-01-01", "end": "2030-02-01"}],
        "start": None,
        "start_basis": None,
        "end": None,
        "cited": [],
        "score": 10,
        "level": "minor",
    }


ROWS = [_row("nation:1", "Iran"), _row("nation:2", "Caliphate"), _row("faction:1", "the Resistance")]
NATIONS = [
    {"save": "a.json", "date": "2030-01-01T00:00:00", "nations": {"nation:1": {"numNuclearWeapons": 2, "armies": 4}}},
    {
        "save": "b.json",
        "date": "2030-02-01T00:00:00",
        "nations": {"nation:1": {"numNuclearWeapons": 0, "sustainability": 0.123456789}, "nation:2": {"armies": 1}},
    },
]


def document(names: str | list[str], field: str | None, **extra: Any) -> dict[str, Any]:
    tables = {"c": ROWS}
    index = build_index(["c"], key="k", extracted_at="", kinds=synthetic_kinds(tables), names={})
    state = override_state(default_state(index), index)
    listed = [names] if isinstance(names, str) else names
    return views_document(
        index, tables, None, state, views=("nation-field",), names=listed, field=field, nations={"c": NATIONS}, **extra
    )


def values(found: dict[str, Any]) -> list[list[Any]]:
    return [save["values"] for save in found["views"]["nation-field"]["campaigns"]["c"]["saves"]]


def test_a_scalar_is_given_as_saved_and_an_absent_nation_is_absent() -> None:
    assert values(document(["Iran", "Caliphate"], "numNuclearWeapons")) == [[2, "absent"], [0, "unknown"]]


def test_a_present_nation_without_the_field_is_unknown_and_floats_are_unrounded() -> None:
    assert values(document("Iran", "sustainability")) == [["unknown"], [0.123456789]]
    assert values(document("Iran", "armies")) == [[4], ["unknown"]]


def test_text_and_json_hold_the_same_values() -> None:
    found = document(["Iran", "Caliphate"], "numNuclearWeapons")
    text = render_views(found)
    assert "a.json" in text and "absent" in text and "0.123" not in text
    assert [line.split()[-2:] for line in text.splitlines() if line.startswith("  2030-01")] == [["2", "absent"]]


@pytest.mark.parametrize(
    ("names", "field", "message"),
    [
        ("Iran", "nope", "accepted fields"),
        ("Iran", "publicOpinion", "is a map"),
        ("Iran", "tracker_GDPChangeReason_AllTime", "is a map"),
        ("Atlantis", "armies", "--view names --name"),
        ("the Resistance", "armies", "names a faction"),
        ("Ira", "armies", "no nation"),
    ],
)
def test_an_unanswerable_field_or_name_is_an_error(names: str, field: str, message: str) -> None:
    with pytest.raises(ViewError, match=message):
        document(names, field)


def test_the_view_needs_a_field_and_a_name_and_a_field_needs_the_view() -> None:
    with pytest.raises(ViewError, match="needs --field and --name"):
        document("Iran", None)
    with pytest.raises(ViewError, match="needs --field and --name"):
        document([], "armies")
    tables = {"c": ROWS}
    index = build_index(["c"], key="k", extracted_at="", kinds=synthetic_kinds(tables), names={})
    state = override_state(default_state(index), index)
    with pytest.raises(ViewError, match="--field belongs"):
        views_document(index, tables, None, state, views=("names",), field="armies")


HOLDER_ROWS = [*ROWS, _row("faction:2", "Humanity First")]
HOLDER_NATIONS = [
    {
        "save": "a.json",
        "date": "2030-01-01T00:00:00",
        "nations": {
            "nation:1": {
                "controlPointHolders": [
                    {"type": "Executive", "holder": "faction:1"},
                    {"type": "Military", "holder": None},
                ],
                "executiveHolder": "faction:1",
            }
        },
    },
    {
        "save": "b.json",
        "date": "2030-02-01T00:00:00",
        "nations": {
            "nation:1": {
                "controlPointHolders": [
                    {"type": "Executive", "holder": "faction:2"},
                    {"type": "Military", "holder": "faction:1"},
                ],
                "executiveHolder": "faction:2",
            },
            "nation:2": {"armies": 1},
        },
    },
]


def holders(names: list[str]) -> dict[str, Any]:
    tables = {"c": HOLDER_ROWS}
    index = build_index(["c"], key="k", extracted_at="", kinds=synthetic_kinds(tables), names={})
    state = override_state(default_state(index), index)
    return views_document(
        index,
        tables,
        None,
        state,
        views=("nation-field",),
        names=names,
        field="controlPointHolders",
        nations={"c": HOLDER_NATIONS},
    )


def test_holders_name_each_point_and_the_executive_per_save_with_a_changed_holder_and_an_unheld_point() -> None:
    found = holders(["Iran", "Caliphate"])
    first, second = values(found)
    assert first == [
        {
            "controlPoints": [
                {"type": "Executive", "holder": "the Resistance"},
                {"type": "Military", "holder": "unheld"},
            ],
            "executive": "the Resistance",
        },
        "absent",
    ]
    assert second[0]["executive"] == "Humanity First"
    assert second[0]["controlPoints"][1] == {"type": "Military", "holder": "the Resistance"}
    assert second[1] == "unknown"
    text = render_views(found)
    assert "executive: the Resistance; Executive: the Resistance, Military: unheld" in text
    assert "absent" in text
