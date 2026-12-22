"""The crowding view of the calibration report: what a tried state moves across the package level, and what that
crowds out."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.benchmarking.calibration_support import FIRST, SECOND, THIRD, calibration_document
from tests.benchmarking.test_calibration_must_tell import event, index_of, inputs, table
from tests.fixtures import FIXTURES_ROOT
from tests.golden import AssertGolden
from tinarrative.benchmarking.calibration.crowding import CROWD_CAP, render_crowding
from tinarrative.benchmarking.calibration.must_tell import MustTellInputs
from tinarrative.benchmarking.calibration.readout import override_state
from tinarrative.benchmarking.calibration.replay import default_state
from tinarrative.benchmarking.calibration.views import ViewError, render_views

GOLDEN = FIXTURES_ROOT / "benchmarking" / "calibration_crowding"
FRANCE = ("nation:2", "France", "actor")
TRIED = (f"{FIRST}=campaign_defining", f"{THIRD}=minor")
"""Raises the reform of France (and the late German cession) to campaign-defining, and drops the milestone and the
Peruvian drifts below major."""

LIST = """
cutoff = 2031-01-01

[[entries]]
title = "Germany unites"
period = [2030-04-01, 2030-04-01]
concerns = ["Germany"]
source = "recalled"
note = "The first union."

[[entries]]
title = "The French accord"
period = [2030-07-01, 2030-07-01]
concerns = ["France"]
types = ["campaign.first_milestone"]
source = "added"
note = "A minor treaty the dev remembers."

[[entries]]
title = "The Resistance's first milestone"
period = [2030-10-01, 2030-10-01]
concerns = ["the Resistance"]
types = ["campaign.first_milestone"]
source = "recalled"
note = "A first."
"""


def rows() -> list[dict[str, Any]]:
    """The must-tell rows, with France's neighbours in 2030: some it concerns under the role rule, some not."""
    many = [(f"nation:{n}", f"Nation {n}", "target") for n in (20, 21, 22)]
    return [
        *table(),
        event("paris", SECOND, "major", 2, FRANCE),
        event("visit", SECOND, "major", 2, ("nation:7", "Italy", "actor"), ("nation:2", "France", "target")),
        # France is one of four targets: a bloc is about its actor.
        event("bloc", SECOND, "major", 2, ("nation:6", "Brazil", "actor"), ("nation:2", "France", "target"), *many),
        # A location is a region, no nation or faction: no concern.
        event("aside", SECOND, "major", 2, ("nation:8", "Chile", "actor"), ("region:2", "Ile-de-France", "location")),
        # Within the widened window, in the next period.
        event("rally", SECOND, "major", 4, FRANCE),
        # Out of the window.
        event("far", SECOND, "major", 6, FRANCE),
        event("accord", THIRD, "minor", 2, FRANCE),
        event("drift", THIRD, "major", 3, ("nation:9", "Peru", "actor")),
        event("drift-2", THIRD, "major", 3, ("nation:9", "Peru", "actor")),
    ]


def document(
    bases: tuple[str, ...] = TRIED,
    *,
    views: tuple[str, ...] = ("crowding",),
    types: tuple[str, ...] = (),
    **kwargs: Any,
) -> dict[str, Any]:
    found = rows()
    index = index_of(found)
    state = override_state(default_state(index), index, bases=list(bases), types=list(types))
    kwargs.setdefault("period", "year")
    return calibration_document(index, {"c": found}, None, state, views=views, must_tell=inputs(LIST), **kwargs)


