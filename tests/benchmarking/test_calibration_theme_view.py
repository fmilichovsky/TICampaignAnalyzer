"""The theme view and the ``--theme`` filter of the calibration report."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

import pytest

from tests.benchmarking.calibration_support import FIRST, GROUP, MEMBER, SECOND, THIRD, calibration_document
from tests.benchmarking.test_calibration_must_tell import JAPAN, LIST, index_of, inputs, table
from tests.fixtures import FIXTURES_ROOT
from tests.golden import AssertGolden
from tinarrative.benchmarking.calibration.replay import CalibrationTable
from tinarrative.benchmarking.calibration.state import StateFlags, default_state, report_state
from tinarrative.benchmarking.calibration.themes import Theme, ThemeFile, ThemesError, select_themes
from tinarrative.benchmarking.calibration.views import ViewError, render_views, themed_state

GOLDEN = FIXTURES_ROOT / "benchmarking" / "calibration_theme_view"
BLOCS = Theme("Blocs", "Unions of nations.", (FIRST, SECOND, MEMBER, "nation.nothing"))
WARS = Theme("Wars", "Armed conflict.", (THIRD,))
FILE = ThemeFile((BLOCS, WARS), ())
THEMED_LIST = LIST.replace('types = ["nation.expansion"]', 'theme = "Blocs"')


def theme_document(
    names: tuple[Theme, ...] = (BLOCS,),
    *,
    text: str = LIST,
    bases: tuple[str, ...] = (),
    views: tuple[str, ...] = ("theme",),
    periods: tuple[str, ...] = (),
) -> dict[str, Any]:
    rows = table()
    index = index_of(rows)
    state = report_state(None, StateFlags(type_bases=list(bases)), index)
    must_tell = replace(inputs(text), theme_types={theme.name: theme.event_types for theme in names})
    return calibration_document(
        index, {"c": rows}, None, state, views=views, themes=names, must_tell=must_tell, periods=periods
    )


def of(document: dict[str, Any], name: str = "Blocs") -> dict[str, Any]:
    return document["views"]["theme"]["themes"][name]


# --- The filter ---------------------------------------------------------------------------------------------------


def test_select_themes_keeps_the_order_asked_and_names_an_unknown_or_repeated_one() -> None:
    assert [theme.name for theme in select_themes(FILE, ["Wars", "Blocs"])] == ["Wars", "Blocs"]
    with pytest.raises(ThemesError, match="Nowhere.*Blocs, Wars"):
        select_themes(FILE, ["Nowhere"])
    with pytest.raises(ThemesError, match="given twice.*Wars"):
        select_themes(FILE, ["Wars", "Wars"])


def test_the_filter_is_the_themes_types_present_in_the_rows_narrowed_by_the_types_given() -> None:
    rows = table()
    index = index_of(rows)
    state = default_state(index)

    both = themed_state(state, (BLOCS, WARS), CalibrationTable(index, {"c": rows}))
    assert both.types == tuple(sorted({FIRST, SECOND, MEMBER, THIRD}))
    # A type of the theme no row has is no filter entry: the replay would refuse it.
    assert "nation.nothing" not in both.types

    narrowed = themed_state(replace(state, types=(FIRST, GROUP)), (BLOCS,), CalibrationTable(index, {"c": rows}))
    assert narrowed.types == (FIRST,)


def test_a_filter_no_row_meets_is_an_error_not_every_type() -> None:
    rows = table()
    index = index_of(rows)
    state = default_state(index)

    with pytest.raises(ViewError, match="no event.*Blocs"):
        themed_state(state, (Theme("Blocs", "x", ("nation.nothing",)),), CalibrationTable(index, {"c": rows}))
    with pytest.raises(ViewError, match="share no event type"):
        themed_state(replace(state, types=(THIRD,)), (BLOCS,), CalibrationTable(index, {"c": rows}))


# --- The view -----------------------------------------------------------------------------------------------------


def test_the_view_says_the_type_list_is_a_handle_and_carries_the_description() -> None:
    found = of(theme_document())

    assert found["description"] == "Unions of nations."
    assert "handle" in found["note"] and "not the theme" in found["note"]


def test_each_type_carries_its_base_reason_scaling_and_coverage() -> None:
    types = of(theme_document())["types"]

    assert list(types) == [FIRST, SECOND, MEMBER, "nation.nothing"]
    first = types[FIRST]
    assert {"base", "code_base", "scaling", "reason", "coverage"} <= set(first)
    assert first["base"] == first["code_base"]
    assert first["reason"]["status"] == "unexamined"
    assert first["coverage"]["label"] in {"thin", "covered"}
    assert first["coverage"]["campaigns"] == {"c": sum(1 for item in table() if item["type"] == FIRST)}
    # A type of the list no sample has still prints, thin.
    assert types["nation.nothing"]["coverage"] == {"campaigns": {"c": 0}, "total": 0, "label": "thin"}


def test_a_tried_base_shows_beside_the_codes() -> None:
    types = of(theme_document(bases=(f"{FIRST}=minor",)))["types"]

    assert types[FIRST]["base"] == "minor" != types[FIRST]["code_base"]
    assert types[SECOND]["base"] == types[SECOND]["code_base"]


def test_the_events_per_level_per_period_count_the_theme_types_only() -> None:
    campaign = of(theme_document())["campaigns"]["c"]["period"]
    counted = sum(
        cell["replay"] for entry in campaign["periods"] for cells in entry["grid"].values() for cell in cells.values()
    )

    # Three of FIRST, three of SECOND and five takeovers; the wave, the milestone and THIRD's events are no theme's.
    assert counted == 11
    assert campaign["top_level"]["replay"] == sum(entry["top_level"]["replay"] for entry in campaign["periods"])


def test_periods_filter_the_theme_view() -> None:
    document = theme_document(periods=("2030-H1",))

    assert [entry["key"] for entry in of(document)["campaigns"]["c"]["period"]["periods"]] == ["2030-H1"]
    with pytest.raises(ViewError, match="unknown period"):
        theme_document(periods=("1999",))


def test_the_must_tell_entries_that_name_or_match_the_theme_come_with_verdict_and_crowd() -> None:
    document = theme_document(text=THEMED_LIST)
    entries = {entry["title"]: entry for entry in of(document)["campaigns"]["c"]["must_tell"]["entries"]}

    # "Spain fights on" names the theme; the takeover entry is narrowed to a type of it.
    assert entries["Spain fights on"]["relation"] == "names"
    assert entries["The Resistance takes Japan"]["relation"] == "types"
    assert entries["Germany after the war"]["relation"] == "types"
    # Narrowed to a type outside the theme, with a best candidate outside it too.
    assert "The Resistance's first milestone" not in entries
    japan = entries["The Resistance takes Japan"]
    assert japan["verdict"] == "member" and [event["id"] for event in japan["crowd"]] == ["academy"]
    assert "code_verdict" in japan and "fragmentation" in japan


def test_an_entry_whose_best_candidate_is_of_the_theme_matches_by_its_best() -> None:
    text = THEMED_LIST.replace(JAPAN, 'concerns = ["Japan"]')
    entries = {
        entry["title"]: entry for entry in of(theme_document(text=text))["campaigns"]["c"]["must_tell"]["entries"]
    }

    # The Academy's takeover centers on Japan and so outranks the wave, no theme's type, that takes it among others.
    japan = entries["The Resistance takes Japan"]
    assert japan["relation"] == "best" and japan["best"]["id"] == "academy"


def test_an_entry_narrowed_to_types_of_the_theme_matches_by_its_types() -> None:
    text = LIST.replace('types = ["nation.expansion"]', f'types = ["{FIRST}", "{THIRD}"]')
    entries = {
        entry["title"]: entry for entry in of(theme_document(text=text))["campaigns"]["c"]["must_tell"]["entries"]
    }

    assert entries["Spain fights on"]["relation"] == "types"


def test_a_campaign_without_a_list_says_so_and_the_view_needs_the_lists() -> None:
    rows = table()
    index = index_of(rows)
    absent = replace(inputs(), lists={"c": None})
    document = calibration_document(
        index, {"c": rows}, None, default_state(index), views=("theme",), themes=(BLOCS,), must_tell=absent
    )

    assert of(document)["campaigns"]["c"]["must_tell"] == {"list": False}
    with pytest.raises(ViewError, match="no must-tell lists"):
        calibration_document(index, {"c": rows}, None, default_state(index), views=("theme",), themes=(BLOCS,))


def test_the_view_needs_a_theme() -> None:
    rows = table()
    index = index_of(rows)

    with pytest.raises(ViewError, match="needs --theme"):
        calibration_document(index, {"c": rows}, None, default_state(index), views=("theme",), must_tell=inputs())


def test_a_theme_view_prints_after_the_must_tell_view_and_beside_the_others() -> None:
    document = theme_document(views=("period", "theme"))

    assert list(document["views"]) == ["period", "theme"]
    text = render_views(document)
    assert text.index("period view") < text.index("theme view")


@pytest.mark.parametrize(("name", "bases"), [("code", ()), ("lowered", (f"{FIRST}=minor",))])
def test_the_theme_view_is_current(name: str, bases: tuple[str, ...], assert_golden: AssertGolden) -> None:
    document = {**theme_document(text=THEMED_LIST, bases=bases), "hash": name}

    assert_golden(render_views(document), GOLDEN / f"{name}.txt")
    assert_golden(json.dumps(document, indent=2) + "\n", GOLDEN / f"{name}.json")
