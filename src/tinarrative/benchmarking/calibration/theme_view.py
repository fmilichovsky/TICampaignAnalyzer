"""The ``theme`` view of the calibration report: per named theme, its event types with what the calibration says of
each, its events per level per period and the must-tell entries that name or match it; evaluation tooling only. The
views module assembles the inputs; what the view prints is on the command page (``benchmark calibrate report``)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from tinarrative.benchmarking.calibration.counting import ViewError
from tinarrative.benchmarking.calibration.coverage import coverage, coverage_label
from tinarrative.benchmarking.calibration.declaration import Declaration, Given, Printing, Shared, Traits
from tinarrative.benchmarking.calibration.events_view import reason_of
from tinarrative.benchmarking.calibration.must_tell import entry_text
from tinarrative.benchmarking.calibration.period_view import period_view
from tinarrative.benchmarking.calibration.state import CalibrationState, type_scaling
from tinarrative.benchmarking.calibration.table import Index, Tables
from tinarrative.benchmarking.calibration.themes import Theme

NOTE: Final = (
    "The event type list is the tool's handle on the theme, not the theme: an event of another type may belong to "
    "it, and a review may report one."
)
_LEVEL_NAMES: Final = {"campaign_defining": "defining"}


def theme_view(
    index: Index,
    tables: Tables,
    state: CalibrationState,
    themes: Sequence[Theme],
    *,
    campaigns: Sequence[str],
    reasons: Mapping[str, Mapping[str, Any]],
    periods: Mapping[str, Mapping[str, Any]],
    must_tell: Mapping[str, Any],
) -> dict[str, Any]:
    """The view's document: per theme its description, the handle note, its types and, per campaign, the period
    view of its types and its must-tell entries. ``periods`` is each campaign's period view of the theme's types
    (``theme name`` then campaign), ``must_tell`` the must-tell view's ``campaigns``, ``reasons`` each type's reason
    and ``state`` the replayed state, whose type bases and scalings the types show against the code's."""
    covered = coverage(index, tables)["types"]
    found: dict[str, Any] = {}
    for theme in themes:
        types = {
            event_type: _type(index, state, event_type, covered, tables, reasons) for event_type in theme.event_types
        }
        found[theme.name] = {
            "description": theme.description,
            "note": NOTE,
            "types": types,
            "campaigns": {
                name: {
                    "period": periods[theme.name][name],
                    "must_tell": _must_tell(must_tell[name], theme),
                }
                for name in campaigns
            },
        }
    return {"themes": found}


