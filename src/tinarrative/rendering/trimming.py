"""Trimming: what the narrator package leaves out of the report document, and a chapter out of the package.

It reads and writes plain JSON-shaped values, so ``narrator`` may import it.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence, Set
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
"""The narrator package's key for ``GDP`` in billions."""
OTHER_BODIES = "other_bodies"
"""The narrator package's key for how many bodies ``habs_by_body`` leaves out, a faction holding one hab on each."""
MEMBER_OF = "member_of"
"""A member digest's key for the ID of the group it is told inside."""
TOLD_BY = "told_by"
"""The immediate account carrying a full unification step, which still has its own dates and standings."""
CREATED_KEYS = (GDP_BN, OTHER_BODIES, MEMBER_OF, TOLD_BY, "unifications")
"""Every key trimming creates rather than keeps. The narrator prompt explains each by name."""
MEMBER_DIGEST_KEYS = (
    "id",
    "event_type",
    "significance",
    "start",
    "start_basis",
    "end",
    "end_basis",
    "roles",
    "intervals",
)
"""What a member digest keeps, besides ``MEMBER_OF``. It is told in its chapter, so it names who it concerns and
says how its start and end are known."""
RECALLED_DIGEST_KEYS = ("id", "event_type", "significance", "start", "start_basis", "end", "end_basis", "roles")
"""What a recalled digest keeps. It is only referred back to, so its ``roles`` name each entity by ``ref`` alone, the
glossary giving the name."""
BASIS_KEYS = ("start_basis", "end_basis", "date_basis")
"""The date basis keys. The narrator package states one only when it is ``record``; a missing one means ``interval``."""
ATOMIC_KEYS = ("events", "inferred")
"""The interval keys of a package's atomic events, which no chapter carries (ADR-0035)."""
UNCARRIED_KEYS = ("constituents",)
"""Package keys no chapter carries: which atomic events the package lists says nothing to a chapter."""
UNCARRIED_ENTRY_KEYS = ("intervals", "standings")
"""Narrative event keys no chapter carries: the planner has placed the event by its intervals, and its standings are
for the chapters it runs past."""
IN_SAVE_ID = "in-save-id"
"""The identity confidence a state reference leaves unsaid, as almost every one has it."""


def unification_parents(events: Iterable[tuple[str, str, Sequence[str]]]) -> dict[str, str]:
    """Direct ownership among listed events. Only the gain edges established by ADR-0030 qualify."""
    gains = {
        key: (kind, cited)
        for key, kind, cited in events
        if kind in {"nation.expansion", "federation.lifecycle", "nation.merger"}
    }
    mergers = {key for key, (kind, _) in gains.items() if kind == "nation.merger"}
    parents = {
        child: key
        for key, (kind, cited) in gains.items()
        if kind == "federation.lifecycle"
        for child in cited
        if child in mergers
    }
    steps = mergers | set(parents.values())
    for key, (kind, cited) in gains.items():
        if kind == "nation.expansion":
            for child in cited:
                if child in steps:
                    parents.setdefault(child, key)
    return parents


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
    _drop_interval_bases(document["narrative"])
    _trim_constituents(document["narrative"], {event["id"] for event in events})
    parents = unification_parents(
        (event["id"], event.get("event_type", ""), event.get("constituents", ())) for event in document["narrative"]
    )
    for event in document["narrative"]:
        if event["id"] in parents:
            event[TOLD_BY] = parents[event["id"]]
    _trim_nations(document["saves"], referenced(events))
    cast = referenced([event.get("roles") for event in document["narrative"]])
    trim_situations(document["saves"], top_economies=top_economies, cast=cast)
    trimmed: dict[str, Any] = _trim_values(document)
    return trimmed


