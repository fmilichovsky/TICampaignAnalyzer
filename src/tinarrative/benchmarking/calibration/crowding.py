"""The ``crowding`` view of the calibration report: per period, the events a tried state moves across the package
level and what each crowds out, so a value proposal's effect is read, not computed; evaluation tooling only. The
views module assembles the inputs; what the view prints is on the command page (``benchmark calibrate report``)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from tinarrative.benchmarking.calibration.coverage import Tables
from tinarrative.benchmarking.calibration.must_tell import concerned, event_date, meets, row_span, widen
from tinarrative.benchmarking.calibration.replay import LEVELS, Replay
from tinarrative.benchmarking.calibration.report_settings import REPORT_SETTINGS, ReportSettings

MOVED_CAP: Final = 15
"""Moved events the text lists one by one per list and period before it prints a count of the cut ones."""
CROWD_CAP: Final = 5
"""Crowded events the text lists per entered event."""
GROUP_SHOWN: Final = 5
"""Labels the text names on a grouped line."""
_LEVEL_NAMES: Final = {"campaign_defining": "defining"}

Tier = tuple[str, str] | None
"""A row's level and tier at one state, ``None`` for a row the package does not count (``row_tiers``)."""


@dataclass(frozen=True)
class Placement:
    """One campaign's rows placed by the views module: each row's period, the periods in order, and each row's
    level and tier at the replayed state."""

    periods: Mapping[str, str]
    keys: tuple[str, ...]
    replayed: Mapping[str, Tier]


def crowding_view(
    index: Mapping[str, Any],
    tables: Tables,
    result: Replay,
    baseline: Replay,
    placements: Mapping[str, Placement],
    must_tell: Mapping[str, Any],
    *,
    types: frozenset[str],
    chosen: frozenset[str],
    settings: ReportSettings = REPORT_SETTINGS,
) -> dict[str, Any]:
    """The view's document: per campaign, the periods something moved in, each with its **entered** events (risen
    to the package level or above), each with what it crowds, and its **left** events (fallen below it), each with
    the must-tell verdicts it changed. ``must_tell`` is the must-tell view's ``campaigns``; ``types`` filters the
    moved events, never the crowd, and ``chosen`` the periods printed."""
    package = LEVELS.index(index["constants"]["package_level"])
    return {
        "settings": {"span_margin_months": settings.span_margin_months, "few_targets": settings.few_targets},
        "campaigns": {
            name: _campaign(
                tables[name],
                result["campaigns"][name]["events"],
                baseline["campaigns"][name]["events"],
                placement,
                must_tell[name],
                package,
                types,
                chosen,
                settings,
            )
            for name, placement in placements.items()
        },
    }


def _campaign(
    rows: Sequence[Mapping[str, Any]],
    now_events: Sequence[Mapping[str, Any]],
    then_events: Sequence[Mapping[str, Any]],
    placement: Placement,
    must_tell: Mapping[str, Any],
    package: int,
    types: frozenset[str],
    chosen: frozenset[str],
    settings: ReportSettings,
) -> dict[str, Any]:
    by_id = {row["id"]: row for row in rows}
    now = {event["id"]: event for event in now_events}
    then = {event["id"]: event for event in then_events}
    narrative = [row for row in rows if row["tier"] == "narrative"]
    roles = {row["id"]: concerned(row, settings) for row in narrative}
    windows = {row["id"]: widen(span, settings) for row in narrative if (span := row_span(row)) is not None}
    closure = _closure(rows)
    entries = must_tell["entries"] if must_tell["list"] else []
    best_of: dict[str, list[dict[str, str]]] = {}
    for entry in entries:
        if entry["best"] is not None:
            best_of.setdefault(entry["best"]["id"], []).append({"title": entry["title"], "verdict": entry["verdict"]})
    top = {
        identifier
        for identifier, placed in placement.replayed.items()
        if placed is not None and placed[1] == "top-level"
    }
    rivals = sorted(top | set(best_of), key=lambda identifier: (-now[identifier]["score"], identifier))

    def above(identifier: str, events: Mapping[str, Mapping[str, Any]]) -> bool:
        return LEVELS.index(events[identifier]["level"]) >= package

    def ref(identifier: str, period: str) -> dict[str, Any]:
        row = by_id[identifier]
        found: dict[str, Any] = {"id": identifier, "label": row["label"]}
        if placement.periods.get(identifier, period) != period:
            found["at"] = event_date(row)
        return found

    def tier(identifier: str) -> str | None:
        placed = placement.replayed.get(identifier)
        return None if placed is None else placed[1]

    def crowds(identifier: str, period: str) -> list[dict[str, Any]]:
        own, window, score = roles[identifier], windows.get(identifier), now[identifier]["score"]
        if window is None:
            return []
        return [
            {
                **ref(other, period),
                "type": by_id[other]["type"],
                "level": now[other]["level"],
                "score": now[other]["score"],
                "tier": tier(other),
                "best_of": best_of.get(other, []),
            }
            for other in rivals
            if other != identifier
            and now[other]["score"] <= score
            and roles.get(other, frozenset()) & own
            and meets(windows.get(other), window)
            and other not in closure[identifier]
            and identifier not in closure[other]
        ]

    changed = [entry for entry in entries if entry["verdict"] != entry["code_verdict"]]
    moved: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for row in narrative:
        identifier = row["id"]
        period = placement.periods[identifier]
        if (types and row["type"] not in types) or (chosen and period not in chosen):
            continue
        rose, was = above(identifier, now), above(identifier, then)
        if rose == was:
            continue
        found = {
            **ref(identifier, period),
            "type": row["type"],
            "actor": next((entity["name"] for entity in row["entities"] if entity["role"] == "actor"), None),
            "level": now[identifier]["level"],
            "code_level": then[identifier]["level"],
            "score": now[identifier]["score"],
            "code_score": then[identifier]["score"],
            "tier": tier(identifier),
        }
        lists = moved.setdefault(period, {"entered": [], "left": []})
        if rose:
            lists["entered"].append({**found, "crowds": crowds(identifier, period)})
        else:
            verdicts = [
                {"title": entry["title"], "verdict": entry["verdict"], "code_verdict": entry["code_verdict"]}
                for entry in changed
                if identifier in _matched(entry)
            ]
            lists["left"].append({**found, "verdicts": verdicts})
    for lists in moved.values():
        lists["entered"].sort(key=lambda entry: (-entry["score"], entry["id"]))
        lists["left"].sort(key=lambda entry: (-entry["code_score"], entry["id"]))
    return {
        "list": bool(must_tell["list"]),
        "periods": [{"key": key, **moved[key]} for key in placement.keys if key in moved],
    }


