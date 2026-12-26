"""The ``smells`` view of the calibration report: the calibration smells raised at a state, each a trigger to look,
and at a tried state those raised and cleared against the code's; evaluation tooling only. The views module
assembles the inputs; when each smell is raised and what the view prints is on the command page."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any, Final

from tinarrative.benchmarking.calibration.concerns import centers_on, undeclared_roles
from tinarrative.benchmarking.calibration.must_tell import event_date, row_span, shift_months
from tinarrative.benchmarking.calibration.report_settings import REPORT_SETTINGS, SMELL_THRESHOLDS, ReportSettings
from tinarrative.benchmarking.calibration.state import LEVELS
from tinarrative.benchmarking.calibration.stats import percentiles
from tinarrative.benchmarking.calibration.table import Tables

SMELLS: Final = (
    "flood",
    "repeats",
    "fragmentation",
    "outranked entry",
    "broad match",
    "flat scores",
    "inverted pyramid",
    "undeclared role",
)
"""The smells, in the order the view prints them."""
NAMED_CAP: Final = 5
"""Events the text names on a smell's line before it counts the rest."""
_LEVEL_NAMES: Final = {"campaign_defining": "defining"}
_MARKS: Final = {"standing": " " * 9, "raised": "raised   ", "cleared": "cleared  "}
"""The mark of each status at a tried state, of one width so the smells align."""
_MAJOR: Final = LEVELS.index("major")
FRAGMENTED: Final = 2
"""The top-level events stating one must-tell entry that make it fragmented: a fixed comparison, no setting."""
SIZED: Final = LEVELS[1:]
"""The levels flood and inverted pyramid count: trivial is a role (evidence and churn), not a size, so it has no
place in a level's fill."""

Tier = tuple[str, str] | None
"""A row's level and tier at one state, ``None`` for a row the package does not count (``row_tiers``)."""
Raised = tuple[tuple[Any, ...], dict[str, Any]]
"""Where a smell was raised, unique among the smells of its name, and its entry."""


@dataclass(frozen=True)
class _Smells:
    """One campaign's smells at one state by key, and the keys the type filter keeps of them."""

    raised: Mapping[tuple[Any, ...], dict[str, Any]]
    kept: frozenset[tuple[Any, ...]]


@dataclass(frozen=True)
class Placement:
    """One campaign's periods, as the views module places its rows: each row's period, the periods in order and the
    low-resolution ones with their longest save gap in days."""

    periods: Mapping[str, str]
    keys: tuple[str, ...]
    low_resolution: Mapping[str, int]


@dataclass(frozen=True)
class Reading:
    """One campaign at one state: each row's level and tier, the replayed events by id (level and score), the
    must-tell view's reading of the campaign at that state, and the atomic and reconstructed rows that decide a
    narrative event's level there, as far as the deciders view reaches."""

    placed: Mapping[str, Tier]
    events: Mapping[str, Mapping[str, Any]]
    must_tell: Mapping[str, Any]
    deciding: frozenset[str]


def smells_view(
    tables: Tables,
    placements: Mapping[str, Placement],
    now: Mapping[str, Reading],
    then: Mapping[str, Reading] | None,
    *,
    types: frozenset[str],
    settings: ReportSettings = REPORT_SETTINGS,
) -> dict[str, Any]:
    """The view's document: the thresholds, the campaigns without a must-tell list (whose must-tell smells are
    skipped) and every smell raised at ``now``, each ``standing``. With ``then``, the code's reading, a smell only
    ``now`` raises is ``raised`` and one only ``then`` raises is ``cleared``, with its numbers there. ``types``
    filters the smells as the command page says."""
    found: list[Raised] = []
    for position, (name, placement) in enumerate(placements.items()):
        current = _smells(name, tables[name], placement, now[name], types, settings)
        before = None if then is None else _smells(name, tables[name], placement, then[name], types, settings)
        kept = current.kept | (frozenset() if before is None else before.kept)
        for key, item in current.raised.items():
            if key in kept:
                status = "standing" if before is None or key in before.raised else "raised"
                found.append(((position, *key), {**item, "status": status}))
        for key, item in {} if before is None else before.raised.items():
            if key in kept and key not in current.raised:
                found.append(((position, *key), {**item, "status": "cleared"}))
    found.sort(key=lambda pair: (SMELLS.index(pair[1]["smell"]), pair[0]))
    thresholds = asdict(settings)
    return {
        "thresholds": {name: thresholds[name] for name in SMELL_THRESHOLDS},
        "skipped": [name for name in placements if not now[name].must_tell["list"]],
        "smells": [item for _, item in found],
    }


