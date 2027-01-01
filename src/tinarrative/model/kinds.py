"""The event kind contract: what one declaration of an event type holds (ADR-0001)."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum, StrEnum
from typing import Final

from .body_significance import BodySignificance
from .events import Event, Role, Significance
from .principles import Principle


class Rule(StrEnum):
    """A context rule: sets an event's level from what the event itself says, overriding its base level."""

    RELATION_CHANGED = "relation_changed"
    POPULATION_CHANGED = "population_changed"
    SPACE_ASSETS_CHANGED = "space_assets_changed"
    STAKED_HAB = "staked_hab"
    """An event of a hab whose core is not known to be complete, a staked site not yet established: trivial."""
    STAKED_HAB_DESTROYED = "staked_hab_destroyed"
    """A destruction entry tied to a hab whose core was not known to be complete records no loss: trivial."""
    BAND_SHIFT = "band_shift"
    """A narrative-event kind's rule: statistics that are always major, severe unrest, cohesion extremes and two bands
    crossed are major, others minor."""
    COLLAPSE_AFTER_STRIKES = "collapse_after_strikes"
    """A narrative-event kind's rule: a population collapse of nuked regions, or with nuclear strikes, is campaign
    defining."""
    MILESTONE_TIER = "milestone_tier"
    """A narrative-event kind's rule: it sets the level from the curated tier of the completed template."""


class Measure(StrEnum):
    """The world total a share is taken of. Each measure's label and description are its entry in
    ``narrative.measures.MEASURES``."""

    POWER = "power"
    POPULATION = "population"
    ORGANIZATION = "organization"
    HAB = "hab"
    FLEET = "fleet"
    BATTLE = "battle"
    SPACE_LOSS = "space_loss"
    FACTION = "faction"
    NUCLEAR = "nuclear"
    SPACE_PROGRAM = "space_program"
    REGION_WEIGHT = "region_weight"


class ShareOf(StrEnum):
    """What an event's score scales with: a measure and the entities of the event whose share it is."""

    NATION = "nation"
    BELLIGERENTS = "belligerents"
    TERRITORY = "territory"
    UNIFIED = "unified"
    """The power share of the nations absorbed in a unification."""
    CONTROL_POINT = "control_point"
    ORGANIZATION = "organization"
    ACTOR = "actor"
    """A narrative-event share: the power share of the nation in the actor role, the nation the event is about."""
    TARGETS = "targets"
    """A narrative-event share: the power share of the nations in the target role."""
    PAIR_POWER = "pair_power"
    """The geometric mean of the partners' power shares, weighted by the observed duration of the old tie."""
    CONTESTED_POWER = "contested_power"
    """A narrative-event share: the contested power of a war's two sides."""
    MEMBERS = "members"
    """A narrative-event share: the power share of every nation that was a member."""
    REGIONS = "regions"
    """A narrative-event share: the population share of the regions the event lists."""
    REGION_WEIGHT = "region_weight"
    """A narrative-event share: the weighted population, GDP and region count share of the regions the event lists."""
    HAB = "hab"
    """The hab share of the habs the event is about: its ``habs`` attribute, else its first hab."""
    FLEET = "fleet"
    """The fleet share of the fleet the event is about."""
    COMBAT = "combat"
    """The contested mass of the recorded combat, read from its record entry."""
    SPACE_LOSSES = "space_losses"
    """The space-loss share of the ships and habs the event lists: their mass and tier² over the human totals."""
    LEFT_FACTION = "left_faction"
    """The share of the faction a transition leaves, on the interval's earlier side."""
    COLONY = "colony"
    """A narrative-event share: the hab share of every hab the cited first-presence events list."""
    NEW_SHIPS = "new_ships"
    """A narrative-event share: the fleet share of every ship the cited appearance events are about."""
    SPACE_OPERATION = "space_operation"
    """A narrative-event share: the space-loss share of every ship and hab the cited space losses list, or the
    stake of the largest combat it cites where that is larger."""
    NUCLEAR_ARC = "nuclear_arc"
    """A narrative-event share: the nuclear share of the arc's net move, its actor the nation."""
    SPACE_PROGRAM = "space_program"
    """A narrative-event share: the space program share of what the nation in the actor role added itself."""


