"""The parsed values of every nation of one save, as the calibration table keeps them for its nation-field view.

A scalar is kept as the save gives it, an entity reference as its identity and a list as its count. A map field
(``publicOpinion``, the ``tracker_*`` maps) is not kept, nor is a value the save does not establish: a missing field
is ``unknown`` to the view, never 0 (ADR-0005).
"""

from __future__ import annotations

from typing import Any, Final

from ..model.entities import EntityRef
from ..model.snapshot import SaveSnapshot
from ..model.values import FrozenMap, Unknown
from ..parsing.fields import ENTITY_FIELDS

NATION_STATE: Final = "TINationState"
MAP_FIELDS: Final = ("publicOpinion",)
MAP_FIELD_PREFIX: Final = "tracker_"


def is_map_field(name: str) -> bool:
    """Whether the nation field is a map in the save, which the view does not give."""
    return name in MAP_FIELDS or name.startswith(MAP_FIELD_PREFIX)


def nation_fields() -> tuple[str, ...]:
    """The parsed nation fields the view accepts, by their save spelling, in the parser's order."""
    return tuple(name for name in ENTITY_FIELDS[NATION_STATE] if not is_map_field(name))


def nation_values(snapshot: SaveSnapshot) -> dict[str, dict[str, Any]]:
    """Per nation (its entity ID as text), the scalar and list-count fields the save establishes for it."""
    found: dict[str, dict[str, Any]] = {}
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
        found[str(state.ref.entity_id)] = values
    return found
