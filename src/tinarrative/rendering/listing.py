"""Which events a sequence report lists, shared by the Markdown and the JSON renderer so the two cannot drift.

With a narrative, an atomic event is listed only as a transitive constituent of a listed narrative event, and only when
``constituents`` is ``"all"``; a cited narrative event is listed whatever its significance, as a digest when it is a
member (``_split``).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final, Literal

from ..kinds import kind_for
from ..model.events import Event, Significance
from ..sequence import IntervalResult, event_stream

Constituents = Literal["all", "none"]
CONSTITUENTS: Final[tuple[Constituents, ...]] = ("all", "none")
EVENTS_MIN_SIGNIFICANCE: Final = Significance.TRIVIAL
"""What ``events`` lists without ``--min-significance``."""
EVENTS_CONSTITUENTS: Final[Constituents] = "none"
"""What ``events`` lists without ``--constituents``."""

WITHHELD: Final = "omitted with --constituents none"
NOT_CITED: Final = "omitted: not cited by a listed narrative event"


@dataclass(frozen=True)
class Listing:
    """``constituents`` is ``None`` when atomic events are filtered by significance; else it holds the objective and
    inferred events the listed narrative events are built from, with ``--constituents all``, and none otherwise.
    ``digested`` maps each narrative event listed as a digest to the narrative event it is a member of; ``narrative``
    holds both kinds.
    """

    minimum: Significance
    narrative: tuple[Event, ...] | None
    constituents: frozenset[str] | None
    mode: Constituents
    digested: Mapping[str, str] = field(default_factory=dict)

    def keeps(self, event: Event) -> bool:
        if self.constituents is None:
            return event.significance.rank >= self.minimum.rank
        return event.id in self.constituents

    def kept(self, events: Iterable[Event]) -> tuple[Event, ...]:
        return tuple(event for event in events if self.keeps(event))

    @property
    def filters(self) -> bool:
        """Whether an atomic event can be left out at all."""
        return self.constituents is not None or self.minimum is not Significance.TRIVIAL

    def reason(self, event: Event) -> str:
        """Why an atomic event is not listed, completing ``N events ...``."""
        if self.constituents is None:
            return f"below {self.minimum.value} significance omitted"
        if self.mode == "none":
            return WITHHELD
        return NOT_CITED

    def omissions(self, events: Iterable[Event]) -> list[tuple[int, str]]:
        """How many of ``events`` are not listed, per reason, in a fixed order."""
        counts = Counter(self.reason(event) for event in events if not self.keeps(event))
        order = (f"below {self.minimum.value} significance omitted", WITHHELD, NOT_CITED)
        return [(counts[reason], reason) for reason in order if counts[reason]]


def listing(
    intervals: Sequence[IntervalResult],
    narrative: Sequence[Event] | None,
    *,
    minimum: Significance,
    constituents: Constituents = "none",
) -> Listing:
    if narrative is None:
        return Listing(minimum, None, None, constituents)
    roots = {event.id for event in narrative if event.significance.rank >= minimum.rank}
    full, digested = _split(narrative, roots)
    atomic: dict[str, Event] = {}
    if constituents != "none":
        narrative_ids = {event.id for event in narrative}
        stream = {event.id: event for event in event_stream(intervals)}
        pending = [constituent for event in narrative if event.id in full for constituent in event.constituents]
        while pending:
            current = pending.pop()
            if current in narrative_ids or current in atomic:
                continue
            found = stream.get(current)
            if found is None:
                continue
            atomic[current] = found
            pending.extend(found.constituents)
    return Listing(
        minimum,
        tuple(event for event in narrative if event.id in full or event.id in digested),
        frozenset(atomic),
        constituents,
        digested,
    )


def _split(narrative: Sequence[Event], roots: set[str]) -> tuple[set[str], dict[str, str]]:
    """The narrative events listed in full, and those listed as digests with the narrative event citing them.

    An event is decided after every event citing it (citations only reach earlier layers, so this terminates): in full
    when a full non-digesting event cites it, else a digest when a full
    event whose kind ``digests_members`` cites it, else in full when it is a root. Such an event tells its members
    together: a member only it cites is a digest whatever its own significance, and the member's own constituents are
    not reached through it.
    """
    by_id = {event.id: event for event in narrative}
    citers: dict[str, list[Event]] = defaultdict(list)
    for event in sorted(narrative, key=lambda item: item.sort_key):
        for constituent in event.constituents:
            if constituent in by_id:
                citers[constituent].append(event)
    full: set[str] = set()
    digested: dict[str, str] = {}
    decided: set[str] = set()

    def decide(identifier: str) -> None:
        if identifier in decided:
            return
        decided.add(identifier)
        for citer in citers[identifier]:
            decide(citer.id)
        listing_citers = [citer for citer in citers[identifier] if citer.id in full]
        waves = [citer for citer in listing_citers if _digests_members(citer)]
        if len(waves) < len(listing_citers):
            full.add(identifier)
        elif waves:
            digested[identifier] = waves[0].id
        elif identifier in roots:
            full.add(identifier)

    for identifier in by_id:
        decide(identifier)
    return full, digested


def _digests_members(event: Event) -> bool:
    kind = kind_for(event.event_type)
    return kind is not None and kind.digests_members