class Scaling(StrEnum):
    """How a share moves a kind's level: a named scaling, whose measure, rise share, drop share and reason are its
    entry in ``narrative.scalings.SCALINGS``. Kinds share one only when the same reason holds for both (ADR-0011)."""

    POWER = "power"
    POPULATION = "population"
    ORGANIZATION = "organization"
    HAB = "hab"
    FLEET = "fleet"
    BATTLE = "battle"
    SPACE_LOSS = "space_loss"
    FACTION = "faction"
    NUCLEAR = "nuclear"
    SPACE_PROGRAM = "space_program"
    REGION_WEIGHT = "region_weight"
    DIPLOMATIC_REVERSAL = "nation.diplomatic_reversal"
    NATION_CESSION = "nation.cession"
    FACTION_TAKEOVER = "faction.takeover"
    FACTION_TAKEOVER_WAVE = "faction.takeover_wave"
    FACTION_SPACE_OPERATION = "faction.space_operation"
    NATION_CLAIMS_DECLARED = "nation.claims_declared"
    WAR_ARC = "war.arc"
    NATION_SPACE_PROGRAM_GROWTH = "nation.space_program_growth"


Template = Callable[[Event], str]


class Unexamined(Enum):
    """The marker of a base level or a scaling that no calibration review has examined yet; a starting state."""

    UNEXAMINED = "unexamined"


UNEXAMINED: Final = Unexamined.UNEXAMINED


class ReasonStatus(StrEnum):
    EXAMINED = "examined"
    STALE = "stale"
    """Judged under an earlier revision of its principle: listed for review, not a fault (ADR-0024)."""
    UNEXAMINED = "unexamined"


_NOT_IN_A_REASON = re.compile(r"[0-9#]")


@dataclass(frozen=True)
class Reason:
    """Why a base level or a scaling's shares sit where they do: the principle applied, under the revision it was
    judged at, and ``because``, what applies it in game terms. ``because`` never restates the principle or the level:
    one line, no digit, no issue number."""

    principle: Principle
    because: str
    revision: int

    def __post_init__(self) -> None:
        if not self.because or self.because != self.because.strip() or "\n" in self.because:
            raise ValueError(f"a reason under {self.principle.identifier} says what applies it in one line")
        if _NOT_IN_A_REASON.search(self.because):
            raise ValueError(f"the reason {self.because!r} holds a digit or an issue number")
        if self.because.lower().startswith(self.principle.title.lower()):
            raise ValueError(f"the reason {self.because!r} restates its principle's name")
        if not 1 <= self.revision <= self.principle.revision:
            raise ValueError(
                f"the reason {self.because!r} is judged at r{self.revision}; {self.principle.identifier} is at "
                f"r{self.principle.revision}"
            )

    @property
    def stale(self) -> bool:
        return self.revision < self.principle.revision


def reason_status(reason: Reason | Unexamined) -> ReasonStatus:
    if not isinstance(reason, Reason):
        return ReasonStatus.UNEXAMINED
    return ReasonStatus.STALE if reason.stale else ReasonStatus.EXAMINED


@dataclass(frozen=True)
class Novelty:
    """How many occurrences of a kind stay news, and why (ADR-0031): the first is lifted one level, each repeat an
    even step less, and after ``lasts`` occurrences nothing is."""

    lasts: int
    reason: Reason | Unexamined
    """Why the novelty lasts that long, or ``UNEXAMINED``; held to a base level's reason checks."""

    def __post_init__(self) -> None:
        if isinstance(self.lasts, bool) or not isinstance(self.lasts, int) or self.lasts < 1:
            raise ValueError(f"a novelty lasts a positive whole number of occurrences, not {self.lasts!r}")


class PlaceOf(StrEnum):
    """Where an event's place contribution reads the theatres whose body significance it judges (ADR-0036)."""

    THEATRES = "theatres"
    """The holders of the event's theatre role."""
    BODY = "body"
    """The theatre the body or Lagrange point of the event's ``body`` attribute lies in."""


