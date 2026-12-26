"""The place view of the calibration report: per event type with a body adjustment, the levels its events reach at
each tier of their theatres on each sample campaign (ADR-0036). The command page (``benchmark calibrate report``,
Views) says what a reader takes from it."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from tinarrative.benchmarking.calibration.declaration import Declaration, Printing, Shared, Traits, no_options
from tinarrative.benchmarking.calibration.replay import Replay
from tinarrative.benchmarking.calibration.state import (
    LEVELS,
    TIER_NAMES,
    CalibrationState,
    adjustment_text,
    adjustments_of,
    switched_adjustments,
)
from tinarrative.benchmarking.calibration.table import Index, Tables


def place_view(
    index: Index, tables: Tables, state: CalibrationState, result: Replay, baseline: Replay
) -> dict[str, Any]:
    """Per event type with a place reading and a body adjustment, declared by its kind or tried in ``state``, sorted
    by type: the adjustment at ``state`` (``None`` for one tried away) and as its kind declares, and per campaign the
    count of its rows no theatre places, and per tier its rows hold, in tier order, their count, the levels the
    adjustment moves them by and their levels at ``state`` and at the code's. A type ``moves_every_event`` when every
    placed row of it, in every campaign, sits at a tier the adjustment names. A type filter of ``state`` narrows the
    types."""
    kinds = index["kinds"]
    declared = {
        event_type: kind["body_adjustment"]
        for event_type, kind in kinds.items()
        if kind.get("body_adjustment") is not None
    }
    tried = switched_adjustments(state, index)
    at_state = adjustments_of(state, index)
    wanted = frozenset(state.types)
    types: dict[str, Any] = {}
    for event_type in sorted({*declared, *tried}):
        if (wanted and event_type not in wanted) or event_type not in kinds or kinds[event_type]["place"] is None:
            continue
        found = at_state.get(event_type)
        campaigns = {
            name: _campaign(tables[name], event_type, found, result, baseline, name) for name in state.campaigns
        }
        placed = [tier for campaign in campaigns.values() for tier in campaign["tiers"]]
        types[event_type] = {
            "adjustment": _ordered(found),
            "code": _ordered(declared.get(event_type)),
            "moves_every_event": bool(placed) and all(tier["levels"] != 0 for tier in placed),
            "campaigns": campaigns,
        }
    return {"campaigns": list(state.campaigns), "types": types}


def _ordered(levels: Mapping[str, int] | None) -> dict[str, int] | None:
    return None if levels is None else {tier: levels[tier] for tier in TIER_NAMES if tier in levels}


def _campaign(
    rows: Sequence[Mapping[str, Any]],
    event_type: str,
    adjustment: Mapping[str, int] | None,
    result: Replay,
    baseline: Replay,
    name: str,
) -> dict[str, Any]:
    now, then = result["campaigns"][name]["events"], baseline["campaigns"][name]["events"]
    unplaced = 0
    replayed: dict[str, Counter[str]] = {}
    code: dict[str, Counter[str]] = {}
    for at, row in enumerate(rows):
        if row["type"] != event_type:
            continue
        tier = row.get("theatre_tier")
        if tier is None:
            unplaced += 1
            continue
        replayed.setdefault(tier, Counter())[now[at]["level"]] += 1
        code.setdefault(tier, Counter())[then[at]["level"]] += 1
    return {
        "unplaced": unplaced,
        "tiers": [
            {
                "tier": tier,
                "count": sum(replayed[tier].values()),
                "levels": 0 if adjustment is None else adjustment.get(tier, 0),
                "replay": _counts(replayed[tier]),
                "code": _counts(code[tier]),
            }
            for tier in TIER_NAMES
            if tier in replayed
        ],
    }


def _counts(found: Counter[str]) -> dict[str, int]:
    """The level counts in level order, the levels no row reaches left out."""
    return {level: found[level] for level in LEVELS if found[level]}


def _levels_text(counts: Mapping[str, int]) -> str:
    return ", ".join(f"{level} {count}" for level, count in counts.items())


def _tier_text(tier: Mapping[str, Any]) -> str:
    moved = f"{tier['levels']:+d} level{'' if abs(tier['levels']) == 1 else 's'}" if tier["levels"] else "unmoved"
    text = f"{tier['tier']} {tier['count']} ({moved}): {_levels_text(tier['replay'])}"
    return text if tier["replay"] == tier["code"] else f"{text} (code {_levels_text(tier['code'])})"


def render_place(view: Mapping[str, Any]) -> list[str]:
    """The view as text lines: per type its body adjustment (the code's beside a tried one) and per campaign each
    tier's count of events, the levels it moves them by and the levels they reach, ``level count``."""
    lines = ["place view - the levels of each event type by the tier of its theatres"]
    if not view["types"]:
        return [*lines, "", "no event type has a body adjustment, declared or tried"]
    for event_type, entry in view["types"].items():
        head = f"{event_type} - body adjustment {adjustment_text(entry['adjustment'])}"
        if entry["adjustment"] != entry["code"]:
            head += f" (code {adjustment_text(entry['code'])})"
        lines += ["", head]
        if entry["moves_every_event"]:
            lines.append("  moves every placed event of it: a base level under another name")
        for name, found in entry["campaigns"].items():
            tiers = "; ".join(_tier_text(tier) for tier in found["tiers"]) or "none placed"
            unplaced = f"; {found['unplaced']} unplaced" if found["unplaced"] else ""
            lines.append(f"  {name}: {tiers}{unplaced}")
    return lines


def _shown(campaign: Mapping[str, Any]) -> str:
    return "; ".join(f"{tier['tier']} {_levels_text(tier['replay'])}" for tier in campaign["tiers"]) or "none"


def place_changes(old: Mapping[str, Any], new: Mapping[str, Any]) -> Sequence[str]:
    """One line per type whose body adjustment or levels by tier differ between two reports of the view (base and
    head)."""
    lines: list[str] = []
    for event_type, entry in new["types"].items():
        before = old["types"].get(event_type)
        if before is None:
            lines.append(f"- `{event_type}`: new body adjustment, {adjustment_text(entry['adjustment'])}")
            continue
        shown = [
            f"{name}: {_shown(then)} → {_shown(found)}"
            for name, found in entry["campaigns"].items()
            if (then := before["campaigns"].get(name)) is not None and then["tiers"] != found["tiers"]
        ]
        if before["adjustment"] != entry["adjustment"] or shown:
            lines.append(
                f"- `{event_type}`: body adjustment {adjustment_text(before['adjustment'])} → "
                f"{adjustment_text(entry['adjustment'])}" + "".join(f"; {text}" for text in shown)
            )
    lines += [
        f"- `{event_type}`: body adjustment gone at head"
        for event_type in old["types"]
        if event_type not in new["types"]
    ]
    return lines


def _build(shared: Shared, options: None) -> dict[str, Any]:
    return place_view(shared.index, shared.tables, shared.state, shared.result, shared.baseline)


def _render(view: Mapping[str, Any], printing: Printing) -> list[str]:
    return ["", *render_place(view)]


PLACE: Declaration[None] = Declaration(name="place", traits=Traits(), options=no_options, build=_build, render=_render)
