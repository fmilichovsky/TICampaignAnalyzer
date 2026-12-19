"""Rule helpers: the date index equals the ``overlaps`` filter; runs starting in one interval are numbered."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace

import pytest

from tests.narrative.support import atomic
from tinarrative.model.events import DateBasis, Event
from tinarrative.model.values import Unknown
from tinarrative.narrative.rulekit import DatedEvents, Run, anchored, chained, overlaps
from tinarrative.narrative.stream import EventStream

K1 = "2032-04-01T00:00:00"
K2 = "2032-07-01T00:00:00"
EVENTS = (
    atomic("ledger.charge/3", K2, date="2032-05-20T00:00:00", date_basis=DateBasis.RECORD),
    atomic("ledger.charge/1", K1, date="2032-03-10T00:00:00", date_basis=DateBasis.RECORD),
    atomic("ledger.charge/2", K1, not_before="2032-01-01T00:00:00"),
    atomic("ledger.charge/4", K2, date="2032-05-20T00:00:00", date_basis=DateBasis.RECORD),
    atomic("ledger.charge/5", K2, date=Unknown(), date_basis=DateBasis.RECORD),
    atomic("ledger.charge/6", K2, date="garbled", date_basis=DateBasis.RECORD),
)


@pytest.mark.parametrize(
    ("low", "high"),
    [
        ("2032-03-10T00:00:00", "2032-05-20T00:00:00"),
        ("2032-03-11T00:00:00", "2032-05-19T00:00:00"),
        ("2031-01-01T00:00:00", "2033-01-01T00:00:00"),
        ("2032-06-01T00:00:00", "2032-06-02T00:00:00"),
        (None, "2033-01-01T00:00:00"),
        ("2031-01-01T00:00:00", "garbled"),
    ],
)
def test_overlapping_equals_the_overlaps_filter_in_input_order(low: str | None, high: str | None) -> None:
    expected = [event.id for event in EVENTS if overlaps(event, low, high)]
    assert [event.id for event in DatedEvents(EVENTS).overlapping(low, high)] == expected


def _on(raw_id: str, key: str, date: str | Unknown) -> Event:
    return atomic(raw_id, key, date=date, date_basis=DateBasis.RECORD)


LONG = "2033-01-01T00:00:00"
LONG_RUNS = (
    _on("habs/1", LONG, "2032-01-10T00:00:00"),
    _on("habs/2", LONG, "2032-01-20T00:00:00"),
    _on("habs/3", LONG, "2032-11-10T00:00:00"),
    _on("habs/4", LONG, "2032-11-20T00:00:00"),
    _on("habs/5", K2, "2032-06-20T00:00:00"),
)


@pytest.mark.parametrize("runs_of", [anchored, chained])
def test_a_later_run_starting_in_the_same_interval_is_numbered_and_the_first_is_not(
    runs_of: Callable[[Sequence[Event], int, EventStream], Sequence[Run]],
) -> None:
    runs = runs_of(LONG_RUNS, 30, EventStream(LONG_RUNS))

    assert [[event.id.split("@")[0] for event in run] for run in runs] == [
        ["habs/1", "habs/2"],
        ["habs/5"],
        ["habs/3", "habs/4"],
    ]
    assert [run.discriminator for run in runs] == [(), (), ("run2",)]


@pytest.mark.parametrize("runs_of", [anchored, chained])
def test_undated_members_each_start_a_run_and_are_numbered_apart(
    runs_of: Callable[[Sequence[Event], int, EventStream], Sequence[Run]],
) -> None:
    undated = [_on("habs/1", K1, Unknown()), _on("habs/2", K1, Unknown())]
    runs = runs_of(undated, 30, EventStream(undated))

    assert [run.discriminator for run in runs] == [(), ("run2",)]


def test_a_run_reads_as_the_sequence_of_its_members() -> None:
    [run] = anchored(LONG_RUNS[:2], 30, EventStream(LONG_RUNS))

    assert (len(run), run[0], run[-1], [*run]) == (2, LONG_RUNS[0], LONG_RUNS[1], list(LONG_RUNS[:2]))


# --- Episode gaps between gap dates (ADR-0033) ---------------------------------------------------------------------


def _between(raw_id: str, not_before: str, date: str) -> Event:
    return atomic(raw_id, date, not_before=not_before, date=date)


def _ids(runs: Sequence[Run]) -> list[list[str]]:
    return [[event.id.split("@")[0] for event in run] for run in runs]


CONSECUTIVE = (
    _between("gain/1", "2032-01-01T00:00:00", "2032-09-01T00:00:00"),
    _between("gain/2", "2032-09-01T00:00:00", "2033-05-01T00:00:00"),
)
"""Two long consecutive intervals: 0 days apart by their save boundaries, about 243 between their midpoints."""


@pytest.mark.parametrize(("days", "expected"), [(365, [["gain/1", "gain/2"]]), (200, [["gain/1"], ["gain/2"]])])
def test_consecutive_interval_dated_events_are_measured_between_their_interval_midpoints(
    days: int, expected: list[list[str]]
) -> None:
    assert _ids(chained(CONSECUTIVE, days, EventStream(CONSECUTIVE))) == expected


MIXED = (
    _on("gain/1", "2032-04-01T00:00:00", "2032-03-01T00:00:00"),
    _between("gain/2", "2032-04-01T00:00:00", "2032-12-01T00:00:00"),
)
"""A record-dated event on 2032-03-01, then an interval-dated one whose midpoint is 2032-08-01: 153 days apart."""


@pytest.mark.parametrize(("days", "expected"), [(160, [["gain/1", "gain/2"]]), (150, [["gain/1"], ["gain/2"]])])
def test_a_record_dated_event_is_measured_at_its_record_date(days: int, expected: list[list[str]]) -> None:
    assert _ids(chained(MIXED, days, EventStream(MIXED))) == expected


ANCHORED = (
    _between("wave/1", "2032-01-01T00:00:00", "2032-03-01T00:00:00"),
    _on("wave/2", "2032-03-01T00:00:00", "2032-02-25T00:00:00"),
    _between("wave/3", "2032-03-01T00:00:00", "2032-05-11T00:00:00"),
)
"""Midpoint 2032-01-31, then 2032-02-25, then midpoint 2032-04-05: 65 days after the first, 40 after the second."""


def test_anchored_measures_from_the_gap_date_of_the_runs_first_member() -> None:
    assert _ids(anchored(ANCHORED, 60, EventStream(ANCHORED))) == [["wave/1", "wave/2"], ["wave/3"]]
    assert _ids(chained(ANCHORED, 60, EventStream(ANCHORED))) == [["wave/1", "wave/2", "wave/3"]]


LIFECYCLE_PARTS = (
    _between("federation.formed/1", "2032-01-01T00:00:00", "2032-05-01T00:00:00"),
    _on("federation.joined/1", "2033-02-01T00:00:00", "2033-01-10T00:00:00"),
)
LIFECYCLE = replace(
    atomic("federation.lifecycle/1", "2033-06-01T00:00:00", not_before="2032-01-01T00:00:00"),
    intervals=("2032-05-01T00:00:00", "2033-02-01T00:00:00", "2033-06-01T00:00:00"),
    constituents=tuple(event.id for event in LIFECYCLE_PARTS),
    start="2032-01-01T00:00:00",
    start_basis=DateBasis.INTERVAL,
    end="2033-06-01T00:00:00",
    end_basis=DateBasis.INTERVAL,
)
"""A narrative gain whose own end (2033-06-01) is later than its constituents' latest gap date (2033-01-10)."""
ANNEXATION = _between("nation.annexation/1", "2033-06-01T00:00:00", "2034-02-01T00:00:00")
"""Midpoint 2033-10-01, 264 days after the lifecycle's latest constituent."""


@pytest.mark.parametrize(
    ("days", "expected"),
    [
        (300, [["federation.lifecycle/1", "nation.annexation/1"]]),
        (200, [["federation.lifecycle/1"], ["nation.annexation/1"]]),
    ],
)
def test_a_narrative_member_is_measured_by_its_constituents_gap_dates(days: int, expected: list[list[str]]) -> None:
    stream = EventStream((*LIFECYCLE_PARTS, LIFECYCLE, ANNEXATION))

    assert _ids(chained([LIFECYCLE, ANNEXATION], days, stream)) == expected


def test_a_narrative_member_whose_constituents_the_stream_does_not_show_is_undated_and_starts_its_own_run() -> None:
    stream = EventStream((LIFECYCLE, ANNEXATION))

    assert _ids(chained([LIFECYCLE, ANNEXATION], 3650, stream)) == [["federation.lifecycle/1"], ["nation.annexation/1"]]
