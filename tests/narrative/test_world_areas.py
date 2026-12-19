from __future__ import annotations

from tinarrative.model.world_areas import WorldArea
from tinarrative.narrative.world_areas import _BY_AREA, AREA_OF_REGION, area_of


def test_every_region_template_is_in_exactly_one_area() -> None:
    listed = [template for templates in _BY_AREA.values() for template in templates]

    assert len(listed) == len(set(listed)) == len(AREA_OF_REGION)


def test_every_world_area_holds_regions_and_has_a_label() -> None:
    assert set(_BY_AREA) == set(WorldArea)
    assert all(_BY_AREA[area] and area.label for area in WorldArea)


def test_an_unlisted_or_missing_region_has_no_area() -> None:
    assert area_of("2026_NoSuchRegion") is None and area_of(None) is None
    assert area_of("2026_Poland") is WorldArea.EUROPE
