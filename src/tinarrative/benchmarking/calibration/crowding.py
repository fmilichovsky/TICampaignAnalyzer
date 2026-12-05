"""The crowd rule and its two views: ``crowding`` (what a tried state moves across the package level and what each
crowds out) and ``narrative`` (every narrative event with its stable key and crowd, for ``compare``); evaluation
tooling only. The views module assembles the inputs; the command page (``benchmark calibrate report``) says more."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from tinarrative.benchmarking.calibration.concerns import concerned
from tinarrative.benchmarking.calibration.coverage import Tables
from tinarrative.benchmarking.calibration.must_tell import event_date, meets, row_span, widen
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
        "settings": {"span_margin_months": settings.span_margin_months, "few_holders": settings.few_holders},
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


def narrative_view(
    index: Mapping[str, Any],
    tables: Tables,
    result: Replay,
    placements: Mapping[str, Placement],
    must_tell: Mapping[str, Any],
    *,
    settings: ReportSettings = REPORT_SETTINGS,
) -> dict[str, Any]:
    """The ``narrative`` view's document: per campaign, every narrative event at the replayed state with its stable
    key (type, concerns and widened span), its period, level, score and tier, and, at the package level or above,
    what it crowds. It is what ``benchmark calibrate compare`` matches base and head by; ``must_tell`` is the
    must-tell view's ``campaigns``."""
    package = LEVELS.index(index["constants"]["package_level"])
    campaigns: dict[str, Any] = {}
    for name, placement in placements.items():
        rows = tables[name]
        crowd = _Crowd.of(rows, result["campaigns"][name]["events"], placement, must_tell[name], settings)
        events = []
        for row in rows:
            if row["tier"] != "narrative":
                continue
            identifier = row["id"]
            period = placement.periods[identifier]
            now = crowd.now[identifier]
            window = crowd.windows.get(identifier)
            span = row_span(row)
            found: dict[str, Any] = {
                "id": identifier,
                "label": row["label"],
                "type": row["type"],
                "actor": _actor(row),
                "concerns": sorted(crowd.roles[identifier]),
                "span": None if span is None else list(span),
                "window": None if window is None else list(window),
                "period": period,
                "level": now["level"],
                "score": now["score"],
                "tier": crowd.tier(identifier),
            }
            if LEVELS.index(now["level"]) >= package:
                found["crowds"] = crowd.crowds(identifier, period)
            events.append(found)
        events.sort(key=lambda entry: (-entry["score"], entry["id"]))
        campaigns[name] = {"list": bool(must_tell[name]["list"]), "events": events}
    return {
        "package_level": index["constants"]["package_level"],
        "settings": {"span_margin_months": settings.span_margin_months, "few_holders": settings.few_holders},
        "campaigns": campaigns,
    }


@dataclass(frozen=True)
class _Crowd:
    """One campaign's crowd rule at one state: an event crowds the events whose score is at or below its own that
    share a concern with it by the role rule and whose widened spans meet its own, among the top-level events and
    the must-tell entries' best matches, leaving out what it is built from or what is built from it."""

    by_id: Mapping[str, Mapping[str, Any]]
    now: Mapping[str, Mapping[str, Any]]
    placement: Placement
    roles: Mapping[str, frozenset[str]]
    windows: Mapping[str, tuple[str, str]]
    closure: Mapping[str, frozenset[str]]
    best_of: Mapping[str, list[dict[str, str]]]
    rivals: tuple[str, ...]

    @classmethod
    def of(
        cls,
        rows: Sequence[Mapping[str, Any]],
        now_events: Sequence[Mapping[str, Any]],
        placement: Placement,
        must_tell: Mapping[str, Any],
        settings: ReportSettings,
    ) -> _Crowd:
        now = {event["id"]: event for event in now_events}
        narrative = [row for row in rows if row["tier"] == "narrative"]
        entries = must_tell["entries"] if must_tell["list"] else []
        best_of: dict[str, list[dict[str, str]]] = {}
        for entry in entries:
            if entry["best"] is not None:
                best_of.setdefault(entry["best"]["id"], []).append(
                    {"title": entry["title"], "verdict": entry["verdict"]}
                )
        top = {
            identifier
            for identifier, placed in placement.replayed.items()
            if placed is not None and placed[1] == "top-level"
        }
        return cls(
            by_id={row["id"]: row for row in rows},
            now=now,
            placement=placement,
            roles={row["id"]: concerned(row, settings) for row in narrative},
            windows={row["id"]: widen(span, settings) for row in narrative if (span := row_span(row)) is not None},
            closure=_closure(rows),
            best_of=best_of,
            rivals=tuple(sorted(top | set(best_of), key=lambda identifier: (-now[identifier]["score"], identifier))),
        )

    def ref(self, identifier: str, period: str) -> dict[str, Any]:
        row = self.by_id[identifier]
        found: dict[str, Any] = {"id": identifier, "label": row["label"]}
        if self.placement.periods.get(identifier, period) != period:
            found["at"] = event_date(row)
        return found

    def tier(self, identifier: str) -> str | None:
        placed = self.placement.replayed.get(identifier)
        return None if placed is None else placed[1]

    def crowds(self, identifier: str, period: str) -> list[dict[str, Any]]:
        own, window, score = self.roles[identifier], self.windows.get(identifier), self.now[identifier]["score"]
        if window is None:
            return []
        return [
            {
                **self.ref(other, period),
                "type": self.by_id[other]["type"],
                "level": self.now[other]["level"],
                "score": self.now[other]["score"],
                "tier": self.tier(other),
                "best_of": self.best_of.get(other, []),
            }
            for other in self.rivals
            if other != identifier
            and self.now[other]["score"] <= score
            and self.roles.get(other, frozenset()) & own
            and meets(self.windows.get(other), window)
            and other not in self.closure[identifier]
            and identifier not in self.closure[other]
        ]


