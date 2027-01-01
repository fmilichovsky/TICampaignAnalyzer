"""The counting the calibration views share: each campaign's rows placed in their periods at the replayed state and at
the code's, the grids of their tiers and levels, and the text that prints a grid. The period, tiers, events and
deciders views count through it; ``views.py`` assembles them."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, NamedTuple

from tinarrative.benchmarking.calibration.periods import (
    PERIODS,
    SpanSettings,
    interval_granularity,
    period_bounds,
    period_label,
    span_period,
)
from tinarrative.benchmarking.calibration.replay import CalibrationTable, CampaignResult, Replay
from tinarrative.benchmarking.calibration.state import LEVELS
from tinarrative.benchmarking.calibration.table import (
    ReplayError,
)
from tinarrative.narrator.chapters import filing_position
from tinarrative.rendering.trimming import unification_parents

TIERS: Final = ("top-level", "member", "cited only", "explained", "below")
"""How the narrator package tells an event, the first that holds; see ``row_tiers``."""
LOW_RESOLUTION_DAYS: Final = 365
"""Saves further apart than this make every period between them low-resolution: no density conclusion is drawn."""
LEVEL_NAMES: Final = {"campaign_defining": "defining"}
"""Level names shortened to fit the grid's first column."""
_WIDTH: Final = 14

Cell = dict[str, int]
"""A count at the replayed state and at the code's: ``{"replay": n, "code": m}``."""
Grid = dict[str, dict[str, Cell]]
"""Level, most significant first, then tier; a cell that is 0 at both states is left out."""


class ViewError(ReplayError):
    """An unknown view or period key, or a period flag without a view that reads it."""


@dataclass(frozen=True)
class CampaignPeriods:
    """The package's periods of one campaign."""

    period: str
    """The period asked for or derived from the span; coarsened labels are coarser."""
    requested: bool
    span_days: int
    keys: tuple[str, ...]
    """Every period from the first to the last closing save, in order, empty ones included."""
    intervals: tuple[Mapping[str, Any], ...]
    """Every interval in order, as the narrator package writes it (``key``, ``not_before``, ``date``)."""
    labels: tuple[str, ...]
    """The period of each of ``intervals``."""
    coarsened: tuple[str, ...]
    """The periods coarser than ``period`` because the saves are too sparse for it."""
    low_resolution: Mapping[str, int]
    """Each low-resolution period with the longest save gap over ``LOW_RESOLUTION_DAYS`` that touches it, in days."""
    positions: Mapping[str, int]
    """The position of each interval key in ``intervals``."""

    def of_row(self, row: Mapping[str, Any]) -> str:
        """The period ``row`` is counted in: an atomic row in its interval's, a narrative row by
        ``filing_position``, where ``narrate`` files it; ``ViewError`` for a row whose interval has no dates."""
        positions = self.positions
        if row["interval"] not in positions:
            raise ViewError(f"row {row['id']} names interval {row['interval']}, which has no dates")
        if row["tier"] != "narrative":
            return self.labels[positions[row["interval"]]]
        event = {
            "start": row["start"],
            "start_basis": row["start_basis"],
            "end": row["end"],
            "intervals": [interval["key"] for interval in row["intervals"]] or [row["interval"]],
        }
        return self.labels[filing_position(event, self.intervals, positions)]


def items_of(values: Sequence[str]) -> list[str]:
    return [item.strip() for value in values for item in value.split(",") if item.strip()]


