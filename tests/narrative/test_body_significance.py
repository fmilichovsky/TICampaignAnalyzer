from __future__ import annotations

from dataclasses import replace

import pytest

from tests.narrative.support import declared_attributes
from tinarrative.kinds import KINDS
from tinarrative.kinds.space import SPACE_OPERATION
from tinarrative.model.body_significance import BODY_SIGNIFICANCE, BodySignificance
from tinarrative.model.contributions import Contribution, Source
from tinarrative.model.entities import EntityDomain, EntityId, EntityRef, IdentityConfidence
from tinarrative.model.events import (
    SCORE_BANDS,
    SCORE_MAX,
    Confidence,
    DateBasis,
    Event,
    EventStatus,
    Role,
    Significance,
)
from tinarrative.model.kinds import UNEXAMINED, BodyAdjustment, EventKind, PlaceOf
from tinarrative.model.values import Unknown
from tinarrative.narrative.scalings import LEVEL_POINTS
from tinarrative.narrative.shares import SaveShares
from tinarrative.narrative.significance import IntervalShares, score_event

JUPITER, EARTH, ROCK, UNTABLED = (EntityId(EntityDomain.SPACE_BODY, key) for key in ("6", "2", "40", "41"))
GANYMEDE = EntityId(EntityDomain.SPACE_BODY, "60")
TIERS = {JUPITER: BodySignificance.FRONTIER, EARTH: BodySignificance.NOTABLE, ROCK: BodySignificance.ORDINARY}
ADJUSTMENT = BodyAdjustment(((BodySignificance.FRONTIER, 1), (BodySignificance.ORDINARY, -1)), UNEXAMINED)
"""A synthetic adjustment, so no test reads the space operation's calibrated one; the ordinary instance is notable."""


def test_the_giant_planets_are_frontier_and_the_inner_planets_notable() -> None:
    for name in ("Jupiter", "Saturn", "Uranus", "Neptune"):
        assert BODY_SIGNIFICANCE[name] is BodySignificance.FRONTIER
    for name in ("Mercury", "Venus", "Earth", "Mars"):
        assert BODY_SIGNIFICANCE[name] is BodySignificance.NOTABLE
    assert "Ganymede" not in BODY_SIGNIFICANCE  # a moon is in its planet's theatre


def kind(adjustment: BodyAdjustment | None = ADJUSTMENT, base: Significance = Significance.MAJOR) -> EventKind:
    return replace(
        KINDS[SPACE_OPERATION.event_type],
        base=base,
        share=None,
        scaling=None,
        place=PlaceOf.THEATRES,
        body_adjustment=adjustment,
    )


def operation(*theatres: EntityId, event_id: str = "faction.space_operation/x") -> Event:
    refs = tuple(EntityRef(theatre, IdentityConfidence.IN_SAVE_ID, name=str(theatre)) for theatre in theatres)
    return Event(
        id=event_id,
        event_type=SPACE_OPERATION.event_type,
        status=EventStatus.INFERRED,
        confidence=Confidence.MEDIUM,
        date=Unknown(),
        date_basis=DateBasis.INTERVAL,
        not_before=Unknown(),
        sources=(),
        entities=refs,
        attributes=declared_attributes(SPACE_OPERATION.event_type, ()),
        roles=tuple((Role.THEATRE, ref) for ref in refs),
    )


def shares(
    tiers: dict[EntityId, BodySignificance] = TIERS, placed: dict[EntityId, EntityId] | None = None
) -> IntervalShares:
    save = SaveShares(theatres=tiers, placed=placed or {})
    return IntervalShares(save, save)


@pytest.mark.parametrize(
    ("theatres", "levels"),
    [
        pytest.param((JUPITER,), 1, id="a tier's own levels"),
        pytest.param((ROCK,), -1, id="a tier below the ordinary instance's lowers"),
        pytest.param((ROCK, JUPITER), 1, id="the most significant theatre decides"),
        pytest.param((EARTH,), 0, id="the ordinary instance's tier moves nothing"),
    ],
)
def test_a_body_adjustment_moves_the_own_score_by_whole_levels(theatres: tuple[EntityId, ...], levels: int) -> None:
    scored = score_event(kind(), operation(*theatres), shares=shares())
    tier = max((TIERS[theatre] for theatre in theatres), key=list(BodySignificance).index)
    assert scored.contributions == (Contribution(Source.PLACE, tier.value, levels * LEVEL_POINTS),)
    assert scored.own == scored.score == Significance.MAJOR.base + levels * LEVEL_POINTS


