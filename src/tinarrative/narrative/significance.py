"""Significance rules: which events a campaign history keeps and which are routine churn. See ADR-0011.

One path scores atomic and narrative events alike; evidence for the entries is in ``docs/game-data-notes/``.
"""

from __future__ import annotations

import logging
import math
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum

from ..analyzers.common import Lookup, Side
from ..analyzers.politics.bands import ALWAYS_MAJOR, COHESION_EXTREMES, UNREST_SEVERE, crossed, crosses
from ..analyzers.space.combat import side_factions
from ..kinds import kind_for
from ..kinds.nations import REGION_NATION_CHANGED
from ..kinds.space import FACTION_COMBAT_RECORDED, SHIP_APPEARED
from ..log import fields as log_fields
from ..log import get_logger
from ..model.body_significance import BodySignificance
from ..model.contributions import Contribution, Source
from ..model.entities import EntityDomain, EntityId, EntityRef
from ..model.events import SIGNIFICANCE_ORDER, Event, Role, Significance, SignificanceBasis
from ..model.kinds import EventKind, Measure, PlaceOf, Rule, Scaling, ShareOf
from ..model.snapshot import SaveSnapshot, is_established
from ..model.values import FrozenMap, Observed, number
from .contributions import body_points, counted, highest_tier, kept_own, own_score
from .milestones import MILESTONE_TEMPLATES
from .novelty import lift
from .scalings import SCALINGS, ScalingSpec, decided_outright, scale
from .shares import ALIEN_MASS_WEIGHT, FLEET_SATURATION, SaveShares, contested_amount, fleet_share, total

__all__ = [
    "CONTRIBUTORS",
    "PLACE_IMPLEMENTATIONS",
    "RULE_IMPLEMENTATIONS",
    "SIGNIFICANCE_ORDER",
    "SHARE_IMPLEMENTATIONS",
    "ContextRule",
    "EventScore",
    "IntervalShares",
    "ShareReading",
    "ShareVariant",
    "Significance",
    "assign_significance",
    "decide",
    "own_score",
    "place_tier",
    "scale",
    "score_event",
    "settled_score",
    "significance_of",
    "starting_scaling",
]

logger = get_logger(__name__)

# --- Thresholds -------------------------------------------------------------------------------------------
# Only what ranks emitted events; thresholds that decide whether an event exists live with its analyzer.

WAR_RELATION = "wars"
"""The ``nation.relation_changed`` relation that names a war; ``allies`` and ``rivals`` are routine diplomacy."""

# --- Context rules ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ContextRule:
    """A kind's context rule: it reads the event, and the snapshot lookup when ``needs_lookup``."""

    judge: Callable[[Event, Lookup | None], Significance | None]
    """``None`` defers to the base level."""
    needs_lookup: bool = False


def _from_event(rule: Callable[[Event], Significance | None]) -> ContextRule:
    return ContextRule(lambda event, lookup: rule(event))


def _from_snapshots(rule: Callable[[Event, Lookup], Significance | None]) -> ContextRule:
    def judge(event: Event, lookup: Lookup | None) -> Significance | None:
        if lookup is None:
            raise ValueError(f"rule {rule.__name__} of {event.event_type} needs the snapshot lookup")
        return rule(event, lookup)

    return ContextRule(judge, needs_lookup=True)


def _subject(event: Event) -> EntityRef | None:
    return event.entities[0] if event.entities else None


def _relation_changed(event: Event) -> Significance | None:
    return Significance.MAJOR if event.attribute("relation") == WAR_RELATION else Significance.MINOR


def _population_changed(event: Event) -> Significance | None:
    """A population drop beyond territory is major, since routine decline is far slower; growth is minor."""
    return Significance.MAJOR if event.attribute("direction") == "drop" else Significance.MINOR


def _space_assets_changed(event: Event) -> Significance | None:
    """A nation's first space defences are major (they appear only late); boost and mission control moves are
    minor."""
    first = event.attribute("statistic") == "spaceDefences" and event.attribute("before") == 0
    return Significance.MAJOR if first else Significance.MINOR


def _staked_hab(event: Event, lookup: Lookup) -> Significance | None:
    """An event of a hab not known to be established (its later state, else its earlier) is trivial: a staked site
    enters the history once its core completes."""
    subject = _subject(event)
    if subject is None:
        return None
    state = lookup.state(subject.entity_id, Side.AFTER) or lookup.state(subject.entity_id, Side.BEFORE)
    return None if is_established(state) else Significance.TRIVIAL


