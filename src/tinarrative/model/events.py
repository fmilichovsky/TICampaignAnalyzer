"""Structured events: categorized claims backed by literal state changes; prose is not part of this model.

Attributes are literal copies of normalized values, never a reinterpretation. An inferred event's ``sources``
include every source of its ``constituents``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Final

from .changes import StateChange
from .contributions import Contribution, Source
from .entities import EntityRef
from .evidence import SourceLocation
from .values import FieldValue, Observed, Unknown, to_jsonable

if TYPE_CHECKING:
    from .kinds import Measure, Rule  # the kind contract builds on events


class EventStatus(StrEnum):
    OBJECTIVE = "objective"
    INFERRED = "inferred"


class Confidence(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Significance(StrEnum):
    """How much an event matters to a campaign history; independent of confidence (ADR-0011).

    Assigned by ``tinarrative.narrative.significance``; ``SIGNIFICANCE_ORDER`` is the ranking. Each level is a fixed
    band of the 0-100 ``Event.score`` (``SCORE_BANDS``). What each level means to a reader is stated in
    ``docs/editorial-direction.md``.
    """

    TRIVIAL = "trivial"
    MINOR = "minor"
    """The default for an unclassified type."""
    MAJOR = "major"
    CAMPAIGN_DEFINING = "campaign_defining"

    @property
    def rank(self) -> int:
        return SIGNIFICANCE_ORDER.index(self)

    @property
    def band(self) -> tuple[int, int]:
        """The lowest and highest score of this level, both inclusive."""
        return SCORE_BANDS[self]

    @property
    def base(self) -> int:
        """The band's midpoint: the score of an event whose type alone decides its level."""
        low, high = self.band
        return (low + high) // 2

    @classmethod
    def of(cls, score: int) -> Significance:
        """The level whose band holds ``score``; ``ValueError`` outside 0-100 or for a non-integer."""
        if isinstance(score, bool) or not isinstance(score, int):
            raise ValueError(f"a significance score is an integer, not {score!r}")
        for level, (low, high) in SCORE_BANDS.items():
            if low <= score <= high:
                return level
        raise ValueError(f"a significance score runs 0-100, not {score}")


SIGNIFICANCE_ORDER: tuple[Significance, ...] = (
    Significance.TRIVIAL,
    Significance.MINOR,
    Significance.MAJOR,
    Significance.CAMPAIGN_DEFINING,
)
"""Least to most significant; compare levels through ``Significance.rank``, never by enum declaration order."""

SCORE_BANDS: Mapping[Significance, tuple[int, int]] = {
    Significance.TRIVIAL: (0, 24),
    Significance.MINOR: (25, 49),
    Significance.MAJOR: (50, 74),
    Significance.CAMPAIGN_DEFINING: (75, 100),
}
"""Fixed, so an event's score and level can never disagree; the scaling that moves a score is configured."""

SCORE_MIN: Final = 0
SCORE_MAX: Final = 100
"""The bounds of an ``Event.score``."""

UNSCORED: Final = -1
"""The ``Event.score`` default: replaced by the base of the event's level on construction."""


@dataclass(frozen=True)
class SignificanceBasis:
    """How a share moved an event's score: ``score = base + scale``, clipped at 100 and at the bottom of minor (of
    trivial for a trivial base); ``scale`` is what the kind's scaling made of ``share`` (ADR-0011)."""

    base: int
    measure: Measure
    share: float
    scale: int
    entities: tuple[EntityRef, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "base": self.base,
            "measure": self.measure.value,
            "share": float(f"{self.share:.6g}"),
            "scale": self.scale,
            "entities": [to_jsonable(ref) for ref in self.entities],
        }


class DateBasis(StrEnum):
    """What a date of an event is derived from."""

    INTERVAL = "interval"
    """A snapshot's date, which only bounds the change. ``date`` and ``end`` are that of the snapshot first showing the
    new state, so the change happened by then; ``start`` is that of the snapshot before, so it happened after."""
    RECORD = "record"
    """The date carried by a save-carried record entry cited among the sources."""


class Role(StrEnum):
    """What part an entity plays in a narrative event (ADR-0009); ``ROLE_ORDER`` is the ranking."""

    ACTOR = "actor"
    TARGET = "target"
    SIDE = "side"
    BENEFICIARY = "beneficiary"
    LOSER = "loser"
    ASSISTING = "assisting"
    LOCATION = "location"
    BODY = "body"
    THEATRE = "theatre"

    @property
    def rank(self) -> int:
        return ROLE_ORDER.index(self)


