"""Federation presence, membership, names, mirrored nation references, and the lifecycle of each federation."""

from __future__ import annotations

from ..model.entities import EntityDomain, EntityRef
from ..model.events import Event, Role, Significance
from ..model.kinds import UNEXAMINED, EventKind, EvidenceRole, Scaling, ShareOf
from .narrative import count, narrative_kind, role
from .text import attribute_label, list_changed, plain, subject_label

BOOKKEEPING = EvidenceRole.BOOKKEEPING
EVIDENCE = EvidenceRole.EVIDENCE


def _side_list(event: Event) -> str:
    nations = ", ".join(ref.label() for ref in event.entities[1:] if ref.entity_id.domain is EntityDomain.NATION)
    return nations or "no nations"


def _appeared(event: Event) -> str:
    return f"{subject_label(event)} appeared (members {_side_list(event)})"


def _disappeared(event: Event) -> str:
    return f"{subject_label(event)} disappeared (members {_side_list(event)})"


def _members_changed(event: Event) -> str:
    if event.attribute("transition") == "unresolved":
        return list_changed(event)
    sign = "+" if event.attribute("transition") == "added" else "-"
    return f"{subject_label(event)} members: {sign}{attribute_label(event, 'member')}"


def _renamed(event: Event) -> str:
    return f"{subject_label(event)} renamed: {attribute_label(event, 'before')} -> {attribute_label(event, 'after')}"


APPEARED = EventKind(
    "federation.appeared", _appeared, EVIDENCE, frozenset({"side"}), base=Significance.MAJOR, reason=UNEXAMINED
)
DISAPPEARED = EventKind(
    "federation.disappeared", _disappeared, EVIDENCE, frozenset({"side"}), base=Significance.MAJOR, reason=UNEXAMINED
)
MEMBERS_CHANGED = EventKind(
    "federation.members_changed",
    _members_changed,
    EVIDENCE,
    required=frozenset({"transition"}),
    optional=frozenset({"member", "before", "after"}),
    base=Significance.MAJOR,
    reason=UNEXAMINED,
)
RENAMED = EventKind(
    "federation.renamed",
    _renamed,
    EVIDENCE,
    required=frozenset({"transition", "before", "after"}),
    optional=frozenset({"federation_name_before", "federation_name_after"}),
    base=Significance.MAJOR,
    reason=UNEXAMINED,
)
NATION_FEDERATION_CHANGED = EventKind(
    "nation.federation_changed",
    plain("federation"),
    BOOKKEEPING,
    required=frozenset({"transition", "before", "after"}),
    share=ShareOf.NATION,
    scaling=Scaling.POWER,
    base=Significance.MAJOR,
    reason=UNEXAMINED,
)


def _net_change(event: Event) -> str:
    initial = event.attribute("members_initial")
    final = event.attribute("members_final")
    if not isinstance(initial, tuple) or not isinstance(final, tuple):
        return "net change unknown"
    joined = [f"+{item.label()}" for item in final if item not in initial and isinstance(item, EntityRef)]
    left = [f"-{item.label()}" for item in initial if item not in final and isinstance(item, EntityRef)]
    return "net " + ", ".join(joined + left) if joined or left else "no net change"


def _lifecycle(event: Event) -> str:
    changes = event.attribute("member_changes")
    number = len(changes) if isinstance(changes, tuple) else 0
    return (
        f"{role(event, Role.ACTOR)} members: {_net_change(event)}; {attribute_label(event, 'members_initial')} -> "
        f"{attribute_label(event, 'members_final')} ({count(number, 'member change')})"
    )


LIFECYCLE = narrative_kind(
    "federation.lifecycle",
    _lifecycle,
    required=frozenset({"members_initial", "member_changes", "members_final", "metric_shifts"}),
    base=Significance.MAJOR,
    reason=UNEXAMINED,
    share=ShareOf.MEMBERS,
    scaling=Scaling.POWER,
    exclusive_constituents=True,
    shared_roles=frozenset({Role.SIDE}),
)

KINDS = (APPEARED, DISAPPEARED, MEMBERS_CHANGED, RENAMED, NATION_FEDERATION_CHANGED, LIFECYCLE)
