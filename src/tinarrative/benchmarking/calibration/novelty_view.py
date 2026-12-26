"""The novelty view of the calibration report: the level each lifted occurrence of an event type reaches on each
sample campaign, beside the campaign's count of occurrences, so a review can judge how long a novelty should last
(ADR-0031). The command page (``benchmark calibrate report``, Views) says what a reader takes from it."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from tinarrative.benchmarking.calibration.coverage import Tables
from tinarrative.benchmarking.calibration.declaration import Declaration, Printing, Shared, Traits, no_options
from tinarrative.benchmarking.calibration.replay import Replay
from tinarrative.benchmarking.calibration.state import CalibrationState, novelties_of


def novelty_view(
    index: Mapping[str, Any], tables: Tables, state: CalibrationState, result: Replay, baseline: Replay
) -> dict[str, Any]:
    """Per event type with a novelty, declared by its kind or tried in ``state``, sorted by type: the occurrences
    its novelty lasts at ``state`` (``None`` for one tried away) and as its kind declares, and per campaign the
    count of its non-trivial events (the occurrences) with the level each of the first ``lasts`` reached at ``state``
    and at the code's. A type is ``outlasting`` when its novelty lasts past the count of every campaign, so every
    event of it is lifted. A type filter of ``state`` narrows the types."""
    declared = {
        event_type: kind["novelty"] for event_type, kind in index["kinds"].items() if kind.get("novelty") is not None
    }
    lasts = novelties_of(state, index)
    wanted = frozenset(state.types)
    types: dict[str, Any] = {}
    for event_type in sorted({*declared, *state.novelties}):
        if wanted and event_type not in wanted:
            continue
        found = lasts.get(event_type)
        campaigns: dict[str, Any] = {}
        for name in state.campaigns:
            rows = tables[name]
            now, then = result["campaigns"][name]["events"], baseline["campaigns"][name]["events"]
            placed = sorted(
                (row["occurrence"], at)
                for at, row in enumerate(rows)
                if row["type"] == event_type and row.get("occurrence") is not None
            )
            campaigns[name] = {
                "count": len(placed),
                "lifted": [
                    {"occurrence": occurrence, "level": now[at]["level"], "code": then[at]["level"]}
                    for occurrence, at in placed
                    if found is not None and occurrence <= found
                ],
            }
        types[event_type] = {
            "novelty": found,
            "code": declared.get(event_type),
            "outlasting": found is not None
            and any(item["count"] for item in campaigns.values())
            and all(found > item["count"] for item in campaigns.values()),
            "campaigns": campaigns,
        }
    return {"campaigns": list(state.campaigns), "types": types}


def _lasts(lasts: int | None) -> str:
    return "none" if lasts is None else f"{lasts} occurrences"


def _lifted_only(item: Mapping[str, Any]) -> str:
    return f"{item['occurrence']}:{item['level']}"


def _lifted(item: Mapping[str, Any]) -> str:
    text = _lifted_only(item)
    return text if item["level"] == item["code"] else f"{text} (code {item['code']})"


def render_novelty(view: Mapping[str, Any]) -> list[str]:
    """The view as text lines: per type its novelty (the code's beside a tried one) and per campaign the count of
    occurrences with the level of each lifted one, ``occurrence:level``."""
    lines = ["novelty view - the level of each lifted occurrence"]
    if not view["types"]:
        return [*lines, "", "no event type has a novelty, declared or tried"]
    for event_type, entry in view["types"].items():
        head = f"{event_type} - novelty {_lasts(entry['novelty'])}"
        if entry["novelty"] != entry["code"]:
            head += f" (code {_lasts(entry['code'])})"
        lines += ["", head]
        if entry["outlasting"]:
            lines.append("  outlasts every campaign: every event of it is lifted")
        for name, found in entry["campaigns"].items():
            lifted = " ".join(_lifted(item) for item in found["lifted"]) or "none lifted"
            lines.append(f"  {name}: {found['count']} occurrences - {lifted}")
    return lines


def novelty_changes(old: Mapping[str, Any], new: Mapping[str, Any]) -> Sequence[str]:
    """One line per type whose novelty or lifted levels differ between two reports of the view (base and head)."""
    lines: list[str] = []
    for event_type, entry in new["types"].items():
        before = old["types"].get(event_type)
        if before is None:
            lines.append(f"- `{event_type}`: new novelty, {_lasts(entry['novelty'])}")
            continue
        shown = [
            f"{name}: {' '.join(_lifted_only(item) for item in then['lifted']) or 'none'}"
            f" → {' '.join(_lifted_only(item) for item in found['lifted']) or 'none'}"
            for name, found in entry["campaigns"].items()
            if (then := before["campaigns"].get(name)) is not None
            and [_lifted_only(item) for item in then["lifted"]] != [_lifted_only(item) for item in found["lifted"]]
        ]
        if before["novelty"] != entry["novelty"] or shown:
            lines.append(
                f"- `{event_type}`: novelty {_lasts(before['novelty'])} → {_lasts(entry['novelty'])}"
                + "".join(f"; {text}" for text in shown)
            )
    lines += [
        f"- `{event_type}`: novelty gone at head" for event_type in old["types"] if event_type not in new["types"]
    ]
    return lines


def _build(shared: Shared, options: None) -> dict[str, Any]:
    return novelty_view(shared.index, shared.tables, shared.state, shared.result, shared.baseline)


def _render(view: Mapping[str, Any], printing: Printing) -> list[str]:
    return ["", *render_novelty(view)]


NOVELTY: Declaration[None] = Declaration(
    name="novelty", traits=Traits(), options=no_options, build=_build, render=_render
)
