from __future__ import annotations

from tinarrative.model.world_areas import WorldArea
from tinarrative.narrative.world_areas import AREA_OF_REGION, area_of


def test_every_world_area_holds_regions_and_has_a_label() -> None:
    assert set(AREA_OF_REGION.values()) == set(WorldArea)
    assert all(area.label for area in WorldArea)


def test_an_unlisted_or_missing_region_has_no_area() -> None:
    assert area_of("2026_NoSuchRegion") is None and area_of(None) is None
    assert area_of("2026_Poland") is WorldArea.EUROPE
