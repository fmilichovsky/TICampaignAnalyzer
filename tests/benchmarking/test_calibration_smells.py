"""The smells view of the calibration report: the triggers to look, each raised at its threshold, and raised and
cleared against the code's state."""

from __future__ import annotations

import math
from typing import Any

import pytest

from tests.benchmarking.calibration_support import FIRST, SECOND, THIRD, assert_view_goldens, calibration_document
from tests.benchmarking.test_calibration_must_tell import event, index_of
from tests.fixtures import FIXTURES_ROOT
from tests.golden import AssertGolden
from tinarrative.benchmarking.calibration.must_tell import MustTellInputs, parse_list, shift_months, widen
from tinarrative.benchmarking.calibration.replay import CalibrationTable
from tinarrative.benchmarking.calibration.report_settings import REPORT_SETTINGS, SMELL_THRESHOLDS
from tinarrative.benchmarking.calibration.state import StateFlags, default_state, report_state
from tinarrative.benchmarking.calibration.themes import Theme
from tinarrative.benchmarking.calibration.views import ViewError, render_views, themed_state

GOLDEN = FIXTURES_ROOT / "benchmarking" / "calibration_smells"
ARC = "war.arc"
BUILDUP = "nation.military_buildup"
FRANCE = ("nation:2", "France", "actor")
SPAIN = ("nation:4", "Spain", "actor")
SETTINGS = REPORT_SETTINGS
FLOOD_AT = math.ceil(SETTINGS.flood_share * SETTINGS.flood_minimum)
"""The fewest events of one type that flood a level holding the flood minimum."""


def nation(number: int, role: str = "actor") -> tuple[str, str, str]:
    return (f"nation:{number}", f"Nation {number}", role)


def dated(identifier: str, event_type: str, level: str, month: int, *entities: tuple[str, str, str]) -> dict[str, Any]:
    """A narrative row in a one-month interval closing ``month`` months after 2030-04-01."""
    end = shift_months("2030-04-01", month)
    key = f"{end}T00:00:00"
    interval = {"key": key, "start": f"{shift_months(end, -1)}T00:00:00", "end": key}
    return {**event(identifier, event_type, level, 1, *entities), "interval": key, "intervals": [interval]}


