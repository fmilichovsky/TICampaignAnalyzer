"""Novelty: a kind's early occurrences are lifted above what they would otherwise score (ADR-0031)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

import pytest

from tests.narrative.support import atomic, narrative_fixture_kind, nation
from tinarrative.kinds.narrative import narrative_kind
from tinarrative.model.contributions import Contribution, Source
from tinarrative.model.entities import EntityDomain, EntityId
from tinarrative.model.events import SCORE_MAX, Event, Significance
from tinarrative.model.kinds import UNEXAMINED, EventKind, Novelty, Scaling, ShareOf
from tinarrative.narrative.aggregation import Join, MemberGate, NarrativeBuilder, aggregate
from tinarrative.narrative.novelty import lift, lifted, occurrences
from tinarrative.narrative.scalings import LEVEL_POINTS
from tinarrative.narrative.shares import SaveShares
from tinarrative.narrative.significance import IntervalShares, score_event
from tinarrative.narrative.situation import SituationReport
from tinarrative.narrative.stream import EventStream

KEYS = tuple(f"2032-{month:02d}-01T00:00:00" for month in range(1, 13))
GERMANY = nation("1", "Germany")
NOVEL = "test.novel"


def novel_kind(lasts: int, base: Significance = Significance.MINOR, event_type: str = NOVEL) -> EventKind:
    return EventKind(
        event_type,
        lambda event: event.id,
        frozenset(),
        base=base,
        reason=UNEXAMINED,
        novelty=Novelty(lasts, UNEXAMINED),
    )


def registry(*kinds: EventKind) -> Callable[[str], EventKind | None]:
    return {kind.event_type: kind for kind in kinds}.get


def happening(index: int, event_type: str = NOVEL, level: Significance = Significance.MINOR, **fields: object) -> Event:
    """An atomic event of ``event_type`` in the ``index``-th interval, scored at ``level``'s base unless a ``score``
    is given."""
    return atomic(f"{event_type}/{index}", KEYS[index], significance=level, **fields)  # type: ignore[arg-type]


# --- The lift ---------------------------------------------------------------------------------------------


def test_the_first_occurrence_rises_one_level_and_each_repeat_an_even_step_less() -> None:
    novelty = Novelty(5, UNEXAMINED)

    steps = [lift(novelty, occurrence) for occurrence in range(1, 8)]

    assert steps[0] == LEVEL_POINTS
    assert steps[:5] == sorted(steps[:5], reverse=True) and min(steps[:5]) > 0
    assert len({first - second for first, second in zip(steps[:5], steps[1:5], strict=False)}) == 1
    assert steps[5:] == [0, 0]


def test_a_novelty_that_lasts_five_lifts_by_a_fifth_of_a_level_less_at_each_repeat() -> None:
    fifths = [LEVEL_POINTS * remaining // 5 for remaining in range(5, 0, -1)]

    assert [lift(Novelty(5, UNEXAMINED), occurrence) for occurrence in range(1, 6)] == fifths


def test_a_novelty_that_lasts_once_lifts_only_the_first() -> None:
    assert [lift(Novelty(1, UNEXAMINED), occurrence) for occurrence in (1, 2)] == [LEVEL_POINTS, 0]


def points(event: Event) -> int:
    """The points the event's novelty contribution added; 0 without one."""
    found = event.contribution(Source.NOVELTY)
    return 0 if found is None else found.points


# --- Atomic events ----------------------------------------------------------------------------------------


def test_the_first_occurrences_of_an_atomic_kind_are_lifted_and_later_ones_are_not() -> None:
    lasts = 3
    events = [happening(index) for index in range(lasts + 2)]

    result = lifted(events, registry(novel_kind(lasts)))

    assert [event.occurrence for event in result] == list(range(1, lasts + 3))
    assert [points(event) for event in result] == [lift(Novelty(lasts, UNEXAMINED), n) for n in range(1, lasts + 3)]
    for before, after in zip(events, result, strict=True):
        assert after.score == before.score + points(after)
        assert after.significance is Significance.of(after.score)
    assert result[0].significance is Significance.MAJOR
    assert result[-1] == replace(events[-1], contributions=(Contribution(Source.NOVELTY, lasts + 2, 0),))


