"""The parsed values of every nation of one save, kept by the calibration table for its nation-field view: scalars as
saved, references as identities, lists as counts; maps and values the save does not establish are left out."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Final

from ..model.entities import EntityRef
from ..model.snapshot import EntityState, SaveSnapshot
from ..model.values import FrozenMap, Unknown
from .fields import ENTITY_FIELDS

NATION_STATE: Final = "TINationState"
MAP_FIELDS: Final = ("publicOpinion",)
MAP_FIELD_PREFIX: Final = "tracker_"
HOLDERS: Final = "controlPointHolders"
"""The nation-field view's holders field: not a save field, but the faction holding each control point."""
POINT_HOLDERS: Final = "controlPointHolders"
EXECUTIVE_HOLDER: Final = "executiveHolder"
UNHELD: Final = None
"""A control point whose ``faction`` is ``null`` in the save: nobody holds it."""
UNKNOWN_HOLDER: Final = "unknown"
"""A control point the save does not establish a holder for."""
EXECUTIVE_TYPE: Final = "Executive"
EXECUTIVE_POSITION: Final = 0


def is_map_field(name: str) -> bool:
    """Whether the nation field is a map in the save, which the view does not give."""
    return name in MAP_FIELDS or name.startswith(MAP_FIELD_PREFIX)


def nation_fields() -> tuple[str, ...]:
    """The parsed nation fields the view accepts, by their save spelling, in the parser's order."""
    return tuple(name for name in ENTITY_FIELDS[NATION_STATE] if not is_map_field(name))


def nation_values(snapshot: SaveSnapshot) -> dict[str, dict[str, Any]]:
    """Per nation (its entity ID as text), the scalar and list-count fields the save establishes for it."""
    found: dict[str, dict[str, Any]] = {}
    points = {point.ref: point for point in snapshot.control_points}
    for state in snapshot.nations:
        values: dict[str, Any] = {}
        for name, value in state.fields:
            if isinstance(value, Unknown | FrozenMap):
                continue
            if isinstance(value, EntityRef):
                values[name] = str(value.entity_id)
            elif isinstance(value, tuple):
                values[name] = len(value)
            else:
                values[name] = value
        listed = state.get("controlPoints")
        if isinstance(listed, tuple):
            held = [points.get(item) for item in listed if isinstance(item, EntityRef)]
            values[POINT_HOLDERS] = [
                {"type": _type(point), "holder": _holder(point)} if point is not None else _unestablished()
                for point in held
            ]
            seat = _executive(point for point in held if point is not None)
            values[EXECUTIVE_HOLDER] = UNKNOWN_HOLDER if seat is None else _holder(seat)
        found[str(state.ref.entity_id)] = values
    return found


def _type(point: EntityState) -> str | None:
    kind = point.get("controlPointType")
    return kind if isinstance(kind, str) else None


def _holder(point: EntityState) -> str | None:
    faction = point.get("faction")
    if faction is None:
        return UNHELD
    return str(faction.entity_id) if isinstance(faction, EntityRef) else UNKNOWN_HOLDER


def _unestablished() -> dict[str, str | None]:
    return {"type": None, "holder": UNKNOWN_HOLDER}


def _executive(points: Iterable[EntityState]) -> EntityState | None:
    """The point typed ``Executive``, else the one at position 0 (as ``reconstruction.common.executive_seat``)."""
    fallback: EntityState | None = None
    for point in points:
        if _type(point) == EXECUTIVE_TYPE:
            return point
        position = point.get("positionInNation")
        if fallback is None and position == EXECUTIVE_POSITION and not isinstance(position, bool):
            fallback = point
    return fallback