def _staked_hab_destroyed(event: Event, lookup: Lookup) -> Significance | None:
    """An entry tied to a hab not known to be established in the earlier save records no loss; an entry tied to no
    single hab keeps its base level."""
    hab = event.attribute("hab")
    if not isinstance(hab, EntityRef):
        return None
    return None if is_established(lookup.state(hab.entity_id, Side.BEFORE)) else Significance.TRIVIAL


def _band_shift(event: Event) -> Significance | None:
    """Major for a statistic that is always major, a crossing into severe unrest, a crossing of a cohesion extreme or
    two bands crossed, else minor."""
    statistic, before, after = (
        event.attribute("statistic"),
        number(event.attribute("before")),
        number(event.attribute("after")),
    )
    if not isinstance(statistic, str) or before is None or after is None:
        return None
    move = crossed(statistic, before, after)
    bands = move.bands_crossed if move is not None else 0
    if statistic in ALWAYS_MAJOR:
        major = True
    elif statistic == "unrest":
        major = bands >= 2 or crosses(UNREST_SEVERE, before, after)
    elif statistic == "cohesion":
        major = any(crosses(boundary, before, after) for boundary in COHESION_EXTREMES)
    else:
        major = bands >= 2
    return Significance.MAJOR if major else Significance.MINOR


def _collapse_after_strikes(event: Event) -> Significance | None:
    """A population collapse of nuked regions, or one citing nuclear strikes, is campaign defining."""
    nuked = event.attribute("nuked_regions")
    if (isinstance(nuked, tuple) and nuked) or event.attribute("nuclear_strikes") is True:
        return Significance.CAMPAIGN_DEFINING
    return None


def _milestone_tier(event: Event) -> Significance | None:
    """A completion's level is the tier the curated milestone list gives its template."""
    template = event.attribute("template")
    milestone = MILESTONE_TEMPLATES.get(template) if isinstance(template, str) else None
    return milestone.significance if milestone is not None else None


RULE_IMPLEMENTATIONS: Mapping[Rule, ContextRule] = {
    Rule.RELATION_CHANGED: _from_event(_relation_changed),
    Rule.POPULATION_CHANGED: _from_event(_population_changed),
    Rule.SPACE_ASSETS_CHANGED: _from_event(_space_assets_changed),
    Rule.STAKED_HAB: _from_snapshots(_staked_hab),
    Rule.STAKED_HAB_DESTROYED: _from_snapshots(_staked_hab_destroyed),
    Rule.BAND_SHIFT: _from_event(_band_shift),
    Rule.COLLAPSE_AFTER_STRIKES: _from_event(_collapse_after_strikes),
    Rule.MILESTONE_TIER: _from_event(_milestone_tier),
}
"""Every ``Rule``'s implementation."""

# --- Shares -----------------------------------------------------------------------------------------------


class IntervalShares:
    """The shares of the two saves of one interval, the earlier side read first."""

    def __init__(self, before: SaveShares, after: SaveShares) -> None:
        self._saves = {Side.BEFORE: before, Side.AFTER: after}

    def save(self, side: Side) -> SaveShares:
        return self._saves[side]

    def shares(self, measure: Measure, side: Side) -> Mapping[EntityId, float]:
        return self._saves[side].of(measure)

    def share(self, measure: Measure, entities: Iterable[EntityId]) -> float | None:
        """The summed share of the distinct ``entities`` on the interval's earlier side, an entity without one there
        read on the later side; ``None`` when no entity has a share on either."""
        before, after = self.shares(measure, Side.BEFORE), self.shares(measure, Side.AFTER)
        found = {
            entity: (before if entity in before else after)[entity]
            for entity in set(entities)
            if entity in before or entity in after
        }
        return total(found, found) if found else None

    def world_warheads(self, side: Side) -> float | None:
        """The warheads of every nation in the side's save whose count is known; ``None`` when no count is known."""
        return self._saves[side].world_warheads