def _smells(
    name: str,
    rows: Sequence[Mapping[str, Any]],
    placement: Placement,
    reading: Reading,
    types: frozenset[str],
    settings: ReportSettings,
) -> _Smells:
    """The smells ``reading`` raises in one campaign, by a key of its name and where it was raised, which sorts it
    within its smell. The must-tell smells are raised whatever the filter, so that it never decides their status."""
    filtered = (
        *_floods(rows, placement, reading, types, settings),
        *_repeats(rows, reading, types, settings),
        *_flat(rows, reading, types, settings),
        *_pyramids(rows, placement, reading, types, settings),
        *_undeclared(rows, reading, types),
    )
    must_tell = tuple(_must_tell(rows, reading, types))
    every = (*filtered, *(found for found, _ in must_tell))
    printable = (*filtered, *(found for found, passes_filter in must_tell if passes_filter))
    return _Smells(
        raised={(item["smell"], *key): {**item, "campaign": name} for key, item in every},
        kept=frozenset((item["smell"], *key) for key, item in printable),
    )


def _kept(event_type: str, types: frozenset[str]) -> bool:
    return not types or event_type in types


def _read(row: Mapping[str, Any], reading: Reading) -> bool:
    """Whether a smell on the row's kind reads it: a narrative row, or an atomic or reconstructed row that decides a
    narrative event's level (ADR-0035: the narrator reads narrative events, and an atomic kind matters through the
    levels it decides)."""
    return row["tier"] == "narrative" or row["id"] in reading.deciding


def _read_level(row: Mapping[str, Any], reading: Reading) -> str | None:
    """The level a smell reads the row at: a narrative row's counted level, ``None`` when the package does not count
    it; a deciding atomic or reconstructed row's replayed level, which the deciders view reaches beyond the tiers;
    ``None`` for any other row."""
    if row["tier"] == "narrative":
        placed = reading.placed.get(row["id"])
        return None if placed is None else placed[0]
    return reading.events[row["id"]]["level"] if row["id"] in reading.deciding else None


def _level_counts(
    rows: Sequence[Mapping[str, Any]], placement: Placement, reading: Reading, types: frozenset[str]
) -> dict[str, dict[str, Counter[str]]]:
    """Per period and level, the counted narrative events of each type ``types`` keeps (every type when empty), over
    every tier, as the period view counts them: a level holds only what the narrator can tell."""
    counts: dict[str, dict[str, Counter[str]]] = {}
    for row in rows:
        placed = reading.placed.get(row["id"])
        if placed is None or row["tier"] != "narrative" or not _kept(row["type"], types):
            continue
        counts.setdefault(placement.periods[row["id"]], {}).setdefault(placed[0], Counter())[row["type"]] += 1
    return counts


def _floods(
    rows: Sequence[Mapping[str, Any]],
    placement: Placement,
    reading: Reading,
    types: frozenset[str],
    settings: ReportSettings,
) -> Iterator[Raised]:
    """A type the filter keeps that is at least the flood share of a sized level of at least the flood minimum in a
    period; the level counts every type."""
    counts = _level_counts(rows, placement, reading, frozenset())
    for order, period in enumerate(placement.keys):
        for level in reversed(SIZED):
            level_counts = counts.get(period, {}).get(level, Counter())
            total = sum(level_counts.values())
            if total < settings.flood_minimum:
                continue
            for event_type, count in sorted(level_counts.items()):
                if count < settings.flood_share * total or not _kept(event_type, types):
                    continue
                yield (
                    (order, -LEVELS.index(level), event_type),
                    {
                        "smell": "flood",
                        "period": period,
                        "level": level,
                        "type": event_type,
                        "count": count,
                        "of": total,
                        "low_resolution": placement.low_resolution.get(period),
                        "threshold": {"share": settings.flood_share, "minimum": settings.flood_minimum},
                    },
                )


