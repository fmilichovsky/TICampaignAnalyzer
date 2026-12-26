"""The package-shape views of the calibration report: count grids of the narrator package at a calibration state,
each count against the code's state. Periods are the report's own counting grid (``periods.py``); the tier rule is on
``row_tiers``, and what both mean to a reader on the command page (``benchmark calibrate report``, Views). Each view
is built and printed by its own module; this one assembles them."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from dataclasses import field as dataclass_field
from functools import cached_property
from typing import Any, Final

from tinarrative.benchmarking.calibration.counting import TIERS, items_of
from tinarrative.benchmarking.calibration.counting import ViewError as ViewError
from tinarrative.benchmarking.calibration.coverage import Tables
from tinarrative.benchmarking.calibration.deciders_view import DECIDERS
from tinarrative.benchmarking.calibration.declaration import Declaration, Given, Printing, Shared
from tinarrative.benchmarking.calibration.declaration import Sources as Sources
from tinarrative.benchmarking.calibration.distribution import DISTRIBUTION
from tinarrative.benchmarking.calibration.events_view import EVENTS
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
from tinarrative.benchmarking.calibration.replay import SCHEMA_VERSION
from tinarrative.benchmarking.calibration.state import CalibrationState
from tinarrative.benchmarking.calibration.theme_view import THEME
from tinarrative.benchmarking.calibration.themes import Theme, select_themes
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
"""The views that count events per period; ``--in-period`` filters these."""
ATOMIC_VIEWS: Final = tuple(declaration.name for declaration in TABLE if declaration.traits.atomic)
"""The views that list the atomic and reconstructed rows when asked (``--include-atomic``); the others list narrative
events only or show atomic kinds always."""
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


def refuse_type_filter(views: Sequence[str], state: CalibrationState) -> None:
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


def themed_state(state: CalibrationState, themes: Sequence[Theme], tables: Tables) -> CalibrationState:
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


@dataclass(frozen=True)
class Flags:
    """The raw values of the view flags of ``benchmark calibrate report``, as the command line gives them."""

    views: Sequence[str] = ()
    period: str | None = None
    periods: Sequence[str] = ()
    themes: Sequence[str] = ()
    names: Sequence[str] = ()
    concerns: Sequence[str] = ()
    entry: str | None = None
    tiers: Sequence[str] = ()
    field: str | None = None
    text: Sequence[str] = ()
    group: bool = False
    include_non_standard: bool = False
    include_atomic: bool = False
    one_line: bool = False


@dataclass(frozen=True)
class Request:
    """What to build: ``views`` at ``state`` against the code's state on the same campaigns and types, each with
    the options it takes of ``given``. The document step trusts it; ``parse_request`` builds a checked one from the
    flags, and a caller that knows its views are valid builds one directly.

    ``period`` is the period length the periods are cut by; ``periods`` the period keys printed (a campaign's
    headline still counts its full window). ``sources`` is what views read besides the table.
    """

    index: Mapping[str, Any]
    tables: Tables
    drafts: Tables | None
    state: CalibrationState
    views: tuple[str, ...]
    sources: Sources = dataclass_field(default_factory=Sources)
    given: Given = Given()
    period: str | None = None
    periods: tuple[str, ...] = ()
    settings: SpanSettings | None = None

    @cached_property
    def chosen(self) -> tuple[Declaration[Any], ...]:
        """The declarations of ``views``, in print order."""
        return tuple(declaration for declaration in TABLE if declaration.name in self.views)

    @cached_property
    def options(self) -> dict[str, Any]:
        """Each chosen view's options; ``ViewError`` when one lacks what it requires."""
        return {declaration.name: declaration.options(self.given) for declaration in self.chosen}

    @cached_property
    def shared(self) -> Shared:
        """What the chosen views read, each part computed on first use."""
        return Shared(
            self.index,
            self.tables,
            self.drafts,
            self.state,
            period=self.period,
            settings=self.settings,
            chosen=frozenset(self.periods),
            sources=self.sources,
        )


def parse_request(
    flags: Flags,
    index: Mapping[str, Any],
    tables: Tables,
    drafts: Tables | None,
    state: CalibrationState,
    *,
    sources: Sources | None = None,
    settings: SpanSettings | None = None,
) -> Request:
    """The checked request of ``flags`` at ``state``. The views and tiers are parsed; the themes of ``--theme`` filter
    the state (``themed_state``) and ``--include-atomic`` asks it for the atomic rows. The request's state is what
    the readout replays when no view is asked for.

    ``ViewError`` for an unknown or repeated view, tier or period key; a type filter beside a view that reads every
    type; ``--include-atomic`` beside a view that does not take it; a period flag or a view flag without a view that
    reads it; and a view without what it requires. ``ThemesError`` for an unknown or repeated theme.
    """
    sources = sources or Sources()
    views = parse_views(flags.views)
    themes = select_themes(sources.themes, chosen) if (chosen := items_of(flags.themes)) else ()
    if themes:
        state = themed_state(state, themes, tables)
    refuse_type_filter(views, state)
    keys = tuple(items_of(flags.periods))
    if not views and (flags.period is not None or keys):
        raise ViewError("--period and --in-period choose the periods of a --view")
    if flags.include_atomic:
        refuse_atomic(views)
        state = replace(state, atomic=True)
    given = Given(
        themes=themes,
        names=flags.names,
        concerns=flags.concerns,
        entry=flags.entry,
        tiers=parse_tiers(flags.tiers),
        field=flags.field,
        text=flags.text,
        group=flags.group,
        include_non_standard=flags.include_non_standard,
        one_line=flags.one_line,
    )
    request = Request(
        index,
        tables,
        drafts,
        state,
        views,
        sources=sources,
        given=given,
        period=flags.period,
        periods=keys,
        settings=settings,
    )
    for flag in given.flags():
        if not any(flag in declaration.owns for declaration in request.chosen):
            owners = [declaration.name for declaration in TABLE if flag in declaration.owns]
            raise ViewError(f"{flag} belongs to the {_names(owners)} view{'s' if len(owners) > 1 else ''}")
    request.options  # noqa: B018 - a view's own refusals
    if keys:
        if not any(declaration.traits.per_period for declaration in request.chosen):
            raise ViewError(f"--in-period filters the {_names(PERIOD_VIEWS)} views; the other views have no periods")
        known = {key for _, found in request.shared.counted.values() for key in found.keys}
        unknown = [key for key in keys if key not in known]
        if unknown:
            raise ViewError(
                f"unknown period(s): {', '.join(unknown)} (known: {', '.join(sorted(known, key=period_bounds))})"
            )
    return request


def document(request: Request, *, state_hash: str = "") -> dict[str, Any]:
    """The JSON document of the request's views; ``state_hash`` is the state's hash it echoes."""
    shared = request.shared
    return {
        "schema_version": SCHEMA_VERSION,
        "key": request.index["key"],
        "hash": state_hash,
        "code_state": shared.code_state,
        "state": shared.result["state"],
        "periods": list(request.periods),
        "atomic_types": (
            _atomic_types(request.tables, request.state)
            if any(declaration.traits.atomic for declaration in request.chosen)
            else []
        ),
        "views": {
            declaration.name: declaration.build(shared, request.options[declaration.name])
            for declaration in request.chosen
        },
    }


def _atomic_types(tables: Tables, state: CalibrationState) -> list[str]:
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
