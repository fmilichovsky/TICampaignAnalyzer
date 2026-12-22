"""The declarations of the views built in ``must_tell.py``, ``crowding.py`` and ``smells.py``: the must-tell,
blind-spots, names, crowding, smells and narrative views. Those modules sit below the declaration module, whose shared
object reads the must-tell match and the placements from them, so their views are declared here."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from tinarrative.benchmarking.calibration.counting import items_of
from tinarrative.benchmarking.calibration.crowding import (
    crowding_view,
    narrative_view,
    render_crowding,
    render_narrative,
)
from tinarrative.benchmarking.calibration.deciders_view import atomic_deciders
from tinarrative.benchmarking.calibration.declaration import Declaration, Given, Shared, Traits, no_options
from tinarrative.benchmarking.calibration.must_tell import (
    group_blind_spots,
    must_tell_view,
    names_view,
    only_entry,
    render_blind_spots,
    render_must_tell,
    render_names,
)
from tinarrative.benchmarking.calibration.replay import Replay
from tinarrative.benchmarking.calibration.smells import Placement as SmellPlacement
from tinarrative.benchmarking.calibration.smells import Reading, render_smells, smells_view


@dataclass(frozen=True)
class MustTellOptions:
    """The must-tell view's options: the title of the only entry or draft it keeps (``--entry``)."""

    entry: str | None


def _must_tell_options(given: Given) -> MustTellOptions:
    return MustTellOptions(given.entry)


def _must_tell(shared: Shared, options: MustTellOptions) -> dict[str, Any]:
    matched = shared.reading.view
    return matched if options.entry is None else only_entry(matched, options.entry)


MUST_TELL: Declaration[MustTellOptions] = Declaration(
    name="must-tell",
    traits=Traits(untyped=True, must_tell=True),
    options=_must_tell_options,
    build=_must_tell,
    render=lambda view, printing: ["", *render_must_tell(view, printing.code_state)],
    owns=("--entry",),
)


@dataclass(frozen=True)
class BlindSpotsOptions:
    """The blind-spots view's options: whether each campaign's spots are also nested by type, then party
    (``--group``)."""

    group: bool


def _blind_spots_options(given: Given) -> BlindSpotsOptions:
    return BlindSpotsOptions(given.group)


def _blind_spots(shared: Shared, options: BlindSpotsOptions) -> dict[str, Any]:
    view = shared.reading.blind_spots
    return _grouped(view) if options.group else view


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


BLIND_SPOTS: Declaration[BlindSpotsOptions] = Declaration(
    name="blind-spots",
    traits=Traits(untyped=True, must_tell=True),
    options=_blind_spots_options,
    build=_blind_spots,
    render=lambda view, printing: ["", *render_blind_spots(view)],
    owns=("--group",),
)


@dataclass(frozen=True)
class NamesOptions:
    """The names view's options: the names it looks up (``--name``)."""

    names: tuple[str, ...]


def _names_options(given: Given) -> NamesOptions:
    return NamesOptions(tuple(items_of(given.names)))


def _names(shared: Shared, options: NamesOptions) -> dict[str, Any]:
    return names_view(shared.index, shared.tables, shared.state.campaigns, options.names)


NAMES: Declaration[NamesOptions] = Declaration(
    name="names",
    traits=Traits(untyped=True),
    options=_names_options,
    build=_names,
    render=lambda view, printing: ["", *render_names(view)],
    owns=("--name",),
)


def _crowding(shared: Shared, options: None) -> dict[str, Any]:
    return crowding_view(
        shared.index,
        shared.tables,
        shared.result,
        shared.baseline,
        shared.placements,
        shared.reading.view["campaigns"],
        types=shared.types,
        chosen=shared.chosen,
    )


CROWDING: Declaration[None] = Declaration(
    name="crowding",
    traits=Traits(per_period=True, must_tell=True),
    options=no_options,
    build=_crowding,
    render=lambda view, printing: ["", *render_crowding(view, printing.code_state)],
)


def _smells(shared: Shared, options: None) -> dict[str, Any]:
    """The smells view at the replayed state, raised and cleared against the code's unless the two are one; the
    code's must-tell reading is matched afresh, as the must-tell view reads only the replayed state in full."""
    tables, campaigns, tiers = shared.tables, shared.state.campaigns, shared.tiers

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

    now = readings(shared.result, shared.reading.view, 0)
    then = None
    if shared.baseline is not shared.result:
        coded = {name: (pair[1], pair[1]) for name, pair in tiers.items()}
        code_view = must_tell_view(
            shared.index, tables, shared.baseline, shared.baseline, campaigns, shared.must_tell, coded
        )
        then = readings(shared.baseline, code_view, 1)
    placements = {
        name: SmellPlacement(
            periods={item.id: item.period for item in rows}, keys=found.keys, low_resolution=found.low_resolution
        )
        for name, (rows, found) in shared.counted.items()
    }
    return smells_view(tables, placements, now, then, types=shared.types)


SMELLS: Declaration[None] = Declaration(
    name="smells",
    traits=Traits(must_tell=True),
    options=no_options,
    build=_smells,
    render=lambda view, printing: ["", *render_smells(view, printing.code_state)],
)


def _narrative(shared: Shared, options: None) -> dict[str, Any]:
    return narrative_view(
        shared.index, shared.tables, shared.result, shared.placements, shared.reading.view["campaigns"]
    )


NARRATIVE: Declaration[None] = Declaration(
    name="narrative",
    traits=Traits(untyped=True, must_tell=True),
    options=no_options,
    build=_narrative,
    render=lambda view, printing: ["", *render_narrative(view)],
)
"""The narrative view: it stays whole by type as ``benchmark calibrate compare`` pairs base and head by all of it."""