def _repeats(
    rows: Sequence[Mapping[str, Any]], reading: Reading, types: frozenset[str], settings: ReportSettings
) -> Iterator[Raised]:
    """The most events of one type, at major or above, centering on one concern by the role rule, within the repeats
    window, when they are at least the repeats count. An atomic kind counts only its deciding rows, at their level."""
    on: dict[tuple[str, str], list[tuple[str, Mapping[str, Any]]]] = {}
    for row in rows:
        level = _read_level(row, reading)
        day = event_date(row)
        if level is None or day is None or LEVELS.index(level) < _MAJOR or not _kept(row["type"], types):
            continue
        for entity in sorted(centers_on(row)):
            on.setdefault((row["type"], entity), []).append((day, row))
    for (event_type, entity), dated in sorted(on.items()):
        dated.sort(key=lambda item: (item[0], item[1]["id"]))
        best: list[tuple[str, Mapping[str, Any]]] = []
        for start, (day, _) in enumerate(dated):
            closes = shift_months(day, settings.repeats_months)
            window = [item for item in dated[start:] if item[0] <= closes]
            if len(window) > len(best):
                best = window
        if len(best) < settings.repeats_count:
            continue
        named = [ref["name"] for _, row in best for ref in row["entities"] if ref["id"] == entity and ref["name"]]
        yield (
            (event_type, entity),
            {
                "smell": "repeats",
                "type": event_type,
                "concern": {"id": entity, "name": named[-1] if named else entity},
                "count": len(best),
                "first": best[0][0],
                "last": best[-1][0],
                "events": [_ref(row, reading) for _, row in best],
                "threshold": {"count": settings.repeats_count, "months": settings.repeats_months},
            },
        )


def _must_tell(
    rows: Sequence[Mapping[str, Any]], reading: Reading, types: frozenset[str]
) -> Iterator[tuple[Raised, bool]]:
    """Fragmentation (two or more top-level events state an entry), a broad match (every top-level event stating an
    entry starts before its widened period and ends after it) and an outranked entry (an event of its crowd scores at
    or above its best candidate), each with whether the filter keeps it, through the entry's types or the events
    named."""
    campaign = reading.must_tell
    if not campaign["list"]:
        return
    spans = {row["id"]: row_span(row) for row in rows}
    for order, entry in enumerate(campaign["entries"]):
        narrowed = frozenset(entry["types"] or ())

        def kept(events: Sequence[Mapping[str, Any]], narrowed: frozenset[str] = narrowed) -> bool:
            return not types or bool(narrowed & types) or any(item["type"] in types for item in events)

        stating = sorted(
            [item for item in entry["candidates"] if item["tier"] == "top-level"] + entry["shared"],
            key=lambda item: (-item["score"], item["id"]),
        )
        if entry["fragmentation"]["replay"] >= FRAGMENTED:
            fragmented = {
                "smell": "fragmentation",
                "entry": entry["title"],
                "count": entry["fragmentation"]["replay"],
                "shared": entry["fragmentation"]["shared"],
                "events": [_listed(item) for item in stating],
                "threshold": None,
            }
            yield ((order,), fragmented), kept(stating)
        opens, closes = entry["window"]
        straddling = [
            {**_listed(item), "span": list(span)}
            for item in stating
            if (span := spans[item["id"]]) is not None and span[0] < opens and span[1] > closes
        ]
        if stating and len(straddling) == len(stating):
            broad = {
                "smell": "broad match",
                "entry": entry["title"],
                "period": entry["period"],
                "window": entry["window"],
                "events": straddling,
                "threshold": None,
            }
            yield ((order,), broad), kept(stating)
        best = entry["best"]
        if best is None:
            continue
        outranking = [item for item in entry["crowd"] if item["score"] >= best["score"]]
        if outranking:
            outranked = {
                "smell": "outranked entry",
                "entry": entry["title"],
                "best": _listed(best),
                "outranked_by": [_listed(item) for item in outranking],
                "threshold": None,
            }
            yield ((order,), outranked), kept([best, *outranking])


