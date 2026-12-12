"""Alien presence on Earth as the region sub-states show it: crashdowns, landings, facilities, xenoforming."""

from __future__ import annotations

from ..model.events import Event, Significance
from ..model.kinds import UNEXAMINED, EventKind
from ..model.values import Unknown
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
    optional=frozenset({"crashdown_time"}),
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

KINDS = (CRASHDOWN_CHANGED, LANDING_CHANGED, ALIEN_FACILITY_CHANGED, XENOFORMING_CHANGED)
