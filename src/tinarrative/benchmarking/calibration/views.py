"""The package-shape views of the calibration report: count grids of the narrator package at a calibration state,
each count against the code's state. Periods are the report's own counting grid (``periods.py``); the tier rule is on
``row_tiers``, and what both mean to a reader on the command page (``benchmark calibrate report``, Views)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from dataclasses import field as dataclass_field
from datetime import datetime
from typing import Any, Final, NamedTuple

from tinarrative.benchmarking.calibration.concerns import links
from tinarrative.benchmarking.calibration.coverage import Tables
from tinarrative.benchmarking.calibration.crowding import (
    Placement,
    crowding_view,
    narrative_view,
    render_crowding,
    render_narrative,
)
from tinarrative.benchmarking.calibration.distribution import distribution_view, render_distribution
from tinarrative.benchmarking.calibration.must_tell import (
    CampaignNames,
    MustTellInputs,
    event_date,
    group_blind_spots,
    must_tell_reading,
    must_tell_view,
    names_view,
    only_entry,
    render_blind_spots,
    render_must_tell,
    render_names,
)
from tinarrative.benchmarking.calibration.nation_field_view import (
    NationFieldError,
    NationSaves,
    nation_field_view,
    render_nation_field,
)
from tinarrative.benchmarking.calibration.novelty_view import novelty_view, render_novelty
from tinarrative.benchmarking.calibration.periods import (
    PERIODS,
    SpanSettings,
    interval_granularity,
    period_bounds,
    period_label,
    span_period,
)
from tinarrative.benchmarking.calibration.place_view import place_view, render_place
from tinarrative.benchmarking.calibration.readout import reason_text
from tinarrative.benchmarking.calibration.replay import (
    LEVELS,
    SCHEMA_VERSION,
    CampaignResult,
    Replay,
    ReplayError,
    ReplayState,
    default_state,
    replay,
    replayed_reason,
    type_scaling,
)
from tinarrative.benchmarking.calibration.smells import Placement as SmellPlacement
from tinarrative.benchmarking.calibration.smells import Reading, render_smells, smells_view
from tinarrative.benchmarking.calibration.theme_view import render_theme, theme_view
from tinarrative.benchmarking.calibration.themes import Theme
from tinarrative.narrative.scalings import decided_outright
from tinarrative.narrator.chapters import filing_position

VIEWS: Final = (
    "period",
    "tiers",
    "must-tell",
    "blind-spots",
    "names",
    "nation-field",
    "theme",
    "crowding",
    "smells",
    "events",
    "deciders",
    "distribution",
    "novelty",
    "place",
    "narrative",
)
"""The views ``--view`` takes, in the order they print."""
PERIOD_VIEWS: Final = ("period", "tiers", "theme", "crowding", "events")
"""The views that count events per period; ``--periods`` filters these."""
PLACED_VIEWS: Final = (*PERIOD_VIEWS, "smells", "narrative")
"""The views that place events in periods; ``--period`` applies to these."""
ATOMIC_VIEWS: Final = ("period", "tiers", "theme", "events")
"""The views that list the atomic and reconstructed rows when asked (``--include-atomic``); the others list narrative
events only or show atomic kinds always."""
MUST_TELL_VIEWS: Final = ("must-tell", "blind-spots", "theme", "crowding", "smells", "narrative")
"""The views that read the must-tell lists."""
UNTYPED_VIEWS: Final = ("must-tell", "blind-spots", "names", "nation-field", "narrative")
"""The views that read every event type: a type filter (``--type``, ``--theme``) is refused with them. The narrative
view stays whole as ``benchmark calibrate compare`` pairs base and head by all of it."""
TIERS: Final = ("top-level", "member", "cited only", "explained", "below")
"""How the narrator package tells an event, the first that holds; see ``row_tiers``."""
TIER_FLAGS: Final = {tier.replace(" ", "-"): tier for tier in TIERS}
"""Each tier by its ``--tier`` spelling, a hyphen for a space."""
LOW_RESOLUTION_DAYS: Final = 365
"""Saves further apart than this make every period between them low-resolution: no density conclusion is drawn."""
_LEVEL_NAMES: Final = {"campaign_defining": "defining"}
"""Level names shortened to fit the grid's first column."""
_WIDTH: Final = 14
EVENTS_CAP: Final = 15
"""Events the text lists per campaign period before it prints a count of the cut ones; JSON carries all."""
MEMBERS_SHOWN: Final = 3
"""Member labels the text digest names."""

Cell = dict[str, int]
"""A count at the replayed state and at the code's: ``{"replay": n, "code": m}``."""
Grid = dict[str, dict[str, Cell]]
"""Level, most significant first, then tier; a cell that is 0 at both states is left out."""


class ViewError(ReplayError):
    """An unknown view or period key, or a period flag without a view that reads it."""