@pytest.mark.parametrize(
    "theatres", [pytest.param((UNTABLED,), id="a theatre the table lacks"), pytest.param((), id="no theatre")]
)
def test_an_event_without_a_known_theatre_has_no_place_contribution(theatres: tuple[EntityId, ...]) -> None:
    scored = score_event(kind(), operation(*theatres), shares=shares())
    assert scored.contributions == () and scored.score == Significance.MAJOR.base


def test_a_body_that_enters_the_save_later_still_counts() -> None:
    scored = score_event(kind(), operation(JUPITER), shares=shares({}), last=shares())
    assert scored.score - Significance.MAJOR.base == LEVEL_POINTS


def test_a_place_never_drops_an_event_below_minor_nor_raises_it_past_100() -> None:
    deep = BodyAdjustment(((BodySignificance.ORDINARY, -3),), UNEXAMINED)
    assert score_event(kind(deep), operation(ROCK), shares=shares()).score == SCORE_BANDS[Significance.MINOR][0]
    top = score_event(kind(base=Significance.CAMPAIGN_DEFINING), operation(JUPITER), shares=shares())
    assert top.score == SCORE_MAX


def test_a_trivial_event_is_never_moved_by_its_place() -> None:
    scored = score_event(kind(base=Significance.TRIVIAL), operation(JUPITER), shares=shares())
    assert scored.contributions == () and scored.score == Significance.TRIVIAL.base


def test_the_place_moves_the_own_score_and_the_cited_maximum_comes_after() -> None:
    cited = replace(operation(JUPITER, event_id="cited"), significance=Significance.CAMPAIGN_DEFINING, score=SCORE_MAX)
    scored = score_event(kind(), operation(JUPITER), (cited,), shares=shares())
    assert scored.own == Significance.MAJOR.base + LEVEL_POINTS
    assert scored.score == SCORE_MAX  # the place adds nothing on top of the cited score


def test_without_shares_there_is_no_place() -> None:
    assert score_event(kind(), operation(JUPITER)).contributions == ()


def test_a_kind_without_a_body_adjustment_records_no_place_contribution() -> None:
    assert score_event(kind(None), operation(JUPITER), shares=shares()).contributions == ()


def test_a_body_reading_takes_the_theatre_the_body_lies_in() -> None:
    moon = EntityRef(GANYMEDE, IdentityConfidence.IN_SAVE_ID, name="Ganymede")
    atomic = replace(
        kind(), event_type="test.atomic_body", narrative=False, shared_roles=frozenset(), place=PlaceOf.BODY
    )
    event = replace(operation(), event_type=atomic.event_type, attributes=(("body", moon),), roles=())
    scored = score_event(atomic, event, shares=shares(placed={GANYMEDE: JUPITER}))
    assert scored.contributions == (Contribution(Source.PLACE, BodySignificance.FRONTIER.value, LEVEL_POINTS),)
    assert score_event(atomic, event, shares=shares()).contributions == ()  # a body in no theatre


@pytest.mark.parametrize(
    ("levels", "place"),
    [
        pytest.param(((BodySignificance.FRONTIER, 0),), PlaceOf.THEATRES, id="zero levels"),
        pytest.param(((BodySignificance.FRONTIER, 1), (BodySignificance.FRONTIER, 2)), PlaceOf.THEATRES, id="a repeat"),
        pytest.param((), PlaceOf.THEATRES, id="no tier"),
        pytest.param(((BodySignificance.FRONTIER, 1),), None, id="no place reading"),
    ],
)
def test_a_body_adjustment_names_each_tier_once_by_non_zero_levels_on_a_place_reading(
    levels: tuple[tuple[BodySignificance, int], ...], place: PlaceOf | None
) -> None:
    with pytest.raises(ValueError):
        replace(kind(None), place=place, body_adjustment=BodyAdjustment(levels, UNEXAMINED))