def trim_chapter(
    package: Mapping[str, Any],
    *,
    saves: Sequence[Mapping[str, Any]],
    intervals: Sequence[Mapping[str, Any]],
    narrative: Sequence[Mapping[str, Any]],
    continuity: Mapping[str, Any],
    top_economies: int,
) -> dict[str, Any]:
    """The narrator ``package`` as one chapter carries it, given what was selected for the chapter; changes no argument.

    A carried event keeps only the constituents the chapter lists, a situation report only the nations the chapter
    references and its largest economies, and the glossary only the entries the chapter references.
    """
    listed = {event["id"] for event in (*narrative, *continuity["continuing"], *continuity["earlier"])}
    carried = _carried(narrative, listed)
    continuing = _carried(continuity["continuing"], listed)
    # Select standings first. A merger belongs only in the chapter where it happened,
    # even when its federation or expansion started several chapters earlier.
    accounts = {event["id"]: event for event in (*carried, *continuing)}
    for group in (carried, continuing):
        for event in group:
            parent = accounts.get(event.get(TOLD_BY))
            if parent is not None:
                parent.setdefault("unifications", []).append(event)
        group[:] = [event for event in group if event.get(TOLD_BY) not in accounts]
    carried_continuity = {**continuity, "continuing": continuing}
    named = referenced([carried, carried_continuity])
    told = referenced([carried, continuing])
    chapter: dict[str, Any] = {key: value for key, value in package.items() if key not in UNCARRIED_KEYS}
    chapter["saves"] = [_trim_save(save, named, told, top_economies) for save in saves]
    chapter["intervals"] = [
        {key: value for key, value in interval.items() if key not in ATOMIC_KEYS} for interval in intervals
    ]
    chapter["narrative"] = carried
    chapter["continuity"] = carried_continuity
    refs = referenced({key: value for key, value in chapter.items() if key != "glossary"})
    chapter["glossary"] = [entry for entry in package["glossary"] if entry["ref"] in refs]
    return chapter


def member_digest(entry: Mapping[str, Any], member_of: str) -> dict[str, Any]:
    """The digest of the narrative event ``entry``, told inside the group ``member_of``."""
    return {**{key: entry[key] for key in MEMBER_DIGEST_KEYS}, MEMBER_OF: member_of}


def recalled_digest(entry: Mapping[str, Any]) -> dict[str, Any]:
    """The digest of the narrative event ``entry``, recalled from an earlier chapter."""
    digest = {key: entry.get(key) for key in RECALLED_DIGEST_KEYS if key in entry or key not in BASIS_KEYS}
    if digest["roles"]:
        digest["roles"] = [{**role, "entity": {"ref": role["entity"]["ref"]}} for role in digest["roles"]]
    return digest


def references(node: Any) -> Iterator[tuple[str, str | None]]:
    """The ref rule: every ref under ``node``, each with the ``name`` carried beside it; named ones in document order.

    The faction keys of ``shares`` and the ref strings of ``allies`` are references by ID only, so they carry none.
    """
    if isinstance(node, dict):
        ref, name = node.get("ref"), node.get("name")
        if isinstance(ref, str):
            yield ref, name if isinstance(name, str) else None
        for key, value in node.items():
            if key == "shares" and isinstance(value, dict):
                yield from ((holder, None) for holder in value)
            elif key == "allies" and isinstance(value, list):
                yield from ((ally, None) for ally in value if isinstance(ally, str))
            yield from references(value)
    elif isinstance(node, list):
        for item in node:
            yield from references(item)


def referenced(node: Any) -> set[str]:
    """Every ref under ``node``, by the rule of ``references``."""
    return {ref for ref, _ in references(node)}


def trim_situations(saves: list[dict[str, Any]], *, top_economies: int, cast: Set[str]) -> None:
    """Trim every save's situation report to what a reader narrates from.

    A faction's ``habs`` still counts every established hab. Allies are dropped. ``DETAIL`` stays only for the
    report's ``top_economies`` landed nations by GDP and the nations in ``cast``; GDP is written in billions as
    ``GDP_bn``.
    """
    for report in (save["situation"] for save in saves if save["situation"] is not None):
        largest = _largest(report["nations"], top_economies, gdp_key="GDP")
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
                    trimmed[OTHER_BODIES] = len(bodies) - len(shared)
            factions.append(trimmed)
        report["factions"] = factions


def _carried(events: Iterable[Mapping[str, Any]], listed: Set[str]) -> list[dict[str, Any]]:
    """Copies of the narrative ``events`` as a chapter listing the IDs ``listed`` carries them."""
    carried: list[dict[str, Any]] = []
    for event in events:
        copy = {key: value for key, value in event.items() if key not in UNCARRIED_ENTRY_KEYS}
        if "constituents" in copy:
            # Moved last: the key order is part of a request's bytes, which a kept response is matched by.
            copy["constituents"] = copy.pop("constituents")
        carried.append(copy)
    _trim_constituents(carried, listed)
    return carried


