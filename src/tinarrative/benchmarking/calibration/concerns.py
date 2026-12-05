"""The role rule: which nations, factions and federations a calibration table row concerns, the one rule the
must-tell, events, crowding, smells and blind-spots views read concern by; evaluation tooling only, the narrator package
never reads it. The command page states the rule (``benchmark calibrate report``, The role rule)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from tinarrative.benchmarking.calibration.report_settings import REPORT_SETTINGS, ReportSettings

CONCERN_DOMAINS: Final = ("nation", "faction", "federation")
"""The entity domains a must-tell concern names: nations and factions, and the federations lists name as blocs; no
other entity is ever concerned."""


@dataclass(frozen=True)
class Holding:
    """A concern entity a row names: the role it holds with the fewest holders (``None`` in a roleless row) and that
    role's number of concern holders."""

    entity: str
    role: str | None
    holders: int


def is_concern(entity: str) -> bool:
    """Whether an entity id is in a concern domain."""
    return entity.partition(":")[0] in CONCERN_DOMAINS


def holdings(row: Mapping[str, Any]) -> dict[str, Holding]:
    """Each concern entity (nation, faction, federation) a row names, by id. A narrative row names those holding any
    of its roles; an atomic or reconstructed row, which has no roles, names its concern entities as one more role.
    Where an entity holds several roles, the one with the fewest holders stands, the higher-ranked on a tie."""
    groups: Sequence[tuple[str | None, Sequence[str]]] = (
        [(None, [ref["id"] for ref in row["entities"]])] if row["roles"] is None else list(row["roles"].items())
    )
    found: dict[str, Holding] = {}
    for role, entities in groups:
        held = sorted({entity for entity in entities if is_concern(entity)})
        for entity in held:
            if entity not in found or len(held) < found[entity].holders:
                found[entity] = Holding(entity, role, len(held))
    return found


def is_counted(holding: Holding, settings: ReportSettings) -> bool:
    """Whether a holding counts as a concern: its role has no more holders than the few-holder cap."""
    return holding.holders <= settings.few_holders


def concerned(row: Mapping[str, Any], settings: ReportSettings = REPORT_SETTINGS) -> frozenset[str]:
    """The concern entities a row concerns: those holding a role with no more holders than the cap."""
    return frozenset(entity for entity, holding in holdings(row).items() if is_counted(holding, settings))


def concerns_match(
    row: Mapping[str, Any],
    concerns: Sequence[tuple[str, Sequence[str]]],
    settings: ReportSettings = REPORT_SETTINGS,
) -> bool:
    """Whether a row matches resolved ``concerns`` (each a name and the entity ids it stands for): it concerns each
    of them, or, with none (an entry about the whole world), it names no concern entity in any role, whatever the
    cap."""
    if not concerns:
        return not holdings(row)
    found = concerned(row, settings)
    return all(found & set(ids) for _, ids in concerns)
