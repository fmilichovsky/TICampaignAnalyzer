"""The role rule: the statements a calibration table row makes and the nations, factions and federations it mentions,
centers on and links, the one rule the must-tell, events, crowding, smells and blind-spots views read concern by;
evaluation tooling only, the narrator package never reads it. The command page states the rule (``benchmark
calibrate report``, The role rule; ADR-0027)."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from itertools import product
from typing import Any, Final

CONCERN_DOMAINS: Final = ("nation", "faction", "federation")
"""The entity domains a must-tell concern names: nations and factions, and the federations lists name as blocs; no
other entity is ever concerned."""


def is_concern(entity: str) -> bool:
    """Whether an entity id is in a concern domain."""
    return entity.partition(":")[0] in CONCERN_DOMAINS


def _held(entities: Sequence[str]) -> list[str]:
    """The concern entities among ``entities``, once each, in order."""
    return list(dict.fromkeys(entity for entity in entities if is_concern(entity)))


def statements(row: Mapping[str, Any]) -> tuple[frozenset[str], ...]:
    """The concern entities of each statement a row makes; none when it holds no concern entity.

    An atomic or reconstructed row, which has no roles, is one shared statement of its concern entities. A narrative
    row's shared roles put all their holders in every statement, and each other role gives each of its holders a
    statement of its own: a role its kind declared neither way reads as split."""
    if row["roles"] is None:
        held = _held([ref["id"] for ref in row["entities"]])
        return (frozenset(held),) if held else ()
    declared = row["declared_roles"] or {}
    shared: set[str] = set()
    split: list[list[str]] = []
    for role, entities in row["roles"].items():
        held = _held(entities)
        if not held:
            continue
        if declared.get(role) == "shared":
            shared.update(held)
        else:
            split.append(held)
    if not shared and not split:
        return ()
    return tuple(dict.fromkeys(frozenset({*shared, *picked}) for picked in product(*split)))


def mentions(row: Mapping[str, Any]) -> frozenset[str]:
    """The concern entities in any of a row's statements."""
    return frozenset().union(*statements(row))


def centers_on(row: Mapping[str, Any]) -> frozenset[str]:
    """The concern entities in every one of a row's statements; none when it makes none."""
    found = statements(row)
    return frozenset.intersection(*found) if found else frozenset()


def links(row: Mapping[str, Any], concerns: Sequence[Collection[str]]) -> bool:
    """Whether one of a row's statements holds each of ``concerns``, each a set of entity ids standing for one name;
    for a lone concern, whether the row mentions it."""
    return any(all(statement & set(ids) for ids in concerns) for statement in statements(row))


def concerns_match(row: Mapping[str, Any], concerns: Sequence[tuple[str, Sequence[str]]]) -> bool:
    """Whether a row matches resolved ``concerns`` (each a name and the entity ids it stands for): it links them all,
    or, with none (an entry about the whole world), it mentions nobody."""
    if not concerns:
        return not mentions(row)
    return links(row, [ids for _, ids in concerns])


def undeclared_roles(row: Mapping[str, Any]) -> tuple[str, ...]:
    """The roles of a narrative row that several concern entities hold and its kind declared neither split nor
    shared; the role rule reads them as split, and the smells view flags them."""
    if row["roles"] is None:
        return ()
    declared = row["declared_roles"] or {}
    return tuple(role for role, entities in row["roles"].items() if role not in declared and len(_held(entities)) > 1)