def periods(found: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {entry["key"]: entry for entry in found["views"]["crowding"]["campaigns"]["c"]["periods"]}


def moved(entries: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {entry["id"]: entry for entry in entries}


def test_entered_lists_the_events_that_rose_to_the_package_level() -> None:
    found = periods(document())

    entered = {key: [entry["id"] for entry in entry["entered"]] for key, entry in found.items()}
    # Only the periods something moved in print.
    assert entered == {"2030": ["reform"], "2033": ["late"]}
    reform = moved(found["2030"]["entered"])["reform"]
    assert (reform["code_level"], reform["level"]) == ("minor", "campaign_defining")
    assert reform["label"] == "reform"


def test_an_entered_event_crowds_what_shares_a_concern_by_the_role_rule_within_the_window() -> None:
    reform = moved(periods(document())["2030"]["entered"])["reform"]
    crowd = [item["id"] for item in reform["crowds"]]

    # France's actor and its one-target visitor, the rally just past the period, and the must-tell best match below.
    assert crowd == ["paris", "rally", "visit", "accord"]
    # The bloc names France among four targets, the aside only a region, and the far event falls out of the window.
    assert not {"bloc", "aside", "far"} & set(crowd)
    # The events built from the reform hold it rather than crowd it.
    assert not {"cover", "wider"} & set(crowd)


def test_a_crowded_event_outside_the_period_carries_its_date_and_a_best_match_its_entry() -> None:
    crowd = {item["id"]: item for item in moved(periods(document())["2030"]["entered"])["reform"]["crowds"]}

    assert crowd["rally"]["at"] == "2031-01-01"
    assert "at" not in crowd["paris"]
    assert crowd["accord"]["best_of"] == [{"title": "The French accord", "verdict": "missing"}]
    assert crowd["accord"]["tier"] == "below"
    assert crowd["paris"]["best_of"] == []


def test_left_lists_the_events_that_fell_below_with_the_verdicts_they_changed() -> None:
    left = moved(periods(document())["2030"]["left"])

    assert set(left) == {"milestone", "drift", "drift-2"}
    # A left event lists the verdicts it changed, never a crowd.
    assert "crowds" not in left["milestone"]
    assert left["milestone"]["verdicts"] == [
        {"title": "The Resistance's first milestone", "verdict": "missing", "code_verdict": "stated"}
    ]
    assert left["drift"]["verdicts"] == []


def test_the_type_filter_narrows_the_moved_events_never_the_crowd() -> None:
    found = periods(document(types=(FIRST,)))

    assert all(not entry["left"] for entry in found.values())
    reform = moved(found["2030"]["entered"])["reform"]
    assert [item["id"] for item in reform["crowds"]] == ["paris", "rally", "visit", "accord"]


def test_periods_filter_the_view() -> None:
    assert list(periods(document(periods=("2033",)))) == ["2033"]


def test_the_view_is_empty_at_the_codes_state_and_says_so() -> None:
    found = document(())

    assert found["views"]["crowding"]["campaigns"]["c"]["periods"] == []
    assert "the code's state: no event moves" in render_views(found)


def test_a_campaign_without_a_list_has_no_best_matches_and_the_view_needs_the_lists() -> None:
    found = rows()
    index = index_of(found)
    state = override_state(default_state(index), index, bases=list(TRIED))

    with pytest.raises(ViewError, match="need the must-tell lists"):
        calibration_document(index, {"c": found}, None, state, views=("crowding",))
    absent = calibration_document(
        index,
        {"c": found},
        None,
        state,
        views=("crowding",),
        period="year",
        must_tell=MustTellInputs(lists={"c": None}),
    )
    campaign = absent["views"]["crowding"]["campaigns"]["c"]
    assert campaign["list"] is False
    reform = moved({entry["key"]: entry for entry in campaign["periods"]}["2030"]["entered"])["reform"]
    assert [item["id"] for item in reform["crowds"]] == ["paris", "rally", "visit"]


def test_the_text_groups_moved_events_with_nothing_to_show_and_caps_the_crowd() -> None:
    text = render_views(document())

    # The two drifts share one line; the milestone, with a verdict under it, keeps its own.
    grouped = [line for line in text.splitlines() if "drift" in line or ("Peru" in line and "×2" in line)]
    assert len(grouped) == 1 and "drift" not in grouped[0]
    many = [
        {"id": f"e{n}", "label": f"e{n}", "type": SECOND, "level": "major", "score": 62, "tier": "top-level"}
        for n in range(CROWD_CAP + 2)
    ]
    view = {
        "settings": {"span_margin_months": 3},
        "campaigns": {
            "c": {
                "list": True,
                "periods": [
                    {
                        "key": "2030",
                        "entered": [
                            {
                                "id": "x",
                                "label": "x",
                                "type": FIRST,
                                "level": "major",
                                "code_level": "minor",
                                "score": 62,
                                "code_score": 37,
                                "tier": "top-level",
                                "crowds": [{**item, "best_of": []} for item in many],
                            }
                        ],
                        "left": [],
                    }
                ],
            }
        },
    }
    lines = render_crowding(view, code_state=False)
    crowded = [line for line in lines if line.startswith("        e")]
    assert len(crowded) == CROWD_CAP
    assert any("2 more cut" in line for line in lines)


def test_the_narrative_view_lists_every_narrative_event_with_its_key_and_crowd() -> None:
    found = document(views=("narrative", "crowding"))
    listed = {item["id"]: item for item in found["views"]["narrative"]["campaigns"]["c"]["events"]}

    # Atomic rows are no narrative events.
    assert "quiet" not in listed
    reform = listed["reform"]
    assert (reform["type"], reform["concerns"], reform["level"]) == (FIRST, ["nation:2"], "campaign_defining")
    assert reform["span"][0] >= reform["window"][0] and reform["span"][1] <= reform["window"][1]
    # The crowd is the crowding view's, at the replayed state.
    entered = moved(periods(found)["2030"]["entered"])["reform"]
    assert reform["crowds"] == entered["crowds"]
    # Below the package level an event carries no crowd.
    assert "crowds" not in listed["accord"]


def test_a_takeover_wave_s_key_holds_its_faction_alone_whatever_the_number_of_nations_taken() -> None:
    found = document(views=("narrative",))
    listed = {item["id"]: item for item in found["views"]["narrative"]["campaigns"]["c"]["events"]}

    # The wave takes four nations, each in a statement of its own: it centers on the Resistance alone.
    assert listed["wave"]["concerns"] == ["faction:1"]


def test_the_narrative_view_text_counts_what_the_json_lists() -> None:
    found = document(views=("narrative",))
    listed = found["views"]["narrative"]["campaigns"]["c"]["events"]
    line = next(line for line in render_views(found).splitlines() if line.startswith("c - "))

    assert str(len(listed)) in line
    assert str(sum(1 for item in listed if item["tier"] == "top-level")) in line


@pytest.mark.parametrize(("name", "bases"), [("code", ()), ("tried", TRIED)])
def test_the_crowding_view_is_current(name: str, bases: tuple[str, ...], assert_golden: AssertGolden) -> None:
    found = {**document(bases), "hash": name}

    assert_golden(render_views(found), GOLDEN / f"{name}.txt")
    assert_golden(json.dumps(found, indent=2) + "\n", GOLDEN / f"{name}.json")