@dataclass(frozen=True)
class BodyAdjustment:
    """The whole levels a kind moves its events by for the body significance of their most significant theatre, up or
    down, and why (ADR-0036). A tier the kind does not name moves nothing, so the tier of its ordinary instance is
    left out."""

    levels: tuple[tuple[BodySignificance, int], ...]
    reason: Reason | Unexamined
    """Why events of the kind matter more or less for where they happened, or ``UNEXAMINED``."""

    def __post_init__(self) -> None:
        tiers = [tier for tier, _ in self.levels]
        if not tiers or len(set(tiers)) != len(tiers):
            raise ValueError(f"a body adjustment names each tier it moves once, not {self.levels!r}")
        if any(isinstance(count, bool) or not isinstance(count, int) or count == 0 for _, count in self.levels):
            raise ValueError(
                f"a body adjustment moves a tier by a non-zero whole number of levels, not {self.levels!r}"
            )

    def of(self, tier: BodySignificance) -> int:
        """The levels ``tier`` moves by; 0 for a tier the kind does not name."""
        return dict(self.levels).get(tier, 0)


METRIC_SHIFTS_OMITTED = frozenset({"metric_shifts_omitted"})
"""How many shifts the bound cut; present only when it cut any. Any kind that requires ``metric_shifts`` allows it."""


@dataclass(frozen=True)
class EventKind:
    """The single declaration of one event type.

    A ``narrative`` kind is one a narrative rule builds. Every kind declares its ``base`` level and the ``reason``
    for it; a narrative rule chooses neither. An emitter always passes every ``required`` attribute, its value
    possibly ``Unknown``; an attribute whose presence depends on the save is ``optional``. A narrative-event kind
    that ``digests_members`` groups the narrative events it cites as its members: the listing tells such a member
    as a digest under it. A narrative-event kind with ``exclusive_constituents`` cites them as its own: no
    narrative event of another kind may cite them (ADR-0002). A narrative-event kind declares how the holders of
    each role with several divide it into statements: a ``split_roles`` holder each makes a statement of its own,
    the ``shared_roles`` holders are all part of one statement (ADR-0027). An event's own score is its base level moved
    by its contributions (ADR-0036): its size through its ``share`` and ``scaling``, its place through its
    ``body_adjustment``, read where its ``place`` reading says, and its novelty through its ``novelty`` (ADR-0031).
    """

    event_type: str
    template: Template
    base: Significance = field(kw_only=True)
    reason: Reason | Unexamined = field(kw_only=True)
    """Why the base level sits there, or ``UNEXAMINED``."""
    required: frozenset[str]
    optional: frozenset[str] = frozenset()
    rule: Rule | None = None
    share: ShareOf | None = None
    scaling: Scaling | None = None
    """How the share moves the level; declared exactly when ``share`` is."""
    narrative: bool = False
    digests_members: bool = False
    exclusive_constituents: bool = False
    split_roles: frozenset[Role] = frozenset()
    """The roles whose holders each get a statement of their own (a takeover wave's targets)."""
    shared_roles: frozenset[Role] = frozenset()
    """The roles whose holders all share one statement (a war's attackers)."""
    novelty: Novelty | None = None
    place: PlaceOf | None = None
    """Where the theatres of the event are read; the calibration table records their tier wherever it is declared."""
    body_adjustment: BodyAdjustment | None = None
    """The levels the body significance of the event's theatres moves it by; declared only with ``place``."""

    @property
    def is_prefix(self) -> bool:
        """Whether the declared type ends in ``*`` and covers every type with that prefix (names the save supplies)."""
        return self.event_type.endswith("*")

    @property
    def prefix(self) -> str:
        return self.event_type.removesuffix("*")

    def __post_init__(self) -> None:
        if "metric_shifts" in self.required:
            object.__setattr__(self, "optional", self.optional | METRIC_SHIFTS_OMITTED)
        shared = self.required & self.optional
        if shared:
            raise ValueError(f"kind {self.event_type}: {sorted(shared)} are both required and optional")
        if (self.share is None) != (self.scaling is None):
            raise ValueError(f"kind {self.event_type}: a share and a scaling are declared together or not at all")
        if self.body_adjustment is not None and self.place is None:
            raise ValueError(f"kind {self.event_type}: a body adjustment needs a place reading")
        both = self.split_roles & self.shared_roles
        if both:
            raise ValueError(f"kind {self.event_type}: {sorted(both)} are both split and shared roles")
        if not self.narrative and (self.split_roles or self.shared_roles):
            raise ValueError(f"kind {self.event_type}: only a narrative-event kind declares split or shared roles")
