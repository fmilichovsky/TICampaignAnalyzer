"""The deciders view of the calibration report: per event type and campaign, the events it decides for itself, the
events it decides as cited evidence, and its events by the type that decides them, at the replayed state beside the
code's. The command page (``benchmark calibrate report``, Views) says what a reader takes from it."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from typing import Any, Final

from tinarrative.benchmarking.calibration.counting import Cell, cell_text, row_tiers
from tinarrative.benchmarking.calibration.coverage import Tables
from tinarrative.benchmarking.calibration.declaration import Declaration, Printing, Shared, Traits, no_options
from tinarrative.benchmarking.calibration.replay import CampaignResult, Replay

_STATES: Final = ("replay", "code")
"""The two states a view counts at, in ``Cell`` order."""


@dataclass
class _Decides:
    """What one event type decides in one campaign, a count per state (``_STATES``)."""

    own: Counter[str] = dataclass_field(default_factory=Counter)
    cited: Counter[str] = dataclass_field(default_factory=Counter)
    by: dict[str, Counter[str]] = dataclass_field(default_factory=dict)
    """The type's events by the type of the event that decides them, ``own`` for its own."""

    def document(self) -> dict[str, Any]:
        """The ``own``, ``cited`` and ``by_decider`` cells; ``own`` first in ``by_decider``, then most first."""
        order = sorted(
            self.by, key=lambda name: (name != "own", -self.by[name]["replay"], -self.by[name]["code"], name)
        )
        return {
            "own": _state_cell(self.own),
            "cited": _state_cell(self.cited),
            "by_decider": {name: _state_cell(self.by[name]) for name in order},
        }


def _state_cell(counts: Counter[str]) -> Cell:
    return {state: counts[state] for state in _STATES}


def deciders_view(
    index: Mapping[str, Any],
    tables: Tables,
    campaigns: Sequence[str],
    result: Replay,
    baseline: Replay,
    types: frozenset[str],
) -> dict[str, Any]:
    """Per event type and campaign, over ``_deciding_rows`` at each state: how many of the type's own events its own
    share, rule or base decides (``own``); how many other events one of its events decides as cited evidence
    (``cited``); and the type's events by the type of the event that decides them (``by_decider``)."""
    found: dict[str, dict[str, _Decides]] = {}
    for state, replayed in zip(_STATES, (result, baseline), strict=True):
        for name in campaigns:
            rows = tables[name]
            campaign = replayed["campaigns"][name]
            type_of = {row["id"]: row["type"] for row in rows}
            decided = {event["id"]: event["decided_by"] for event in campaign["events"]}
            for row in _deciding_rows(rows, row_tiers(index, rows, campaign)):
                by = decided[row["id"]]
                own = found.setdefault(row["type"], {}).setdefault(name, _Decides())
                if by == row["id"]:
                    own.own[state] += 1
                    own.by.setdefault("own", Counter())[state] += 1
                    continue
                found.setdefault(type_of[by], {}).setdefault(name, _Decides()).cited[state] += 1
                own.by.setdefault(type_of[by], Counter())[state] += 1
    return {
        event_type: {
            "campaigns": {name: found[event_type][name].document() for name in campaigns if name in found[event_type]}
        }
        for event_type in sorted(found)
        if not types or event_type in types
    }


def _deciding_rows(
    rows: Sequence[Mapping[str, Any]], tiers: Sequence[tuple[str, str] | None]
) -> list[Mapping[str, Any]]:
    """The rows the tiers view counts (``tiers``), and the rows a member reaches through its citations, further down
    too, which the tiers view leaves out as the narrator listing digests members."""
    cited = {row["id"]: row["cited"] for row in rows}
    counted = {row["id"] for row, tier in zip(rows, tiers, strict=True) if tier is not None}
    pending = [
        item for row, tier in zip(rows, tiers, strict=True) if tier and tier[1] == "member" for item in cited[row["id"]]
    ]
    reached: set[str] = set()
    while pending:
        identifier = pending.pop()
        if identifier in reached:
            continue
        reached.add(identifier)
        pending.extend(cited.get(identifier, ()))
    kept = counted | reached
    return [row for row in rows if row["id"] in kept]


def atomic_deciders(
    rows: Sequence[Mapping[str, Any]], tiers: Sequence[tuple[str, str] | None], campaign: CampaignResult
) -> frozenset[str]:
    """The atomic and reconstructed rows that decide another row's level as cited evidence, over the rows the deciders
    view reaches: the instances its ``as evidence`` column counts. Only a narrative row cites, so each decides a
    narrative event's level."""
    decided = {event["id"]: event["decided_by"] for event in campaign["events"]}
    below_narrative = {row["id"] for row in rows if row["tier"] != "narrative"}
    return frozenset(
        decided[row["id"]]
        for row in _deciding_rows(rows, tiers)
        if decided[row["id"]] != row["id"] and decided[row["id"]] in below_narrative
    )


def render_deciders(types: Mapping[str, Any]) -> list[str]:
    lines = ["deciders view - the events the tiers view counts and the events members cite, every period"]
    if not types:
        return [*lines, "", "no events"]
    for event_type, entry in types.items():
        lines += ["", event_type, f"  {'campaign':24}{'own':>10}{'as evidence':>14}   its events by deciding kind"]
        for name, counts in entry["campaigns"].items():
            deciders = ", ".join(f"{decider} {cell_text(cell)}" for decider, cell in counts["by_decider"].items())
            own, cited = cell_text(counts["own"]), cell_text(counts["cited"])
            lines.append(f"  {name:24}{own:>10}{cited:>14}   {deciders or '-'}".rstrip())
    return lines


def _build(shared: Shared, options: None) -> dict[str, Any]:
    return {
        "types": deciders_view(
            shared.index, shared.tables, shared.state.campaigns, shared.result, shared.baseline, shared.types
        )
    }


def _render(view: Mapping[str, Any], printing: Printing) -> list[str]:
    return ["", *render_deciders(view["types"])]


DECIDERS: Declaration[None] = Declaration(
    name="deciders", traits=Traits(), options=no_options, build=_build, render=_render
)