ROLE_ORDER: tuple[Role, ...] = (
    Role.ACTOR,
    Role.TARGET,
    Role.SIDE,
    Role.BENEFICIARY,
    Role.LOSER,
    Role.ASSISTING,
    Role.LOCATION,
    Role.BODY,
    Role.THEATRE,
)
"""The order roles are listed in; compare through ``Role.rank``."""


class SourceRole(StrEnum):
    PRIMARY = "primary"
    """The change the event is directly about; every event has at least one."""
    CORROBORATING = "corroborating"
    """A further literal change consistent with the primary one (for example the mirrored membership list)."""


@dataclass(frozen=True)
class EventSource:
    """One literal change cited by an event.

    ``member`` names the element of a membership change (or the key of a record entry) the event is about,
    when the change covers several. ``entry`` is the location of the cited record entry
    (``RecordSet.entry_location``) for record-backed sources.
    """

    change: StateChange
    role: SourceRole = SourceRole.PRIMARY
    member: FieldValue | None = None
    entry: SourceLocation | None = None

    @property
    def sort_key(self) -> tuple[int, tuple[str, int, int, str, str], str]:
        return (0 if self.role is SourceRole.PRIMARY else 1, self.change.sort_key, _member_key(self.member))

    def to_dict(self) -> dict[str, Any]:
        return {
            "role": self.role.value,
            "member": to_jsonable(self.member),
            "entry": self.entry.to_dict() if self.entry else None,
            "change": self.change.to_dict(),
        }


def _member_key(member: FieldValue | None) -> str:
    if isinstance(member, EntityRef):
        return str(member.entity_id)
    return json.dumps(to_jsonable(member), sort_keys=True, ensure_ascii=True)


@dataclass(frozen=True)
class Standing:
    """A narrative event as it stood at the later save of ``interval``, one of its intervals but the last (glossary:
    Standing; ADR-0025). Its ID, type, level and start are the event's."""

    interval: str
    attributes: tuple[tuple[str, Observed], ...]
    roles: tuple[tuple[Role, EntityRef], ...]
    end: Observed
    end_basis: DateBasis | None
    open: bool

    def __post_init__(self) -> None:
        object.__setattr__(self, "attributes", tuple(sorted(self.attributes, key=lambda item: item[0])))
        object.__setattr__(self, "roles", _sorted_roles(self.roles))

    def to_dict(self) -> dict[str, Any]:
        return {
            "attributes": {key: to_jsonable(value) for key, value in self.attributes},
            "roles": _roles_dict(self.roles),
            "end": to_jsonable(self.end),
            "end_basis": None if self.end_basis is None else self.end_basis.value,
            "open": self.open,
        }