def test_no_lift_takes_a_score_past_one_hundred() -> None:
    events = [happening(index, level=Significance.CAMPAIGN_DEFINING, score=SCORE_MAX - 3) for index in range(2)]

    result = lifted(events, registry(novel_kind(2, Significance.CAMPAIGN_DEFINING)))

    assert [event.score for event in result] == [SCORE_MAX, SCORE_MAX]
    assert all(points(event) > 0 for event in result)


def test_a_kind_without_a_novelty_is_never_lifted() -> None:
    plain = replace(novel_kind(1), novelty=None)
    events = [happening(index) for index in range(3)]

    assert lifted(events, registry(plain)) == events
    assert lifted(events, registry()) == events


def test_a_trivial_event_is_neither_counted_nor_lifted() -> None:
    staked = happening(0, level=Significance.TRIVIAL)
    first, second = happening(1), happening(2)

    result = lifted([staked, first, second], registry(novel_kind(2)))

    assert result[0] == staked and staked.occurrence is None
    assert [event.occurrence for event in result[1:]] == [1, 2]
    assert points(result[1]) == LEVEL_POINTS


def test_a_lift_adds_to_a_score_a_share_has_moved() -> None:
    kind = replace(novel_kind(2), share=ShareOf.NATION, scaling=Scaling.POWER)
    event = replace(happening(0), entities=(GERMANY,))
    shares = SaveShares(power={EntityId(EntityDomain.NATION, "1"): 0.3}, population={}, control_points={})
    moved = score_event(kind, event, shares=IntervalShares(shares, shares))
    assert moved.basis is not None and moved.score != Significance.MINOR.base
    scored = replace(
        event, score=moved.score, significance=Significance.of(moved.score), significance_basis=moved.basis
    )

    [result] = lifted([scored], registry(kind))

    assert result.score == min(SCORE_MAX, moved.score + LEVEL_POINTS)
    assert result.significance_basis == moved.basis


def test_a_lift_goes_into_the_own_score_before_the_cited_maximum_is_taken_again() -> None:
    own = Significance.MINOR.base
    cited_max = Significance.MAJOR.band[1]
    raised_by_citation = replace(happening(0, level=Significance.MAJOR, score=cited_max), own=own)

    [result] = lifted([raised_by_citation], registry(novel_kind(1)))

    assert result.own_score == own + LEVEL_POINTS
    assert result.score == cited_max  # the lift adds nothing on top of the cited score


def test_events_no_date_tells_apart_take_the_streams_order_on_every_run() -> None:
    same_day = [atomic(f"{NOVEL}/{name}", KEYS[0]) for name in ("b", "a", "c")]
    kinds = registry(novel_kind(3))

    runs = [lifted(order, kinds) for order in (same_day, same_day[::-1], [same_day[1], same_day[2], same_day[0]])]

    places = [{event.id: event.occurrence for event in run} for run in runs]
    assert places[0] == places[1] == places[2]
    assert sorted(places[0].values()) == [1, 2, 3]


def test_one_count_spans_every_event_type_a_prefix_kind_covers() -> None:
    kind = novel_kind(3, event_type="test.prefixed.*")
    events = [atomic(f"test.prefixed.{name}/{index}", KEYS[index]) for index, name in enumerate(("one", "two"))]

    result = lifted(events, lambda event_type: kind if event_type.startswith(kind.prefix) else None)

    assert [event.occurrence for event in result] == [1, 2]


def test_every_non_trivial_event_has_an_occurrence_whether_or_not_its_kind_declares_a_novelty() -> None:
    events = [happening(0, "test.plain"), happening(1, "test.plain", Significance.TRIVIAL), happening(2, "test.plain")]

    assert occurrences(events, registry()) == {events[0].id: 1, events[2].id: 2}


# --- Narrative events -------------------------------------------------------------------------------------

