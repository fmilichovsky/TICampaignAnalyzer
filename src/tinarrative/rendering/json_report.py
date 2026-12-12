"""The JSON report of an analyzed save sequence: the narrator package when narrative events are supplied."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence, Set
from dataclasses import replace
from typing import Any

from ..config import Settings
from ..grouping import CampaignGroup
from ..model.entities import IdentityConfidence
from ..model.events import DateBasis, Event, Significance
from ..narrative.glossary import build_glossary
from ..sequence import IntervalResult, SequencePlan, situations
from .listing import Constituents, listing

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
"""Nation counts the narrator form leaves out when they are zero, as most nations' are."""
ATOMIC_DROPPED_ATTRIBUTES = ("faction_kinds", "side")
"""Attributes of an atomic event the narrator form leaves out: snapshot context, never evidence."""
UNEXPLAINED_STATISTICS = ("spaceFunding_year", "militaryTechLevel")
"""Statistics the prompt never explains; ``militaryTechLevel`` stays in the full report: the band rules read it."""
DETAIL = ("population", "statistics", "strength", "armies", "navies", "boost", "mission_control")
"""Nation members only the top economies and the nations named in a role of a listed narrative event keep: float
drift changes most of them between saves, so they cannot be dropped as unchanged."""
GDP_BN = "GDP_bn"
"""The narrator form's key for ``GDP`` in billions; the chapter planner ranks by it."""
DIGEST_KEYS = ("id", "event_type", "significance", "start", "start_basis", "end", "roles", "intervals")
"""What a narrative event listed as a digest keeps, besides ``member_of``."""


def build_document(
    plan: SequencePlan,
    intervals: Sequence[IntervalResult],
    *,
    campaign: CampaignGroup,
    settings: Settings,
    narrative: Sequence[Event] | None,
    min_significance: Significance = Significance.TRIVIAL,
    constituents: Constituents = "none",
) -> dict[str, Any]:
    """The report document; events are chosen by ``listing``.

    Dropped events are counted (``omitted`` per interval, ``narrative_omitted``) so an omission is never hidden;
    state changes are never filtered.
    """
    document: dict[str, Any] = {"campaign": campaign.to_dict(), **plan.to_dict()}
    reports = situations(intervals)
    document["saves"] = [
        {**save, "situation": reports[position].to_dict() if position < len(reports) else None}
        for position, save in enumerate(document["saves"])
    ]
    chosen = listing(intervals, narrative, minimum=min_significance, constituents=constituents)
    document["min_significance"] = min_significance.value
    document["constituents"] = None if narrative is None else constituents
    document["settings"] = None if narrative is None else {"events": settings.to_dict()["events"]}
    listed = chosen.narrative
    document["narrative"] = None if listed is None else [_entry(event, chosen.digested) for event in listed]
    document["narrative_omitted"] = None if listed is None or narrative is None else len(narrative) - len(listed)
    rendered: list[dict[str, Any]] = []
    for interval in intervals:
        objective = chosen.kept(interval.objective)
        inferred = None if interval.inferred is None else chosen.kept(interval.inferred)
        entry = replace(interval, objective=objective, inferred=inferred).to_dict()
        entry["omitted"] = {
            "objective": len(interval.objective) - len(objective),
            "inferred": None
            if inferred is None or interval.inferred is None
            else len(interval.inferred) - len(inferred),
        }
        rendered.append(entry)
    document["intervals"] = rendered
    if narrative is None:
        document["glossary"] = None
        return document
    return _narrator_package(document, top_economies=settings.narrator.top_economies)