def _contested_share(event: Event, shares: IntervalShares) -> tuple[float, tuple[EntityRef, ...]] | None:
    """A recorded combat's contested mass over the world's weighted ship mass in the interval's earlier snapshot,
    with the factions of its sides; ``None`` when the event does not carry enough to measure it.

    Each side's mass is the event's ``side_dry_mass`` (priced by the analyzer), alien ships weighted up by the
    faction kinds the event carries. An event with one side is contested mass 0 (the analyzer leaves the mass of a
    one-sided record with a ``HabFaction`` unknown, as the hab is not named).
    """
    masses = event.attribute("side_dry_mass")
    factions = side_factions(event.attribute("sides"))
    if not isinstance(masses, tuple) or not 1 <= len(masses) <= 2 or len(masses) != len(factions):
        return None
    kinds = event.attribute("faction_kinds")
    kind_of = dict(kinds.items) if isinstance(kinds, FrozenMap) else {}
    weighted = [
        (ALIEN_MASS_WEIGHT if kind_of.get(str(faction.entity_id)) == "alien" else 1.0) * mass
        for faction, mass in zip(factions, masses, strict=True)
        if isinstance(mass, int | float)
    ]
    if len(weighted) != len(masses):
        return None
    mass = contested_amount(weighted[0], weighted[1]) if len(weighted) == 2 else 0.0
    world = max(shares.save(Side.BEFORE).world_ship_mass, FLEET_SATURATION)
    return mass / world, factions


def _staked_share(cited: Sequence[Event], shares: IntervalShares) -> tuple[float, tuple[EntityRef, ...]] | None:
    """The stake of the largest cited combat over the human ships' total in the interval's earlier snapshot, with the
    factions of its sides. A combat's stake is its smaller side's dry mass: what it could cost at most in an even
    fight, in the unit of a space loss. ``None`` when no cited combat has two sides of known mass."""
    human = shares.save(Side.BEFORE).human_ship_mass
    found: list[tuple[float, tuple[EntityRef, ...]]] = []
    for combat in cited:
        masses = combat.attribute("side_dry_mass")
        if combat.event_type != FACTION_COMBAT_RECORDED.event_type or not isinstance(masses, tuple):
            continue
        priced = [mass for mass in masses if isinstance(mass, int | float)]
        if len(priced) == len(masses) == 2:
            found.append((fleet_share(min(priced), human), side_factions(combat.attribute("sides"))))
    return max(found, key=lambda item: item[0], default=None)


def _lost_or_staked(
    lost: tuple[EntityRef, ...], measure: Measure, cited: Sequence[Event], shares: IntervalShares
) -> tuple[float, tuple[EntityRef, ...]] | None:
    """The larger of the summed share of what was ``lost`` and the stake of the largest cited combat, with the
    entities it is read from (ADR-0040); ``None`` when neither is known."""
    share = shares.share(measure, (ref.entity_id for ref in lost))
    found = [item for item in ((share, lost) if share is not None else None, _staked_share(cited, shares)) if item]
    return max(found, key=lambda item: item[0], default=None)


Selector = Callable[[Event, Sequence[Event]], tuple[EntityRef, ...]]
"""An event and the events it cites in, the entities whose summed share is the event's share out; no entities, no
scale."""


class ShareVariant(StrEnum):
    """How a reading's share is taken when it is not the summed share of its entities."""

    PER_POINT = "per_point"
    """The share of a single control point: the nation's, divided by the points it holds."""
    BATTLE = "battle"
    """The share is read from the side masses the event carries (``_contested_share``), not from the shares of the
    entities."""
    LOST_OR_STAKED = "lost_or_staked"
    """The share of the entities, or the stake of the largest combat the event cites where that is larger
    (``_lost_or_staked``)."""
    PAIR = "pair"
    """The two partners' power at completion, weighted by the history of the tie they reversed."""
    CONTESTED = "contested"
    """What the event's two sides contest (``_contested_power``), not the sum of their shares."""
    NET_MOVE = "net_move"
    """The share is the arc's net move over the world total at its larger end (``_nuclear_share``)."""
    OWN_GROWTH = "own_growth"
    """The share is what the event says the nation added itself (``_space_program_share``)."""


@dataclass(frozen=True)
class ShareReading:
    """A ``ShareOf``'s implementation: its measure and the entities (of the event, or of the events it cites) whose
    summed share, in the shares of the event's first interval, is the share."""

    measure: Measure
    entities: Selector
    variant: ShareVariant | None = None


def _first(event: Event, domain: EntityDomain) -> tuple[EntityRef, ...]:
    return next(((ref,) for ref in event.entities if ref.entity_id.domain is domain), ())


def _nation(event: Event, cited: Sequence[Event] = ()) -> tuple[EntityRef, ...]:
    return _first(event, EntityDomain.NATION)


