from __future__ import annotations

from collections import Counter
from dataclasses import replace

import pytest

from tests.narrative.support import declared_attributes
from tinarrative.kinds import KINDS
from tinarrative.kinds.space import SPACE_CAMPAIGN
from tinarrative.model import body_significance
from tinarrative.model.body_significance import BODY_SIGNIFICANCE, BodySignificance
from tinarrative.model.entities import EntityDomain, EntityId, EntityRef, IdentityConfidence
from tinarrative.model.events import Confidence, DateBasis, Event, EventStatus, Role, Significance
from tinarrative.model.values import Unknown
from tinarrative.narrative.shares import SaveShares
from tinarrative.narrative.significance import IntervalShares, score_event

JUPITER, EARTH, ROCK, UNTABLED = (EntityId(EntityDomain.SPACE_BODY, key) for key in ("6", "2", "40", "41"))
TIERS = {JUPITER: BodySignificance.FRONTIER, EARTH: BodySignificance.NOTABLE, ROCK: BodySignificance.ORDINARY}


def test_the_frontier_is_the_giant_planets_and_the_richest_dwarf_planets_beyond_them() -> None:
    frontier = {name for name, tier in BODY_SIGNIFICANCE.items() if tier is BodySignificance.FRONTIER}
    assert frontier == {"Jupiter", "Saturn", "Uranus", "Neptune", "Pluto", "Haumea", "Makemake"}
    notable = {name for name, tier in BODY_SIGNIFICANCE.items() if tier is BodySignificance.NOTABLE}
    assert notable == {"Mercury", "Venus", "Earth", "Mars", "Ceres", "2Pallas", "4Vesta", "10Hygiea", "16Psyche"}


def test_every_theatre_is_in_one_tier_only() -> None:
    listed = Counter(name for names in body_significance._BY_TIER.values() for name in names)
    assert [name for name, count in listed.items() if count > 1] == []
    assert {"SunJupiterL4", "Quaoar", "Ganymede"} & set(BODY_SIGNIFICANCE) == {"SunJupiterL4", "Quaoar"}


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


def shares() -> IntervalShares:
    return IntervalShares(SaveShares(theatres=TIERS), SaveShares(theatres=TIERS))


@pytest.mark.parametrize(
    ("theatres", "lift"),
    [
        pytest.param((JUPITER,), 25, id="at the frontier"),
        pytest.param((EARTH, JUPITER), 25, id="the most significant theatre decides"),
        pytest.param((EARTH,), 0, id="notable"),
        pytest.param((ROCK,), 0, id="ordinary"),
        pytest.param((UNTABLED,), 0, id="a theatre the table lacks"),
        pytest.param((), 0, id="no theatre"),
    ],
)
def test_a_space_campaign_rises_a_level_at_a_frontier_theatre(theatres: tuple[EntityId, ...], lift: int) -> None:
    kind = KINDS[SPACE_CAMPAIGN.event_type]
    plain = score_event(replace(kind, body_lift=None), campaign(*theatres), shares=shares())
    lifted = score_event(kind, campaign(*theatres), shares=shares())
    assert (lifted.score - plain.score, lifted.body_lift) == (lift, lift)
    assert Significance.of(lifted.score) is (Significance.MAJOR if lift else Significance.MINOR)


def test_the_lift_never_passes_100_and_never_raises_a_trivial_event() -> None:
    kind = KINDS[SPACE_CAMPAIGN.event_type]
    top = score_event(kind, campaign(JUPITER), shares=shares(), base=Significance.CAMPAIGN_DEFINING)
    assert (top.score, top.body_lift) == (100, 100 - Significance.CAMPAIGN_DEFINING.base)
    trivial = score_event(kind, campaign(JUPITER), shares=shares(), base=Significance.TRIVIAL)
    assert (trivial.score, trivial.body_lift) == (Significance.TRIVIAL.base, 0)


def test_without_shares_nothing_is_lifted() -> None:
    assert score_event(KINDS[SPACE_CAMPAIGN.event_type], campaign(JUPITER)).body_lift == 0
