"""The package-shape views of the calibration report: count grids of the narrator package at a calibration state,
each count against the code's state. Periods are the report's own counting grid (``periods.py``); the tier rule is on
``row_tiers``, and what both mean to a reader on the command page (``benchmark calibrate report``, Views). Each view
is built and printed by its own module; this one assembles them."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any, Final

from tinarrative.benchmarking.calibration.counting import (
    TIERS,
    CampaignPeriods,
    Counted,
    campaign_periods,
    count_campaign,
    items_of,
    narrative_rows,
    row_tiers,
)
from tinarrative.benchmarking.calibration.counting import ViewError as ViewError
from tinarrative.benchmarking.calibration.coverage import Tables
from tinarrative.benchmarking.calibration.crowding import (
    Placement,
    crowding_view,
    narrative_view,
    render_crowding,
    render_narrative,
)
from tinarrative.benchmarking.calibration.deciders_view import atomic_deciders, deciders_view, render_deciders
from tinarrative.benchmarking.calibration.distribution import distribution_view, render_distribution
from tinarrative.benchmarking.calibration.events_view import events_view, reason_of, render_events, words_of
from tinarrative.benchmarking.calibration.must_tell import (
    MustTellInputs,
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
from tinarrative.benchmarking.calibration.period_view import period_view, render_period
from tinarrative.benchmarking.calibration.periods import SpanSettings, period_bounds
from tinarrative.benchmarking.calibration.place_view import place_view, render_place
from tinarrative.benchmarking.calibration.replay import (
    SCHEMA_VERSION,
    Replay,
    ReplayState,
    default_state,
    replay,
)
from tinarrative.benchmarking.calibration.smells import Placement as SmellPlacement
from tinarrative.benchmarking.calibration.smells import Reading, render_smells, smells_view
from tinarrative.benchmarking.calibration.theme_view import render_theme, theme_view
from tinarrative.benchmarking.calibration.themes import Theme
from tinarrative.benchmarking.calibration.tiers_view import render_tiers, tiers_view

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
TIER_FLAGS: Final = {tier.replace(" ", "-"): tier for tier in TIERS}
"""Each tier by its ``--tier`` spelling, a hyphen for a space."""


def parse_views(values: Sequence[str]) -> tuple[str, ...]:
    """The views of comma-separated, repeatable ``--view`` values, in ``VIEWS`` order; ``ViewError`` for an unknown
    or repeated one."""
    names = items_of(values)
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
    names = items_of(values)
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
    words = words_of(text)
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
    keys = items_of(periods)
    counted = {
        name: count_campaign(
            index, tables[name], result, baseline, name, campaign_periods(tables[name], period, settings)
        )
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
    listing = (
        counted if state.atomic else {name: (narrative_rows(rows), found) for name, (rows, found) in counted.items()}
    )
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
                name: period_view(tables[name], rows, found, types, chosen, state.atomic)
                for name, (rows, found) in listing.items()
            }
        }
    if "tiers" in views:
        document["views"]["tiers"] = {"types": tiers_view(listing, types, chosen)}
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
                    event_type: reason_of(index, event_type) for theme in themes for event_type in theme.event_types
                },
                periods={
                    theme.name: {
                        name: period_view(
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
        document["views"]["names"] = names_view(index, tables, state.campaigns, items_of(names))
    if "nation-field" in views:
        if nations is None or field is None:
            raise ViewError("the nation-field view needs the saves' nation values")
        try:
            document["views"]["nation-field"] = nation_field_view(
                index, tables, nations, state.campaigns, items_of(names), field
            )
        except NationFieldError as error:
            raise ViewError(str(error)) from error
    if "events" in views:
        document["views"]["events"] = events_view(
            index, tables, state, result, baseline, listing, types, chosen, concerns, frozenset(tiers), words
        )
    if "deciders" in views:
        document["views"]["deciders"] = {
            "types": deciders_view(index, tables, state.campaigns, result, baseline, types)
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
    counted: Mapping[str, tuple[Counted, CampaignPeriods]],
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
                deciding=atomic_deciders(tables[name], tiers[name][at], replayed["campaigns"][name]),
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


def _atomic_types(tables: Tables, state: ReplayState) -> list[str]:
    """The filtered types no narrative row has, which a view listing narrative rows only leaves empty; none when the
    atomic rows are asked for."""
    if state.atomic:
        return []
    narrative = {row["type"] for rows in tables.values() for row in rows if row["tier"] == "narrative"}
    return [event_type for event_type in sorted(state.types) if event_type not in narrative]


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
            lines += ["", *render_period(name, campaign)]
    if "tiers" in views:
        lines += ["", *render_tiers(views["tiers"]["types"], document["periods"])]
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
        lines += ["", *render_events(views["events"], one_line)]
    if "deciders" in views:
        lines += ["", *render_deciders(views["deciders"]["types"])]
    if "distribution" in views:
        lines += ["", *render_distribution(views["distribution"])]
    if "novelty" in views:
        lines += ["", *render_novelty(views["novelty"])]
    if "place" in views:
        lines += ["", *render_place(views["place"])]
    if "narrative" in views:
        lines += ["", *render_narrative(views["narrative"])]
    return "\n".join(lines) + "\n"
