"""The settings of ``benchmark calibrate report``'s views: tool settings that decide what the views compare, never a
score. The command page documents each with its default and its status (``benchmark calibrate report``, Report
settings); a change to one goes in a pull request of its own, with its reason."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class ReportSettings:
    """The report's settings table; each setting's meaning and status is on the command page."""

    span_margin_months: int = 3
    draft_window_months: int = 24
    few_targets: int = 3
    flood_share: float = 0.5
    flood_minimum: int = 6
    repeats_count: int = 3
    repeats_months: int = 24
    flat_instances: int = 10
    flat_span: int = 5
    pyramid_minimum: int = 6


REPORT_SETTINGS: Final = ReportSettings()
SMELL_THRESHOLDS: Final = (
    "flood_share",
    "flood_minimum",
    "repeats_count",
    "repeats_months",
    "flat_instances",
    "flat_span",
    "pyramid_minimum",
)
"""The settings that are the smells view's thresholds: they decide when a smell is raised, never a score."""
UNEXAMINED_SETTINGS: Final = ("few_targets", *SMELL_THRESHOLDS)
"""The settings whose default no review has judged yet; the command page marks them."""