@dataclass(frozen=True)
class Event:
    """A categorized, evidence-backed narrative event; sorted deterministically on construction.

    ``not_before`` is the date of the interval's earlier snapshot; it and ``date`` may be ``Unknown``.
    ``significance`` and ``score`` are set by the narrative stage; analyzers leave the defaults. A score left
    ``UNSCORED`` becomes the level's base, and one outside the level's band raises ``ValueError``. The stage also sets
    ``context_rule``, the kind's context rule when it decided the level (``None`` when the base level stood); it is not
    part of ``to_dict``. It sets ``contributions``, what each source of variation added to the event's own score, and
    ``own`` where the events it cites raised ``score`` above that own score (ADR-0036). Only a narrative event has
    non-empty ``intervals``; for every other event the span, ``open``, ``roles`` and ``standings`` fields keep their
    defaults. ``standings`` are in interval order.
    """

    id: str
    event_type: str
    status: EventStatus
    confidence: Confidence
    date: Observed
    date_basis: DateBasis
    not_before: Observed
    sources: tuple[EventSource, ...]
    entities: tuple[EntityRef, ...]
    attributes: tuple[tuple[str, Observed], ...] = ()
    significance: Significance = Significance.MINOR
    score: int = UNSCORED
    significance_basis: SignificanceBasis | None = None
    context_rule: Rule | None = None
    constituents: tuple[str, ...] = ()
    start: Observed = None
    start_basis: DateBasis | None = None
    end: Observed = None
    end_basis: DateBasis | None = None
    open: bool = False
    intervals: tuple[str, ...] = ()
    roles: tuple[tuple[Role, EntityRef], ...] = ()
    standings: tuple[Standing, ...] = ()
    contributions: tuple[Contribution, ...] = ()
    """One per source of variation that read an input for this event, in source order; its points may be zero."""
    own: int | None = None
    """The own score, below ``score`` when a cited event raised it; ``None`` when ``score`` is the own score."""

    def __post_init__(self) -> None:
        sources = [contribution.source for contribution in self.contributions]
        if len(set(sources)) != len(sources):
            raise ValueError(f"event {self.id}: one contribution per source, not {[str(item) for item in sources]}")
        if self.score == UNSCORED:
            object.__setattr__(self, "score", self.significance.base)
        elif Significance.of(self.score) is not self.significance:
            raise ValueError(f"event {self.id}: score {self.score} is outside the {self.significance} band")
        if self.own is not None and not SCORE_MIN <= self.own < self.score:
            raise ValueError(f"event {self.id}: an own score of {self.own} is not below its score of {self.score}")
        object.__setattr__(self, "sources", tuple(sorted(self.sources, key=lambda source: source.sort_key)))
        object.__setattr__(self, "constituents", tuple(sorted(set(self.constituents))))
        object.__setattr__(self, "entities", _unique(self.entities))
        object.__setattr__(self, "attributes", tuple(sorted(self.attributes, key=lambda item: item[0])))
        object.__setattr__(self, "roles", _sorted_roles(self.roles))
        order = list(Source)
        object.__setattr__(
            self, "contributions", tuple(sorted(self.contributions, key=lambda item: order.index(item.source)))
        )

    @property
    def own_score(self) -> int:
        """The score the event's own contributions made, before the events it cites raised it (ADR-0011)."""
        return self.score if self.own is None else self.own

    @property
    def occurrence(self) -> int | None:
        """The occurrence its novelty contribution read; ``None`` without one."""
        found = self.contribution(Source.NOVELTY)
        return None if found is None else int(found.input)

    def contribution(self, source: Source) -> Contribution | None:
        return next((item for item in self.contributions if item.source is source), None)

    @property
    def is_narrative(self) -> bool:
        return bool(self.intervals)

    @property
    def sort_key(self) -> tuple[str, str, str]:
        """Date (undated first), type, ID; a narrative event is placed by its start, where a history lists it."""
        placed = self.start if self.is_narrative else self.date
        date = "" if isinstance(placed, Unknown) else str(placed)
        return (date, self.event_type, self.id)

    def attribute(self, name: str) -> Observed:
        for key, value in self.attributes:
            if key == name:
                return value
        return Unknown()

    def to_dict(self) -> dict[str, Any]:
        """The event as JSON; the narrative fields only for a narrative event."""
        document = {
            "id": self.id,
            "event_type": self.event_type,
            "status": self.status.value,
            "confidence": self.confidence.value,
            "significance": self.significance.value,
            "score": self.score,
            "date": to_jsonable(self.date),
            "date_basis": self.date_basis.value,
            "not_before": to_jsonable(self.not_before),
            "entities": [to_jsonable(ref) for ref in self.entities],
            "attributes": {key: to_jsonable(value) for key, value in self.attributes},
            "sources": [source.to_dict() for source in self.sources],
            "constituents": list(self.constituents),
        }
        if self.significance_basis is not None:
            document["significance_basis"] = self.significance_basis.to_dict()
        if self.contributions:
            document["contributions"] = [contribution.to_dict() for contribution in self.contributions]
        if self.is_narrative:
            document.update(
                {
                    "start": to_jsonable(self.start),
                    "start_basis": None if self.start_basis is None else self.start_basis.value,
                    "end": to_jsonable(self.end),
                    "end_basis": None if self.end_basis is None else self.end_basis.value,
                    "open": self.open,
                    "intervals": list(self.intervals),
                    "roles": _roles_dict(self.roles),
                }
            )
            if self.standings:
                document["standings"] = {standing.interval: standing.to_dict() for standing in self.standings}
        return document


def _sorted_roles(roles: tuple[tuple[Role, EntityRef], ...]) -> tuple[tuple[Role, EntityRef], ...]:
    return tuple(sorted(set(roles), key=lambda item: (item[0].rank, item[1].entity_id.sort_key)))


def _roles_dict(roles: tuple[tuple[Role, EntityRef], ...]) -> list[dict[str, Any]]:
    return [{"role": role.value, "entity": to_jsonable(ref)} for role, ref in roles]


def _unique(refs: tuple[EntityRef, ...]) -> tuple[EntityRef, ...]:
    seen: set[EntityRef] = set()
    result: list[EntityRef] = []
    for ref in refs:
        if ref not in seen:
            seen.add(ref)
            result.append(ref)
    return tuple(result)
