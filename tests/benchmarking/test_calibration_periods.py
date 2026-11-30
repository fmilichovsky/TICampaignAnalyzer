"""The calendar periods the calibration views count by: labels, the span default and coarsening over sparse saves."""

from __future__ import annotations

import pytest

from tinarrative.benchmarking.calibration.periods import (
    SpanSettings,
    interval_granularity,
    period_bounds,
    period_label,
    span_period,
    sparse_periods,
)


def _intervals(dates: list[str]) -> list[dict[str, str]]:
    return [{"key": end, "not_before": start, "date": end} for start, end in zip(dates, dates[1:], strict=False)]


# Monthly saves through 2032, then saves eight and six months apart.
SPARSE_2033 = [f"2032-{month:02d}-01T00:00:00" for month in range(1, 11)] + [
    "2033-06-01T00:00:00",
    "2033-12-01T00:00:00",
]


@pytest.mark.parametrize(
    ("date", "period", "label"),
    [
        ("2032-06-30T00:00:00", "year", "2032"),
        ("2032-06-30T00:00:00", "half", "2032-H1"),
        ("2032-07-01T00:00:00", "half", "2032-H2"),
        ("2032-10-01T00:00:00", "quarter", "2032-Q4"),
    ],
)
def test_period_labels(date: str, period: str, label: str) -> None:
    assert period_label(date, period) == label
    opens, closes = period_bounds(label)
    assert opens.isoformat() <= date < closes.isoformat()


@pytest.mark.parametrize(
    ("last", "period"),
    [("2033-12-31T00:00:00", "quarter"), ("2036-12-30T00:00:00", "half"), ("2037-01-02T00:00:00", "year")],
)
def test_the_period_follows_the_campaign_span(last: str, period: str) -> None:
    assert span_period("2032-01-01T00:00:00", last, SpanSettings()) == period


def test_a_period_the_saves_are_too_sparse_for_is_counted_coarser() -> None:
    granularity = interval_granularity(_intervals(SPARSE_2033), "quarter", requested=False)

    assert granularity == ["quarter"] * 9 + ["year", "year"]


def test_a_requested_period_is_kept_and_its_sparse_periods_are_found() -> None:
    intervals = _intervals(SPARSE_2033)

    granularity = interval_granularity(intervals, "quarter", requested=True)

    assert set(granularity) == {"quarter"}
    assert [label for _, label in sparse_periods(intervals, granularity)] == ["2033-Q2", "2033-Q4"]


def test_a_quarter_with_one_long_interval_among_short_ones_stays_a_quarter() -> None:
    dates = ["2032-04-01T00:00:00", "2032-06-25T00:00:00", "2032-10-01T00:00:00", "2032-10-15T00:00:00"]
    dates.append("2032-11-01T00:00:00")

    assert set(interval_granularity(_intervals(dates), "quarter", requested=False)) == {"quarter"}