def _type(
    index: Index,
    state: CalibrationState,
    event_type: str,
    covered: Mapping[str, Mapping[str, Any]],
    tables: Tables,
    reasons: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    kind = index["kinds"].get(event_type)
    code_base = None if kind is None else kind["base"]
    counts = {name: 0 for name in tables}
    own = covered.get(event_type, {"campaigns": counts, "total": 0, "label": coverage_label(counts)})
    return {
        "base": state.type_bases.get(event_type, code_base),
        "code_base": code_base,
        "scaling": type_scaling(index, state, event_type),
        "code_scaling": None if kind is None else kind["scaling"],
        "reason": reasons[event_type],
        "coverage": {"campaigns": own["campaigns"], "total": own["total"], "label": own["label"]},
    }


def _must_tell(campaign: Mapping[str, Any], theme: Theme) -> dict[str, Any]:
    if not campaign["list"]:
        return {"list": False}
    own = frozenset(theme.event_types)
    entries = []
    for entry in campaign["entries"]:
        relation = _relation(entry, theme.name, own)
        if relation is not None:
            entries.append({**entry, "relation": relation})
    return {"list": True, "cutoff": campaign["cutoff"], "entries": entries}


def _relation(entry: Mapping[str, Any], theme: str, own: frozenset[str]) -> str | None:
    if entry["theme"] == theme:
        return "names"
    if entry["types"] is not None and own & set(entry["types"]):
        return "types"
    if entry["best"] is not None and entry["best"]["type"] in own:
        return "best"
    return None


# --- Text ------------------------------------------------------------------------------------------------------


def render_theme(view: Mapping[str, Any], code_state: bool) -> list[str]:
    """The view as text lines: per theme its description and types, then per campaign its levels per period and its
    must-tell entries."""
    lines = ["theme view"]
    for name, theme in view["themes"].items():
        lines += ["", f"theme {name}", f"  {' '.join(theme['description'].split())}", f"  {theme['note']}", ""]
        lines += _types_text(theme["types"])
        for campaign, entry in theme["campaigns"].items():
            lines += [
                "",
                *_period_text(name, campaign, entry["period"]),
                *_must_tell_text(entry["must_tell"], code_state),
            ]
    return lines


def _types_text(types: Mapping[str, Mapping[str, Any]]) -> list[str]:
    lines = ["  types"]
    for event_type, entry in types.items():
        base = _changed(_level(entry["base"]), _level(entry["code_base"]))
        scaling = _changed(entry["scaling"] or "no scaling", entry["code_scaling"] or "no scaling")
        coverage = entry["coverage"]
        per = ", ".join(f"{name} {count}" for name, count in coverage["campaigns"].items())
        lines += [
            f"    {event_type}   base {base} - scaling {scaling} - {coverage['label']} ({coverage['total']}: {per})",
            f"      {entry['reason']['text']}",
        ]
    return lines


def _changed(now: str, then: str) -> str:
    return now if now == then else f"{now} (code: {then})"


def _level(level: str | None) -> str:
    return "none" if level is None else _LEVEL_NAMES.get(level, level)


def _period_text(theme: str, campaign: str, period: Mapping[str, Any]) -> list[str]:
    headline = f"{theme} - {campaign} - by {period['period']} - {period['rows']} events"
    lines = [f"{headline} - top-level {_cell(period['top_level'])}"]
    for entry in period["periods"]:
        levels = _levels(entry["grid"])
        counted = ", ".join(f"{level} {count}" for level, count in levels.items()) or "no events"
        low = (
            "" if entry["low_resolution"] is None else f"   low resolution: saves {entry['low_resolution']} days apart"
        )
        lines.append(f"  {entry['key']}   top-level {_cell(entry['top_level'])}   {counted}{low}")
    return lines


def _levels(grid: Mapping[str, Mapping[str, Mapping[str, int]]]) -> dict[str, str]:
    """Each level's events over every tier, as ``N`` or ``N +d`` against the code's."""
    return {
        _level(level): _cell(
            {
                "replay": sum(cell["replay"] for cell in cells.values()),
                "code": sum(cell["code"] for cell in cells.values()),
            }
        )
        for level, cells in grid.items()
    }


def _cell(cell: Mapping[str, int]) -> str:
    change = cell["replay"] - cell["code"]
    return str(cell["replay"]) if not change else f"{cell['replay']} {change:+d}"


def _must_tell_text(found: Mapping[str, Any], code_state: bool) -> list[str]:
    if not found["list"]:
        return ["  no must-tell list; no verdicts"]
    entries = found["entries"]
    lines = ["", f"  must-tell entries naming or matching the theme: {len(entries)} (cut-off {found['cutoff']})"]
    for entry in entries:
        lines += ["", f"  [{entry['relation']}]", *entry_text(entry, code_state)]
    return lines


@dataclass(frozen=True)
class ThemeOptions:
    """The theme view's options: the themes it reads (``--theme``)."""

    themes: tuple[Theme, ...]


def _options(given: Given) -> ThemeOptions:
    if not given.themes:
        raise ViewError("the theme view needs --theme")
    return ThemeOptions(tuple(given.themes))


def _build(shared: Shared, options: ThemeOptions) -> dict[str, Any]:
    themes = options.themes
    return theme_view(
        shared.index,
        shared.tables,
        shared.tried,
        themes,
        campaigns=shared.state.campaigns,
        reasons={
            event_type: reason_of(shared.index, event_type) for theme in themes for event_type in theme.event_types
        },
        periods={
            theme.name: {
                name: period_view(
                    shared.tables[name],
                    rows,
                    found,
                    frozenset(theme.event_types) & shared.types or frozenset(theme.event_types),
                    shared.chosen,
                    shared.state.atomic,
                )
                for name, (rows, found) in shared.listing.items()
            }
            for theme in themes
        },
        must_tell=shared.reading.view["campaigns"],
    )


def _render(view: Mapping[str, Any], printing: Printing) -> list[str]:
    return ["", *render_theme(view, printing.code_state)]


THEME: Declaration[ThemeOptions] = Declaration(
    name="theme",
    traits=Traits(per_period=True, atomic=True),
    options=_options,
    build=_build,
    render=_render,
)
