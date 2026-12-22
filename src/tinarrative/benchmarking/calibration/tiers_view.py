"""The tiers view of the calibration report: per event type, the events of every enabled campaign counted by level and
tier, at the replayed state beside the code's. The command page (``benchmark calibrate report``, Views) says what a
reader takes from it."""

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


def tiers_view(
    counted: Mapping[str, tuple[Counted, CampaignPeriods]], types: frozenset[str], chosen: frozenset[str]
) -> dict[str, Any]:
    by_type: dict[str, dict[str, dict[str, Counted]]] = {}
    for name, (rows, _) in counted.items():
        for item in rows:
            if (types and item.type not in types) or (chosen and item.period not in chosen):
                continue
            if item.replayed is None and item.coded is None:
                continue
            by_type.setdefault(item.type, {}).setdefault(name, {}).setdefault(item.period, []).append(item)
    found: dict[str, Any] = {}
    for event_type in sorted(by_type):
        campaigns = by_type[event_type]
        grid, top = grid_of([item for keys in campaigns.values() for items in keys.values() for item in items])
        found[event_type] = {
            "top_level": top,
            "grid": grid,
            "campaigns": {
                name: {key: grid_of(items)[0] for key, items in keys.items()} for name, keys in campaigns.items()
            },
        }
    return found


def render_tiers(types: Mapping[str, Any], periods: Sequence[str]) -> list[str]:
    scope = f"periods {', '.join(periods)}" if periods else "every period"
    lines = [f"tiers view - every enabled campaign - {scope}"]
    if not types:
        return [*lines, "", "no events"]
    for event_type, entry in types.items():
        lines += ["", f"{event_type}   top-level {cell_text(entry['top_level'])}", *grid_text(entry["grid"])]
    return lines


def _build(shared: Shared, options: None) -> dict[str, Any]:
    return {"types": tiers_view(shared.listing, shared.types, shared.chosen)}


def _render(view: Mapping[str, Any], printing: Printing) -> list[str]:
    return ["", *render_tiers(view["types"], printing.periods)]


TIERS_VIEW: Declaration[None] = Declaration(
    name="tiers",
    traits=Traits(per_period=True, atomic=True),
    options=no_options,
    build=_build,
    render=_render,
)
