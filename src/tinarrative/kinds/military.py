"""Army movements and deployments, the buildups and navies told from a nation's army counts, and a region's nuclear
detonations."""

from __future__ import annotations

from collections.abc import Callable

from ..model.entities import EntityDomain
from ..model.events import Event, Role, Significance
from ..model.kinds import UNEXAMINED, EventKind, EvidenceRole, Reason, Rule, Scaling, ShareOf
from ..model.principles import Principle
from .narrative import TRANSFERRED, count, narrative_kind, role
from .text import TRANSITION, attribute_label, contextual, list_changed, subject_label, transition_label


def _presence(verb: str) -> Callable[[Event], str]:
    """``<army> <verb> (megafauna, faction <f>, region <r>)``; a missing faction or region is left out."""

    def describe(event: Event) -> str:
        details = ["megafauna"] if event.attribute("megafauna") is True else []
        for label, domain in (("faction", EntityDomain.FACTION), ("region", EntityDomain.REGION)):
            ref = next((ref for ref in event.entities[1:] if ref.entity_id.domain is domain), None)
            if ref is not None:
                details.append(f"{label} {ref.label()}")
        text = f"{subject_label(event)} {verb}"
        return f"{text} ({', '.join(details)})" if details else text

    return describe


def _faction_changed(event: Event) -> str:
    """``<army> faction: <before> -> <after> (in <region>)``: the new owner leads, the region follows."""
    region = next((ref for ref in event.entities[1:] if ref.entity_id.domain is EntityDomain.REGION), None)
    text = f"{subject_label(event)} {transition_label(event, 'faction')}"
    return f"{text} (in {region.label()})" if region is not None else text