@dataclass(frozen=True)
class CampaignPeriods:
    """The package's periods of one campaign."""

    period: str
    """The period asked for or derived from the span; coarsened labels are coarser."""
    requested: bool
    span_days: int
    keys: tuple[str, ...]
    """Every period from the first to the last closing save, in order, empty ones included."""
    intervals: tuple[Mapping[str, Any], ...]
    """Every interval in order, as the narrator package writes it (``key``, ``not_before``, ``date``)."""
    labels: tuple[str, ...]
    """The period of each of ``intervals``."""
    coarsened: tuple[str, ...]
    """The periods coarser than ``period`` because the saves are too sparse for it."""
    low_resolution: Mapping[str, int]
    """Each low-resolution period with the longest save gap over ``LOW_RESOLUTION_DAYS`` that touches it, in days."""
    positions: Mapping[str, int]
    """The position of each interval key in ``intervals``."""

    def of_row(self, row: Mapping[str, Any]) -> str:
        """The period ``row`` is counted in: an atomic row in its interval's, a narrative row by
        ``filing_position``, where ``narrate`` files it; ``ViewError`` for a row whose interval has no dates."""
        positions = self.positions
        if row["interval"] not in positions:
            raise ViewError(f"row {row['id']} names interval {row['interval']}, which has no dates")
        if row["tier"] != "narrative":
            return self.labels[positions[row["interval"]]]
        event = {
            "start": row["start"],
            "start_basis": row["start_basis"],
            "end": row["end"],
            "intervals": [interval["key"] for interval in row["intervals"]] or [row["interval"]],
        }
        return self.labels[filing_position(event, self.intervals, positions)]


def parse_views(values: Sequence[str]) -> tuple[str, ...]:
    """The views of comma-separated, repeatable ``--view`` values, in ``VIEWS`` order; ``ViewError`` for an unknown
    or repeated one."""
    names = _items(values)
    unknown = [name for name in names if name not in VIEWS]
    if unknown:
        raise ViewError(f"unknown view(s): {', '.join(unknown)} (known: {', '.join(VIEWS)})")
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise ViewError(f"view(s) given twice: {', '.join(repeated)}")
    return tuple(name for name in VIEWS if name in names)


def parse_tiers(values: Sequence[str]) -> tuple[str, ...]:
    """The tiers of comma-separated, repeatable ``--tier`` values, by their ``TIER_FLAGS`` spelling, in ``TIERS``
    order: every tier when one is ``all``, top-level alone without values. ``ViewError`` for an unknown or repeated
    one."""
    names = _items(values)
    unknown = [name for name in names if name not in TIER_FLAGS and name != "all"]
    if unknown:
        raise ViewError(f"unknown tier(s): {', '.join(unknown)} (known: {', '.join(TIER_FLAGS)}, or all)")
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise ViewError(f"tier(s) given twice: {', '.join(repeated)}")
    if "all" in names:
        return TIERS
    chosen = {TIER_FLAGS[name] for name in names} or {"top-level"}
    return tuple(tier for tier in TIERS if tier in chosen)


def refuse_type_filter(views: Sequence[str], state: ReplayState) -> None:
    """``ViewError`` when ``state`` filters event types and one of ``views`` cannot apply the filter. The command line
    checks this; the evidence block reads the must-tell view beside a filtered state on purpose."""
    untyped = [view for view in views if view in UNTYPED_VIEWS]
    if state.types and untyped:
        raise ViewError(
            f"--type and --theme do not filter the {', '.join(untyped)} view(s); they read every event type"
        )


def refuse_atomic(views: Sequence[str]) -> None:
    """``ViewError`` for ``--include-atomic`` beside a view that does not take it: one that reads narrative events only,
    or that always shows atomic kinds (deciders, distribution) or reads them by its own rule (smells). The readout,
    with no view, takes it."""
    others = [view for view in views if view not in ATOMIC_VIEWS]
    if others:
        raise ViewError(
            f"--include-atomic belongs to the {_names(ATOMIC_VIEWS)} views and the readout, not {', '.join(others)}"
        )


def _names(views: Sequence[str]) -> str:
    return f"{', '.join(views[:-1])} and {views[-1]}"


def _items(values: Sequence[str]) -> list[str]:
    return [item.strip() for value in values for item in value.split(",") if item.strip()]


def campaign_periods(
    rows: Sequence[Mapping[str, Any]], period: str | None = None, settings: SpanSettings | None = None
) -> CampaignPeriods:
    """The periods a campaign's rows are counted in: ``period``, else the
    ``span_period`` of the first and last save under ``settings`` (the defaults when ``None``), coarsened where the
    saves are sparse unless ``period`` is given.

    The intervals are the rows' own; a stretch between two saves no row's interval covers counts as one interval. A
    period is low-resolution when an interval over ``LOW_RESOLUTION_DAYS`` touches it, its closing save included.
    """
    dates: dict[str, tuple[str, str]] = {}
    for row in rows:
        for interval in row["intervals"]:
            dates[interval["key"]] = (interval["start"], interval["end"])
    if not dates:
        raise ViewError("the rows carry no interval dates")
    observed = sorted(dates.items(), key=lambda item: (item[1][1], item[0]))
    intervals: list[dict[str, str]] = []
    for key, (start, end) in observed:
        if intervals and start > intervals[-1]["date"]:
            # No row's interval covers this stretch between two saves: an interval with nothing in it.
            intervals.append({"key": start, "not_before": intervals[-1]["date"], "date": start})
        intervals.append({"key": key, "not_before": start, "date": end})
    first, last = intervals[0]["not_before"], intervals[-1]["date"]
    chosen = period or span_period(first, last, settings or SpanSettings())
    granularity = interval_granularity(intervals, chosen, requested=period is not None)
    labels = [period_label(interval["date"], each) for interval, each in zip(intervals, granularity, strict=True)]
    coarsened = tuple(
        dict.fromkeys(
            period_label(interval["date"], each)
            for interval, each in zip(intervals, granularity, strict=True)
            if each != chosen
        )
    )
    keys = set(labels)
    moment, final = period_bounds(period_label(intervals[0]["date"], chosen))[0], datetime.fromisoformat(last)
    while moment <= final:
        label = period_label(moment.isoformat(), chosen)
        coarser = PERIODS[: PERIODS.index(chosen)]
        if not any(period_label(moment.isoformat(), each) in coarsened for each in coarser):
            keys.add(label)
        moment = period_bounds(label)[1]
    ordered = tuple(sorted(keys, key=period_bounds))
    low: dict[str, int] = {}
    for interval in intervals:
        opening, closing = datetime.fromisoformat(interval["not_before"]), datetime.fromisoformat(interval["date"])
        days = (closing - opening).days
        if days <= LOW_RESOLUTION_DAYS:
            continue
        for key in ordered:
            opens, closes = period_bounds(key)
            if opening < closes and closing >= opens:
                low[key] = max(low.get(key, 0), days)
    span = (datetime.fromisoformat(last) - datetime.fromisoformat(first)).days
    return CampaignPeriods(
        period=chosen,
        requested=period is not None,
        span_days=span,
        keys=ordered,
        intervals=tuple(intervals),
        labels=tuple(labels),
        positions={interval["key"]: position for position, interval in enumerate(intervals)},
        coarsened=coarsened,
        low_resolution=low,
    )


