"""Alien presence on Earth as the region sub-states show it: crashdowns, landings, facilities, xenoforming."""

from __future__ import annotations

from ..model.events import Event, Role, Significance
from ..model.kinds import UNEXAMINED, EventKind, Novelty, Reason
from ..model.principles import Principle
from ..model.values import Unknown
from .narrative import has_role, narrative_kind, role
from .text import TRANSITION, attribute_text, plain, subject_label, transition_label


def _crashdown(event: Event) -> str:
    if event.sources and event.sources[0].change.field == "crashdownTime":
        return f"{subject_label(event)} {transition_label(event, 'crashdown time')}"
    text = f"{subject_label(event)} {transition_label(event, 'crashdown present')}"
    if not isinstance(event.attribute("crashdown_time"), Unknown):
        text += f"; crashdown time {attribute_text(event, 'crashdown_time')}"
    return text


CRASHDOWN_CHANGED = EventKind(
    "region.crashdown_changed",
    _crashdown,
    required=TRANSITION,
    optional=frozenset({"crashdown_time", "nation"}),
    base=Significance.MAJOR,
    reason=UNEXAMINED,
)
LANDING_CHANGED = EventKind(
    "region.landing_changed",
    plain("landing present"),
    required=TRANSITION,
    base=Significance.MAJOR,
    reason=UNEXAMINED,
)
ALIEN_FACILITY_CHANGED = EventKind(
    "region.alien_facility_changed",
    plain("alien facility built"),
    required=TRANSITION,
    base=Significance.MAJOR,
    reason=UNEXAMINED,
)
XENOFORMING_CHANGED = EventKind(
    "region.xenoforming_changed",
    plain("xenoforming level"),
    required=TRANSITION,
    base=Significance.MINOR,
    reason=UNEXAMINED,
)


def _held_by(event: Event) -> str:
    return f", {role(event, Role.TARGET)}" if has_role(event, Role.TARGET) else ""


def _crashdown_told(event: Event) -> str:
    return f"An alien craft crashed down in {role(event, Role.LOCATION)}{_held_by(event)}"


def _landing_told(event: Event) -> str:
    armies = event.attribute("armies")
    return f"{role(event, Role.ACTOR)} landed {armies} armies in {role(event, Role.LOCATION)}{_held_by(event)}"


CRASHDOWN = narrative_kind(
    "region.crashdown",
    _crashdown_told,
    required=frozenset(),
    base=Significance.MINOR,
    reason=Reason(
        Principle.THE_ORDINARY_INSTANCE,
        "a downed craft is colour the world meets again and again, with no fight attached",
        revision=1,
    ),
    novelty=Novelty(
        3,
        Reason(
            Principle.HOW_LONG_A_NOVELTY_LASTS,
            "the first few downed craft stay news before the world stops remarking on them",
            revision=1,
        ),
    ),
)
ALIEN_LANDING = narrative_kind(
    "region.alien_landing",
    _landing_told,
    required=frozenset({"armies"}),
    base=Significance.MAJOR,
    reason=Reason(
        Principle.THE_ORDINARY_INSTANCE,
        "alien war platforms set down on Earth are an episode the history tells, not yet the war itself",
        revision=1,
    ),
    novelty=Novelty(
        2,
        Reason(
            Principle.HOW_LONG_A_NOVELTY_LASTS,
            "the first landing redefines the campaign and the next one still reads as news",
            revision=1,
        ),
    ),
    exclusive_constituents=True,
)

KINDS = (CRASHDOWN_CHANGED, LANDING_CHANGED, ALIEN_FACILITY_CHANGED, XENOFORMING_CHANGED, CRASHDOWN, ALIEN_LANDING)