def _actor(row: Mapping[str, Any]) -> str | None:
    return next((entity["name"] for entity in row["entities"] if entity["role"] == "actor"), None)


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
    crowd = _Crowd.of(rows, now_events, placement, must_tell, settings)
    now = crowd.now
    then = {event["id"]: event for event in then_events}
    entries = must_tell["entries"] if must_tell["list"] else []

    def above(identifier: str, events: Mapping[str, Mapping[str, Any]]) -> bool:
        return LEVELS.index(events[identifier]["level"]) >= package

    changed = [entry for entry in entries if entry["verdict"] != entry["code_verdict"]]
    moved: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for row in rows:
        if row["tier"] != "narrative":
            continue
        identifier = row["id"]
        period = placement.periods[identifier]
        if (types and row["type"] not in types) or (chosen and period not in chosen):
            continue
        rose, was = above(identifier, now), above(identifier, then)
        if rose == was:
            continue
        found = {
            **crowd.ref(identifier, period),
            "type": row["type"],
            "actor": _actor(row),
            "level": now[identifier]["level"],
            "code_level": then[identifier]["level"],
            "score": now[identifier]["score"],
            "code_score": then[identifier]["score"],
            "tier": crowd.tier(identifier),
        }
        lists = moved.setdefault(period, {"entered": [], "left": []})
        if rose:
            lists["entered"].append({**found, "crowds": crowd.crowds(identifier, period)})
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
        f"crowding view - span margin {settings['span_margin_months']} months, few-holder cap {settings['few_holders']}"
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


def render_narrative(view: Mapping[str, Any]) -> list[str]:
    """The narrative view as text: per campaign, how many narrative events it lists, how many sit at the package
    level or above and how many are top-level. The events themselves are for ``--format json``."""
    lines = ["narrative view - every narrative event with its key; --format json lists them for compare"]
    for name, campaign in view["campaigns"].items():
        events = campaign["events"]
        above = sum(1 for event in events if "crowds" in event)
        top = sum(1 for event in events if event["tier"] == "top-level")
        lines.append(
            f"{name} - {len(events)} narrative events, {above} at {level_name(view['package_level'])} or above,"
            f" {top} top-level"
        )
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
            f"    {event_type} {level_name(then)}>{level_name(now)} ×{len(items)}: {names}"
            + (f"… ({cut} cut)" if cut > 0 else "")
        )
    return lines


def _event_text(event: Mapping[str, Any], attached: str) -> list[str]:
    tier = event["tier"] or "not counted"
    lines = [
        f"    {event['label']}{_at(event)} - {event['type']}"
        f" - {level_name(event['code_level'])}>{level_name(event['level'])}"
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
            f"        {item['label']}{_at(item)} - {item['type']} - {level_name(item['level'])} {item['score']}"
            f" - {item['tier'] or 'not counted'}{best}"
        )
    if len(crowd) > CROWD_CAP:
        lines.append(f"      ... {len(crowd) - CROWD_CAP} more cut; --format json lists all")
    return lines


def _at(entry: Mapping[str, Any]) -> str:
    return f" @{entry['at']}" if entry.get("at") else ""


def level_name(level: str) -> str:
    """A level's short name, as the views print it: ``defining`` for campaign-defining."""
    return _LEVEL_NAMES.get(level, level)
