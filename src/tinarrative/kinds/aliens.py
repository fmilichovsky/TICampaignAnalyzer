"""Alien presence on Earth as the region sub-states show it: crashdowns, landings, facilities, xenoforming."""

from __future__ import annotations

from ..diff.render import render_value
from ..model.events import Event, Role, Significance
from ..model.kinds import UNEXAMINED, EventKind, Novelty, Reason
from ..model.principles import Principle
from ..model.values import Unknown
from .narrative import count, has_role, role
from .text import TRANSITION, area_label, attribute_text, plain, refs, subject_label, transition_label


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
    optional=frozenset({"nation", "region_template"}),
    base=Significance.MINOR,
    reason=Reason(
        Principle.THE_ORDINARY_INSTANCE,
        "one alien structure going up or coming down in one region is colour the world meets again and again",
        revision=1,
    ),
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


CRASHDOWN = EventKind(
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
    narrative=True,
)
ALIEN_LANDING = EventKind(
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
    narrative=True,
)


def _facilities(event: Event) -> str:
    number = event.attribute("count")
    return f"{render_value(number)} alien {'facility' if number == 1 else 'facilities'}"


def _facilities_built_told(event: Event) -> str:
    return f"{role(event, Role.ACTOR)} built {_facilities(event)} in {area_label(event)}: {refs(event, 'nations')}"


def _facilities_destroyed_told(event: Event) -> str:
    verb = "was" if event.attribute("count") == 1 else "were"
    return f"{_facilities(event)} {verb} destroyed in {area_label(event)}: {refs(event, 'nations')}"


def _megafauna_spawned_told(event: Event) -> str:
    return (
        f"Alien megafauna appeared in {area_label(event)} ({count(event.attribute('count'), 'creature')}): "
        f"{refs(event, 'nations')}"
    )


def _megafauna_killed_told(event: Event) -> str:
    return (
        f"Alien megafauna were killed in {area_label(event)} ({count(event.attribute('count'), 'creature')}): "
        f"{refs(event, 'nations')}"
    )


_GROUP = frozenset({"nations", "count", "area"})
ALIEN_FACILITIES_BUILT = EventKind(
    "nation.alien_facilities_built",
    _facilities_built_told,
    required=_GROUP,
    base=Significance.MINOR,
    reason=Reason(
        Principle.THE_ORDINARY_INSTANCE,
        "the aliens raise another structure or two in a part of the world that has seen them before",
        revision=1,
    ),
    novelty=Novelty(
        2,
        Reason(
            Principle.HOW_LONG_A_NOVELTY_LASTS,
            "the first alien structure raised on Earth and the next, which shows it was no one-off",
            revision=1,
        ),
    ),
    shared_roles=frozenset({Role.TARGET}),
    narrative=True,
)
ALIEN_FACILITIES_DESTROYED = EventKind(
    "nation.alien_facilities_destroyed",
    _facilities_destroyed_told,
    required=_GROUP,
    base=Significance.MINOR,
    reason=Reason(
        Principle.THE_ORDINARY_INSTANCE,
        "alien structures in one part of the world are torn down, a step in the fight over Earth",
        revision=1,
    ),
    novelty=Novelty(
        1,
        Reason(
            Principle.HOW_LONG_A_NOVELTY_LASTS,
            "the first alien structure torn down shows the world they can be beaten",
            revision=1,
        ),
    ),
    shared_roles=frozenset({Role.TARGET}),
    narrative=True,
)
MEGAFAUNA_SPAWNED = EventKind(
    "nation.megafauna_spawned",
    _megafauna_spawned_told,
    required=_GROUP,
    base=Significance.MINOR,
    reason=Reason(
        Principle.THE_ORDINARY_INSTANCE,
        "alien creatures roam out of the alien flora in a part of the world that has met them before",
        revision=1,
    ),
    novelty=Novelty(
        3,
        Reason(
            Principle.HOW_LONG_A_NOVELTY_LASTS,
            "the first few creatures to walk out of the alien flora stay news",
            revision=1,
        ),
    ),
    shared_roles=frozenset({Role.TARGET}),
    narrative=True,
)
MEGAFAUNA_KILLED = EventKind(
    "nation.megafauna_killed",
    _megafauna_killed_told,
    required=_GROUP,
    base=Significance.MINOR,
    reason=Reason(
        Principle.THE_ORDINARY_INSTANCE,
        "alien creatures are brought down in a part of the world that has fought them before",
        revision=1,
    ),
    novelty=Novelty(
        2,
        Reason(
            Principle.HOW_LONG_A_NOVELTY_LASTS,
            "the first creature brought down and the next, which shows it was no fluke",
            revision=1,
        ),
    ),
    shared_roles=frozenset({Role.TARGET}),
    narrative=True,
)

KINDS = (
    CRASHDOWN_CHANGED,
    LANDING_CHANGED,
    ALIEN_FACILITY_CHANGED,
    XENOFORMING_CHANGED,
    CRASHDOWN,
    ALIEN_LANDING,
    ALIEN_FACILITIES_BUILT,
    ALIEN_FACILITIES_DESTROYED,
    MEGAFAUNA_SPAWNED,
    MEGAFAUNA_KILLED,
)