def themed_state(state: ReplayState, themes: Sequence[Theme], tables: Tables) -> ReplayState:
    """``state`` filtered to the event types of ``themes`` that some row of ``tables`` has, narrowed by the types it
    already filters to. ``ViewError`` when no event type is left, as an empty filter would count every type."""
    present = {row["type"] for rows in tables.values() for row in rows}
    wanted = {event_type for theme in themes for event_type in theme.event_types}
    types = wanted & present
    names = ", ".join(theme.name for theme in themes)
    if not types:
        raise ViewError(f"no event of the theme(s) {names} in the samples")
    if state.types:
        types &= set(state.types)
        if not types:
            raise ViewError(f"--type and --theme share no event type (theme(s) {names})")
    return replace(state, types=tuple(sorted(types)))


def row_tiers(
    index: Mapping[str, Any], rows: Sequence[Mapping[str, Any]], campaign: CampaignResult
) -> list[tuple[str, str] | None]:
    """Each row's replayed level and tier, in table order, ``None`` for a row not counted. ``campaign`` is the rows'
    campaign in a replay without a type filter.

    A row takes the first tier that holds: top-level (a narrative row at the package level or above, no member);
    member (kept by a group in the package); cited only (reached through the citations of a top-level row, never
    through a member's, as the narrator listing digests members); explained (``explained_by`` a top-level row or
    member); below (any other narrative row). A group that falls apart is not counted.
    """
    package_levels = frozenset(LEVELS[LEVELS.index(index["constants"]["package_level"]) :])
    level = {event["id"]: event["level"] for event in campaign["events"]}
    fallen = {member["id"] for member in campaign["members"] if member["verdict"] == "falls_apart"}
    in_package = {
        row["id"]
        for row in rows
        if row["tier"] == "narrative" and row["id"] not in fallen and level[row["id"]] in package_levels
    }
    members = {
        kept
        for member in campaign["members"]
        if member["id"] in in_package and member["verdict"] in {"keeps_members", "loses_members"}
        for kept in member["kept"]
    }
    top = in_package - members
    told = top | members
    cited = {row["id"]: row["cited"] for row in rows}
    reached: set[str] = set()
    pending = [item for identifier in top for item in cited[identifier]]
    while pending:
        identifier = pending.pop()
        if identifier in reached or identifier in told:
            continue
        reached.add(identifier)
        pending.extend(cited.get(identifier, ()))
    tiers: list[tuple[str, str] | None] = []
    for row in rows:
        identifier = row["id"]
        if identifier in top:
            tier = "top-level"
        elif identifier in members:
            tier = "member"
        elif identifier in reached:
            tier = "cited only"
        elif row["explained_by"] in told:
            tier = "explained"
        elif row["tier"] == "narrative" and identifier not in fallen:
            tier = "below"
        else:
            tiers.append(None)
            continue
        tiers.append((level[identifier], tier))
    return tiers