ARC = "test.novel.arc"
GATHERED = "test.gathered"


@dataclass(frozen=True)
class EachRule:
    """Emits one ``kind`` event per event of ``source``, citing it."""

    name: str
    kind: EventKind
    source: str
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()
    window_days: int | None = None

    @property
    def emitted_types(self) -> frozenset[str]:
        return frozenset({self.kind.event_type})

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        return [
            build.event(self.kind, id_parts=[event.id], constituents=[event], roles=[], join=Join.ENTITY)
            for event in stream
            if event.event_type == self.source
        ]


@dataclass(frozen=True)
class GatherRule:
    """Emits one ``test.gathered`` citing every event its gate admits, and records what it saw."""

    name: str
    gate: MemberGate
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()
    window_days: int | None = None
    seen: list[Event] = None  # type: ignore[assignment]

    @property
    def emitted_types(self) -> frozenset[str]:
        return frozenset({GATHERED})

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        self.seen.extend(stream)
        members = [event for event in stream if self.gate.admits(event)]
        if not members:
            return []
        kind = narrative_fixture_kind(GATHERED)
        return [build.event(kind, id_parts=["all"], constituents=members, roles=[], join=Join.ENTITY)]


def arc_kind(lasts: int) -> EventKind:
    return narrative_kind(
        ARC,
        lambda event: event.id,
        frozenset(),
        base=Significance.MINOR,
        reason=UNEXAMINED,
        novelty=Novelty(lasts, UNEXAMINED),
    )


def test_a_narrative_kinds_events_are_lifted_the_same_way() -> None:
    kind = arc_kind(2)
    stream = [happening(index, "test.source") for index in range(3)]

    built = aggregate(stream, (), [EachRule("arcs", kind, "test.source")], kinds=registry(kind))

    assert [event.occurrence for event in built] == [1, 2, 3]
    assert [points(event) for event in built] == [lift(Novelty(2, UNEXAMINED), n) for n in (1, 2, 3)]
    assert built[0].score == Significance.MINOR.base + LEVEL_POINTS


def test_a_narrative_event_that_cites_a_lifted_event_is_never_below_it() -> None:
    novel = novel_kind(1)
    first = lifted([happening(0)], registry(novel))[0]
    citing = narrative_fixture_kind("test.citing.arc", Significance.TRIVIAL)

    [built] = aggregate([first], (), [EachRule("cites", citing, NOVEL)], kinds=registry(novel, citing))

    assert built.score >= first.score > Significance.MINOR.base


def test_a_narrative_event_is_lifted_before_a_rule_that_reads_it_runs() -> None:
    kind = arc_kind(1)
    gate = MemberGate(ARC, frozenset({Significance.MAJOR}), minimum=1)
    reader = GatherRule("gather", gate, reads=frozenset({ARC}), seen=[])
    stream = [happening(index, "test.source") for index in range(2)]

    built = aggregate(stream, (), [EachRule("arcs", kind, "test.source"), reader], kinds=registry(kind))

    arcs = [event for event in reader.seen if event.event_type == ARC]
    assert [points(event) > 0 for event in arcs] == [True, False]
    [gathered] = [event for event in built if event.event_type == GATHERED]
    assert gathered.constituents == (arcs[0].id,)


def test_a_member_gate_judges_a_lifted_atomic_event_at_its_lifted_level() -> None:
    kinds = registry(novel_kind(1))
    stream = lifted([happening(index) for index in range(2)], kinds)
    reader = GatherRule("gather", MemberGate(NOVEL, frozenset({Significance.MAJOR}), minimum=1), seen=[])

    [gathered] = aggregate(stream, (), [reader], kinds=kinds)

    assert gathered.constituents == (stream[0].id,)


# --- Declaration ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("lasts", [0, -1, 1.5, True, "3"])
def test_a_novelty_lasts_a_positive_whole_number_of_occurrences(lasts: object) -> None:
    with pytest.raises(ValueError, match="positive whole number"):
        Novelty(lasts, UNEXAMINED)  # type: ignore[arg-type]