def _trim_save(save: Mapping[str, Any], named: Set[str], told: Set[str], top_economies: int) -> Mapping[str, Any]:
    """``save`` with only the nations of ``named`` and the largest economies in its situation report.

    A landless nation is kept only when ``told`` holds it: a mention in a recalled digest does not keep it.
    """
    situation = save.get("situation")
    if not isinstance(situation, dict) or not isinstance(situation.get("nations"), list):
        return save
    nations: list[Mapping[str, Any]] = situation["nations"]
    largest = _largest(nations, top_economies, gdp_key=GDP_BN)
    kept = [
        nation
        for position, nation in enumerate(nations)
        if position in largest
        or (nation.get("nation") or {}).get("ref") in (told if _is_zero(nation.get("regions")) else named)
    ]
    return {**save, "situation": {**situation, "nations": kept}}


def _trim_constituents(narrative: Iterable[dict[str, Any]], listed: Set[str]) -> None:
    """Drop from each narrative event the constituents ``listed`` lacks, and the list when nothing remains: an ID
    the reader is not given is bookkeeping its development already sums up."""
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
    ``date_basis`` when they are ``end`` and ``end_basis``, ``not_before`` when it equals ``start``; and from its
    ``metric_shifts`` entries the ``date`` and ``date_basis`` when both are the event's, the ``not_before`` the event
    states, and the ``nation`` when it is the event's one role entity. A date and its basis go or stay together, so
    that a missing basis beside a date still means ``interval``. The full report keeps them all."""
    for event in narrative:
        shifts = (event.get("attributes") or {}).get("metric_shifts") or ()
        roles = event.get("roles")
        sole = roles[0]["entity"].get("ref") if isinstance(roles, list) and len(roles) == 1 else None
        for entry in shifts:
            _drop_date(entry, event, "date", "date_basis")
            if "not_before" in entry and entry["not_before"] == event.get("not_before"):
                del entry["not_before"]
            nation = entry.get("nation")
            if sole is not None and isinstance(nation, dict) and nation.get("ref") == sole:
                del entry["nation"]
        event.pop("entities", None)
        _drop_date(event, event, "end", "end_basis")
        if "not_before" in event and "start" in event and event["not_before"] == event["start"]:
            del event["not_before"]


def _drop_date(node: dict[str, Any], event: Mapping[str, Any], date: str, basis: str) -> None:
    """Drop ``date`` and ``date_basis`` from ``node`` when they are the event's ``date`` and ``basis`` members."""
    if "date" in node and date in event and (node["date"], node.get("date_basis")) == (event[date], event.get(basis)):
        del node["date"]
        node.pop("date_basis", None)


def _drop_interval_bases(narrative: list[dict[str, Any]]) -> None:
    """Drop every ``interval`` date basis from each narrative event, its standings and their ``metric_shifts``."""
    for event in narrative:
        for summary in (event, *(event.get("standings") or {}).values()):
            for node in (summary, *((summary.get("attributes") or {}).get("metric_shifts") or ())):
                for key in BASIS_KEYS:
                    if node.get(key) == "interval":
                        del node[key]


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


def _largest(nations: Sequence[Mapping[str, Any]], count: int, *, gdp_key: str) -> set[int]:
    """The positions of the ``count`` landed nations with the largest known GDP, ties in report order. ``gdp_key`` is
    the statistic holding it: ``GDP`` in the full report, ``GDP_BN`` in the narrator package."""
    ranked = sorted(
        (-gdp, position)
        for position, nation in enumerate(nations)
        if isinstance(regions := nation.get("regions"), int)
        and regions > 0
        and (gdp := _gdp(nation, gdp_key)) is not None
    )
    return {position for _, position in ranked[:count]}


def _gdp(nation: Mapping[str, Any], key: str) -> float | None:
    statistics = nation.get("statistics")
    value = statistics.get(key) if isinstance(statistics, dict) else None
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