def _organization(event: Event, cited: Sequence[Event] = ()) -> tuple[EntityRef, ...]:
    return _first(event, EntityDomain.ORGANIZATION)


def _belligerents(event: Event, cited: Sequence[Event] = ()) -> tuple[EntityRef, ...]:
    if event.attribute("relation") != WAR_RELATION:
        return ()
    return tuple(ref for ref in event.entities if ref.entity_id.domain is EntityDomain.NATION)


def _moved_regions(event: Event, cited: Sequence[Event] = ()) -> tuple[EntityRef, ...]:
    """The regions of a transfer: the event's own, else those of the region events it cites; a region event is its
    own territory."""
    if event.event_type == REGION_NATION_CHANGED.event_type:
        return _first(event, EntityDomain.REGION)
    listed = _listed_refs(event.attribute("regions"))
    if listed:
        return listed
    return tuple(
        ref for item in cited if item.event_type == REGION_NATION_CHANGED.event_type for ref in _moved_regions(item)
    )


HAB_STATE_TYPE = "TIHabState"


def _habs(event: Event, cited: Sequence[Event] = ()) -> tuple[EntityRef, ...]:
    """The habs the event lists, else its first hab (lagrange points share the domain, so the state type tells)."""
    listed = _listed_refs(event.attribute("habs"))
    return listed or tuple(ref for ref in event.entities if ref.state_type == HAB_STATE_TYPE)[:1]


def _fleet(event: Event, cited: Sequence[Event] = ()) -> tuple[EntityRef, ...]:
    return _first(event, EntityDomain.FLEET)


def _left_faction(event: Event, cited: Sequence[Event] = ()) -> tuple[EntityRef, ...]:
    """The faction a transition leaves: its ``before`` value."""
    left = event.attribute("before")
    return (left,) if isinstance(left, EntityRef) else ()


def _role_nations(event: Event, wanted: Role) -> tuple[EntityRef, ...]:
    return tuple(ref for role, ref in event.roles if role is wanted and ref.entity_id.domain is EntityDomain.NATION)


def _listed_refs(value: Observed) -> tuple[EntityRef, ...]:
    """The entity references of a list attribute; anything else lists none."""
    return tuple(item for item in value if isinstance(item, EntityRef)) if isinstance(value, tuple) else ()


def _unified(event: Event, cited: Sequence[Event] = ()) -> tuple[EntityRef, ...]:
    return _listed_refs(event.attribute("unified"))


def _actor(event: Event, cited: Sequence[Event] = ()) -> tuple[EntityRef, ...]:
    """The nation the event is about; the kinds with this share name one actor, so a second would be another nation's
    share."""
    return _role_nations(event, Role.ACTOR)[:1]


def _targets(event: Event, cited: Sequence[Event] = ()) -> tuple[EntityRef, ...]:
    return _role_nations(event, Role.TARGET)


WAR_SIDES = ("attackers", "defenders")
"""The ``war.arc`` attributes listing each side's nations."""


def _sides(event: Event) -> tuple[tuple[EntityRef, ...], ...]:
    return tuple(_listed_refs(event.attribute(side)) for side in WAR_SIDES)


def _pair(event: Event, cited: Sequence[Event] = ()) -> tuple[EntityRef, ...]:
    return _role_nations(event, Role.SIDE)


def _pair_power(event: Event, refs: Sequence[EntityRef], shares: IntervalShares) -> float | None:
    """At completion, weight both partners equally. Five observed years earn half the maximum doubling."""
    if len(refs) != 2:
        return None
    first, second = (shares.share(Measure.POWER, (ref.entity_id,)) for ref in refs)
    if first is None or second is None:
        return None
    days = event.attribute("observed_days")
    duration = days if isinstance(days, (int, float)) else 0
    return math.sqrt(first * second) * (1 + duration / (duration + 5 * 365))


def _war_sides(event: Event, cited: Sequence[Event] = ()) -> tuple[EntityRef, ...]:
    return tuple(ref for side in _sides(event) for ref in side)


def _contested_power(event: Event, measure: Measure, shares: IntervalShares) -> float | None:
    """What the war's sides contest of the world's power: small when either side is, so a great power crushing a
    defenceless nation is no great war. ``None`` when a side has no nation of known share: absent is not zero
    (ADR-0005)."""
    first, second = (shares.share(measure, (ref.entity_id for ref in side)) for side in _sides(event))
    return None if first is None or second is None else contested_amount(first, second)


