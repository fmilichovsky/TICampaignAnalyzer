from __future__ import annotations

from dataclasses import replace

import pytest

from tests.narrative.support import declared_attributes
from tinarrative.kinds import KINDS
from tinarrative.kinds.space import SPACE_CAMPAIGN
from tinarrative.model.body_significance import BODY_SIGNIFICANCE, BodySignificance
from tinarrative.model.entities import EntityDomain, EntityId, EntityRef, IdentityConfidence
from tinarrative.model.events import SCORE_MAX, Confidence, DateBasis, Event, EventStatus, Role, Significance
from tinarrative.model.kinds import UNEXAMINED, BodyLift, EventKind
from tinarrative.model.values import Unknown
from tinarrative.narrative.scalings import LEVEL_POINTS
from tinarrative.narrative.shares import SaveShares
from tinarrative.narrative.significance import IntervalShares, score_event

JUPITER, EARTH, ROCK, UNTABLED = (EntityId(EntityDomain.SPACE_BODY, key) for key in ("6", "2", "40", "41"))
TIERS = {JUPITER: BodySignificance.FRONTIER, EARTH: BodySignificance.NOTABLE, ROCK: BodySignificance.ORDINARY}
LIFT = BodyLift(((BodySignificance.FRONTIER, 2), (BodySignificance.NOTABLE, 1)), UNEXAMINED)
"""A synthetic lift, so no test reads the space campaign's calibrated one."""


def test_the_giant_planets_are_frontier_and_the_inner_planets_notable() -> None:
    for name in ("Jupiter", "Saturn", "Uranus", "Neptune"):
        assert BODY_SIGNIFICANCE[name] is BodySignificance.FRONTIER
    for name in ("Mercury", "Venus", "Earth", "Mars"):
        assert BODY_SIGNIFICANCE[name] is BodySignificance.NOTABLE
    assert "Ganymede" not in BODY_SIGNIFICANCE  # a moon is in its planet's theatre


def kind(lift: BodyLift | None = LIFT) -> EventKind:
    return replace(KINDS[SPACE_CAMPAIGN.event_type], base=Significance.MINOR, body_lift=lift)


def campaign(*theatres: EntityId) -> Event:
    refs = tuple(EntityRef(theatre, IdentityConfidence.IN_SAVE_ID, name=str(theatre)) for theatre in theatres)
    return Event(
        id="faction.space_campaign/x",
        event_type=SPACE_CAMPAIGN.event_type,
        status=EventStatus.INFERRED,
        confidence=Confidence.MEDIUM,
        date=Unknown(),
        date_basis=DateBasis.INTERVAL,
        not_before=Unknown(),
        sources=(),
        entities=refs,
        attributes=declared_attributes(SPACE_CAMPAIGN.event_type, ()),
        roles=tuple((Role.THEATRE, ref) for ref in refs),
    )


def shares(tiers: dict[EntityId, BodySignificance] = TIERS) -> IntervalShares:
    return IntervalShares(SaveShares(theatres=tiers), SaveShares(theatres=tiers))


@pytest.mark.parametrize(
    ("theatres", "levels"),
    [
        pytest.param((JUPITER,), 2, id="a tier's own levels"),
        pytest.param((EARTH, JUPITER), 2, id="the most significant theatre decides"),
        pytest.param((ROCK,), 0, id="a tier the kind names no levels for"),
        pytest.param((UNTABLED,), 0, id="a theatre the table lacks"),
        pytest.param((), 0, id="no theatre"),
    ],
)
def test_a_body_lift_adds_whole_levels_on_top_of_the_score(theatres: tuple[EntityId, ...], levels: int) -> None:
    plain = score_event(kind(None), campaign(*theatres), shares=shares())
    lifted = score_event(kind(), campaign(*theatres), shares=shares())
    assert lifted.score - plain.score == lifted.body_lift == levels * LEVEL_POINTS


def test_a_body_that_enters_the_save_later_still_lifts() -> None:
    plain = score_event(kind(None), campaign(JUPITER), shares=shares({}), last=shares())
    lifted = score_event(kind(), campaign(JUPITER), shares=shares({}), last=shares())
    assert lifted.score - plain.score == 2 * LEVEL_POINTS


def test_the_lift_never_passes_100_and_never_raises_a_trivial_event() -> None:
    top = score_event(kind(), campaign(JUPITER), shares=shares(), base=Significance.CAMPAIGN_DEFINING)
    assert (top.score, top.body_lift) == (SCORE_MAX, SCORE_MAX - Significance.CAMPAIGN_DEFINING.base)
    trivial = score_event(kind(), campaign(JUPITER), shares=shares(), base=Significance.TRIVIAL)
    assert (trivial.score, trivial.body_lift) == (Significance.TRIVIAL.base, 0)


def test_without_shares_nothing_is_lifted() -> None:
    assert score_event(kind(), campaign(JUPITER)).body_lift == 0
