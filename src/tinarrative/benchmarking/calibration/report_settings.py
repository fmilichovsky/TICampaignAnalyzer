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
    few_targets: int = 3


REPORT_SETTINGS: Final = ReportSettings()
UNEXAMINED_SETTINGS: Final = ("few_targets",)
"""The settings whose default no review has judged yet; the command page marks them."""