def _matched(entry: Mapping[str, Any]) -> set[str]:
    """The events an entry is matched to: its candidates and the events stating it through a shared constituent."""
    return {item["id"] for item in entry["candidates"]} | {item["id"] for item in entry["shared"]}


def _closure(rows: Sequence[Mapping[str, Any]]) -> dict[str, frozenset[str]]:
    """Each row's citations, directly or further down: an event built from another holds it rather than crowd it."""
    cited = {row["id"]: tuple(row["cited"]) for row in rows}
    found: dict[str, frozenset[str]] = {}
    for identifier in cited:
        seen: set[str] = set()
        pending = list(cited[identifier])
        while pending:
            item = pending.pop()
            if item not in seen:
                seen.add(item)
                pending.extend(cited.get(item, ()))
        found[identifier] = frozenset(seen)
    return found


# --- Text ---------------------------------------------------------------------------------------------------------


def render_crowding(view: Mapping[str, Any], code_state: bool) -> list[str]:
    """The view as text lines: per campaign and period, the entered events with their crowd, then the left ones
    with the verdicts they changed. Moved events of one type and move with nothing listed under them share a line,
    each named by its actor (else its label)."""
    settings = view["settings"]
    if code_state:
        return ["crowding view - the code's state: no event moves across the package level, nothing is crowded"]
    lines = [
        f"crowding view - span margin {settings['span_margin_months']} months, few-target cap {settings['few_targets']}"
    ]
    for name, campaign in view["campaigns"].items():
        if not campaign["list"]:
            lines += ["", f"{name} - no must-tell list; no best matches or verdicts"]
        if not campaign["periods"]:
            lines += ["", f"{name} - no event moves across the package level"]
        for entry in campaign["periods"]:
            entered, left = entry["entered"], entry["left"]
            lines += ["", f"{name} - {entry['key']} - entered {len(entered)}, left {len(left)}"]
            if entered:
                lines += ["  entered", *_moved_text(entered, "crowds")]
            if left:
                lines += ["  left", *_moved_text(left, "verdicts")]
    return lines


def _moved_text(events: Sequence[Mapping[str, Any]], attached: str) -> list[str]:
    alone = [event for event in events if event[attached]]
    grouped: dict[tuple[str, str, str], list[Mapping[str, Any]]] = {}
    for event in events:
        if not event[attached]:
            grouped.setdefault((event["type"], event["code_level"], event["level"]), []).append(event)
    lines: list[str] = []
    for event in alone[:MOVED_CAP]:
        lines += _event_text(event, attached)
    if len(alone) > MOVED_CAP:
        lines.append(f"    ... {len(alone) - MOVED_CAP} more cut; --format json lists all")
    for (event_type, then, now), items in grouped.items():
        if len(items) == 1:
            lines += _event_text(items[0], attached)
            continue
        names = ", ".join(f"{item['actor'] or item['label']}{_at(item)}" for item in items[:GROUP_SHOWN])
        cut = len(items) - GROUP_SHOWN
        lines.append(
            f"    {event_type} {_level(then)}>{_level(now)} ×{len(items)}: {names}"
            + (f"… ({cut} cut)" if cut > 0 else "")
        )
    return lines


def _event_text(event: Mapping[str, Any], attached: str) -> list[str]:
    tier = event["tier"] or "not counted"
    lines = [
        f"    {event['label']}{_at(event)} - {event['type']} - {_level(event['code_level'])}>{_level(event['level'])}"
        f" - score {event['score']} (code: {event['code_score']}) - {tier}"
    ]
    if attached == "verdicts":
        lines += [
            f'      must-tell "{item["title"]}" {item["code_verdict"]}>{item["verdict"]}' for item in event["verdicts"]
        ]
        return lines
    crowd = event["crowds"]
    lines.append(f"      crowds {len(crowd)}")
    for item in crowd[:CROWD_CAP]:
        best = "".join(f' - best match of "{found["title"]}" ({found["verdict"]})' for found in item["best_of"])
        lines.append(
            f"        {item['label']}{_at(item)} - {item['type']} - {_level(item['level'])} {item['score']}"
            f" - {item['tier'] or 'not counted'}{best}"
        )
    if len(crowd) > CROWD_CAP:
        lines.append(f"      ... {len(crowd) - CROWD_CAP} more cut; --format json lists all")
    return lines


def _at(entry: Mapping[str, Any]) -> str:
    return f" @{entry['at']}" if entry.get("at") else ""


def _level(level: str) -> str:
    return _LEVEL_NAMES.get(level, level)