def campaign_periods(
    rows: Sequence[Mapping[str, Any]], period: str | None = None, settings: SpanSettings | None = None
) -> CampaignPeriods:
    """The periods a campaign's rows are counted in: ``period``, else the
    ``span_period`` of the first and last save under ``settings`` (the defaults when ``None``), coarsened where the
    saves are sparse unless ``period`` is given.

    The intervals are the rows' own; a stretch between two saves no row's interval covers counts as one interval. A
    period is low-resolution when an interval over ``LOW_RESOLUTION_DAYS`` touches it, its closing save included.
    """
    dates: dict[str, tuple[str, str]] = {}
    for row in rows:
        for interval in row["intervals"]:
            dates[interval["key"]] = (interval["start"], interval["end"])
    if not dates:
        raise ViewError("the rows carry no interval dates")
    observed = sorted(dates.items(), key=lambda item: (item[1][1], item[0]))
    intervals: list[dict[str, str]] = []
    for key, (start, end) in observed:
        if intervals and start > intervals[-1]["date"]:
            # No row's interval covers this stretch between two saves: an interval with nothing in it.
            intervals.append({"key": start, "not_before": intervals[-1]["date"], "date": start})
        intervals.append({"key": key, "not_before": start, "date": end})
    first, last = intervals[0]["not_before"], intervals[-1]["date"]
    chosen = period or span_period(first, last, settings or SpanSettings())
    granularity = interval_granularity(intervals, chosen, requested=period is not None)
    labels = [period_label(interval["date"], each) for interval, each in zip(intervals, granularity, strict=True)]
    coarsened = tuple(
        dict.fromkeys(
            period_label(interval["date"], each)
            for interval, each in zip(intervals, granularity, strict=True)
            if each != chosen
        )
    )
    keys = set(labels)
    moment, final = period_bounds(period_label(intervals[0]["date"], chosen))[0], datetime.fromisoformat(last)
    while moment <= final:
        label = period_label(moment.isoformat(), chosen)
        coarser = PERIODS[: PERIODS.index(chosen)]
        if not any(period_label(moment.isoformat(), each) in coarsened for each in coarser):
            keys.add(label)
        moment = period_bounds(label)[1]
    ordered = tuple(sorted(keys, key=period_bounds))
    low: dict[str, int] = {}
    for interval in intervals:
        opening, closing = datetime.fromisoformat(interval["not_before"]), datetime.fromisoformat(interval["date"])
        days = (closing - opening).days
        if days <= LOW_RESOLUTION_DAYS:
            continue
        for key in ordered:
            opens, closes = period_bounds(key)
            if opening < closes and closing >= opens:
                low[key] = max(low.get(key, 0), days)
    span = (datetime.fromisoformat(last) - datetime.fromisoformat(first)).days
    return CampaignPeriods(
        period=chosen,
        requested=period is not None,
        span_days=span,
        keys=ordered,
        intervals=tuple(intervals),
        labels=tuple(labels),
        positions={interval["key"]: position for position, interval in enumerate(intervals)},
        coarsened=coarsened,
        low_resolution=low,
    )


def gain_owners(rows: Sequence[Mapping[str, Any]], listed: set[str]) -> dict[str, str]:
    """The outer telling of each listed unification step, including through an ended federation."""
    parents = unification_parents((row["id"], row["type"], row["cited"]) for row in rows if row["id"] in listed)
    return {step: parents.get(parent, parent) for step, parent in parents.items()}


