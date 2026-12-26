"""Trimming: what the narrator package leaves out of the report document, for a reader that cites IDs.

It reads and writes plain JSON-shaped values, so ``narrator`` may import it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence, Set
from typing import Any

FLOAT_DIGITS = 4
"""Significant digits of a float in the narrator package."""
DEFAULT_DROPPED: tuple[tuple[str, Any], ...] = (("alien", False), ("wars", []), ("federation", None))
"""Nation members left out of the narrator package while they hold their default."""
ZERO_DROPPED = (
    "unresolved_points",
    "armies",
    "navies",
    "boost",
    "mission_control",
    "space_defence_regions",
    "sto_fighters",
    "nuclear_weapons",
)
"""Nation counts the narrator package leaves out when they are zero, as most nations' are."""
UNEXPLAINED_STATISTICS = ("spaceFunding_year", "militaryTechLevel")
"""Statistics the prompt never explains; ``militaryTechLevel`` stays in the full report: the band rules read it."""
DETAIL = ("population", "statistics", "strength", "armies", "navies", "boost", "mission_control")
"""Nation members only the top economies and the nations named in a role of a listed narrative event keep: float
drift changes most of them between saves, so they cannot be dropped as unchanged."""
GDP_BN = "GDP_bn"
"""The narrator package's key for ``GDP`` in billions; the chapter planner ranks by it."""
MEMBER_DIGEST_KEYS = ("id", "event_type", "significance", "start", "start_basis", "end", "roles", "intervals")
"""What a member digest keeps, besides ``member_of``. It is told in its chapter, so it names who it concerns and
says how its start is known."""
IN_SAVE_ID = "in-save-id"
"""The identity confidence a state reference leaves unsaid, as almost every one has it."""


def trim_package(document: dict[str, Any], *, top_economies: int) -> dict[str, Any]:
    """The narrator package (ADR-0014): the report without provenance and paths, for a reader that cites IDs.

    ``document`` is the full report's and is consumed. Every ID in the result still resolves in the full report, and
    every constituent in the package.
    """
    document["campaign"] = {key: value for key, value in document["campaign"].items() if key != "sources"}
    document["skipped"] = [{"error_class": skipped["error_class"]} for skipped in document["skipped"]]
    document["saves"] = [
        {key: value for key, value in save.items() if key not in ("source", "aliases")} for save in document["saves"]
    ]
    events: list[dict[str, Any]] = list(document["narrative"])
    for interval in document["intervals"]:
        del interval["before"], interval["after"]
        interval.pop("changes", None)
        interval.pop("omitted", None)
        events.extend(interval["events"])
        events.extend(interval["inferred"] or ())
    for event in events:
        event.pop("sources", None)
        event.pop("significance_basis", None)
        event.pop("contributions", None)
    _drop_shift_event_ids(document["narrative"])
    _drop_duplicates(document["narrative"])
    _trim_constituents(document["narrative"], {event["id"] for event in events})
    _trim_nations(document["saves"], referenced(events))
    cast = referenced([event.get("roles") for event in document["narrative"]])
    trim_situations(document["saves"], top_economies=top_economies, cast=cast)
    trimmed: dict[str, Any] = _trim_values(document)
    return trimmed


def member_digest(entry: Mapping[str, Any], member_of: str) -> dict[str, Any]:
    """The digest of the narrative event ``entry``, told inside the group ``member_of``."""
    return {**{key: entry[key] for key in MEMBER_DIGEST_KEYS}, "member_of": member_of}


def referenced(node: Any) -> set[str]:
    """Every ref under ``node``, with the faction keys of ``shares`` and the ref strings of ``allies``."""
    if isinstance(node, dict):
        found = {node["ref"]} if isinstance(node.get("ref"), str) else set()
        if isinstance(node.get("shares"), dict):
            found.update(node["shares"])
        if isinstance(node.get("allies"), list):
            found.update(ally for ally in node["allies"] if isinstance(ally, str))
        for value in node.values():
            found |= referenced(value)
        return found
    if isinstance(node, list):
        return set().union(*(referenced(item) for item in node)) if node else set()
    return set()


def trim_situations(saves: list[dict[str, Any]], *, top_economies: int, cast: Set[str]) -> None:
    """Trim every save's situation report to what a reader narrates from.

    A faction's ``habs`` still counts every established hab. Allies are dropped. ``DETAIL`` stays only for the
    report's ``top_economies`` landed nations by GDP and the nations in ``cast``; GDP is written in billions as
    ``GDP_bn``.
    """
    for report in (save["situation"] for save in saves if save["situation"] is not None):
        largest = _largest(report["nations"], top_economies)
        for position, nation in enumerate(report["nations"]):
            if position not in largest and (nation.get("nation") or {}).get("ref") not in cast:
                for key in DETAIL:
                    nation.pop(key, None)
            _statistics(nation)
            nation.pop("allies", None)
            for key, default in DEFAULT_DROPPED:
                if key in nation and nation[key] == default and type(nation[key]) is type(default):
                    del nation[key]
            if _executive_holds_all(nation):
                del nation["shares"]
            nation.pop("seat_basis", None)
            for key in ZERO_DROPPED:
                if _is_zero(nation.get(key)):
                    del nation[key]
        factions: list[dict[str, Any]] = []
        for faction in report["factions"]:
            bodies = faction["habs_by_body"]
            shared = [entry for entry in bodies if entry["habs"] > 1]
            trimmed: dict[str, Any] = {}
            for key, value in faction.items():
                trimmed[key] = shared if key == "habs_by_body" else value
                if key == "habs_by_body":
                    trimmed["other_bodies"] = len(bodies) - len(shared)
            factions.append(trimmed)
        report["factions"] = factions