def _flat(
    rows: Sequence[Mapping[str, Any]], reading: Reading, types: frozenset[str], settings: ReportSettings
) -> Iterator[Raised]:
    """A kind with at least the flat-scores instances whose 10th to 90th percentile scores span no more than the
    flat-scores span; an atomic kind's instances are its deciding rows."""
    scores: dict[str, list[int]] = {}
    for row in rows:
        if _read(row, reading) and _kept(row["type"], types):
            scores.setdefault(row["type"], []).append(reading.events[row["id"]]["score"])
    for event_type, values in sorted(scores.items()):
        spread = percentiles(values)
        if spread is None or len(values) < settings.flat_instances:
            continue
        span = spread["p90"] - spread["p10"]
        if span > settings.flat_span:
            continue
        yield (
            (event_type,),
            {
                "smell": "flat scores",
                "type": event_type,
                "instances": len(values),
                "p10": spread["p10"],
                "p90": spread["p90"],
                "span": span,
                "threshold": {"instances": settings.flat_instances, "span": settings.flat_span},
            },
        )


def _pyramids(
    rows: Sequence[Mapping[str, Any]],
    placement: Placement,
    reading: Reading,
    types: frozenset[str],
    settings: ReportSettings,
) -> Iterator[Raised]:
    """A period holding more events, of the types the filter keeps, at a sized level than at the sized level below,
    and at least the pyramid minimum at it."""
    counts = _level_counts(rows, placement, reading, types)
    for order, period in enumerate(placement.keys):
        levels = counts.get(period, {})
        for position in range(len(SIZED) - 1, 0, -1):
            level, below = SIZED[position], SIZED[position - 1]
            count, under = sum(levels.get(level, Counter()).values()), sum(levels.get(below, Counter()).values())
            if count < settings.pyramid_minimum or count <= under:
                continue
            yield (
                (order, -position),
                {
                    "smell": "inverted pyramid",
                    "period": period,
                    "level": level,
                    "count": count,
                    "below": below,
                    "below_count": under,
                    "low_resolution": placement.low_resolution.get(period),
                    "threshold": {"minimum": settings.pyramid_minimum},
                },
            )


def _undeclared(rows: Sequence[Mapping[str, Any]], reading: Reading, types: frozenset[str]) -> Iterator[Raised]:
    """Every role of an event type that several nations, factions or federations hold in some narrative event and
    its kind declared neither split nor shared: the role rule reads it as split, so the kind owes a declaration."""
    on: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for row in rows:
        if row["tier"] != "narrative" or not _kept(row["type"], types):
            continue
        for role in undeclared_roles(row):
            on.setdefault((row["type"], role), []).append(row)
    for (event_type, role), found in sorted(on.items()):
        found.sort(key=lambda row: (event_date(row) or "", row["id"]))
        yield (
            (event_type, role),
            {
                "smell": "undeclared role",
                "type": event_type,
                "role": role,
                "count": len(found),
                "events": [_ref(row, reading) for row in found],
            },
        )


def _ref(row: Mapping[str, Any], reading: Reading) -> dict[str, Any]:
    event = reading.events[row["id"]]
    return {
        "id": row["id"],
        "label": row["label"],
        "type": row["type"],
        "level": event["level"],
        "score": event["score"],
        "at": event_date(row),
    }


def _listed(item: Mapping[str, Any]) -> dict[str, Any]:
    """An event as the must-tell view lists it, in the fields a smell carries."""
    return {key: item[key] for key in ("id", "label", "type", "level", "score", "at")}


# --- Text ---------------------------------------------------------------------------------------------------------


def render_smells(view: Mapping[str, Any], code_state: bool) -> list[str]:
    """The view as text lines: one per smell with where it was raised, its numbers and its threshold; at a tried
    state each smell only it raises is marked ``raised`` and each it clears ``cleared``."""
    lines = ["smells view - a smell is a trigger to look, never a reason or a target; thresholds unexamined"]
    lines += [
        f"{name} - no must-tell list: fragmentation, outranked entry and broad match skipped"
        for name in view["skipped"]
    ]
    if not view["smells"]:
        return [*lines, "", "no smell raised" + ("" if code_state else ", none cleared")]
    lines.append("")
    for item in view["smells"]:
        mark = "" if code_state else _MARKS[item["status"]]
        lines.append(f"{mark}{smell_text(item)}")
    return lines