def views_document(
    index: Mapping[str, Any],
    tables: Tables,
    drafts: Tables | None,
    state: ReplayState,
    *,
    views: Sequence[str],
    period: str | None = None,
    periods: Sequence[str] = (),
    settings: SpanSettings | None = None,
    state_hash: str = "",
    non_standard: Mapping[str, Sequence[str]] | None = None,
    include_non_standard: bool = False,
    must_tell: MustTellInputs | None = None,
    themes: Sequence[Theme] = (),
    names: Sequence[str] = (),
    concerns: Sequence[str] = (),
    entry: str | None = None,
    tiers: Sequence[str] = ("top-level",),
    field: str | None = None,
    nations: NationSaves | None = None,
    text: Sequence[str] = (),
    group: bool = False,
) -> dict[str, Any]:
    """The JSON document of ``views`` at ``state`` against the code's state on the same campaigns and types.

    ``periods`` (comma-separated, repeatable keys) filters the periods printed; a campaign's headline still counts
    its full window. ``ViewError`` for a period key no enabled campaign has. ``non_standard`` is each campaign's
    non-standard marks from its profile; the distribution view leaves a marked campaign out unless
    ``include_non_standard``. ``must_tell`` is what the must-tell view reads besides the table; ``ViewError`` when
    one of ``MUST_TELL_VIEWS`` is asked for without it. ``themes`` are the themes the theme view reads, from
    ``--theme``; ``ViewError`` when that view is asked for without one. The theme filter on the other views is
    ``themed_state``'s, applied to ``state`` beforehand. ``names`` are the names the names view looks up, from
    ``--name``; ``ViewError`` when they come without it. ``concerns`` are the names the events view keeps the events
    of, from ``--concern``; ``ViewError`` when they come without that view or one stands for no entity. ``tiers``
    are the tiers the events view lists, from ``--tier``; ``ViewError`` when other than top-level without that view.
    ``entry`` keeps only the must-tell view's entry or draft of that title, from ``--entry``; ``ViewError`` without
    that view. ``field`` is the nation field the nation-field view gives, from ``--field``, and ``nations`` the saves'
    nation values it reads (``table.read_nation_fields``); ``ViewError`` for a field without that view, or that view
    without a field, a name or the values, or for a field or name it cannot answer. ``text`` are the words the events
    view keeps the events of, from ``--text``: an event is kept when any occurs, in any case, in its label or the
    name of any of its entities; ``ViewError`` when they come without that view or one is empty. ``group`` adds to
    the blind-spots view each campaign's spots nested by type, then party, from ``--group``; ``ViewError`` without
    that view.
    """
    words = _words(text)
    if text and "events" not in views:
        raise ViewError("--text belongs to the events view")
    if group and "blind-spots" not in views:
        raise ViewError("--group belongs to the blind-spots view")
    if "theme" in views and not themes:
        raise ViewError("the theme view needs --theme")
    if names and "names" not in views and "nation-field" not in views:
        raise ViewError("--name belongs to the names and nation-field views")
    if field is not None and "nation-field" not in views:
        raise ViewError("--field belongs to the nation-field view")
    if "nation-field" in views and (field is None or not names):
        raise ViewError("the nation-field view needs --field and --name")
    if concerns and "events" not in views:
        raise ViewError("--concern belongs to the events view")
    if tuple(tiers) != ("top-level",) and "events" not in views:
        raise ViewError("--tier belongs to the events view")
    if entry is not None and "must-tell" not in views:
        raise ViewError("--entry belongs to the must-tell view")
    tried = replace(state, types=(), focus=None)
    code = replace(default_state(index), campaigns=state.campaigns, atomic=state.atomic)
    result = replay(index, tables, tried, drafts)
    baseline = result if tried == code else replay(index, tables, code, drafts)
    types = frozenset(state.types)
    keys = _items(periods)
    counted = {
        name: _counted(index, tables[name], result, baseline, name, campaign_periods(tables[name], period, settings))
        for name in state.campaigns
        if any(view in views for view in PLACED_VIEWS)
    }
    if keys and not any(view in views for view in PERIOD_VIEWS):
        raise ViewError(f"--periods filters the {_names(PERIOD_VIEWS)} views; the other views have no periods")
    known = {key for _, found in counted.values() for key in found.keys}
    unknown = [key for key in keys if key not in known]
    if unknown:
        raise ViewError(
            f"unknown period(s): {', '.join(unknown)} (known: {', '.join(sorted(known, key=period_bounds))})"
        )
    chosen = frozenset(keys)
    listing = counted if state.atomic else {name: (_narrative(rows), found) for name, (rows, found) in counted.items()}
    document: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "key": index["key"],
        "hash": state_hash,
        "code_state": tried == code,
        "state": result["state"],
        "periods": keys,
        "atomic_types": _atomic_types(tables, state) if any(view in views for view in ATOMIC_VIEWS) else [],
        "views": {},
    }
    if "period" in views:
        document["views"]["period"] = {
            "campaigns": {
                name: _period_view(tables[name], rows, found, types, chosen, state.atomic)
                for name, (rows, found) in listing.items()
            }
        }
    if "tiers" in views:
        document["views"]["tiers"] = {"types": _tiers_view(listing, types, chosen)}
    if any(view in views for view in MUST_TELL_VIEWS):
        if must_tell is None:
            raise ViewError(f"the {_names(MUST_TELL_VIEWS)} views need the must-tell lists")
        tiers_by_campaign = {
            name: (
                row_tiers(index, tables[name], result["campaigns"][name]),
                row_tiers(index, tables[name], baseline["campaigns"][name]),
            )
            for name in state.campaigns
        }
        reading = must_tell_reading(index, tables, result, baseline, state.campaigns, must_tell, tiers_by_campaign)
        matched = reading.view
        if "must-tell" in views:
            document["views"]["must-tell"] = matched if entry is None else only_entry(matched, entry)
        if "blind-spots" in views:
            document["views"]["blind-spots"] = _grouped(reading.blind_spots) if group else reading.blind_spots
        if "theme" in views:
            document["views"]["theme"] = theme_view(
                index,
                tables,
                tried,
                themes,
                campaigns=state.campaigns,
                reasons={
                    event_type: _reason(index, event_type) for theme in themes for event_type in theme.event_types
                },
                periods={
                    theme.name: {
                        name: _period_view(
                            tables[name],
                            rows,
                            found,
                            frozenset(theme.event_types) & types or frozenset(theme.event_types),
                            chosen,
                            state.atomic,
                        )
                        for name, (rows, found) in listing.items()
                    }
                    for theme in themes
                },
                must_tell=matched["campaigns"],
            )
        placements = {
            name: Placement(
                periods={item.id: item.period for item in rows},
                keys=found.keys,
                replayed={item.id: item.replayed for item in rows},
            )
            for name, (rows, found) in counted.items()
        }
        if "crowding" in views:
            document["views"]["crowding"] = crowding_view(
                index, tables, result, baseline, placements, matched["campaigns"], types=types, chosen=chosen
            )
        if "narrative" in views:
            document["views"]["narrative"] = narrative_view(index, tables, result, placements, matched["campaigns"])
        if "smells" in views:
            document["views"]["smells"] = _smells_view(
                index, tables, state.campaigns, result, baseline, counted, tiers_by_campaign, matched, must_tell, types
            )
    if "names" in views:
        document["views"]["names"] = names_view(index, tables, state.campaigns, _items(names))
    if "nation-field" in views:
        if nations is None or field is None:
            raise ViewError("the nation-field view needs the saves' nation values")
        try:
            document["views"]["nation-field"] = nation_field_view(
                index, tables, nations, state.campaigns, _items(names), field
            )
        except NationFieldError as error:
            raise ViewError(str(error)) from error
    if "events" in views:
        document["views"]["events"] = _events_view(
            index, tables, state, result, baseline, listing, types, chosen, concerns, frozenset(tiers), words
        )
    if "deciders" in views:
        document["views"]["deciders"] = {
            "types": _deciders_view(index, tables, state.campaigns, result, baseline, types)
        }
    if "distribution" in views:
        document["views"]["distribution"] = distribution_view(
            index,
            tables,
            drafts,
            state,
            non_standard=non_standard or {},
            include_non_standard=include_non_standard,
        )
    if "novelty" in views:
        document["views"]["novelty"] = novelty_view(index, tables, state, result, baseline)
    if "place" in views:
        document["views"]["place"] = place_view(index, tables, state, result, baseline)
    return document