def row_tiers(table: CalibrationTable, name: str, campaign: CampaignResult) -> list[tuple[str, str] | None]:
    """Each row's replayed level and tier, in table order, ``None`` for a row not counted. ``campaign`` is campaign
    ``name`` in a replay without a type filter.

    A row takes the first tier that holds: top-level (a narrative row at the package level or above, no member);
    member (kept by a group in the package); cited only (reached through the citations of a top-level row, never
    through a member's, as the narrator listing digests members); explained (``explained_by`` a top-level row or
    member); below (any other narrative row). A group that falls apart is not counted.
    """
    rows = table.rows[name]
    package_levels = frozenset(LEVELS[LEVELS.index(table.index["constants"]["package_level"]) :])
    level = {event["id"]: event["level"] for event in campaign["events"]}
    fallen = {member["id"] for member in campaign["members"] if member["verdict"] == "falls_apart"}
    in_package = {
        row["id"]
        for row in rows
        if row["tier"] == "narrative" and row["id"] not in fallen and level[row["id"]] in package_levels
    }
    members = {
        kept
        for member in campaign["members"]
        if member["id"] in in_package and member["verdict"] in {"keeps_members", "loses_members"}
        for kept in member["kept"]
    }
    top = in_package - members
    told = top | members
    cited = {row["id"]: row["cited"] for row in rows}
    reached: set[str] = set()
    pending = [item for identifier in top for item in cited[identifier]]
    while pending:
        identifier = pending.pop()
        if identifier in reached or identifier in told:
            continue
        reached.add(identifier)
        pending.extend(cited.get(identifier, ()))
    # Unlike a wave digest, a unification step carries its own constituents.
    owners = gain_owners(rows, top | reached)
    top.difference_update(owners)
    members.update(owners)
    tiers: list[tuple[str, str] | None] = []
    for row in rows:
        identifier = row["id"]
        if identifier in top:
            tier = "top-level"
        elif identifier in members:
            tier = "member"
        elif identifier in reached:
            tier = "cited only"
        elif row["explained_by"] in told:
            tier = "explained"
        elif row["tier"] == "narrative" and identifier not in fallen:
            tier = "below"
        else:
            tiers.append(None)
            continue
        tiers.append((level[identifier], tier))
    return tiers


class Placed(NamedTuple):
    """A row's type, its period, its level and tier at the replayed state and at the code's, and whether it is a
    narrative row."""

    id: str
    type: str
    period: str
    replayed: tuple[str, str] | None
    coded: tuple[str, str] | None
    narrative: bool


Counted = list[Placed]


def count_campaign(
    table: CalibrationTable,
    result: Replay,
    baseline: Replay,
    name: str,
    found: CampaignPeriods,
) -> tuple[Counted, CampaignPeriods]:
    rows = table.rows[name]
    now = row_tiers(table, name, result["campaigns"][name])
    then = now if baseline is result else row_tiers(table, name, baseline["campaigns"][name])
    placed: Counted = [
        Placed(row["id"], row["type"], found.of_row(row), replayed, coded, row["tier"] == "narrative")
        for row, replayed, coded in zip(rows, now, then, strict=True)
    ]
    return placed, found


def narrative_rows(rows: Counted) -> Counted:
    """The narrative rows of ``rows``: what the listing views count unless the atomic rows are asked for."""
    return [item for item in rows if item.narrative]


def grid_of(rows: Counted) -> tuple[Grid, Cell]:
    now: Counter[tuple[str, str]] = Counter()
    then: Counter[tuple[str, str]] = Counter()
    for item in rows:
        if item.replayed is not None:
            now[item.replayed] += 1
        if item.coded is not None:
            then[item.coded] += 1
    grid: Grid = {}
    for level in reversed(LEVELS):
        cells = {
            tier: {"replay": now[level, tier], "code": then[level, tier]}
            for tier in TIERS
            if now[level, tier] or then[level, tier]
        }
        if cells:
            grid[level] = cells
    top = {
        "replay": sum(now[level, "top-level"] for level in LEVELS),
        "code": sum(then[level, "top-level"] for level in LEVELS),
    }
    return grid, top


def grid_text(grid: Grid) -> list[str]:
    if not grid:
        return ["  no events"]
    lines = ["  " + " " * 10 + "".join(f"{tier:>{_WIDTH}}" for tier in TIERS)]
    for level, cells in grid.items():
        values = [cell_text(cells.get(tier, {"replay": 0, "code": 0})) for tier in TIERS]
        lines.append("  " + f"{LEVEL_NAMES.get(level, level):10}" + "".join(f"{value:>{_WIDTH}}" for value in values))
    return lines


def cell_text(cell: Cell) -> str:
    change = cell["replay"] - cell["code"]
    return str(cell["replay"]) if not change else f"{cell['replay']} {change:+d}"