def _trim_constituents(narrative: Iterable[dict[str, Any]], listed: Set[str]) -> None:
    """Drop from each narrative event the constituents ``listed`` lacks, and the list when nothing remains: an ID
    the package does not list is bookkeeping its development already sums up."""
    for event in narrative:
        if "constituents" not in event:
            continue
        kept = [identifier for identifier in event["constituents"] if identifier in listed]
        if kept:
            event["constituents"] = kept
        else:
            del event["constituents"]


def _drop_shift_event_ids(narrative: list[dict[str, Any]]) -> None:
    """They name shift events the package does not list."""
    for event in narrative:
        summaries = [event, *(event.get("standings") or {}).values()]
        for summary in summaries:
            for entry in (summary.get("attributes") or {}).get("metric_shifts") or ():
                entry.pop("events", None)


def _drop_duplicates(narrative: list[dict[str, Any]]) -> None:
    """Drop from each narrative event what it states twice: ``entities`` (its roles name them), ``date`` and
    ``date_basis`` when they equal ``end`` and ``end_basis``, ``not_before`` when it equals ``start``; and from its
    ``metric_shifts`` entries the ``date``, ``date_basis`` and ``not_before`` the event states, and the ``nation``
    when it is the event's one role entity. The full report keeps them all."""
    for event in narrative:
        shifts = (event.get("attributes") or {}).get("metric_shifts") or ()
        roles = event.get("roles")
        sole = roles[0]["entity"].get("ref") if isinstance(roles, list) and len(roles) == 1 else None
        for entry in shifts:
            for key in ("date", "date_basis", "not_before"):
                if key in event and key in entry and entry[key] == event[key]:
                    del entry[key]
            nation = entry.get("nation")
            if sole is not None and isinstance(nation, dict) and nation.get("ref") == sole:
                del entry["nation"]
        event.pop("entities", None)
        for key, twin in (("date", "end"), ("date_basis", "end_basis"), ("not_before", "start")):
            if key in event and twin in event and event[key] == event[twin]:
                del event[key]


def _trim_nations(saves: list[dict[str, Any]], refs: set[str]) -> None:
    """Drop, from every report, the nations that hold no region in any report and that no listed event references."""
    reports = [save["situation"] for save in saves if save["situation"] is not None]
    kept = {
        nation["nation"]["ref"]
        for report in reports
        for nation in report["nations"]
        if nation["regions"] != 0 or nation["nation"]["ref"] in refs
    }
    for report in reports:
        report["nations"] = [nation for nation in report["nations"] if nation["nation"]["ref"] in kept]


def _largest(nations: Sequence[Mapping[str, Any]], count: int) -> set[int]:
    """The positions of the ``count`` landed nations with the largest known GDP, ties in report order."""
    ranked = sorted(
        (
            (-gdp, position)
            for position, nation in enumerate(nations)
            if isinstance(regions := nation.get("regions"), int) and regions > 0 and (gdp := _gdp(nation)) is not None
        )
    )
    return {position for _, position in ranked[:count]}


def _gdp(nation: Mapping[str, Any]) -> float | None:
    statistics = nation.get("statistics")
    value = statistics.get("GDP") if isinstance(statistics, dict) else None
    return None if isinstance(value, bool) or not isinstance(value, int | float) else float(value)


def _statistics(nation: dict[str, Any]) -> None:
    statistics = nation.get("statistics")
    if not isinstance(statistics, dict):
        return
    trimmed: dict[str, Any] = {}
    for key, value in statistics.items():
        if key in UNEXPLAINED_STATISTICS:
            continue
        if key == "GDP":
            numeric = isinstance(value, int | float) and not isinstance(value, bool)
            trimmed[GDP_BN] = value / 1e9 if numeric else value
        else:
            trimmed[key] = value
    nation["statistics"] = trimmed


def _executive_holds_all(nation: dict[str, Any]) -> bool:
    """The one faction in ``shares`` is the executive and holds every control point: both fields already say so."""
    shares, executive = nation.get("shares"), nation.get("executive")
    if not isinstance(shares, dict) or not isinstance(executive, dict) or not isinstance(executive.get("ref"), str):
        return False
    return list(shares) == [executive["ref"]] and shares[executive["ref"]] == nation.get("control_points")


def _is_zero(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and value == 0


def _trim_values(node: Any) -> Any:
    """State references down to what identifies them, and floats to ``FLOAT_DIGITS``."""
    if isinstance(node, dict):
        if isinstance(node.get("ref"), str) and "state_type" in node:
            trimmed: dict[str, Any] = {"ref": node["ref"]}
            if "name" in node:
                trimmed["name"] = node["name"]
            if node.get("confidence") != IN_SAVE_ID:
                trimmed["confidence"] = node.get("confidence")
            return trimmed
        return {key: _trim_values(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_trim_values(item) for item in node]
    if isinstance(node, float):
        return float(f"{node:.{FLOAT_DIGITS}g}")
    return node