def _federation_members(event: Event, cited: Sequence[Event] = ()) -> tuple[EntityRef, ...]:
    changes = event.attribute("member_changes")
    changed = tuple(
        member
        for change in (changes if isinstance(changes, tuple) else ())
        if isinstance(change, FrozenMap) and isinstance(member := dict(change.items).get("nation"), EntityRef)
    )
    return (
        *_listed_refs(event.attribute("members_initial")),
        *_listed_refs(event.attribute("members_final")),
        *changed,
    )


def _listed_regions(event: Event, cited: Sequence[Event] = ()) -> tuple[EntityRef, ...]:
    return _listed_refs(event.attribute("regions"))


def _cited_habs(event: Event, cited: Sequence[Event] = ()) -> tuple[EntityRef, ...]:
    """The working bases cited by a colonisation wave."""
    return tuple(item.entities[0] for item in cited if item.entities)


def _lost_assets(event: Event, cited: Sequence[Event] = ()) -> tuple[EntityRef, ...]:
    """The ships and habs the event lists as lost."""
    return tuple(ref for name in ("ships", "habs") for ref in _listed_refs(event.attribute(name)))


def _cited_losses(event: Event, cited: Sequence[Event] = ()) -> tuple[EntityRef, ...]:
    """The ships and habs of the cited space-losses events."""
    return tuple(ref for item in cited for ref in _lost_assets(item))


def _cited_ships(event: Event, cited: Sequence[Event] = ()) -> tuple[EntityRef, ...]:
    """The ships of the cited appearance events: the first entity of each."""
    return tuple(item.entities[0] for item in cited if item.event_type == SHIP_APPEARED.event_type and item.entities)


SHARE_IMPLEMENTATIONS: Mapping[ShareOf, ShareReading] = {
    ShareOf.NATION: ShareReading(Measure.POWER, _nation),
    ShareOf.BELLIGERENTS: ShareReading(Measure.POWER, _belligerents),
    ShareOf.TERRITORY: ShareReading(Measure.POPULATION, _moved_regions),
    ShareOf.UNIFIED: ShareReading(Measure.POWER, _unified),
    ShareOf.CONTROL_POINT: ShareReading(Measure.POWER, _nation, ShareVariant.PER_POINT),
    ShareOf.ORGANIZATION: ShareReading(Measure.ORGANIZATION, _organization),
    ShareOf.HAB: ShareReading(Measure.HAB, _habs),
    ShareOf.FLEET: ShareReading(Measure.FLEET, _fleet),
    ShareOf.SPACE_LOSSES: ShareReading(Measure.SPACE_LOSS, _lost_assets),
    ShareOf.LEFT_FACTION: ShareReading(Measure.FACTION, _left_faction),
    ShareOf.COMBAT: ShareReading(Measure.BATTLE, lambda event, cited: (), ShareVariant.BATTLE),
    ShareOf.ACTOR: ShareReading(Measure.POWER, _actor),
    ShareOf.TARGETS: ShareReading(Measure.POWER, _targets),
    ShareOf.PAIR_POWER: ShareReading(Measure.POWER, _pair, ShareVariant.PAIR),
    ShareOf.CONTESTED_POWER: ShareReading(Measure.POWER, _war_sides, ShareVariant.CONTESTED),
    ShareOf.MEMBERS: ShareReading(Measure.POWER, _federation_members),
    ShareOf.REGIONS: ShareReading(Measure.POPULATION, _listed_regions),
    ShareOf.REGION_WEIGHT: ShareReading(Measure.REGION_WEIGHT, _listed_regions),
    ShareOf.COLONY: ShareReading(Measure.HAB, _cited_habs),
    ShareOf.NEW_SHIPS: ShareReading(Measure.FLEET, _cited_ships),
    ShareOf.SPACE_OPERATION: ShareReading(Measure.SPACE_LOSS, _cited_losses, ShareVariant.LOST_OR_STAKED),
    ShareOf.NUCLEAR_ARC: ShareReading(Measure.NUCLEAR, _actor, ShareVariant.NET_MOVE),
    ShareOf.SPACE_PROGRAM: ShareReading(Measure.SPACE_PROGRAM, _actor, ShareVariant.OWN_GROWTH),
}
"""Every ``ShareOf``'s implementation; any kind may declare any of them."""


def _points(shares: IntervalShares, nation: EntityId) -> int:
    for side in (Side.BEFORE, Side.AFTER):
        if held := shares.save(side).control_points.get(nation):
            return held
    return 1


