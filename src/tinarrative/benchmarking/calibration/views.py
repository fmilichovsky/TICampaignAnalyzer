"""The package-shape views of the calibration report: count grids of the narrator package at a calibration state,
each count against the code's state. Periods are the report's own counting grid (``periods.py``); the tier rule is on
``row_tiers``, and what both mean to a reader on the command page (``benchmark calibrate report``, Views). Each view
is built and printed by its own module; this one assembles them."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any, Final

from tinarrative.benchmarking.calibration.counting import TIERS, items_of
from tinarrative.benchmarking.calibration.counting import ViewError as ViewError
from tinarrative.benchmarking.calibration.coverage import Tables
from tinarrative.benchmarking.calibration.deciders_view import DECIDERS
from tinarrative.benchmarking.calibration.declaration import Declaration, Given, NationSaves, Printing, Shared
from tinarrative.benchmarking.calibration.distribution import DISTRIBUTION
from tinarrative.benchmarking.calibration.events_view import EVENTS
from tinarrative.benchmarking.calibration.must_tell import MustTellInputs
from tinarrative.benchmarking.calibration.must_tell_views import (
    BLIND_SPOTS,
    CROWDING,
    MUST_TELL,
    NAMES,
    NARRATIVE,
    SMELLS,
)
from tinarrative.benchmarking.calibration.nation_field_view import NATION_FIELD
from tinarrative.benchmarking.calibration.novelty_view import NOVELTY
from tinarrative.benchmarking.calibration.period_view import PERIOD
from tinarrative.benchmarking.calibration.periods import SpanSettings, period_bounds
from tinarrative.benchmarking.calibration.place_view import PLACE
from tinarrative.benchmarking.calibration.replay import SCHEMA_VERSION, ReplayState
from tinarrative.benchmarking.calibration.theme_view import THEME
from tinarrative.benchmarking.calibration.themes import Theme
from tinarrative.benchmarking.calibration.tiers_view import TIERS_VIEW

TABLE: Final[tuple[Declaration[Any], ...]] = (
    PERIOD,
    TIERS_VIEW,
    MUST_TELL,
    BLIND_SPOTS,
    NAMES,
    NATION_FIELD,
    THEME,
    CROWDING,
    SMELLS,
    EVENTS,
    DECIDERS,
    DISTRIBUTION,
    NOVELTY,
    PLACE,
    NARRATIVE,
)
"""Every view, in the order they print. Adding a view is declaring it in its module and listing it here."""
VIEWS: Final = tuple(declaration.name for declaration in TABLE)
"""The views ``--view`` takes, in the order they print."""
PERIOD_VIEWS: Final = tuple(declaration.name for declaration in TABLE if declaration.traits.per_period)
"""The views that count events per period; ``--periods`` filters these."""
ATOMIC_VIEWS: Final = tuple(declaration.name for declaration in TABLE if declaration.traits.atomic)
"""The views that list the atomic and reconstructed rows when asked (``--include-atomic``); the others list narrative
events only or show atomic kinds always."""
MUST_TELL_VIEWS: Final = tuple(declaration.name for declaration in TABLE if declaration.traits.must_tell)
"""The views that read the must-tell lists."""
UNTYPED_VIEWS: Final = tuple(declaration.name for declaration in TABLE if declaration.traits.untyped)
"""The views that read every event type: a type filter (``--type``, ``--theme``) is refused with them."""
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
    return views[0] if len(views) == 1 else f"{', '.join(views[:-1])} and {views[-1]}"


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
    """The JSON document of ``views`` at ``state`` against the code's state on the same campaigns and types: each
    view of ``TABLE`` asked for, built from the options it takes of the values given.

    A view flag's value given without a view that owns it is a ``ViewError``, and so is a view without what it needs.
    ``periods`` (comma-separated, repeatable keys) filters the periods printed; a campaign's headline still counts
    its full window. ``ViewError`` for a period key no enabled campaign has, or with no view counting per period.
    ``non_standard`` is each campaign's non-standard marks from its profile; the distribution view leaves a marked
    campaign out unless ``include_non_standard``. ``must_tell`` is what the views reading the must-tell lists read
    besides the table; ``ViewError`` when one of ``MUST_TELL_VIEWS`` is asked for without it. ``themes`` are the
    themes the theme view reads, from ``--theme``; the theme filter on the other views is ``themed_state``'s, applied
    to ``state`` beforehand. ``names`` are the names the names and nation-field views look up, from ``--name``.
    ``concerns``, ``tiers`` and ``text`` are the events view's ``--concern``, ``--tier`` and ``--text``; ``entry`` the
    must-tell view's ``--entry``; ``field`` the nation-field view's ``--field`` and ``nations`` the saves' nation
    values it reads (``table.read_nation_fields``); ``group`` the blind-spots view's ``--group``.
    """
    given = Given(
        themes=themes,
        names=names,
        concerns=concerns,
        entry=entry,
        tiers=tiers,
        field=field,
        nations=nations,
        text=text,
        group=group,
        non_standard=non_standard or {},
        include_non_standard=include_non_standard,
    )
    chosen = [declaration for declaration in TABLE if declaration.name in views]
    for flag in given.flags():
        owners = [declaration.name for declaration in TABLE if flag in declaration.owns]
        if not any(flag in declaration.owns for declaration in chosen):
            raise ViewError(f"{flag} belongs to the {_names(owners)} view{'s' if len(owners) > 1 else ''}")
    options = {declaration.name: declaration.options(given) for declaration in chosen}
    keys = items_of(periods)
    if keys and not any(declaration.traits.per_period for declaration in chosen):
        raise ViewError(f"--periods filters the {_names(PERIOD_VIEWS)} views; the other views have no periods")
    if must_tell is None and any(declaration.traits.must_tell for declaration in chosen):
        raise ViewError(f"the {_names(MUST_TELL_VIEWS)} views need the must-tell lists")
    shared = Shared(
        index, tables, drafts, state, period=period, settings=settings, chosen=frozenset(keys), must_tell=must_tell
    )
    if keys:
        known = {key for _, found in shared.counted.values() for key in found.keys}
        unknown = [key for key in keys if key not in known]
        if unknown:
            raise ViewError(
                f"unknown period(s): {', '.join(unknown)} (known: {', '.join(sorted(known, key=period_bounds))})"
            )
    return {
        "schema_version": SCHEMA_VERSION,
        "key": index["key"],
        "hash": state_hash,
        "code_state": shared.code_state,
        "state": shared.result["state"],
        "periods": keys,
        "atomic_types": (
            _atomic_types(tables, state) if any(declaration.traits.atomic for declaration in chosen) else []
        ),
        "views": {declaration.name: declaration.build(shared, options[declaration.name]) for declaration in chosen},
    }


def _atomic_types(tables: Tables, state: ReplayState) -> list[str]:
    """The filtered types no narrative row has, which a view listing narrative rows only leaves empty; none when the
    atomic rows are asked for."""
    if state.atomic:
        return []
    narrative = {row["type"] for rows in tables.values() for row in rows if row["tier"] == "narrative"}
    return [event_type for event_type in sorted(state.types) if event_type not in narrative]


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
    printing = Printing(document["code_state"], document["periods"], one_line)
    for declaration in TABLE:
        if declaration.name in document["views"]:
            lines += declaration.render(document["views"][declaration.name], printing)
    return "\n".join(lines) + "\n"
