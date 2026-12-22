"""What every narrative-event kind shares: significance scores it from its base level and context rule, and its
template names entities by role."""

from __future__ import annotations

from ..diff.render import render_value
from ..model.events import Event, Role, Significance
from ..model.kinds import (
    BodyAdjustment,
    EventKind,
    Novelty,
    PlaceOf,
    Reason,
    Rule,
    Scaling,
    ShareOf,
    Template,
    Unexamined,
)
from ..model.values import Observed

METRIC_SHIFTS_OMITTED = frozenset({"metric_shifts_omitted"})
TRANSFERRED = frozenset({"transferred"})
"""What came with nations absorbed whole: part of ``after``, not of the nation's own change; omitted when none."""
"""How many shifts the bound cut; present only when it cut any."""


def narrative_kind(
    event_type: str,
    template: Template,
    required: frozenset[str],
    optional: frozenset[str] = frozenset(),
    *,
    base: Significance,
    reason: Reason | Unexamined,
    rule: Rule | None = None,
    share: ShareOf | None = None,
    scaling: Scaling | None = None,
    digests_members: bool = False,
    exclusive_constituents: bool = False,
    split_roles: frozenset[Role] = frozenset(),
    shared_roles: frozenset[Role] = frozenset(),
    novelty: Novelty | None = None,
    place: PlaceOf | None = None,
    body_adjustment: BodyAdjustment | None = None,
) -> EventKind:
    """A narrative-event kind, scored from its ``base`` and context ``rule``, moved by the contributions of its
    ``share`` through its ``scaling``, its ``body_adjustment`` read at its ``place`` and its ``novelty``; a kind with
    ``metric_shifts`` may also carry ``metric_shifts_omitted``."""
    if "metric_shifts" in required:
        optional |= METRIC_SHIFTS_OMITTED
    return EventKind(
        event_type,
        template,
        required,
        optional,
        rule=rule,
        share=share,
        scaling=scaling,
        narrative=True,
        digests_members=digests_members,
        exclusive_constituents=exclusive_constituents,
        split_roles=split_roles,
        shared_roles=shared_roles,
        base=base,
        reason=reason,
        novelty=novelty,
        place=place,
        body_adjustment=body_adjustment,
    )


def role(event: Event, wanted: Role) -> str:
    refs = [ref.label() for found, ref in event.roles if found is wanted]
    return ", ".join(refs) if refs else "null"


def has_role(event: Event, wanted: Role) -> bool:
    return any(found is wanted for found, _ in event.roles)


def count(value: Observed, noun: str) -> str:
    return f"{render_value(value)} {noun}{'' if value == 1 else 's'}"
