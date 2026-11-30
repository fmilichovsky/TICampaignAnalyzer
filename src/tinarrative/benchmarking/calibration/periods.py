"""The calendar periods the calibration views count a campaign's events in: years, halves or quarters.

They are a counting grid of the report only. ``narrate`` sections its prose by what happened, not by these.
"""

from __future__ import annotations

import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

PERIODS = ("year", "half", "quarter")
LONGEST_DAYS = {"year": 366, "half": 184, "quarter": 92}
"""Saves further apart than this, by median, are too sparse to count by the period."""


@dataclass(frozen=True)
class SpanSettings:
    quarter_span_days: int = 730
    """A campaign spanning this many game days or fewer is counted by quarter."""
    half_span_days: int = 1825
    """A longer campaign spanning this many game days or fewer is counted by half year, a longer one by year."""


def period_label(date: str, period: str) -> str:
    """``2032``, ``2032-H1`` or ``2032-Q2``."""
    moment = datetime.fromisoformat(date)
    if period == "year":
        return f"{moment.year:04d}"
    if period == "half":
        return f"{moment.year:04d}-H{(moment.month - 1) // 6 + 1}"
    return f"{moment.year:04d}-Q{(moment.month - 1) // 3 + 1}"


def period_bounds(label: str) -> tuple[datetime, datetime]:
    """The first moment of a ``period_label`` and the first moment after it."""
    year, _, part = label.partition("-")
    number = int(year)
    if not part:
        return datetime(number, 1, 1), datetime(number + 1, 1, 1)
    months = 6 if part[0] == "H" else 3
    first = (int(part[1:]) - 1) * months + 1
    after = first + months
    return datetime(number, first, 1), datetime(number + after // 13, (after - 1) % 12 + 1, 1)


def span_period(first: str, last: str, settings: SpanSettings) -> str:
    """Quarter for a campaign spanning ``quarter_span_days`` or fewer, half up to ``half_span_days``, else year."""
    span = (datetime.fromisoformat(last) - datetime.fromisoformat(first)).days
    if span <= settings.quarter_span_days:
        return "quarter"
    if span <= settings.half_span_days:
        return "half"
    return "year"


def interval_granularity(intervals: Sequence[Mapping[str, Any]], period: str, *, requested: bool) -> list[str]:
    """The period each interval is counted by: ``period``, coarsened where its saves are too sparse for it unless the
    period was ``requested``. ``intervals`` are in order, each with its ``not_before`` and closing ``date``; an
    interval belongs to the period of its closing save, labelled ``period_label(date, granularity)``."""
    granularity = [period] * len(intervals)
    if requested:
        return granularity
    # Calendar periods nest, so coarsened labels stay contiguous and never overlap.
    while coarsened := [(each, label) for each, label in sparse_periods(intervals, granularity) if each != "year"]:
        parents: set[tuple[str, str]] = set()
        for each, label in coarsened:
            coarser = PERIODS[PERIODS.index(each) - 1]
            parents.update(
                (coarser, period_label(interval["date"], coarser))
                for interval, current in zip(intervals, granularity, strict=True)
                if current == each and period_label(interval["date"], each) == label
            )
        for position, interval in enumerate(intervals):
            for coarser, label in parents:
                finer = PERIODS.index(granularity[position]) > PERIODS.index(coarser)
                if finer and period_label(interval["date"], coarser) == label:
                    granularity[position] = coarser
    return granularity


def sparse_periods(intervals: Sequence[Mapping[str, Any]], granularity: Sequence[str]) -> list[tuple[str, str]]:
    """The ``(period, label)`` pairs whose intervals are longer than ``LONGEST_DAYS`` of the period, by median."""
    lengths: dict[tuple[str, str], list[int]] = {}
    for interval, period in zip(intervals, granularity, strict=True):
        days = (datetime.fromisoformat(interval["date"]) - datetime.fromisoformat(interval["not_before"])).days
        lengths.setdefault((period, period_label(interval["date"], period)), []).append(days)
    return [key for key, days in lengths.items() if statistics.median(days) > LONGEST_DAYS[key[0]]]