def _smells_view(
    index: Mapping[str, Any],
    tables: Tables,
    campaigns: Sequence[str],
    result: Replay,
    baseline: Replay,
    counted: Mapping[str, tuple[_Counted, CampaignPeriods]],
    tiers: Mapping[str, tuple[list[tuple[str, str] | None], list[tuple[str, str] | None]]],
    matched: Mapping[str, Any],
    must_tell: MustTellInputs,
    types: frozenset[str],
) -> dict[str, Any]:
    """The smells view at the replayed state, raised and cleared against the code's unless the two are one; the
    code's must-tell reading is matched afresh, as the must-tell view reads only the replayed state in full."""

    def readings(replayed: Replay, read: Mapping[str, Any], at: int) -> dict[str, Reading]:
        return {
            name: Reading(
                placed={row["id"]: tier for row, tier in zip(tables[name], tiers[name][at], strict=True)},
                events={event["id"]: event for event in replayed["campaigns"][name]["events"]},
                must_tell=read["campaigns"][name],
                deciding=_atomic_deciders(tables[name], tiers[name][at], replayed["campaigns"][name]),
            )
            for name in campaigns
        }

    now = readings(result, matched, 0)
    then = None
    if baseline is not result:
        coded = {name: (pair[1], pair[1]) for name, pair in tiers.items()}
        then = readings(baseline, must_tell_view(index, tables, baseline, baseline, campaigns, must_tell, coded), 1)
    placements = {
        name: SmellPlacement(
            periods={item.id: item.period for item in rows}, keys=found.keys, low_resolution=found.low_resolution
        )
        for name, (rows, found) in counted.items()
    }
    return smells_view(tables, placements, now, then, types=types)


class _Placed(NamedTuple):
    """A row's type, its period, its level and tier at the replayed state and at the code's, and whether it is a
    narrative row."""

    id: str
    type: str
    period: str
    replayed: tuple[str, str] | None
    coded: tuple[str, str] | None
    narrative: bool


_Counted = list[_Placed]


def _counted(
    index: Mapping[str, Any],
    rows: Sequence[Mapping[str, Any]],
    result: Replay,
    baseline: Replay,
    name: str,
    found: CampaignPeriods,
) -> tuple[_Counted, CampaignPeriods]:
    now = row_tiers(index, rows, result["campaigns"][name])
    then = now if baseline is result else row_tiers(index, rows, baseline["campaigns"][name])
    placed: _Counted = [
        _Placed(row["id"], row["type"], found.of_row(row), replayed, coded, row["tier"] == "narrative")
        for row, replayed, coded in zip(rows, now, then, strict=True)
    ]
    return placed, found


def _narrative(rows: _Counted) -> _Counted:
    """The narrative rows of ``rows``: what the listing views count unless the atomic rows are asked for."""
    return [item for item in rows if item.narrative]


def _atomic_types(tables: Tables, state: ReplayState) -> list[str]:
    """The filtered types no narrative row has, which a view listing narrative rows only leaves empty; none when the
    atomic rows are asked for."""
    if state.atomic:
        return []
    narrative = {row["type"] for rows in tables.values() for row in rows if row["tier"] == "narrative"}
    return [event_type for event_type in sorted(state.types) if event_type not in narrative]


def _grid(rows: _Counted) -> tuple[Grid, Cell]:
    now: Counter[tuple[str, str]] = Counter()
    then: Counter[tuple[str, str]] = Counter()
    for item in rows:
        if item.replayed is not None:
            now[item.replayed] += 1
        if item.coded is not None:
            then[item.coded] += 1
    grid: Grid = {}
    for level in reversed(LEVELS):
        cells = {
            tier: {"replay": now[level, tier], "code": then[level, tier]}
            for tier in TIERS
            if now[level, tier] or then[level, tier]
        }
        if cells:
            grid[level] = cells
    top = {
        "replay": sum(now[level, "top-level"] for level in LEVELS),
        "code": sum(then[level, "top-level"] for level in LEVELS),
    }
    return grid, top