def smell_text(item: Mapping[str, Any]) -> str:
    """One smell of the view's document as its line, without its status mark."""
    return f"{item['smell']} - {item['campaign']} - {_TEXT[item['smell']](item)}"


def _flood_text(item: Mapping[str, Any]) -> str:
    threshold = item["threshold"]
    return (
        f"{item['period']} {_level(item['level'])} - {item['type']} {item['count']} of {item['of']}"
        f" ({item['count'] / item['of']:.0%}){_low(item)}"
        f" - threshold {threshold['share']:.0%} of a level of at least {threshold['minimum']}"
    )


def _repeats_text(item: Mapping[str, Any]) -> str:
    threshold = item["threshold"]
    return (
        f"{item['type']} on {item['concern']['name']} - {item['count']} at major or above, {item['first']}.."
        f"{item['last']} - threshold {threshold['count']} within {threshold['months']} months"
    )


def _fragmentation_text(item: Mapping[str, Any]) -> str:
    shared = f" ({item['shared']} through a shared constituent)" if item["shared"] else ""
    return (
        f'"{item["entry"]}" - stated by {item["count"]} top-level events{shared}: {_names(item["events"])}'
        f" - threshold {FRAGMENTED} (fixed)"
    )


def _outranked_text(item: Mapping[str, Any]) -> str:
    best = item["best"]
    scored = [{**each, "label": f"{each['label']} {each['score']}"} for each in item["outranked_by"]]
    return (
        f'"{item["entry"]}" - best candidate {best["label"]} {_level(best["level"])} {best["score"]}'
        f" outranked by {len(scored)}: {_names(scored)} - threshold at or above the best candidate (fixed)"
    )


def _broad_text(item: Mapping[str, Any]) -> str:
    spanned = [{**each, "label": f"{each['label']} {'..'.join(each['span'])}"} for each in item["events"]]
    return (
        f'"{item["entry"]}" {"..".join(item["period"])} - stated only by events that span it: {_names(spanned)}'
        f" - threshold every one starts before and ends after {'..'.join(item['window'])} (fixed)"
    )


def _flat_text(item: Mapping[str, Any]) -> str:
    threshold = item["threshold"]
    return (
        f"{item['type']} - {item['instances']} instances, p10 {item['p10']:.3g} to p90 {item['p90']:.3g},"
        f" span {item['span']:.3g} - threshold span {threshold['span']} over at least {threshold['instances']}"
    )


def _pyramid_text(item: Mapping[str, Any]) -> str:
    return (
        f"{item['period']} - {_level(item['level'])} {item['count']} > {_level(item['below'])} {item['below_count']}"
        f"{_low(item)} - threshold at least {item['threshold']['minimum']} at the higher level"
    )


def _undeclared_text(item: Mapping[str, Any]) -> str:
    return (
        f"{item['type']} {item['role']} - {item['count']} events with several holders, declared neither split nor"
        f" shared, read as split: {_names(item['events'])} - threshold any (fixed)"
    )


_TEXT: Final = {
    "flood": _flood_text,
    "repeats": _repeats_text,
    "fragmentation": _fragmentation_text,
    "outranked entry": _outranked_text,
    "broad match": _broad_text,
    "flat scores": _flat_text,
    "inverted pyramid": _pyramid_text,
    "undeclared role": _undeclared_text,
}


def _names(events: Sequence[Mapping[str, Any]]) -> str:
    names = ", ".join(item["label"] for item in events[:NAMED_CAP])
    cut = len(events) - NAMED_CAP
    return names + (f"… (+{cut})" if cut > 0 else "")


def _low(item: Mapping[str, Any]) -> str:
    days = item["low_resolution"]
    return "" if days is None else f" - low resolution, saves {days} days apart"


def _level(level: str) -> str:
    return _LEVEL_NAMES.get(level, level)
