"""What narrative-event templates share: they name entities by role."""

from __future__ import annotations

from ..diff.render import render_value
from ..model.events import Event, Role
from ..model.values import Observed

TRANSFERRED = frozenset({"transferred"})
"""What came with nations absorbed whole: part of ``after``, not of the nation's own change; omitted when none."""


def role(event: Event, wanted: Role) -> str:
    refs = [ref.label() for found, ref in event.roles if found is wanted]
    return ", ".join(refs) if refs else "null"


def has_role(event: Event, wanted: Role) -> bool:
    return any(found is wanted for found, _ in event.roles)


def count(value: Observed, noun: str) -> str:
    return f"{render_value(value)} {noun}{'' if value == 1 else 's'}"