def views(
    rows: list[dict[str, Any]],
    bases: tuple[str, ...] = (),
    *,
    types: tuple[str, ...] = (),
    themes: tuple[Theme, ...] = (),
    text: str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    index = index_of(rows)
    tables = {"c": rows}
    state = report_state(None, StateFlags(type_bases=list(bases), types=list(types)), index)
    if themes:
        state = themed_state(state, themes, CalibrationTable(index, tables))
    lists = MustTellInputs(lists={"c": None if text is None else parse_list(text, "c")})
    kwargs.setdefault("period", "year")
    return calibration_document(index, tables, None, state, views=("smells",), must_tell=lists, **kwargs)


def smells(document: dict[str, Any], name: str, *, status: str | None = None) -> list[dict[str, Any]]:
    """The smells named ``name`` of the view, those of ``status`` only when given."""
    return [
        item
        for item in document["views"]["smells"]["smells"]
        if item["smell"] == name and (status is None or item["status"] == status)
    ]


def standing(document: dict[str, Any], name: str) -> list[dict[str, Any]]:
    return smells(document, name, status="standing")


# --- Flood ----------------------------------------------------------------------------------------------------------


def flood_rows(arcs: int, others: int) -> list[dict[str, Any]]:
    """``arcs`` war arcs and ``others`` buildups at major in 2030, each on a nation of its own."""
    return [
        *(event(f"arc-{n}", ARC, "major", 1, nation(10 + n)) for n in range(arcs)),
        *(event(f"build-{n}", BUILDUP, "major", 1, nation(30 + n)) for n in range(others)),
    ]


def test_flood_is_raised_for_a_type_at_the_flood_share_of_a_level_at_the_flood_minimum() -> None:
    found = {
        item["type"]: item for item in standing(views(flood_rows(FLOOD_AT, SETTINGS.flood_minimum - FLOOD_AT)), "flood")
    }

    flood = found[ARC]
    assert (flood["period"], flood["level"], flood["count"], flood["of"]) == (
        "2030",
        "major",
        FLOOD_AT,
        SETTINGS.flood_minimum,
    )
    assert flood["threshold"] == {"share": SETTINGS.flood_share, "minimum": SETTINGS.flood_minimum}


def test_flood_is_not_raised_below_the_share_or_on_a_level_under_the_minimum() -> None:
    below = standing(views(flood_rows(FLOOD_AT - 1, SETTINGS.flood_minimum - FLOOD_AT + 1)), "flood")

    assert ARC not in {item["type"] for item in below}
    assert not standing(views(flood_rows(SETTINGS.flood_minimum - 1, 0)), "flood")


def test_flood_counts_the_whole_level_and_is_raised_only_for_a_filtered_type() -> None:
    rows = flood_rows(SETTINGS.flood_minimum - 1, 1)

    assert [item["type"] for item in standing(views(rows, types=(ARC,)), "flood")] == [ARC]
    # The one buildup is under the share of the level: filtered to it, nothing floods.
    assert not standing(views(rows, types=(BUILDUP,)), "flood")


def test_flood_is_cleared_when_a_tried_state_moves_the_type_out_of_the_level() -> None:
    document = views(flood_rows(SETTINGS.flood_minimum - 1, 1), (f"{ARC}=minor",))

    (cleared,) = smells(document, "flood", status="cleared")
    assert (cleared["type"], cleared["level"]) == (ARC, "major")


# --- Repeats --------------------------------------------------------------------------------------------------------


def repeated(span: int, level: str = "major") -> list[dict[str, Any]]:
    """The repeats count of arcs on France, the first and last ``span`` months apart."""
    count = SETTINGS.repeats_count
    return [dated(f"r{n}", ARC, level, n * span // (count - 1), FRANCE) for n in range(count)]


def test_repeats_are_raised_for_events_of_a_type_on_one_concern_within_the_window() -> None:
    rows = [
        *repeated(SETTINGS.repeats_months),
        # Minor or of another type: no repeat.
        dated("minor", ARC, "minor", 1, FRANCE),
        dated("other", BUILDUP, "major", 1, FRANCE),
    ]

    found = standing(views(rows), "repeats")

    assert [(item["type"], item["concern"]["name"], item["count"]) for item in found] == [
        (ARC, "France", SETTINGS.repeats_count)
    ]
    assert [item["id"] for item in found[0]["events"]] == [f"r{n}" for n in range(SETTINGS.repeats_count)]
    assert found[0]["threshold"] == {"count": SETTINGS.repeats_count, "months": SETTINGS.repeats_months}


def test_repeats_count_every_belligerent_a_war_centers_on_however_many_share_it() -> None:
    rows = [
        *repeated(SETTINGS.repeats_months)[1:],
        # France is one of four defenders: the war's one statement holds them all.
        dated("bloc", ARC, "major", 0, nation(7), *(nation(n, "target") for n in (2, 20, 21, 22))),
    ]

    assert [item["concern"]["name"] for item in standing(views(rows), "repeats")] == ["France"]


def test_repeats_do_not_count_a_holder_of_a_split_role_the_event_does_not_center_on() -> None:
    realign = "nation.diplomatic_realignment"
    rows = [
        dated(f"r{n}", realign, "major", n, nation(7 + n), ("nation:2", "France", "target"), nation(30 + n, "target"))
        for n in range(SETTINGS.repeats_count)
    ]

    # Each realignment centers on its own actor; France is a partner of each, in a statement of its own.
    assert not standing(views(rows), "repeats")


def test_repeats_are_not_raised_when_the_events_span_more_than_the_window() -> None:
    assert not standing(views(repeated(SETTINGS.repeats_months + 1)), "repeats")


def test_repeats_are_cleared_when_the_type_drops_below_major() -> None:
    document = views(repeated(SETTINGS.repeats_months), (f"{ARC}=minor",))

    assert [item["status"] for item in smells(document, "repeats")] == ["cleared"]


# --- Flat scores ----------------------------------------------------------------------------------------------------


def scored(scores: list[int]) -> list[dict[str, Any]]:
    return [{**event(f"s{n}", BUILDUP, "minor", 1, nation(n)), "base": score} for n, score in enumerate(scores)]


def spread(span: int, instances: int = SETTINGS.flat_instances) -> list[int]:
    """``instances`` scores whose 10th and 90th percentiles are ``span`` points apart."""
    low = instances // 2
    return [37] * low + [37 + span] * (instances - low)


def test_flat_scores_are_raised_for_a_kind_whose_scores_span_the_flat_span() -> None:
    (flat,) = standing(views(scored(spread(SETTINGS.flat_span))), "flat scores")

    assert (flat["type"], flat["instances"], flat["span"]) == (BUILDUP, SETTINGS.flat_instances, SETTINGS.flat_span)
    assert flat["threshold"] == {"instances": SETTINGS.flat_instances, "span": SETTINGS.flat_span}


def test_flat_scores_are_not_raised_on_a_wider_spread_or_fewer_instances() -> None:
    assert not standing(views(scored(spread(SETTINGS.flat_span + 1))), "flat scores")
    assert not standing(views(scored(spread(0, SETTINGS.flat_instances - 1))), "flat scores")


def test_flat_scores_are_raised_when_a_tried_base_level_evens_the_scores() -> None:
    document = views(scored(spread(SETTINGS.flat_span + 1)), (f"{BUILDUP}=minor",))

    assert [item["status"] for item in smells(document, "flat scores")] == ["raised"]


# --- Atomic kinds ---------------------------------------------------------------------------------------------------

ATOMIC = "nation.relation_changed"


def atomic(row: dict[str, Any]) -> dict[str, Any]:
    """``row`` as an atomic row of ``ATOMIC``, which has no roles."""
    return {**row, "type": ATOMIC, "tier": "atomic", "roles": None, "declared_roles": None}


def citing(identifier: str, cited: str, level: str, at: int, number: int) -> dict[str, Any]:
    """A buildup on a nation of its own citing ``cited``: at a level below the cited row's, the cited row decides it."""
    return event(identifier, BUILDUP, level, at, nation(number), cited=(cited,))


def test_flood_counts_narrative_events_only() -> None:
    rows = [
        *(event(f"arc-{n}", ARC, "major", 1, nation(10 + n), cited=(f"a{n}",)) for n in range(FLOOD_AT)),
        *(atomic(event(f"a{n}", ARC, "major", 1, nation(10 + n))) for n in range(SETTINGS.flood_minimum)),
    ]

    # The cited atomic rows are at major, yet the level the narrator tells holds the arcs alone.
    assert not standing(views(rows), "flood")
    many = [*rows, *(event(f"more-{n}", ARC, "major", 1, nation(40 + n)) for n in range(FLOOD_AT))]
    (flood,) = standing(views(many), "flood")
    assert (flood["type"], flood["count"], flood["of"]) == (ARC, 2 * FLOOD_AT, 2 * FLOOD_AT)


def test_an_inverted_pyramid_counts_narrative_events_only() -> None:
    major = SETTINGS.pyramid_minimum
    rows = [
        *({**item, "cited": [f"a{n}"]} for n, item in enumerate(PYRAMID[:major])),
        *PYRAMID[major:],
        *(atomic(event(f"a{n}", ARC, "minor", 4, nation(10 + n))) for n in range(major)),
    ]

    # The atomic rows the arcs cite fill minor past major, but no reader sees them.
    assert standing(views(rows), "inverted pyramid")


def relations(cited: bool) -> list[dict[str, Any]]:
    """The repeats count of relation changes on France at major, each cited by a minor buildup when ``cited``."""
    count = SETTINGS.repeats_count
    rows = [atomic(dated(f"rel{n}", ARC, "major", n, FRANCE)) for n in range(count)]
    if cited:
        rows += [{**dated(f"b{n}", BUILDUP, "minor", n, nation(50 + n)), "cited": [f"rel{n}"]} for n in range(count)]
    return rows


def test_an_atomic_kind_repeats_only_by_the_instances_that_decide_a_narrative_level() -> None:
    assert not standing(views(relations(cited=False)), "repeats")

    (found,) = standing(views(relations(cited=True)), "repeats")
    assert (found["type"], found["concern"]["name"], found["count"]) == (ATOMIC, "France", SETTINGS.repeats_count)


def test_an_atomic_kinds_repeats_clear_at_a_state_where_it_decides_nothing() -> None:
    # The buildups outscore what they cite: the relation changes stay at major and decide no level.
    document = views(relations(cited=True), (f"{BUILDUP}=campaign_defining",))

    assert [(item["type"], item["status"]) for item in smells(document, "repeats")] == [(ATOMIC, "cleared")]


def test_an_atomic_kind_has_flat_scores_only_over_the_instances_that_decide_a_narrative_level() -> None:
    flat = SETTINGS.flat_instances
    deciding = [atomic({**event(f"a{n}", ARC, "minor", 1, nation(n)), "base": 37}) for n in range(flat)]
    rows = [
        *deciding,
        *(citing(f"b{n}", f"a{n}", "trivial", 1, 30 + n) for n in range(flat)),
        # Instances no narrative event cites would widen the spread.
        *(atomic({**event(f"z{n}", ARC, "minor", 1, nation(70 + n)), "base": 90}) for n in range(flat)),
    ]

    (found,) = [item for item in standing(views(rows), "flat scores") if item["type"] == ATOMIC]
    assert (found["instances"], found["span"]) == (flat, 0)
    assert not [item for item in standing(views(deciding), "flat scores") if item["type"] == ATOMIC]


# --- Inverted pyramid -----------------------------------------------------------------------------------------------


def pyramid_rows(major: int, minor: int) -> list[dict[str, Any]]:
    """``major`` arcs at major and ``minor`` buildups at minor in 2031, each on a nation of its own."""
    return [
        *(event(f"arc-{n}", ARC, "major", 4, nation(10 + n)) for n in range(major)),
        *(event(f"build-{n}", BUILDUP, "minor", 4, nation(40 + n)) for n in range(minor)),
    ]


PYRAMID = pyramid_rows(SETTINGS.pyramid_minimum, SETTINGS.pyramid_minimum - 1)
"""The pyramid minimum at major over one fewer at minor."""


def test_an_inverted_pyramid_is_raised_for_more_events_at_a_level_than_below_and_the_minimum_at_it() -> None:
    (pyramid,) = standing(views(PYRAMID), "inverted pyramid")

    assert (pyramid["period"], pyramid["level"], pyramid["count"]) == ("2031", "major", SETTINGS.pyramid_minimum)
    assert (pyramid["below"], pyramid["below_count"]) == ("minor", SETTINGS.pyramid_minimum - 1)
    assert pyramid["threshold"] == {"minimum": SETTINGS.pyramid_minimum}


def test_an_inverted_pyramid_is_not_raised_on_a_level_as_full_as_below_or_under_the_minimum() -> None:
    minimum = SETTINGS.pyramid_minimum
    assert not standing(views(pyramid_rows(minimum, minimum)), "inverted pyramid")
    assert not standing(views(pyramid_rows(minimum - 1, 0)), "inverted pyramid")


def test_trivial_is_no_level_below_for_an_inverted_pyramid_nor_a_level_to_flood() -> None:
    many = max(SETTINGS.pyramid_minimum, SETTINGS.flood_minimum)
    rows = [*pyramid_rows(0, many), *(event(f"t{n}", ARC, "trivial", 4, nation(70 + n)) for n in range(many))]

    # Minor events over no trivial one, and a level of trivial arcs: trivial is a role, not a size.
    assert not standing(views(rows), "inverted pyramid")
    assert "trivial" not in {item["level"] for item in standing(views(rows), "flood")}


def test_an_inverted_pyramid_counts_the_filtered_types_only() -> None:
    theme = Theme("Builds", "Buildups.", (BUILDUP, ARC))

    assert standing(views(PYRAMID, themes=(theme,)), "inverted pyramid")
    # Filtered to the buildups, the major level is empty.
    assert not standing(views(PYRAMID, types=(BUILDUP,)), "inverted pyramid")


def test_an_inverted_pyramid_is_cleared_when_a_tried_state_lowers_the_level() -> None:
    document = views(PYRAMID, (f"{ARC}=minor",))

    assert [item["status"] for item in smells(document, "inverted pyramid")] == ["cleared"]


# --- Must-tell smells -----------------------------------------------------------------------------------------------

LIST = """
cutoff = 2031-01-01

[[entries]]
title = "France reforms"
period = [2030-07-01, 2030-07-01]
concerns = ["France"]
source = "recalled"
note = "Twice told."

[[entries]]
title = "Spain rises"
period = [2030-07-01, 2030-07-01]
concerns = ["Spain"]
types = ["nation.expansion"]
source = "recalled"
note = "Outranked by its arcs."
"""


def told_rows() -> list[dict[str, Any]]:
    """France's reform told by two top-level events; Spain's rise a minor expansion beside a major arc."""
    return [
        event("reform", FIRST, "major", 2, FRANCE),
        event("again", ARC, "major", 2, FRANCE),
        event("rise", SECOND, "minor", 2, SPAIN),
        event("spain-arc", ARC, "major", 2, SPAIN),
        event("closing", BUILDUP, "minor", 4, nation(9)),
    ]


def test_fragmentation_is_raised_for_an_entry_two_top_level_events_state() -> None:
    (found,) = standing(views(told_rows(), text=LIST), "fragmentation")

    assert (found["entry"], found["count"]) == ("France reforms", 2)
    # Highest score first, then by id.
    assert [item["id"] for item in found["events"]] == ["again", "reform"]


def test_fragmentation_is_cleared_when_one_of_the_two_drops_below_the_package() -> None:
    document = views(told_rows(), (f"{FIRST}=minor",), text=LIST)

    assert [item["status"] for item in smells(document, "fragmentation")] == ["cleared"]


def test_an_entry_is_outranked_by_an_unlisted_event_on_its_concerns_scoring_at_or_above_its_best() -> None:
    (found,) = standing(views(told_rows(), text=LIST), "outranked entry")

    assert found["entry"] == "Spain rises"
    assert (found["best"]["id"], found["best"]["score"]) == ("rise", 37)
    assert [item["id"] for item in found["outranked_by"]] == ["spain-arc"]


def test_an_outranked_entry_is_cleared_when_its_best_candidate_rises_to_the_crowd() -> None:
    document = views(told_rows(), (f"{SECOND}=campaign_defining",), text=LIST)

    assert [item["status"] for item in smells(document, "outranked entry")] == ["cleared"]


def fragmented_and_outranked() -> list[dict[str, Any]]:
    """Spain's rise told by two top-level expansions, beside an unlisted arc scoring above both; France's reform told
    once."""
    return [
        event("reform", FIRST, "major", 2, FRANCE),
        event("rise", SECOND, "major", 2, SPAIN),
        event("rise-again", SECOND, "major", 2, SPAIN),
        event("spain-arc", ARC, "campaign_defining", 2, SPAIN),
        event("closing", BUILDUP, "minor", 4, nation(9)),
    ]


@pytest.mark.parametrize(
    ("bases", "fragmentation", "outranked"),
    [
        ((), "standing", "standing"),
        ((f"{ARC}=minor",), "standing", "cleared"),
        ((f"{SECOND}=trivial",), "cleared", "standing"),
    ],
)
def test_an_entry_both_fragmented_and_outranked_raises_each_smell_with_its_own_status(
    bases: tuple[str, ...], fragmentation: str, outranked: str
) -> None:
    document = views(fragmented_and_outranked(), bases, text=LIST)

    found = {
        name: [(item["entry"], item["status"]) for item in smells(document, name)]
        for name in ("fragmentation", "outranked entry")
    }
    assert found == {
        "fragmentation": [("Spain rises", fragmentation)],
        "outranked entry": [("Spain rises", outranked)],
    }


def test_the_must_tell_smells_are_skipped_on_a_campaign_without_a_list() -> None:
    document = views(told_rows())

    assert document["views"]["smells"]["skipped"] == ["c"]
    assert not any(smells(document, name) for name in ("fragmentation", "outranked entry", "broad match"))


def test_a_must_tell_smell_follows_the_type_filter_through_its_entry_or_its_events() -> None:
    assert smells(views(told_rows(), types=(SECOND,), text=LIST), "outranked entry")
    assert smells(views(told_rows(), types=(ARC,), text=LIST), "fragmentation")
    assert not smells(views(told_rows(), types=(BUILDUP,), text=LIST), "fragmentation")


ITALY = ("nation:6", "Italy", "actor")
BATTLE = """
[[entries]]
title = "Italy wins a battle"
period = [2030-07-01, 2030-07-01]
concerns = ["Italy"]
source = "recalled"
note = "One battle of a long war."
"""
BATTLE_LIST = f"cutoff = 2031-01-01\n{BATTLE}"
WINDOW = widen(("2030-07-01", "2030-07-01"), SETTINGS)
BEFORE, AFTER = shift_months(WINDOW[0], -1), shift_months(WINDOW[1], 1)
"""A month outside the battle's widened period, on each side."""


def spanning(identifier: str, event_type: str, level: str, start: str, end: str) -> dict[str, Any]:
    """A narrative row on Italy in one interval from ``start`` to ``end``."""
    key = f"{end}T00:00:00"
    interval = {"key": key, "start": f"{start}T00:00:00", "end": key}
    return {**event(identifier, event_type, level, 1, ITALY), "interval": key, "intervals": [interval]}


def battle_rows(*told: dict[str, Any]) -> list[dict[str, Any]]:
    """The events telling Italy's battle, and rows on other nations closing the saves the list names."""
    return [*told, event("save", BUILDUP, "minor", 2, nation(8)), event("closing", BUILDUP, "minor", 4, nation(9))]


def test_a_broad_match_is_raised_for_an_entry_only_a_straddling_event_states() -> None:
    document = views(battle_rows(spanning("war", ARC, "major", BEFORE, AFTER)), text=BATTLE_LIST)

    (found,) = standing(document, "broad match")
    assert (found["entry"], found["period"], found["window"]) == (
        "Italy wins a battle",
        ["2030-07-01", "2030-07-01"],
        list(WINDOW),
    )
    assert [(item["id"], item["span"]) for item in found["events"]] == [("war", [BEFORE, AFTER])]
    assert found["threshold"] is None


@pytest.mark.parametrize(
    ("start", "end"),
    [
        # Overlapping one side only: a long war that states its own ending, or its own start.
        (BEFORE, "2030-07-01"),
        ("2030-07-01", AFTER),
        # Reaching the edge of the widened period, not past it.
        (WINDOW[0], AFTER),
        (BEFORE, WINDOW[1]),
    ],
)
def test_a_broad_match_is_not_raised_for_an_event_that_does_not_pass_both_sides(start: str, end: str) -> None:
    assert not smells(views(battle_rows(spanning("war", ARC, "major", start, end)), text=BATTLE_LIST), "broad match")


def battle_and_war(battle_level: str) -> list[dict[str, Any]]:
    """Italy's battle told by a straddling war and by an event of its own size at ``battle_level``."""
    return battle_rows(
        spanning("war", ARC, "major", BEFORE, AFTER),
        spanning("battle", SECOND, battle_level, "2030-06-01", "2030-07-01"),
    )


def test_a_broad_match_is_cleared_by_a_second_stating_event_inside_the_period() -> None:
    assert not smells(views(battle_and_war("major"), text=BATTLE_LIST), "broad match")

    document = views(battle_and_war("trivial"), (f"{SECOND}=campaign_defining",), text=BATTLE_LIST)
    assert [item["status"] for item in smells(document, "broad match")] == ["cleared"]


def test_a_broad_match_is_raised_when_a_tried_state_drops_the_event_inside_the_period() -> None:
    document = views(battle_and_war("major"), (f"{SECOND}=trivial",), text=BATTLE_LIST)

    assert [item["status"] for item in smells(document, "broad match")] == ["raised"]


def test_a_broad_match_needs_a_top_level_event() -> None:
    rows = battle_rows(spanning("war", ARC, "trivial", BEFORE, AFTER))

    assert not smells(views(rows, text=BATTLE_LIST), "broad match")


def test_a_broad_match_follows_the_type_filter_through_its_events() -> None:
    rows = battle_rows(spanning("war", ARC, "major", BEFORE, AFTER))

    assert smells(views(rows, types=(ARC,), text=BATTLE_LIST), "broad match")
    assert not smells(views(rows, types=(BUILDUP,), text=BATTLE_LIST), "broad match")


def rivals(arc_level: str) -> list[dict[str, Any]]:
    """Spain's rise a minor expansion beside an arc at ``arc_level`` and a major buildup."""
    return [
        event("rise", SECOND, "minor", 2, SPAIN),
        event("spain-arc", ARC, arc_level, 2, SPAIN),
        event("spain-build", BUILDUP, "major", 2, SPAIN),
        event("closing", BUILDUP, "minor", 4, FRANCE),
    ]


def thrice_told(arc_level: str) -> list[dict[str, Any]]:
    """France's reform stated by two events and by an arc at ``arc_level``."""
    return [
        event("reform", FIRST, "major", 2, FRANCE),
        event("again", SECOND, "major", 2, FRANCE),
        event("arc-again", ARC, arc_level, 2, FRANCE),
        event("closing", BUILDUP, "minor", 4, SPAIN),
    ]


# The arc states or outranks the entry at one of the two states: at the code's state only, or tried only.
ARC_LEAVES = ("major", f"{ARC}=trivial")
ARC_JOINS = ("trivial", f"{ARC}=campaign_defining")


@pytest.mark.parametrize(
    ("arc_level", "base", "tried"),
    [(*ARC_LEAVES, ["spain-build"]), (*ARC_JOINS, ["spain-arc", "spain-build"])],
)
def test_an_entry_outranked_at_both_states_stands_under_a_filter_that_keeps_it_at_one(
    arc_level: str, base: str, tried: list[str]
) -> None:
    document = views(rivals(arc_level), (base,), types=(ARC,), text=LIST)

    (found,) = smells(document, "outranked entry")
    assert found["status"] == "standing"
    assert sorted(item["id"] for item in found["outranked_by"]) == tried


@pytest.mark.parametrize(("arc_level", "base", "count"), [(*ARC_LEAVES, 2), (*ARC_JOINS, 3)])
def test_an_entry_fragmented_at_both_states_stands_under_a_filter_that_keeps_it_at_one(
    arc_level: str, base: str, count: int
) -> None:
    document = views(thrice_told(arc_level), (base,), types=(ARC,), text=LIST)

    (found,) = smells(document, "fragmentation")
    assert (found["status"], found["count"]) == ("standing", count)


@pytest.mark.parametrize(
    ("name", "bases"),
    [("outranked entry", (f"{SECOND}=campaign_defining",)), ("fragmentation", (f"{FIRST}=minor",))],
)
def test_a_must_tell_smell_truly_cleared_stays_cleared_under_a_filter(name: str, bases: tuple[str, ...]) -> None:
    document = views(told_rows(), bases, types=(ARC,), text=LIST)

    assert [item["status"] for item in smells(document, name)] == ["cleared"]


@pytest.mark.parametrize(
    ("rows", "name"),
    [([rivals("trivial")[n] for n in (0, 1, 3)], "outranked entry"), (thrice_told("trivial")[1:], "fragmentation")],
)
def test_a_must_tell_smell_truly_raised_stays_raised_under_a_filter(rows: list[dict[str, Any]], name: str) -> None:
    document = views(rows, (f"{ARC}=campaign_defining",), types=(ARC,), text=LIST)

    assert [item["status"] for item in smells(document, name)] == ["raised"]


# --- The view -------------------------------------------------------------------------------------------------------


def test_the_view_needs_the_must_tell_lists_and_takes_no_periods_filter() -> None:
    rows = told_rows()
    index = index_of(rows)

    with pytest.raises(ViewError, match="no must-tell lists"):
        calibration_document(index, {"c": rows}, None, default_state(index), views=("smells",))
    with pytest.raises(ViewError, match="--in-period filters"):
        views(rows, periods=("2030",))


def test_the_thresholds_are_the_report_settings() -> None:
    thresholds = views(told_rows())["views"]["smells"]["thresholds"]

    assert thresholds == {name: getattr(SETTINGS, name) for name in SMELL_THRESHOLDS}


def every_smell() -> list[dict[str, Any]]:
    """Rows raising each smell at the code's state."""
    many = max(SETTINGS.pyramid_minimum, SETTINGS.flood_minimum)
    return [
        *told_rows(),
        spanning("long-war", THIRD, "major", BEFORE, "2031-02-01"),
        *flood_rows(FLOOD_AT, SETTINGS.flood_minimum - FLOOD_AT),
        *scored([37] * SETTINGS.flat_instances),
        *(event(f"late-{n}", ARC, "major", 6, nation(60 + n)) for n in range(many)),
        *(dated(f"again-{n}", SECOND, "major", 9 + n, nation(90)) for n in range(SETTINGS.repeats_count)),
    ]


TRIED = (f"{FIRST}=minor", f"{BUILDUP}=minor")
"""Clears France's fragmentation, moves the buildups' flood to minor and flattens their scores."""


@pytest.mark.parametrize(
    ("name", "bases", "text"), [("code", (), LIST + BATTLE), ("tried", TRIED, LIST + BATTLE), ("unlisted", (), None)]
)
def test_the_smells_view_is_current(
    name: str, bases: tuple[str, ...], text: str | None, assert_golden: AssertGolden
) -> None:
    found = {**views(every_smell(), bases, text=text), "hash": name}

    assert_view_goldens(assert_golden, found, GOLDEN / name)


# --- Undeclared role ------------------------------------------------------------------------------------------------


def test_an_undeclared_role_is_raised_for_a_role_several_concerns_hold_that_the_kind_declared_neither_way() -> None:
    takeover = "faction.takeover"
    rows = [
        dated(
            "pair",
            takeover,
            "major",
            1,
            ("faction:1", "the Resistance", "actor"),
            nation(2, "target"),
            nation(3, "target"),
        ),
        dated("one", takeover, "major", 2, ("faction:1", "the Resistance", "actor"), nation(4, "target")),
        # A war shares its sides: declared, never raised.
        dated("bloc", ARC, "major", 1, nation(7), nation(8), nation(9, "target")),
    ]

    document = views(rows)
    (found,) = standing(document, "undeclared role")

    assert (found["type"], found["role"], found["count"]) == (takeover, "target", 1)
    assert [item["id"] for item in found["events"]] == ["pair"]
    assert "faction.takeover target - 1 events with several holders, declared neither split nor shared" in render_views(
        document
    )
