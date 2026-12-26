"""Wars, the nation lists that corroborate them, and the arc of each war."""

from __future__ import annotations

from ..model.entities import EntityDomain
from ..model.events import Event, Role, Significance
from ..model.kinds import UNEXAMINED, EventKind, Reason, Scaling, ShareOf, Template
from ..model.principles import Principle
from ..model.values import Unknown
from .narrative import role
from .text import attribute_label, attribute_text, list_changed, plain, region_count, subject_label, transition_label


def _side_list(event: Event) -> str:
    nations = ", ".join(ref.label() for ref in event.entities[1:] if ref.entity_id.domain is EntityDomain.NATION)
    return f"nations {nations}" if nations else "no nations"


def _presence(verb: str) -> Template:
    def describe(event: Event) -> str:
        text = f"{subject_label(event)} {verb}"
        if not isinstance(event.attribute("started_on"), Unknown):
            text += f"; start date {attribute_text(event, 'started_on')}"
        return f"{text}; {_side_list(event)}"

    return describe


def _alliance_changed(event: Event) -> str:
    added = event.attribute("transition") == "added"
    member = attribute_label(event, "member")
    movement = "added to" if added else "removed from"
    return f"{member} {movement} the {attribute_text(event, 'side')} side of {subject_label(event)}"


def _alliance_list(side: str) -> Template:
    """``<member> added to the <side> alliance list of <war>`` (``removed from``), or the literal transition."""

    def describe(event: Event) -> str:
        transition = event.attribute("transition")
        if transition == "unresolved":
            return f"{subject_label(event)} {transition_label(event, f'{side} alliance list')}"
        movement = "added to" if transition == "added" else "removed from"
        return f"{attribute_label(event, 'member')} {movement} the {side} alliance list of {subject_label(event)}"

    return describe


APPEARED = EventKind(
    "war.appeared",
    _presence("appeared"),
    frozenset({"side"}),
    optional=frozenset({"started_on"}),
    base=Significance.MINOR,
    reason=Reason(
        Principle.EVIDENCE_NEVER_OUTRANKS_ITS_READING,
        "a war starting is a step of the war, which its arc may judge as detail by who fights",
        revision=1,
    ),
)
DISAPPEARED = EventKind(
    "war.disappeared",
    _presence("disappeared"),
    frozenset({"side"}),
    base=Significance.MINOR,
    reason=Reason(
        Principle.EVIDENCE_NEVER_OUTRANKS_ITS_READING,
        "a war ending is a step of the war, which its arc may judge as detail by who fought",
        revision=1,
    ),
)
ALLIANCE_CHANGED = EventKind(
    "war.alliance_changed",
    _alliance_changed,
    frozenset({"side", "member", "transition"}),
    base=Significance.MINOR,
    reason=Reason(
        Principle.EVIDENCE_NEVER_OUTRANKS_ITS_READING,
        "a nation joining or leaving a side is a step of the war, which its arc may judge as detail by who fights",
        revision=1,
    ),
)
ATTACKER_CHANGED = EventKind(
    "war.attacker_changed",
    plain("attacker"),
    required=frozenset({"transition", "before", "after"}),
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
DEFENDER_CHANGED = EventKind(
    "war.defender_changed",
    plain("defender"),
    required=frozenset({"transition", "before", "after"}),
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
LAST_FIGHTING_CHANGED = EventKind(
    "war.last_fighting_changed",
    plain("date of last fighting"),
    required=frozenset({"transition", "before", "after"}),
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
ATTACKING_ALLIANCE_CHANGED = EventKind(
    "war.attacking_alliance_changed",
    _alliance_list("attacking"),
    required=frozenset({"transition"}),
    optional=frozenset({"member", "before", "after"}),
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
DEFENDING_ALLIANCE_CHANGED = EventKind(
    "war.defending_alliance_changed",
    _alliance_list("defending"),
    required=frozenset({"transition"}),
    optional=frozenset({"member", "before", "after"}),
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
NATION_WARS_CHANGED = EventKind(
    "nation.wars_changed",
    list_changed,
    required=frozenset({"transition"}),
    optional=frozenset({"member", "before", "after"}),
    base=Significance.MINOR,
    reason=UNEXAMINED,
)


def _war_arc(event: Event) -> str:
    text = f"{attribute_label(event, 'war')} between {role(event, Role.ACTOR)} and {role(event, Role.TARGET)}"
    regions = event.attribute("regions_transferred")
    if isinstance(regions, tuple) and regions:
        text += f"; {region_count(len(regions))} changed hands between the sides"
    return text


ARC = EventKind(
    "war.arc",
    _war_arc,
    required=frozenset(
        {
            "war",
            "started_on",
            "duration_days",
            "duration_days_at_most",
            "attackers",
            "defenders",
            "side_changes",
            "regions_transferred",
            "conquered_on",
            "nuclear_strikes",
            "metric_shifts",
        }
    ),
    base=Significance.MAJOR,
    reason=Reason(
        Principle.THE_ORDINARY_INSTANCE,
        "a great power's war on a regional power that can fight back, which a reader recalls for who fought whom",
        revision=1,
    ),
    share=ShareOf.CONTESTED_POWER,
    scaling=Scaling.WAR_ARC,
    shared_roles=frozenset({Role.ACTOR, Role.TARGET}),
    narrative=True,
)

KINDS = (
    APPEARED,
    DISAPPEARED,
    ALLIANCE_CHANGED,
    ATTACKER_CHANGED,
    DEFENDER_CHANGED,
    LAST_FIGHTING_CHANGED,
    ATTACKING_ALLIANCE_CHANGED,
    DEFENDING_ALLIANCE_CHANGED,
    NATION_WARS_CHANGED,
    ARC,
)