def _narrator_package(document: dict[str, Any], *, top_economies: int) -> dict[str, Any]:
    """The narrator package (ADR-0014): the report without provenance and paths, for a reader that cites IDs.

    Every ID here still resolves in the full report, and every constituent here in the package. The glossary is
    built before references are slimmed.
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
    _drop_shift_events(document["narrative"])
    _drop_duplicates(document["narrative"])
    for interval in document["intervals"]:
        for atomic in (*interval["events"], *(interval["inferred"] or ())):
            _trim_atomic(atomic, interval)
    _strip_constituents(document["narrative"], {event["id"] for event in events})
    _prune_nations(document["saves"], _referenced(events))
    cast = _referenced([event.get("roles") for event in document["narrative"]])
    _slim_situations(document["saves"], top_economies=top_economies, cast=cast)
    glossary = build_glossary(document)
    slimmed: dict[str, Any] = _slim(document)
    slimmed["glossary"] = glossary
    return slimmed


def _trim_atomic(event: dict[str, Any], interval: Mapping[str, Any]) -> None:
    """An atomic event keeps what its development does not already say: no score or significance (the developments
    carry the level), no empty constituents, no snapshot-context attributes, and no date the interval's bounds give."""
    for key in ("score", "significance"):
        event.pop(key, None)
    if not event.get("constituents"):
        event.pop("constituents", None)
    attributes = event.get("attributes")
    if isinstance(attributes, dict):
        for key in ATOMIC_DROPPED_ATTRIBUTES:
            attributes.pop(key, None)
    if event.get("date_basis") == DateBasis.INTERVAL.value and event.get("date") == interval.get("date"):
        del event["date"], event["date_basis"]
    if "not_before" in event and event["not_before"] == interval.get("not_before"):
        del event["not_before"]


def _entry(event: Event, digested: Mapping[str, str]) -> dict[str, Any]:
    entry = event.to_dict()
    member_of = digested.get(event.id)
    if member_of is None:
        return entry
    return {**{key: entry[key] for key in DIGEST_KEYS}, "member_of": member_of}


def _strip_constituents(narrative: Iterable[dict[str, Any]], listed: Set[str]) -> None:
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


def _referenced(node: Any) -> set[str]:
    if isinstance(node, dict):
        found = {node["ref"]} if isinstance(node.get("ref"), str) else set()
        for value in node.values():
            found |= _referenced(value)
        return found
    if isinstance(node, list):
        return set().union(*(_referenced(item) for item in node)) if node else set()
    return set()


def _drop_shift_events(narrative: list[dict[str, Any]]) -> None:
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
    when it is the event's one role entity. The audit form keeps them all."""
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


def _prune_nations(saves: list[dict[str, Any]], referenced: set[str]) -> None:
    """Drop, from every report, the nations that hold no region in any report and that no listed event references."""
    reports = [save["situation"] for save in saves if save["situation"] is not None]
    kept = {
        nation["nation"]["ref"]
        for report in reports
        for nation in report["nations"]
        if nation["regions"] != 0 or nation["nation"]["ref"] in referenced
    }
    for report in reports:
        report["nations"] = [nation for nation in report["nations"] if nation["nation"]["ref"] in kept]


def _slim_situations(saves: list[dict[str, Any]], *, top_economies: int, cast: Set[str]) -> None:
    """Reduce every report to what a reader narrates from; a faction's ``habs`` still counts every established hab.

    Allies stay in the full report only. ``DETAIL`` stays only for the report's ``top_economies`` landed nations by
    GDP and the nations in ``cast``; GDP is written in billions as ``GDP_bn``.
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
            slim: dict[str, Any] = {}
            for key, value in faction.items():
                slim[key] = shared if key == "habs_by_body" else value
                if key == "habs_by_body":
                    slim["other_bodies"] = len(bodies) - len(shared)
            factions.append(slim)
        report["factions"] = factions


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
    slim: dict[str, Any] = {}
    for key, value in statistics.items():
        if key in UNEXPLAINED_STATISTICS:
            continue
        if key == "GDP":
            numeric = isinstance(value, int | float) and not isinstance(value, bool)
            slim[GDP_BN] = value / 1e9 if numeric else value
        else:
            slim[key] = value
    nation["statistics"] = slim


def _executive_holds_all(nation: dict[str, Any]) -> bool:
    """The one faction in ``shares`` is the executive and holds every control point: both fields already say so."""
    shares, executive = nation.get("shares"), nation.get("executive")
    if not isinstance(shares, dict) or not isinstance(executive, dict) or not isinstance(executive.get("ref"), str):
        return False
    return list(shares) == [executive["ref"]] and shares[executive["ref"]] == nation.get("control_points")


def _is_zero(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and value == 0


def _slim(node: Any) -> Any:
    if isinstance(node, dict):
        if isinstance(node.get("ref"), str) and "state_type" in node:
            slim: dict[str, Any] = {"ref": node["ref"]}
            if "name" in node:
                slim["name"] = node["name"]
            if node.get("confidence") != IdentityConfidence.IN_SAVE_ID.value:
                slim["confidence"] = node.get("confidence")
            return slim
        return {key: _slim(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_slim(item) for item in node]
    if isinstance(node, float):
        return float(f"{node:.{FLOAT_DIGITS}g}")
    return node