def _nuclear_share(event: Event, first: IntervalShares, last: IntervalShares) -> float | None:
    """The arc's net move, its first ``before`` to its last ``after``, over the larger world total of the earlier report
    of its first interval and the later report of its last (ADR-0011). A report missing counts can total less than the
    move, so the move bounds the total. ``None`` when a count of the move or both world totals are unknown, or nothing
    moved."""
    before, after = number(event.attribute("before")), number(event.attribute("after"))
    totals = [item for item in (first.world_warheads(Side.BEFORE), last.world_warheads(Side.AFTER)) if item is not None]
    if before is None or after is None or not totals:
        return None
    moved = abs(after - before)
    return moved / max(*totals, moved) if moved > 0 else None


def _space_program_share(event: Event, last: IntervalShares) -> float | None:
    """The mean of the nation's own boost and mission control growth, each over the world's total in the later save of
    the event's last interval (ADR-0038). Own growth leaves out what gained regions brought. A metric the event
    records no growth of adds nothing; ``None`` when it records none of either."""
    world = last.save(Side.AFTER)
    totals = {"boost": world.world_boost, "mission_control": world.world_mission_control}
    grown: list[float] = []
    for metric, total_after in totals.items():
        before, after = number(event.attribute(f"{metric}_before")), number(event.attribute(f"{metric}_after"))
        if before is None or after is None or total_after <= 0:
            continue
        transferred = number(event.attribute(f"{metric}_transferred")) or 0.0
        grown.append(max(after - before - transferred, 0.0) / total_after)
    return math.fsum(grown) / len(totals) if grown else None


def _unique(refs: Iterable[EntityRef]) -> tuple[EntityRef, ...]:
    """The first seen of each entity, in order."""
    seen: dict[EntityId, EntityRef] = {}
    for ref in refs:
        seen.setdefault(ref.entity_id, ref)
    return tuple(seen.values())


def _basis(
    reading: ShareReading,
    scaling: ScalingSpec,
    event: Event,
    cited: Sequence[Event],
    level: Significance,
    shares: IntervalShares,
    last: IntervalShares,
) -> SignificanceBasis | None:
    share: float | None
    if reading.variant is ShareVariant.BATTLE:
        measured = _contested_share(event, shares)
        if measured is None:
            return None
        share, refs = measured
    elif reading.variant is ShareVariant.LOST_OR_STAKED:
        larger = _lost_or_staked(_unique(reading.entities(event, cited)), reading.measure, cited, shares)
        if larger is None:
            return None
        share, refs = larger
    else:
        refs = _unique(reading.entities(event, cited))
        if reading.variant is ShareVariant.NET_MOVE:
            share = _nuclear_share(event, shares, last)
        elif reading.variant is ShareVariant.OWN_GROWTH:
            share = _space_program_share(event, last)
        elif reading.variant is ShareVariant.PAIR:
            share = _pair_power(event, refs, last)
        elif reading.variant is ShareVariant.CONTESTED:
            share = _contested_power(event, reading.measure, shares)
        else:
            share = shares.share(reading.measure, (ref.entity_id for ref in refs))
            if share is not None and reading.variant is ShareVariant.PER_POINT:
                share /= _points(shares, refs[0].entity_id)
        if share is None:
            return None
    return SignificanceBasis(
        base=level.base,
        measure=reading.measure,
        share=share,
        scale=scale(share, scaling.rise, scaling.drop),
        entities=refs,
    )


def settled_score(own: int, cited_scores: Iterable[int]) -> int:
    """The higher of an event's own score and the highest score it cites (ADR-0011)."""
    return max([own, *cited_scores])


def starting_scaling(measure: Measure) -> ScalingSpec:
    """The measure's starting scaling: the one named after it."""
    return SCALINGS[Scaling(measure.value)]


# --- Place ------------------------------------------------------------------------------------------------

TheatresOf = Callable[[Event, SaveShares], Iterable[EntityId]]
"""An event and the shares of one save, the theatres the event names in that save."""


def _role_theatres(event: Event, save: SaveShares) -> Iterable[EntityId]:
    return (ref.entity_id for role, ref in event.roles if role is Role.THEATRE)


def _body_theatre(event: Event, save: SaveShares) -> Iterable[EntityId]:
    body = event.attribute("body")
    theatre = save.placed.get(body.entity_id) if isinstance(body, EntityRef) else None
    return () if theatre is None else (theatre,)