def _period_view(
    table: Sequence[Mapping[str, Any]],
    rows: _Counted,
    found: CampaignPeriods,
    types: frozenset[str],
    chosen: frozenset[str],
    atomic: bool,
) -> dict[str, Any]:
    kept = [item for item in rows if not types or item.type in types]
    _, top = _grid(kept)
    printed = []
    for key in found.keys:
        if chosen and key not in chosen:
            continue
        grid, own = _grid([item for item in kept if item.period == key])
        printed.append({"key": key, "low_resolution": found.low_resolution.get(key), "top_level": own, "grid": grid})
    return {
        "period": found.period,
        "basis": "requested" if found.requested else "campaign_span",
        "span_days": found.span_days,
        "coarsened": list(found.coarsened),
        "rows": sum(
            1 for row in table if (atomic or row["tier"] == "narrative") and (not types or row["type"] in types)
        ),
        "top_level": top,
        "periods": printed,
    }


def _tiers_view(
    counted: Mapping[str, tuple[_Counted, CampaignPeriods]], types: frozenset[str], chosen: frozenset[str]
) -> dict[str, Any]:
    by_type: dict[str, dict[str, dict[str, _Counted]]] = {}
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
        grid, top = _grid([item for keys in campaigns.values() for items in keys.values() for item in items])
        found[event_type] = {
            "top_level": top,
            "grid": grid,
            "campaigns": {
                name: {key: _grid(items)[0] for key, items in keys.items()} for name, keys in campaigns.items()
            },
        }
    return found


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


