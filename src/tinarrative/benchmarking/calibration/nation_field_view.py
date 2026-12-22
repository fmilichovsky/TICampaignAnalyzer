"""The nation-field view: one parsed nation field per save, for the named nations, read from the table alone."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from tinarrative.benchmarking.calibration.counting import ViewError, items_of
from tinarrative.benchmarking.calibration.coverage import Tables
from tinarrative.benchmarking.calibration.declaration import Declaration, Given, NationSaves, Printing, Shared, Traits
from tinarrative.benchmarking.calibration.must_tell import CampaignNames
from tinarrative.parsing.nation_values import (
    EXECUTIVE_HOLDER,
    HOLDERS,
    UNKNOWN_HOLDER,
    is_map_field,
    nation_fields,
)

ABSENT: Final = "absent"
"""The nation is not in the save (before its release, after its absorption)."""
UNHELD_LABEL: Final = "unheld"
"""A control point nobody holds."""
UNKNOWN: Final = "unknown"
"""The nation is in the save but the save lacks the field."""
NATION_DOMAIN: Final = "nation:"
FACTION_DOMAIN: Final = "faction:"


class NationFieldError(ValueError):
    """A field or name the view cannot answer; the caller reports it as a usage error."""


def check_field(field: str) -> None:
    """``NationFieldError`` for a map field or a field the parser has no scalar or list for."""
    if field == HOLDERS:
        return
    if is_map_field(field):
        raise NationFieldError(f"--field {field} is a map; the nation-field view gives scalar and list fields")
    accepted = (*nation_fields(), HOLDERS)
    if field not in accepted:
        raise NationFieldError(f"unknown nation field {field!r}; accepted fields: {', '.join(accepted)}")


def nation_field_view(
    index: Mapping[str, Any],
    tables: Tables,
    nations: NationSaves,
    campaigns: Sequence[str],
    names: Sequence[str],
    field: str,
) -> dict[str, Any]:
    """Per campaign, a row per save (file, game date, one value per column) and a column per nation each of ``names``
    stands for (exactly, by any name it held). A name no selected campaign resolves to a nation is a
    ``NationFieldError``; in a campaign where it resolves to none its column is all ``absent``."""
    check_field(field)
    holders = field == HOLDERS
    resolvers = {c: CampaignNames.of(tables[c], index["names"].get(c, {})) for c in campaigns}
    found: dict[str, list[list[str]]] = {}
    for name in names:
        per_campaign = {c: [e for e, exact in resolvers[c].lookup(name) if exact] for c in campaigns}
        entities = [e for found_in in per_campaign.values() for e in found_in]
        if not any(e.startswith(NATION_DOMAIN) for e in entities):
            if any(e.startswith(FACTION_DOMAIN) for e in entities):
                raise NationFieldError(f"{name!r} names a faction; the nation-field view lists nations")
            raise NationFieldError(f"no nation is named {name!r}; look names up with --view names --name {name}")
        found[name] = [[e for e in found_in if e.startswith(NATION_DOMAIN)] for found_in in per_campaign.values()]
    result: dict[str, Any] = {}
    for position, campaign in enumerate(campaigns):
        columns: list[dict[str, str | None]] = []
        for name in names:
            ids = found[name][position]
            columns += [{"name": name, "id": entity} for entity in ids] or [{"name": name, "id": None}]
        saves = [
            {
                "save": entry["save"],
                "date": entry["date"],
                "values": [
                    _holders_cell(entry["nations"], column["id"], resolvers[campaign])
                    if holders
                    else _cell(entry["nations"], column["id"], field)
                    for column in columns
                ],
            }
            for entry in nations[campaign]
        ]
        result[campaign] = {"columns": columns, "saves": saves}
    return {"field": field, "campaigns": result}


def _cell(nations: Mapping[str, Mapping[str, Any]], entity: str | None, field: str) -> Any:
    state = None if entity is None else nations.get(entity)
    if state is None:
        return ABSENT
    return state[field] if field in state else UNKNOWN


def _holders_cell(nations: Mapping[str, Mapping[str, Any]], entity: str | None, names: CampaignNames) -> Any:
    """The faction holding each control point (in the save's order) and the executive, by display name."""
    state = None if entity is None else nations.get(entity)
    if state is None:
        return ABSENT
    if HOLDERS not in state:
        return UNKNOWN

    def named(holder: str | None) -> str:
        if holder is None:
            return UNHELD_LABEL
        return holder if holder == UNKNOWN_HOLDER else names.display_name(holder) or holder

    return {
        "controlPoints": [{"type": point["type"], "holder": named(point["holder"])} for point in state[HOLDERS]],
        "executive": named(state[EXECUTIVE_HOLDER]),
    }


def render_nation_field(view: Mapping[str, Any]) -> list[str]:
    """The view as text lines: per campaign, a table of date, save and one column per nation."""
    lines = [f"nation-field view - {view['field']}, one row per save"]
    for name, campaign in view["campaigns"].items():
        heads = [
            column["name"] if column["id"] is None else f"{column['name']} ({column['id']})"
            for column in campaign["columns"]
        ]
        rows = [
            [str(save["date"] or "?"), save["save"], *(_text(v) for v in save["values"])] for save in campaign["saves"]
        ]
        table = [["date", "save", *heads], *rows]
        widths = [max(len(row[i]) for row in table) for i in range(len(table[0]))]
        lines += ["", name]
        lines += [
            "  " + "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip()
            for row in table
        ]
    return lines


def _text(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, dict):
        points = ", ".join(f"{point['type'] or '?'}: {point['holder']}" for point in value["controlPoints"])
        return f"executive: {value['executive']}; {points}"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


@dataclass(frozen=True)
class NationFieldOptions:
    """The nation-field view's options: the field it gives (``--field``), the names of its nations (``--name``) and
    the saves' nation values it reads."""

    field: str
    names: tuple[str, ...]
    nations: NationSaves


def _options(given: Given) -> NationFieldOptions:
    if given.field is None or not given.names:
        raise ViewError("the nation-field view needs --field and --name")
    if given.nations is None:
        raise ViewError("the nation-field view needs the saves' nation values")
    return NationFieldOptions(given.field, tuple(items_of(given.names)), given.nations)


def _build(shared: Shared, options: NationFieldOptions) -> dict[str, Any]:
    try:
        return nation_field_view(
            shared.index, shared.tables, options.nations, shared.state.campaigns, options.names, options.field
        )
    except NationFieldError as error:
        raise ViewError(str(error)) from error


def _render(view: Mapping[str, Any], printing: Printing) -> list[str]:
    return ["", *render_nation_field(view)]


NATION_FIELD: Declaration[NationFieldOptions] = Declaration(
    name="nation-field",
    traits=Traits(untyped=True),
    options=_options,
    build=_build,
    render=_render,
    owns=("--name", "--field"),
)
