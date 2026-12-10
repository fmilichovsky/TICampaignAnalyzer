"""The control-point holders the nation values keep: the faction per point, nobody, unknown, and the executive."""

from __future__ import annotations

from tests.analyzers.support import faction_ref, nation_ref, snapshot, state
from tinarrative.model.entities import EntityDomain
from tinarrative.model.values import Unknown
from tinarrative.parsing.nation_values import nation_values

SAVE = "a.json"


def test_each_point_names_its_holder_and_the_executive_follows_the_executive_point() -> None:
    resistance = faction_ref("1")
    points = [
        state(EntityDomain.CONTROL_POINT, "10", SAVE, controlPointType="Military", positionInNation=1, faction=None),
        state(
            EntityDomain.CONTROL_POINT, "11", SAVE, controlPointType="Executive", positionInNation=0, faction=resistance
        ),
        state(EntityDomain.CONTROL_POINT, "12", SAVE, controlPointType="Police", faction=Unknown()),
    ]
    us = state(EntityDomain.NATION, "5", SAVE, controlPoints=tuple(point.ref for point in points))
    values = nation_values(snapshot(SAVE, us, *points))[str(nation_ref("5").entity_id)]
    assert values["controlPointHolders"] == [
        {"type": "Military", "holder": None},
        {"type": "Executive", "holder": str(resistance.entity_id)},
        {"type": "Police", "holder": "unknown"},
    ]
    assert values["executiveHolder"] == str(resistance.entity_id)