def _deciders_view(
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


def _atomic_deciders(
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


class _Named(NamedTuple):
    """Resolves a row id to a name and, outside the printed period, a date."""

    labels: Mapping[str, str]
    periods: Mapping[str, str]
    dates: Mapping[str, str | None]

    def ref(self, identifier: str, period: str) -> dict[str, Any]:
        entry: dict[str, Any] = {"id": identifier, "label": self.labels.get(identifier, identifier)}
        if self.periods.get(identifier, period) != period:
            entry["at"] = self.dates.get(identifier)
        return entry


def _decided(
    index: Mapping[str, Any], state: ReplayState, row: Mapping[str, Any], by: str, named: _Named, period: str
) -> dict[str, Any]:
    """What set the row's level: a cited event, a context rule that names trivial, its own share (with its scaling
    and shares) or, with nothing to scale, its base level."""
    if by != row["id"]:
        return {"kind": "cited", **named.ref(by, period)}
    if row["rule"] is not None and (decided_outright(True, int(row["base"])) or not row["shares"]):
        return {"kind": "rule", "rule": row["rule"]}
    if not row["shares"]:
        return {"kind": "base"}
    scaling = type_scaling(index, state, row["type"])
    found: dict[str, Any] = {"kind": "share", "scaling": scaling, "shares": row["shares"]}
    if scaling is not None and scaling in state.rises:
        found["rise"] = state.rises[scaling]
        found["drop"] = state.drops.get(scaling)
    return found


def _events_view(
    index: Mapping[str, Any],
    tables: Tables,
    state: ReplayState,
    result: Replay,
    baseline: Replay,
    counted: Mapping[str, tuple[_Counted, CampaignPeriods]],
    types: frozenset[str],
    chosen: frozenset[str],
    concerns: Sequence[str] = (),
    tiers: frozenset[str] = frozenset({"top-level"}),
    words: Sequence[str] = (),
) -> dict[str, Any]:
    """The events in one of ``tiers`` at the replayed or the code's state, per campaign and period, each with its
    tier at both and what set its level; the reason of every type listed. With ``concerns``, only the events that
    concern every name under the role rule; ``ViewError`` for a name no campaign has. With ``words``, only those whose
    label or an entity's name holds one."""
    tried = replace(state, types=(), focus=None)
    campaigns: dict[str, Any] = {}
    listed: set[str] = set()
    wanted = _concern_ids(index, tables, list(counted), _items(concerns))
    for name, (placed, found) in counted.items():
        rows = {row["id"]: row for row in tables[name]}
        named = _Named(
            {identifier: row["label"] for identifier, row in rows.items()},
            {item.id: item.period for item in placed},
            {identifier: event_date(row) for identifier, row in rows.items()},
        )
        now = {event["id"]: event for event in result["campaigns"][name]["events"]}
        then = {event["id"]: event for event in baseline["campaigns"][name]["events"]}
        members = {member["id"]: member for member in result["campaigns"][name]["members"]}
        printed: dict[str, list[dict[str, Any]]] = {}
        for item in placed:
            tier = {
                "replay": item.replayed[1] if item.replayed else None,
                "code": item.coded[1] if item.coded else None,
            }
            if not set(tier.values()) & tiers or (types and item.type not in types):
                continue
            if chosen and item.period not in chosen:
                continue
            row, event = rows[item.id], now[item.id]
            if wanted is not None and not links(row, wanted[name]):
                continue
            if words and not text_matches(row, words):
                continue
            group = members.get(item.id)
            kept = [named.ref(each, item.period) for each in (group["kept"] if group else ())]
            lost = [named.ref(each, item.period) for each in (group["lost"] if group else ())]
            listed.add(item.type)
            printed.setdefault(item.period, []).append(
                {
                    **named.ref(item.id, item.period),
                    "date": event_date(row),
                    "type": item.type,
                    "level": event["level"],
                    "code_level": then[item.id]["level"],
                    "tier": tier,
                    "score": event["score"],
                    "decided_by": _decided(index, tried, row, event["decided_by"], named, item.period),
                    "members": {"kept": kept, "lost": lost},
                    "cited": len(row["cited"]),
                }
            )
        for entries in printed.values():
            entries.sort(key=lambda entry: (-entry["score"], entry["id"]))
        campaigns[name] = {
            "period": found.period,
            "periods": [{"key": key, "events": printed[key]} for key in found.keys if key in printed],
        }
    return {
        "tiers": [tier for tier in TIERS if tier in tiers],
        "reasons": {event_type: _reason(index, event_type) for event_type in sorted(listed)},
        "campaigns": campaigns,
    }


def _words(values: Sequence[str]) -> list[str]:
    """The words of ``--text``: comma-separated and repeatable; ``ViewError`` for an empty one."""
    words: list[str] = []
    for value in values:
        for word in value.split(","):
            if not word.strip():
                raise ViewError("--text needs a word; an empty one matches nothing")
            words.append(word.strip())
    return words


def text_matches(row: Mapping[str, Any], words: Sequence[str]) -> bool:
    """Whether any of ``words`` occurs, in any case, in the row's label or the name of any of its entities."""
    haystacks = [row["label"], *(ref["name"] for ref in row["entities"] if ref["name"])]
    return any(word.casefold() in haystack.casefold() for word in words for haystack in haystacks)


def _concern_ids(
    index: Mapping[str, Any], tables: Tables, campaigns: Sequence[str], concerns: Sequence[str]
) -> dict[str, list[frozenset[str]]] | None:
    """Per campaign, the entities each of ``concerns`` ever stood for, by the names view's resolver; ``None`` without
    concerns. A campaign that has no entity of a name keeps none of the events. ``ViewError`` for a name no campaign
    has."""
    if not concerns:
        return None
    found: dict[str, list[frozenset[str]]] = {}
    for campaign in campaigns:
        resolver = CampaignNames.of(tables[campaign], index["names"].get(campaign, {}))
        found[campaign] = [
            frozenset(entity for entity, exact in resolver.lookup(concern) if exact) for concern in concerns
        ]
    for at, concern in enumerate(concerns):
        if not any(ids[at] for ids in found.values()):
            raise ViewError(f"no nation or faction is ever named {concern!r}")
    return found


def _reason(index: Mapping[str, Any], event_type: str) -> dict[str, Any]:
    """The type's principle, what applies it and its status, as ``replayed_reason`` reads them from the index."""
    reason = replayed_reason(index, event_type)
    return {
        "principle": reason["principle"],
        "because": reason["because"],
        "status": reason["status"],
        "text": reason_text(index, event_type),
    }


# --- Text ------------------------------------------------------------------------------------------------------


def _grouped(view: Mapping[str, Any]) -> dict[str, Any]:
    """The blind-spots view with each campaign that has a list carrying its blocks nested by type, then party."""
    campaigns = {
        name: (
            {**campaign, "grouped": {block: group_blind_spots(campaign[block]) for block in ("within", "past")}}
            if campaign["list"]
            else campaign
        )
        for name, campaign in view["campaigns"].items()
    }
    return {**view, "campaigns": campaigns}


def render_views(document: Mapping[str, Any], *, one_line: bool = False) -> str:
    """The views as plain text: a state line, then each view's headlines and grids. Every count prints as ``N``,
    or ``N +d`` / ``N -d`` where it differs from the code's state. ``one_line`` prints the events view as one
    uncut line per event."""
    state = "the code's state" if document["code_state"] else f"#{document['hash']} (delta against the code's state)"
    lines = [f"state  {state}"]
    lines += [
        f"{event_type} is atomic: its rows are listed with --include-atomic, and what it decides in --view deciders"
        for event_type in document.get("atomic_types", ())
    ]
    views = document["views"]
    if "period" in views:
        for name, campaign in views["period"]["campaigns"].items():
            lines += ["", *_period_text(name, campaign)]
    if "tiers" in views:
        lines += ["", *_tiers_text(views["tiers"]["types"], document["periods"])]
    if "must-tell" in views:
        lines += ["", *render_must_tell(views["must-tell"], document["code_state"])]
    if "blind-spots" in views:
        lines += ["", *render_blind_spots(views["blind-spots"])]
    if "names" in views:
        lines += ["", *render_names(views["names"])]
    if "nation-field" in views:
        lines += ["", *render_nation_field(views["nation-field"])]
    if "theme" in views:
        lines += ["", *render_theme(views["theme"], document["code_state"])]
    if "crowding" in views:
        lines += ["", *render_crowding(views["crowding"], document["code_state"])]
    if "smells" in views:
        lines += ["", *render_smells(views["smells"], document["code_state"])]
    if "events" in views:
        lines += ["", *_events_text(views["events"], one_line)]
    if "deciders" in views:
        lines += ["", *_deciders_text(views["deciders"]["types"])]
    if "distribution" in views:
        lines += ["", *render_distribution(views["distribution"])]
    if "novelty" in views:
        lines += ["", *render_novelty(views["novelty"])]
    if "place" in views:
        lines += ["", *render_place(views["place"])]
    if "narrative" in views:
        lines += ["", *render_narrative(views["narrative"])]
    return "\n".join(lines) + "\n"


def _period_text(name: str, campaign: Mapping[str, Any]) -> list[str]:
    years = campaign["span_days"] / 365.25
    basis = "--period" if campaign["basis"] == "requested" else f"span {years:.1f} years, default"
    if campaign["coarsened"]:
        basis += f"; coarsened, saves too sparse: {', '.join(campaign['coarsened'])}"
    lines = [
        f"period view - {name} - by {campaign['period']} ({basis})",
        f"campaign  top-level {_cell(campaign['top_level'])} - rows {campaign['rows']}",
    ]
    for entry in campaign["periods"]:
        headline = f"{entry['key']}   top-level {_cell(entry['top_level'])}"
        if entry["low_resolution"] is not None:
            headline += f"   low resolution: saves {entry['low_resolution']} days apart, no density conclusion"
        lines += ["", headline, *_grid_text(entry["grid"])]
    return lines


def _tiers_text(types: Mapping[str, Any], periods: Sequence[str]) -> list[str]:
    scope = f"periods {', '.join(periods)}" if periods else "every period"
    lines = [f"tiers view - every enabled campaign - {scope}"]
    if not types:
        return [*lines, "", "no events"]
    for event_type, entry in types.items():
        lines += ["", f"{event_type}   top-level {_cell(entry['top_level'])}", *_grid_text(entry["grid"])]
    return lines


def _events_text(view: Mapping[str, Any], one_line: bool = False) -> list[str]:
    lines = [f"events view - the {', '.join(view['tiers'])} events"]
    if not view["reasons"]:
        return [*lines, "", "no events"]
    if one_line:
        for name, campaign in view["campaigns"].items():
            for entry in campaign["periods"]:
                lines += ["", f"{name} - {entry['key']} - {len(entry['events'])} events"]
                lines += [f"  {_event_line(event)}" for event in entry["events"]]
        return lines
    lines += ["", "reasons"]
    lines += [f"  {event_type}   {reason['text']}" for event_type, reason in view["reasons"].items()]
    for name, campaign in view["campaigns"].items():
        for entry in campaign["periods"]:
            events = entry["events"]
            lines += ["", f"{name} - {entry['key']} - {len(events)} events"]
            for event in events[:EVENTS_CAP]:
                lines += _event_text(event)
            if len(events) > EVENTS_CAP:
                lines.append(f"  ... {len(events) - EVENTS_CAP} more cut; --format json lists all")
    return lines


def _deciders_text(types: Mapping[str, Any]) -> list[str]:
    lines = ["deciders view - the events the tiers view counts and the events members cite, every period"]
    if not types:
        return [*lines, "", "no events"]
    for event_type, entry in types.items():
        lines += ["", event_type, f"  {'campaign':24}{'own':>10}{'as evidence':>14}   its events by deciding kind"]
        for name, counts in entry["campaigns"].items():
            deciders = ", ".join(f"{decider} {_cell(cell)}" for decider, cell in counts["by_decider"].items())
            lines.append(
                f"  {name:24}{_cell(counts['own']):>10}{_cell(counts['cited']):>14}   {deciders or '-'}".rstrip()
            )
    return lines


def _event_line(event: Mapping[str, Any]) -> str:
    level = _LEVEL_NAMES.get(event["level"], event["level"])
    date = f" @{event['date']}" if event["date"] else ""
    return f"{event['label']}{date} - {event['type']} - {level} - {_tier_text(event)} - score {event['score']}"


def _tier_text(event: Mapping[str, Any]) -> str:
    """The event's tier at the replayed state, and at the code's where that differs; ``none`` where a state does not
    count the row."""
    replay, code = event["tier"]["replay"] or "none", event["tier"]["code"] or "none"
    return replay if replay == code else f"{replay} (code: {code})"


def _event_text(event: Mapping[str, Any]) -> list[str]:
    level = _LEVEL_NAMES.get(event["level"], event["level"])
    if event["code_level"] != event["level"]:
        level += f" (code: {_LEVEL_NAMES.get(event['code_level'], event['code_level'])})"
    lines = [
        f"  {event['label']}{_at(event)}",
        f"    {event['type']} - {level} - {_tier_text(event)} - score {event['score']} - cited {event['cited']}",
        f"    decided by {_decided_text(event['decided_by'])}",
    ]
    members = event["members"]
    if members["kept"] or members["lost"]:
        names = [f"{item['label']}{_at(item)}" for item in members["kept"][:MEMBERS_SHOWN]]
        rest = len(members["kept"]) - MEMBERS_SHOWN
        digest = f"{len(members['kept'])} members: {', '.join(names)}" + (f", +{rest} more" if rest > 0 else "")
        if members["lost"]:
            digest += f"; lost {len(members['lost'])}"
        lines.append(f"    {digest}")
    return lines


def _at(entry: Mapping[str, Any]) -> str:
    return f" @{entry['at']}" if entry.get("at") else ""


def _decided_text(decided: Mapping[str, Any]) -> str:
    if decided["kind"] == "cited":
        return f"cited event {decided['label']}{_at(decided)}"
    if decided["kind"] == "rule":
        return f"context rule {decided['rule']}"
    if decided["kind"] == "base":
        return "its base level"
    shares = ", ".join(f"{item['measure']} {item['share']:.3g}" for item in decided["shares"])
    scaling = decided["scaling"]
    text = f"own share {shares}" + ("" if scaling is None else f" on scaling {scaling}")
    if "rise" in decided:
        drop = "" if decided["drop"] is None else f", drop {decided['drop']:.3g}"
        text += f" (rise {decided['rise']:.3g}{drop})"
    return text


def _grid_text(grid: Grid) -> list[str]:
    if not grid:
        return ["  no events"]
    lines = ["  " + " " * 10 + "".join(f"{tier:>{_WIDTH}}" for tier in TIERS)]
    for level, cells in grid.items():
        values = [_cell(cells.get(tier, {"replay": 0, "code": 0})) for tier in TIERS]
        lines.append("  " + f"{_LEVEL_NAMES.get(level, level):10}" + "".join(f"{value:>{_WIDTH}}" for value in values))
    return lines


def _cell(cell: Cell) -> str:
    change = cell["replay"] - cell["code"]
    return str(cell["replay"]) if not change else f"{cell['replay']} {change:+d}"
