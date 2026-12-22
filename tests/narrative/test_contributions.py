from __future__ import annotations

import itertools

import pytest

from tinarrative.model.contributions import Contribution, Source
from tinarrative.model.events import SCORE_BANDS, SCORE_MAX, SCORE_MIN, Significance
from tinarrative.narrative.contributions import own_score, raised
from tinarrative.narrative.scalings import LEVEL_POINTS

MINOR_FLOOR = SCORE_BANDS[Significance.MINOR][0]
MAJOR = Significance.MAJOR.base


def test_no_contribution_leaves_the_start() -> None:
    assert own_score(MAJOR, ()) == MAJOR


def test_contributions_sum() -> None:
    assert own_score(MAJOR, ((Source.SIZE, -3), (Source.PLACE, 5), (Source.NOVELTY, 2))) == MAJOR + 4


def test_the_drops_are_floored_at_minor_before_the_rises_are_added() -> None:
    # A tiny outpost at a frontier body: a deep size drop does not swallow the place's rise.
    contributions = ((Source.SIZE, -3 * LEVEL_POINTS), (Source.PLACE, LEVEL_POINTS))
    assert own_score(MAJOR, contributions) == MINOR_FLOOR + LEVEL_POINTS


def test_the_order_contributions_come_in_never_matters() -> None:
    contributions = [(Source.SIZE, -40), (Source.PLACE, 10), (Source.NOVELTY, 7)]
    assert len({own_score(MAJOR, order) for order in itertools.permutations(contributions)}) == 1


def test_the_rises_never_pass_100() -> None:
    assert own_score(MAJOR, ((Source.SIZE, 80), (Source.PLACE, 20))) == SCORE_MAX


def test_a_trivial_start_is_moved_by_its_size_alone() -> None:
    trivial = Significance.TRIVIAL.base
    assert own_score(trivial, ((Source.PLACE, LEVEL_POINTS), (Source.NOVELTY, LEVEL_POINTS))) == trivial
    assert own_score(trivial, ((Source.SIZE, -100),)) == SCORE_MIN
    assert own_score(trivial, ((Source.SIZE, LEVEL_POINTS),)) == trivial + LEVEL_POINTS


@pytest.mark.parametrize("start", [MAJOR, Significance.TRIVIAL.base])
@pytest.mark.parametrize("late", [0, 7, 100])
def test_a_rise_read_late_adds_what_it_would_have_added_at_once(start: int, late: int) -> None:
    early = ((Source.SIZE, -60), (Source.PLACE, 10))
    assert raised(own_score(start, early), Source.NOVELTY, late) == own_score(start, (*early, (Source.NOVELTY, late)))


def test_a_contribution_read_late_never_lowers() -> None:
    with pytest.raises(ValueError):
        raised(MAJOR, Source.NOVELTY, -1)


def test_a_contribution_records_its_source_input_and_points() -> None:
    assert Contribution(Source.SIZE, 0.123456789, -4).to_dict() == {"source": "size", "input": 0.123457, "points": -4}
    assert Contribution(Source.PLACE, "frontier", 25).to_dict() == {
        "source": "place",
        "input": "frontier",
        "points": 25,
    }