REGION_CHANGED = EventKind(
    "army.region_changed",
    contextual("region", EntityDomain.FACTION),
    EvidenceRole.BOOKKEEPING,
    required=TRANSITION,
    optional=frozenset({"home_nation"}),
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
FACTION_CHANGED = EventKind(
    "army.faction_changed",
    _faction_changed,
    EvidenceRole.BOOKKEEPING,
    required=TRANSITION,
    optional=frozenset({"home_nation"}),
    base=Significance.MAJOR,
    reason=UNEXAMINED,
)
DESTROYED_CHANGED = EventKind(
    "army.destroyed_changed",
    contextual("destroyed flag", EntityDomain.FACTION),
    EvidenceRole.BOOKKEEPING,
    required=TRANSITION,
    optional=frozenset({"home_nation"}),
    base=Significance.MAJOR,
    reason=UNEXAMINED,
)
STRENGTH_CHANGED = EventKind(
    "army.strength_changed",
    contextual("strength", EntityDomain.FACTION),
    EvidenceRole.BOOKKEEPING,
    required=TRANSITION,
    optional=frozenset({"home_nation"}),
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
TYPE_CHANGED = EventKind(
    "army.type_changed",
    contextual("type", EntityDomain.FACTION),
    EvidenceRole.BOOKKEEPING,
    required=TRANSITION,
    optional=frozenset({"home_nation"}),
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
DEPLOYMENT_TYPE_CHANGED = EventKind(
    "army.deployment_type_changed",
    contextual("deployment type", EntityDomain.FACTION),
    EvidenceRole.BOOKKEEPING,
    required=TRANSITION,
    optional=frozenset({"home_nation"}),
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
HOME_REGION_CHANGED = EventKind(
    "army.home_region_changed",
    contextual("home region", EntityDomain.FACTION),
    EvidenceRole.BOOKKEEPING,
    required=TRANSITION,
    optional=frozenset({"home_nation"}),
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
APPEARED = EventKind(
    "army.appeared",
    _presence("appeared"),
    EvidenceRole.BOOKKEEPING,
    required=frozenset({"side"}),
    optional=frozenset({"deployment_type", "megafauna", "home_nation"}),
    rule=Rule.ARMY_PRESENCE,
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
DISAPPEARED = EventKind(
    "army.disappeared",
    _presence("disappeared"),
    EvidenceRole.BOOKKEEPING,
    required=frozenset({"side"}),
    optional=frozenset({"deployment_type", "megafauna", "home_nation"}),
    rule=Rule.ARMY_PRESENCE,
    base=Significance.MINOR,
    reason=UNEXAMINED,
)

FACTION_ARMIES_CHANGED = EventKind(
    "faction.armies_changed",
    list_changed,
    EvidenceRole.BOOKKEEPING,
    required=frozenset({"transition"}),
    optional=frozenset({"member", "before", "after"}),
    base=Significance.TRIVIAL,
    reason=UNEXAMINED,
)
NATION_ARMIES_CHANGED = EventKind(
    "nation.armies_changed",
    list_changed,
    EvidenceRole.BOOKKEEPING,
    required=frozenset({"transition"}),
    optional=frozenset({"member", "before", "after"}),
    base=Significance.TRIVIAL,
    reason=UNEXAMINED,
)
REGION_ARMIES_CHANGED = EventKind(
    "region.armies_changed",
    list_changed,
    EvidenceRole.BOOKKEEPING,
    required=frozenset({"transition"}),
    optional=frozenset({"member", "before", "after"}),
    base=Significance.TRIVIAL,
    reason=UNEXAMINED,
)


def _army_count(change: str) -> Callable[[Event], str]:
    def describe(event: Event) -> str:
        return (
            f"{role(event, Role.ACTOR)} {change} its standard armies: {attribute_label(event, 'before')} -> "
            f"{attribute_label(event, 'after')}"
        )

    return describe


def _navy_established(event: Event) -> str:
    return f"{role(event, Role.ACTOR)} established a navy ({count(event.attribute('navies'), 'naval army')})"


_ARMY_COUNT = frozenset({"before", "after", "gdp_rank", "strength_rank"})
MILITARY_BUILDUP = narrative_kind(
    "nation.military_buildup",
    _army_count("built up"),
    required=_ARMY_COUNT,
    optional=TRANSFERRED,
    base=Significance.MAJOR,
    reason=UNEXAMINED,
    share=ShareOf.ACTOR,
    scaling=Scaling.POWER,
)
DEMOBILIZATION = narrative_kind(
    "nation.demobilization",
    _army_count("demobilized"),
    required=_ARMY_COUNT,
    optional=TRANSFERRED,
    base=Significance.MAJOR,
    reason=UNEXAMINED,
    share=ShareOf.ACTOR,
    scaling=Scaling.POWER,
)
NUCLEAR_DETONATIONS_CHANGED = EventKind(
    "region.nuclear_detonations_changed",
    contextual("nuclear detonations", EntityDomain.NATION),
    EvidenceRole.BOOKKEEPING,
    required=TRANSITION | {"nation_before", "nation_after"},
    base=Significance.TRIVIAL,
    reason=Reason(Principle.TRIVIAL_IS_A_ROLE, "evidence for the nuclear strikes that cite the count", revision=1),
)
NAVY_ESTABLISHED = narrative_kind(
    "nation.navy_established",
    _navy_established,
    required=frozenset({"navies", "gdp_rank", "strength_rank"}),
    base=Significance.MAJOR,
    reason=UNEXAMINED,
    share=ShareOf.ACTOR,
    scaling=Scaling.POWER,
)

KINDS = (
    REGION_CHANGED,
    FACTION_CHANGED,
    DESTROYED_CHANGED,
    STRENGTH_CHANGED,
    TYPE_CHANGED,
    DEPLOYMENT_TYPE_CHANGED,
    HOME_REGION_CHANGED,
    APPEARED,
    DISAPPEARED,
    FACTION_ARMIES_CHANGED,
    NATION_ARMIES_CHANGED,
    REGION_ARMIES_CHANGED,
    NUCLEAR_DETONATIONS_CHANGED,
    MILITARY_BUILDUP,
    DEMOBILIZATION,
    NAVY_ESTABLISHED,
)
