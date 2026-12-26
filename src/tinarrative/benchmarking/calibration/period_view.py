"""The period view of the calibration report: each campaign's events counted per period by tier and level, at the
replayed state beside the code's. The command page (``benchmark calibrate report``, Views) says what a reader takes
from it."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from tinarrative.benchmarking.calibration.counting import (
    CampaignPeriods,
    Counted,
    cell_text,
    grid_of,
    grid_text,
)
from tinarrative.benchmarking.calibration.declaration import Declaration, Printing, Shared, Traits, no_options


def period_view(
    table: Sequence[Mapping[str, Any]],
    rows: Counted,
    found: CampaignPeriods,
    types: frozenset[str],
    chosen: frozenset[str],
    atomic: bool,
) -> dict[str, Any]:
    kept = [item for item in rows if not types or item.type in types]
    _, top = grid_of(kept)
    printed = []
    for key in found.keys:
        if chosen and key not in chosen:
            continue
        grid, own = grid_of([item for item in kept if item.period == key])
        printed.append({"key": key, "low_resolution": found.low_resolution.get(key), "top_level": own, "grid": grid})
    return {
        "period": found.period,
        "basis": "requested" if found.requested else "campaign_span",
        "span_days": found.span_days,
        "coarsened": list(found.coarsened),
        "rows": sum(
            1 for row in table if (atomic or row["tier"] == "narrative") and (not types or row["type"] in types)
        ),
        "top_level": top,
        "periods": printed,
    }


def render_period(name: str, campaign: Mapping[str, Any]) -> list[str]:
    years = campaign["span_days"] / 365.25
    basis = "--period" if campaign["basis"] == "requested" else f"span {years:.1f} years, default"
    if campaign["coarsened"]:
        basis += f"; coarsened, saves too sparse: {', '.join(campaign['coarsened'])}"
    lines = [
        f"period view - {name} - by {campaign['period']} ({basis})",
        f"campaign  top-level {cell_text(campaign['top_level'])} - rows {campaign['rows']}",
    ]
    for entry in campaign["periods"]:
        headline = f"{entry['key']}   top-level {cell_text(entry['top_level'])}"
        if entry["low_resolution"] is not None:
            headline += f"   low resolution: saves {entry['low_resolution']} days apart, no density conclusion"
        lines += ["", headline, *grid_text(entry["grid"])]
    return lines


def _build(shared: Shared, options: None) -> dict[str, Any]:
    return {
        "campaigns": {
            name: period_view(shared.table.rows[name], rows, found, shared.types, shared.chosen, shared.state.atomic)
            for name, (rows, found) in shared.listing.items()
        }
    }


def _render(view: Mapping[str, Any], printing: Printing) -> list[str]:
    return [line for name, campaign in view["campaigns"].items() for line in ("", *render_period(name, campaign))]


PERIOD: Declaration[None] = Declaration(
    name="period",
    traits=Traits(per_period=True, atomic=True),
    options=no_options,
    build=_build,
    render=_render,
)