PLACE_IMPLEMENTATIONS: Mapping[PlaceOf, TheatresOf] = {
    PlaceOf.THEATRES: _role_theatres,
    PlaceOf.BODY: _body_theatre,
}
"""Every ``PlaceOf``'s implementation; any kind may declare any of them."""


def place_tier(
    place: PlaceOf, event: Event, shares: IntervalShares | None, last: IntervalShares | None = None
) -> BodySignificance | None:
    """The most significant tier among the theatres ``place`` reads of ``event``, by the body significance of any save
    of its first interval (``shares``) or its last (``last``): a body can enter the save after a campaign begins.
    ``None`` without shares or a theatre the saves know."""
    if shares is None:
        return None
    saves = [interval.save(side) for interval in (shares, last or shares) for side in (Side.BEFORE, Side.AFTER)]
    theatres = PLACE_IMPLEMENTATIONS[place]
    return highest_tier(
        tier for save in saves for theatre in theatres(event, save) if (tier := save.theatres.get(theatre)) is not None
    )


# --- Contributions ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Reading:
    """What one event's contributions are read from."""

    kind: EventKind
    event: Event
    basis: SignificanceBasis | None
    shares: IntervalShares | None
    last: IntervalShares | None
    occurrence: int | None


def _size(reading: _Reading) -> Contribution | None:
    basis = reading.basis
    return None if basis is None else Contribution(Source.SIZE, basis.share, basis.scale)


def _place(reading: _Reading) -> Contribution | None:
    kind = reading.kind
    if kind.place is None or kind.body_adjustment is None:
        return None
    tier = place_tier(kind.place, reading.event, reading.shares, reading.last)
    if tier is None:
        return None
    return Contribution(Source.PLACE, tier.value, body_points(dict(kind.body_adjustment.levels), tier))


def _novelty(reading: _Reading) -> Contribution | None:
    novelty, occurrence = reading.kind.novelty, reading.occurrence
    if novelty is None or occurrence is None:
        return None
    return Contribution(Source.NOVELTY, occurrence, lift(novelty, occurrence))


CONTRIBUTORS: Mapping[Source, Callable[[_Reading], Contribution | None]] = {
    Source.SIZE: _size,
    Source.PLACE: _place,
    Source.NOVELTY: _novelty,
}
"""How each source's contribution is read from an event, ``None`` where it has none (ADR-0036)."""


# --- Entry points -----------------------------------------------------------------------------------------


def _kind(event: Event) -> EventKind:
    kind = kind_for(event.event_type)
    if kind is None:
        raise ValueError(f"event type {event.event_type} is declared by no kind")
    return kind


def decide(kind: EventKind, event: Event, lookup: Lookup | None = None) -> tuple[Significance, Rule | None]:
    """The kind's context-rule level, else its base level, and the context rule that decided it, ``None`` when the
    base level stood. A rule that needs the snapshot lookup raises ``ValueError`` without one: a code bug."""
    if kind.rule is not None:
        decided = RULE_IMPLEMENTATIONS[kind.rule].judge(event, lookup)
        if decided is not None:
            return decided, kind.rule
    return kind.base, None


def significance_of(event: Event, lookup: Lookup) -> Significance:
    """The kind's context rule, else its base level: the level before the share scales the score.

    Raises ``ValueError`` for a type no kind declares, or a narrative-event kind, scored when the narrative builder
    builds it: each is a code bug, as every emitter passes a kind and narrative events are not ranked here.
    """
    kind = _kind(event)
    if kind.narrative:
        raise ValueError(f"event type {event.event_type} is a narrative event, scored when it is built")
    return decide(kind, event, lookup)[0]


@dataclass(frozen=True)
class EventScore:
    """An event scored by ``score_event``."""

    score: int
    basis: SignificanceBasis | None
    rule: Rule | None
    """The kind's context rule that decided ``level``; ``None`` when the base level stood."""
    level: Significance
    """The level the own score starts from, before the contributions move it."""
    own: int
    """The own score: ``level``'s base moved by the ``contributions`` (ADR-0036)."""
    contributions: tuple[Contribution, ...] = ()

    @property
    def ruled(self) -> bool:
        """The kind's context rule decided ``level``; the base did not apply."""
        return self.rule is not None

    @property
    def raised_own(self) -> int | None:
        """The own score where the cited events raised ``score`` above it, as ``Event.own`` holds it."""
        return kept_own(self.own, self.score)

    def applied_to(self, event: Event) -> Event:
        """``event`` carrying this score: its significance, score, basis, context rule, contributions and own."""
        return replace(
            event,
            significance=Significance.of(self.score),
            score=self.score,
            significance_basis=self.basis,
            context_rule=self.rule,
            contributions=self.contributions,
            own=self.raised_own,
        )


