"""The role rule: the statements a calibration table row makes and the nations, factions and federations it mentions,
centers on and links, the one rule the must-tell, events, crowding, smells and blind-spots views read concern by;
evaluation tooling only, the narrator package never reads it. The command page states the rule (``benchmark
calibrate report``, The role rule; ADR-0027)."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from itertools import product
from typing import Any, Final

from tinarrative.model.events import ROLE_ORDER, Role

CONCERN_DOMAINS: Final = ("nation", "faction", "federation")
"""The entity domains a must-tell concern names: nations and factions, and the federations lists name as blocs; no
other entity is ever concerned."""

PLACE_ROLES: Final = (Role.LOCATION.value, Role.BODY.value, Role.THEATRE.value)
"""The roles an event holds the places it happened at in: what a must-tell entry's places are read by."""


def is_concern(entity: str) -> bool:
    """Whether an entity id is in a concern domain."""
    return entity.partition(":")[0] in CONCERN_DOMAINS


def _held(entities: Sequence[str]) -> list[str]:
    """The concern entities among ``entities``, once each, in order."""
    return list(dict.fromkeys(entity for entity in entities if is_concern(entity)))


def role_statements(row: Mapping[str, Any]) -> tuple[dict[str, frozenset[str]], ...]:
    """Each statement a row makes, as its concern entities with the roles each holds in it; none when it holds no
    concern entity.

    An atomic or reconstructed row, which has no roles, is one shared statement of its concern entities, each holding
    no role. A narrative row's shared roles put all their holders in every statement, and each other role gives each
    of its holders a statement of its own: a role its kind declared neither way reads as split."""
    if row["roles"] is None:
        held = _held([ref["id"] for ref in row["entities"]])
        return ({entity: frozenset() for entity in held},) if held else ()
    declared = row["declared_roles"] or {}
    shared: dict[str, set[str]] = {}
    split: list[list[tuple[str, str]]] = []
    for role, entities in row["roles"].items():
        held = _held(entities)
        if not held:
            continue
        if declared.get(role) == "shared":
            for entity in held:
                shared.setdefault(entity, set()).add(role)
        else:
            split.append([(role, entity) for entity in held])
    if not shared and not split:
        return ()
    found = []
    for picked in product(*split):
        statement = {entity: set(roles) for entity, roles in shared.items()}
        for role, entity in picked:
            statement.setdefault(entity, set()).add(role)
        found.append({entity: frozenset(roles) for entity, roles in statement.items()})
    return tuple(found)


def statements(row: Mapping[str, Any]) -> tuple[frozenset[str], ...]:
    """The concern entities of each statement a row makes (``role_statements`` without the roles), each set once."""
    return tuple(dict.fromkeys(frozenset(statement) for statement in role_statements(row)))


def mentions(row: Mapping[str, Any]) -> frozenset[str]:
    """The concern entities in any of a row's statements."""
    return frozenset().union(*statements(row))


def centers_on(row: Mapping[str, Any]) -> frozenset[str]:
    """The concern entities in every one of a row's statements; none when it makes none."""
    found = statements(row)
    return frozenset.intersection(*found) if found else frozenset()


def places_held(row: Mapping[str, Any]) -> tuple[str, ...]:
    """The entities a row holds in a place role, once each, in rank order; none for a row without roles."""
    roles = row["roles"] or {}
    return tuple(dict.fromkeys(entity for role in PLACE_ROLES for entity in roles.get(role, ())))


@dataclass(frozen=True)
class Resolved:
    """A must-tell concern or place resolved against a campaign: its name, the entity ids it stands for, and the role
    it must hold (``None`` for any, and for a place)."""

    name: str
    ids: tuple[str, ...]
    role: str | None = None


def _holds(statement: Mapping[str, frozenset[str]], ids: Collection[str], role: str | None) -> bool:
    return any(entity in statement and (role is None or role in statement[entity]) for entity in ids)


def links(
    row: Mapping[str, Any], concerns: Sequence[Collection[str]], roles: Sequence[str | None] | None = None
) -> bool:
    """Whether one of a row's statements holds each of ``concerns``, each a set of entity ids standing for one name,
    in the role ``roles`` names at the same place where it names one; for a lone concern without a role, whether
    the row mentions it."""
    wanted = list(roles) if roles is not None else [None] * len(concerns)
    if len(wanted) != len(concerns):
        raise ValueError("links takes one role, or None, per concern")
    return any(
        all(_holds(statement, ids, role) for ids, role in zip(concerns, wanted, strict=True))
        for statement in role_statements(row)
    )


def concerns_match(row: Mapping[str, Any], concerns: Sequence[Resolved]) -> bool:
    """Whether a row matches resolved ``concerns``: it links them all, each in its role where one is named, or, with
    none (an entry about the whole world), it mentions nobody."""
    if not concerns:
        return not mentions(row)
    return links(row, [concern.ids for concern in concerns], [concern.role for concern in concerns])


def roles_given(row: Mapping[str, Any], concerns: Sequence[Resolved]) -> tuple[tuple[str, ...], ...]:
    """Per concern, the roles its entities hold in the row's statements that link every concern in any role, in
    rank order; none for a concern no such statement gives a role."""
    found: list[set[str]] = [set() for _ in concerns]
    for statement in role_statements(row):
        if not all(_holds(statement, concern.ids, None) for concern in concerns):
            continue
        for held, concern in zip(found, concerns, strict=True):
            held.update(role for entity in concern.ids for role in statement.get(entity, ()))
    order = [role.value for role in ROLE_ORDER]
    return tuple(tuple(sorted(held, key=order.index)) for held in found)


def undeclared_roles(row: Mapping[str, Any]) -> tuple[str, ...]:
    """The roles of a narrative row that several concern entities hold and its kind declared neither split nor
    shared; the role rule reads them as split, and the smells view flags them."""
    if row["roles"] is None:
        return ()
    declared = row["declared_roles"] or {}
    return tuple(role for role, entities in row["roles"].items() if role not in declared and len(_held(entities)) > 1)
