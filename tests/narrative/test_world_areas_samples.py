"""The region table against the region templates of the committed benchmark campaigns."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.samples import save_paths
from tinarrative.io.save_loader import load_raw_save
from tinarrative.narrative.world_areas import AREA_OF_REGION
from tinarrative.parsing.normalization import normalize

pytestmark = pytest.mark.samples


@pytest.fixture(scope="module")
def sample_templates(sample_campaign: Path) -> set[str]:
    paths = save_paths(sample_campaign)
    snapshots = [normalize(load_raw_save(path)) for path in (paths[0], paths[-1])]
    return {
        name
        for snapshot in snapshots
        for state in snapshot.regions
        if isinstance(name := state.get("templateName"), str)
    }


def test_the_region_table_names_exactly_the_region_templates_of_the_samples(sample_templates: set[str]) -> None:
    assert sample_templates - AREA_OF_REGION.keys() == set(), "a region template the table lacks"
    assert AREA_OF_REGION.keys() - sample_templates == set(), "a table entry no sample save has (a typo)"