def score_event(
    kind: EventKind,
    event: Event,
    cited: Iterable[Event] = (),
    *,
    shares: IntervalShares | None = None,
    last: IntervalShares | None = None,
    lookup: Lookup | None = None,
    reading: ShareReading | None = None,
    scaling: ScalingSpec | None = None,
    base: Significance | None = None,
    floored: bool = True,
    occurrence: int | None = None,
) -> EventScore:
    """The one scoring path of every event: the kind's context rule, else its base level, moved by its contributions
    into its own score, never below the highest score among the ``cited`` events (ADR-0011, ADR-0036). A context
    rule that names trivial decides outright: trivial is a role, so nothing moves it.

    ``shares`` are the saves' shares of the event's first interval, without them there is no size or place; ``last``
    those of its last interval (by default the first's), read by nuclear arcs, diplomatic reversals and place.
    ``lookup`` supplies snapshots to context rules. ``reading``, ``scaling`` and ``base`` override the kind's own
    share, scaling and base level; the context rule still decides first, ``base`` applying only where it defers. A
    ``reading`` without a ``scaling`` takes the measure's starting scaling. ``floored`` is false where the cited
    events only locate the share's entities and their scores must not lift the event: an atomic event's evidence.
    ``occurrence`` is the event's occurrence where it is known while scoring; the pipeline reads it over the whole
    line afterwards (``novelty.lifted``).
    """
    cited = tuple(cited)
    decided, rule = decide(kind, event, lookup)
    level = decided if rule is not None else (base if base is not None else kind.base)
    if reading is None and kind.share is not None and kind.scaling is not None:
        reading, scaling = SHARE_IMPLEMENTATIONS[kind.share], SCALINGS[kind.scaling]
    elif reading is not None and scaling is None:
        scaling = starting_scaling(reading.measure)
    if reading is not None and scaling is not None and scaling.measure is not reading.measure:
        raise ValueError(f"{event.event_type}: a scaling on {scaling.measure} cannot read a share on {reading.measure}")
    outright = decided_outright(rule is not None, level.base)
    basis = (
        _basis(reading, scaling, event, cited, level, shares, last or shares)
        if reading is not None and scaling is not None and shares is not None and not outright
        else None
    )
    read = _Reading(kind, event, basis, shares, last or shares, occurrence)
    sources = () if outright else counted(level.base, CONTRIBUTORS)
    contributions = tuple(found for source in sources if (found := CONTRIBUTORS[source](read)) is not None)
    own = own_score(level.base, ((item.source, item.points) for item in contributions))
    score = settled_score(own, (item.score for item in cited) if floored else ())
    return EventScore(score, basis, rule, level, own, contributions)


def assign_significance(
    events: Iterable[Event],
    before: SaveSnapshot,
    after: SaveSnapshot,
    shares: tuple[SaveShares, SaveShares],
    *,
    evidence: Iterable[Event] = (),
) -> tuple[Event, ...]:
    """Each event gets its score (its level's base, moved by its share when the type has one) and the level
    of that score; keeps the given order. ``shares`` are the two snapshots' (``shares.build_shares``, built once per
    save); ``evidence`` are the events a reconstructed one may cite for its share."""
    interval = IntervalShares(*shares)
    lookup = Lookup(before, after)
    known = {event.id: event for event in evidence}
    assigned = tuple(_ranked(event, known, interval, lookup) for event in events)
    if logger.isEnabledFor(logging.DEBUG):
        counts = Counter(event.significance.value for event in assigned)
        logger.debug(
            "significance assigned %s",
            log_fields(
                events=len(assigned),
                scaled=sum(event.significance_basis is not None for event in assigned),
                **{level.value: counts.get(level.value, 0) for level in SIGNIFICANCE_ORDER},
            ),
        )
    return assigned


def _ranked(event: Event, known: Mapping[str, Event], shares: IntervalShares, lookup: Lookup) -> Event:
    cited = tuple(known[item] for item in event.constituents if item in known)
    scored = score_event(_kind(event), event, cited, shares=shares, lookup=lookup, floored=False)
    return scored.applied_to(event)
