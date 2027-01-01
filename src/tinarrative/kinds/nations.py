"""Nation territory, structure, relations, claims, names, statistics, population, space and rank, the territorial
readings inferred from region transfers, and the narrative events told from them."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from types import MappingProxyType

from ..model.entities import EntityDomain, EntityRef
from ..model.events import Event, Role, Significance
from ..model.kinds import UNEXAMINED, EventKind, Reason, Rule, Scaling, ShareOf
from ..model.principles import Principle
from ..model.values import FrozenMap, Unknown
from .narrative import TRANSFERRED, count, has_role, role
from .text import (
    TRANSITION,
    attribute_label,
    attribute_text,
    bands,
    entity,
    list_changed,
    name,
    plain,
    refs,
    region_count,
    regions,
    render_event_value,
    subject_label,
    transition_label,
)


def _relation_changed(event: Event) -> str:
    pair = " and ".join(ref.label() for ref in event.entities)
    listing = (
        "listed by both"
        if event.attribute("reciprocal") is True
        else f"listed by {attribute_label(event, 'listed_by')} only"
    )
    return f"{pair}: {attribute_text(event, 'relation')} entry {attribute_text(event, 'transition')} ({listing})"


def _executive_change(event: Event) -> str:
    """``<nation> new executive <faction>[ (previously <faction>)]; change recorded <date>``."""
    text = f"{subject_label(event)} new executive {attribute_label(event, 'new_executive')}"
    previous = event.attribute("previous_executive")
    if not isinstance(previous, Unknown):
        text += f" (previously {render_event_value(previous)})"
    return f"{text}; change recorded {attribute_text(event, 'recorded_on')}"


def _presence(verb: str) -> Callable[[Event], str]:
    """``<nation> appeared`` / ``<nation> disappeared``; the snapshot side is what the type name already says."""

    def describe(event: Event) -> str:
        return f"{subject_label(event)} {verb}"

    return describe


def _claims_changed(label: str) -> Callable[[Event], str]:
    """``<nation> <label> list +<n>/-<m>: +[regions] -[regions]``, an empty side left out; unresolved as a transition.

    The counts lead so the size of the change reads before the (possibly long) region lists.
    """

    def describe(event: Event) -> str:
        if not isinstance(event.attribute("transition"), Unknown):
            return f"{subject_label(event)} {transition_label(event, f'{label} list')}"
        counts = "/".join(
            f"{sign}{len(value) if isinstance(value := event.attribute(key), tuple) else '?'}"
            for sign, key in (("+", "added"), ("-", "removed"))
        )
        parts = [
            f"{sign}{attribute_label(event, key)}"
            for sign, key in (("+", "added"), ("-", "removed"))
            if event.attribute(key)
        ]
        return f"{subject_label(event)} {label} list {counts}: {' '.join(parts)}"

    return describe


def _renamed(event: Event) -> str:
    return f"{subject_label(event)} renamed: {attribute_label(event, 'before')} -> {attribute_label(event, 'after')}"


def _unrest_attempts_changed(event: Event) -> str:
    if not isinstance(event.attribute("transition"), Unknown):
        return f"{subject_label(event)} {transition_label(event, 'faction unrest attempts')}"
    label = f"unrest attempts by {attribute_label(event, 'faction')}"
    return f"{subject_label(event)} {transition_label(event, label)}"


def _new_government_recorded(event: Event) -> str:
    if not isinstance(event.attribute("after"), str):
        return f"{subject_label(event)} {transition_label(event, 'new government date')}"
    text = f"{subject_label(event)} records a new government dated {attribute_text(event, 'after')}"
    if isinstance(event.attribute("before"), str):
        text += f" (previously {attribute_text(event, 'before')})"
    return text


def _statistic_shifted(event: Event) -> str:
    """``<nation> <statistic>[ <key>]: before -> after``; the cause map is evidence for readers, not echoed."""
    label = attribute_text(event, "statistic")
    if not isinstance(event.attribute("key"), Unknown):
        label += f" {attribute_text(event, 'key')}"
    return f"{subject_label(event)} {transition_label(event, label)}"


def _sustainability_moved(event: Event) -> str:
    return f"{subject_label(event)} {transition_label(event, 'pollution multiplier')}"


def _policy_changed(event: Event) -> str:
    return f"{subject_label(event)} {transition_label(event, 'policy ' + attribute_text(event, 'policy'))}"


def _band_crossed(event: Event) -> str:
    """``<nation> <statistic>: <band> -> <band> (before -> after)``; the game's own band labels."""
    return (
        f"{subject_label(event)} {bands(event)} "
        f"({attribute_label(event, 'before')} -> {attribute_label(event, 'after')})"
    )


def _population_changed(event: Event) -> str:
    """``<nation> population <direction>: before -> after (residual <residual>)``; the residual excludes territory."""
    return (
        f"{subject_label(event)} population {attribute_text(event, 'direction')}: "
        f"{attribute_label(event, 'before')} -> {attribute_label(event, 'after')} "
        f"(residual {attribute_label(event, 'residual')})"
    )


def _pcgdp_trend(event: Event) -> str:
    """``<nation> per-capita GDP <boom|slump> at quarter <q>: before -> after``, over the trailing window."""
    return (
        f"{subject_label(event)} per-capita GDP {attribute_text(event, 'direction')} at quarter "
        f"{attribute_label(event, 'quarter')}: "
        f"{attribute_label(event, 'before')} -> {attribute_label(event, 'after')}"
    )


def _space_assets_changed(event: Event) -> str:
    """``<nation> <statistic> <growth|decline>: before -> after``; the territory share is evidence, not echoed."""
    return (
        f"{subject_label(event)} {attribute_text(event, 'statistic')} {attribute_text(event, 'direction')}: "
        f"{attribute_label(event, 'before')} -> {attribute_label(event, 'after')}"
    )


def _rank_changed(event: Event) -> str:
    """``<nation> <metric> rank: before -> after``; a side without a place is ``unranked``."""

    def rank(key: str) -> str:
        return "unranked" if event.attribute(key) is None else attribute_label(event, key)

    return (
        f"{subject_label(event)} {attribute_text(event, 'metric')} rank: {rank('before_rank')} -> {rank('after_rank')}"
    )


def _territory_gained(event: Event) -> str:
    return f"{subject_label(event)} gained {regions(event)} from {refs(event, 'counterparts')}"


def _territory_lost(event: Event) -> str:
    return f"{subject_label(event)} lost {regions(event)} to {refs(event, 'counterparts')}"


def _independence(event: Event) -> str:
    releaser = event.attribute("releasing_nation")
    if event.attribute("released") is True and isinstance(releaser, EntityRef):
        return f"{subject_label(event)} was released by {releaser.label()}"
    return f"{subject_label(event)} became independent of {refs(event, 'parents')}"


def _unification(event: Event) -> str:
    return f"{subject_label(event)} unified with {refs(event, 'unified')}"


def _annexation(event: Event) -> str:
    return f"{subject_label(event)} annexed {regions(event)} of {name(entity(event, EntityDomain.NATION))}"


ALTERNATIVES = "alternatives"
AMBIGUITY = frozenset({"ambiguous", ALTERNATIVES})
"""Added to every reading of a gainer that more than one interpretation fits."""

REGION_NATION_CHANGED = EventKind(
    "region.nation_changed",
    plain("nation"),
    required=TRANSITION,
    share=ShareOf.TERRITORY,
    scaling=Scaling.POPULATION,
    base=Significance.MAJOR,
    reason=UNEXAMINED,
)
CAPITAL_CHANGED = EventKind(
    "nation.capital_changed",
    plain("capital"),
    required=TRANSITION,
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
RELATION_CHANGED = EventKind(
    "nation.relation_changed",
    _relation_changed,
    required=frozenset({"relation", "transition", "reciprocal"}),
    optional=frozenset({"listed_by"}),
    rule=Rule.RELATION_CHANGED,
    share=ShareOf.BELLIGERENTS,
    scaling=Scaling.POWER,
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
BREAKAWAY_PARENT_CHANGED = EventKind(
    "nation.breakaway_parent_changed",
    plain("breakaway parent"),
    required=TRANSITION,
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
EXECUTIVE_CHANGE_RECORDED = EventKind(
    "nation.executive_change_recorded",
    _executive_change,
    required=frozenset({"new_executive", "recorded_on", "cause"}),
    optional=frozenset({"previous_executive", "previous_recorded_on", "previous_cause"}),
    share=ShareOf.NATION,
    scaling=Scaling.POWER,
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
APPEARED = EventKind(
    "nation.appeared",
    _presence("appeared"),
    required=frozenset({"side", "population"}),
    share=ShareOf.NATION,
    scaling=Scaling.POWER,
    base=Significance.CAMPAIGN_DEFINING,
    reason=UNEXAMINED,
)
DISAPPEARED = EventKind(
    "nation.disappeared",
    _presence("disappeared"),
    required=frozenset({"side", "population"}),
    share=ShareOf.NATION,
    scaling=Scaling.POWER,
    base=Significance.CAMPAIGN_DEFINING,
    reason=UNEXAMINED,
)
CLAIMS_CHANGED = EventKind(
    "nation.claims_changed",
    _claims_changed("claims"),
    required=frozenset(),
    optional=TRANSITION | {"added", "removed", "added_owners"},
    base=Significance.MINOR,
    reason=Reason(
        Principle.ATOMIC_KINDS_ARE_JUDGED_ALONE,
        "one nation's claim list changing is a stated ambition that nothing has yet acted on",
        revision=2,
    ),
)
HOSTILE_CLAIMS_CHANGED = EventKind(
    "nation.hostile_claims_changed",
    _claims_changed("hostile claims"),
    required=frozenset(),
    optional=TRANSITION | {"added", "removed", "added_owners"},
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
RENAMED = EventKind("nation.renamed", _renamed, required=TRANSITION, base=Significance.MAJOR, reason=UNEXAMINED)
UNREST_ATTEMPTS_CHANGED = EventKind(
    "nation.unrest_attempts_changed",
    _unrest_attempts_changed,
    required=frozenset({"before", "after"}),
    optional=frozenset({"transition", "faction"}),
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
NEW_GOVERNMENT_RECORDED = EventKind(
    "nation.new_government_recorded",
    _new_government_recorded,
    required=TRANSITION,
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
NUCLEAR_PROGRAM_CHANGED = EventKind(
    "nation.nuclear_program_changed",
    plain("nuclear program"),
    required=TRANSITION,
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
POLICY_CHANGED = EventKind(
    "nation.policy_changed",
    _policy_changed,
    required=TRANSITION | {"policy"},
    base=Significance.MINOR,
    reason=UNEXAMINED,
)

LIST_FIELDS = ("regions", "breakaways", "allies", "rivals")
"""The nation lists whose leftover members are events: the ones the nation analyzer handles."""


def _list_changed_kind(field: str) -> EventKind:
    return EventKind(
        f"nation.{field}_changed",
        list_changed,
        required=frozenset({"transition"}),
        optional=frozenset({"member", "before", "after"}),
        base=Significance.MINOR,
        reason=UNEXAMINED,
    )


LIST_CHANGED: Mapping[str, EventKind] = MappingProxyType({field: _list_changed_kind(field) for field in LIST_FIELDS})
"""The list-changed kind of each handled nation list, by the list's field name."""

BAND_CROSSED = EventKind(
    "nation.band_crossed",
    _band_crossed,
    required=frozenset(
        {"statistic", "before", "after", "from_band", "to_band", "bands_crossed", "margin", "interval_days"}
    ),
    optional=frozenset({"causes", "rest_value_share"}),
    base=Significance.TRIVIAL,
    reason=Reason(Principle.TRIVIAL_IS_A_ROLE, "evidence for the band-shift events that cite it", revision=1),
)
PCGDP_TREND = EventKind(
    "nation.pcgdp_trend",
    _pcgdp_trend,
    required=frozenset(
        {
            "direction",
            "quarter",
            "window_quarters",
            "window_start",
            "before",
            "after",
            "change",
            "before_sequence",
        }
    ),
    base=Significance.TRIVIAL,
    reason=Reason(Principle.TRIVIAL_IS_A_ROLE, "evidence for the economic trajectory that cites it", revision=1),
)
STATISTIC_SHIFTED = EventKind(
    "nation.statistic_shifted",
    _statistic_shifted,
    required=frozenset({"statistic", "before", "after", "relative_change", "interval_days"}),
    optional=frozenset({"causes", "key"}),
    share=ShareOf.NATION,
    scaling=Scaling.POWER,
    base=Significance.TRIVIAL,
    reason=Reason(Principle.TRIVIAL_IS_A_ROLE, "evidence for the readings that cite the shift", revision=1),
)
SUSTAINABILITY_MOVED = EventKind(
    "nation.sustainability_moved",
    _sustainability_moved,
    required=frozenset({"before", "after", "interval_days"}),
    base=Significance.TRIVIAL,
    reason=Reason(Principle.TRIVIAL_IS_A_ROLE, "evidence for the pollution readings that cite the move", revision=1),
)
POPULATION_CHANGED = EventKind(
    "nation.population_changed",
    _population_changed,
    required=frozenset(
        {"direction", "before", "after", "residual", "relative_change", "interval_days", "nuked_regions", "causes"}
    ),
    rule=Rule.POPULATION_CHANGED,
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
SPACE_ASSETS_CHANGED = EventKind(
    "nation.space_assets_changed",
    _space_assets_changed,
    required=frozenset(
        {
            "statistic",
            "direction",
            "before",
            "after",
            "relative_change",
            "territory_delta",
            "territory_share",
            "gained_before",
            "regions_gained",
            "regions_lost",
            "interval_days",
        }
    ),
    rule=Rule.SPACE_ASSETS_CHANGED,
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
RANK_CHANGED = EventKind(
    "nation.rank_changed",
    _rank_changed,
    required=frozenset({"metric", "before_rank", "after_rank", "before", "after"}),
    base=Significance.TRIVIAL,
    reason=Reason(Principle.TRIVIAL_IS_A_ROLE, "evidence for the ranking events that cite it", revision=1),
)

TERRITORY_GAINED = EventKind(
    "nation.territory_gained",
    _territory_gained,
    required=frozenset({"regions", "region_count", "population", "counterparts", "territory_causes"}),
    share=ShareOf.TERRITORY,
    scaling=Scaling.POPULATION,
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
TERRITORY_LOST = EventKind(
    "nation.territory_lost",
    _territory_lost,
    required=frozenset({"regions", "region_count", "population", "counterparts", "territory_causes"}),
    share=ShareOf.TERRITORY,
    scaling=Scaling.POPULATION,
    base=Significance.MINOR,
    reason=UNEXAMINED,
)
INDEPENDENCE = EventKind(
    "nation.independence",
    _independence,
    required=frozenset({"parents", "signals", "independence_causes", "released"}),
    optional=frozenset({"release_causes", "releasing_nation", "releasing_basis", "releasing_executive_faction"})
    | AMBIGUITY,
    share=ShareOf.TERRITORY,
    scaling=Scaling.POPULATION,
    base=Significance.MAJOR,
    reason=Reason(
        Principle.THE_ORDINARY_INSTANCE, "a people gaining a state of its own, a new name on the map", revision=1
    ),
)
UNIFICATION = EventKind(
    "nation.unification",
    _unification,
    required=frozenset({"unified", "unifying_faction", "bases", "executive_since"}),
    optional=frozenset({"signals"}) | AMBIGUITY,
    share=ShareOf.TERRITORY,
    scaling=Scaling.POPULATION,
    base=Significance.MAJOR,
    reason=UNEXAMINED,
)
ANNEXATION = EventKind(
    "nation.annexation",
    _annexation,
    required=frozenset({"regions", "region_count", "signals"}),
    optional=AMBIGUITY,
    share=ShareOf.TERRITORY,
    scaling=Scaling.POPULATION,
    base=Significance.MAJOR,
    reason=UNEXAMINED,
)

# --- Narrative events ---------------------------------------------------------------------------------------------

SHIFTED = frozenset({"gdp_rank", "metric_shifts"})
"""What a nation-level narrative event with metric shifts always carries besides its own facts."""


def _expansion(event: Event) -> str:
    text = f"{role(event, Role.ACTOR)} expanded over {role(event, Role.TARGET)}: {regions(event)}"
    mode = event.attribute("mode")
    return f"{text} ({mode})" if isinstance(mode, str) else text


def _cession(event: Event) -> str:
    return f"{role(event, Role.ACTOR)} ceded {regions(event)} to {role(event, Role.BENEFICIARY)}"


def _conquest(event: Event) -> str:
    gains = []
    acquisitions = event.attribute("acquisitions")
    for gain in acquisitions if isinstance(acquisitions, tuple) else ():
        if not isinstance(gain, FrozenMap):
            continue
        fields = dict(gain.items)
        recipient, taken = fields.get("recipient"), fields.get("regions")
        if isinstance(recipient, EntityRef) and isinstance(taken, tuple):
            places = ", ".join(name(region) for region in taken if isinstance(region, EntityRef))
            gains.append(f"{name(recipient)} annexed {places}")
    text = f"{role(event, Role.TARGET)} lost its last territory: " + "; ".join(gains)
    weapons = event.attribute("inherited_warheads")
    if isinstance(weapons, int):
        text += f" and inherited {weapons} warhead{'s' if weapons != 1 else ''}"
        text += f" ({event.attribute('arsenal_before')} to {event.attribute('arsenal_after')})"
    return text


def _merger(event: Event) -> str:
    text = f"{role(event, Role.ACTOR)} absorbed {role(event, Role.TARGET)} by unification"
    faction = event.attribute("unifying_faction")
    return f"{text} under {name(faction)}" if isinstance(faction, EntityRef) else text


def _founding_claims(event: Event) -> str:
    """``, claiming <n> regions`` for the claims a nation was formed with; empty when it was formed with none."""
    claimed = event.attribute("claims")
    return f", claiming {region_count(len(claimed))}" if isinstance(claimed, tuple) and claimed else ""


def _release(event: Event) -> str:
    if has_role(event, Role.ACTOR):
        return f"{role(event, Role.ACTOR)} released {role(event, Role.BENEFICIARY)}{_founding_claims(event)}"
    return f"{role(event, Role.BENEFICIARY)} was released by one of {refs(event, 'parents')}{_founding_claims(event)}"


def _breakaway(event: Event) -> str:
    return f"{role(event, Role.ACTOR)} broke away from {role(event, Role.TARGET)}{_founding_claims(event)}"


def _claims_declared(event: Event) -> str:
    return f"{role(event, Role.ACTOR)} claimed regions of {role(event, Role.TARGET)}"


def _band_shift(event: Event) -> str:
    return f"{role(event, Role.ACTOR)} {bands(event)}"


def _population_collapse(event: Event) -> str:
    return (
        f"{role(event, Role.ACTOR)} population collapse: {attribute_label(event, 'before')} -> "
        f"{attribute_label(event, 'residual')}"
    )


def _economic_trajectory(event: Event) -> str:
    return (
        f"{role(event, Role.ACTOR)} per-capita GDP {attribute_text(event, 'direction')}: "
        f"{attribute_label(event, 'first_value')} -> {attribute_label(event, 'last_value')}"
    )


def _pollution_decline(event: Event) -> str:
    return (
        f"{role(event, Role.ACTOR)} cut its pollution: multiplier {attribute_label(event, 'first_value')} -> "
        f"{attribute_label(event, 'last_value')}"
    )


def _emissions_neutral(event: Event) -> str:
    return (
        f"{role(event, Role.ACTOR)} stopped adding emissions: pollution multiplier "
        f"{attribute_label(event, 'before')} -> 0, so it can now clean the atmosphere"
    )


def _diplomatic_reversal(event: Event) -> str:
    first, second = event.entities
    return (
        f"{first.label()} and {second.label()} went from "
        f"{attribute_text(event, 'before')} to {attribute_text(event, 'after')}"
    )


def _diplomatic_realignment(event: Event) -> str:
    def listed(key: str) -> int:
        value = event.attribute(key)
        return len(value) if isinstance(value, tuple) else 0

    text = (
        f"{role(event, Role.ACTOR)} realigned its diplomacy with {attribute_label(event, 'partner_count')} partners: "
        f"allies +{listed('allies_gained')}/-{listed('allies_lost')}, "
        f"rivals +{listed('rivals_gained')}/-{listed('rivals_lost')}"
    )
    if listed("reversed_partners"):
        text += f"; reversed with {attribute_label(event, 'reversed_partners')}"
    if event.attribute("executive") is not None:
        text += f"; executive {attribute_label(event, 'executive')}"
    return text


def _nuclear_arsenal(change: str) -> Callable[[Event], str]:
    def describe(event: Event) -> str:
        return (
            f"{role(event, Role.ACTOR)} {change}: {attribute_label(event, 'before')} -> "
            f"{attribute_label(event, 'after')} nuclear weapons"
        )

    return describe


def _nuclear_strike(event: Event) -> str:
    launcher = role(event, Role.ACTOR) if has_role(event, Role.ACTOR) else "An undetermined launcher"
    text = (
        f"{launcher} struck {role(event, Role.LOCATION)}, held by {role(event, Role.TARGET)}, with "
        f"{count(event.attribute('detonations'), 'nuclear detonation')}"
    )
    if event.attribute("defensive") is True:
        text += ", defensively"
    if event.attribute("wars"):
        text += f", in {attribute_label(event, 'wars')}"
    return text


def _space_program_growth(event: Event) -> str:
    return (
        f"{role(event, Role.ACTOR)} space program grew: boost {attribute_label(event, 'boost_before')} -> "
        f"{attribute_label(event, 'boost_after')}, mission control {attribute_label(event, 'mission_control_before')} "
        f"-> {attribute_label(event, 'mission_control_after')}"
    )


def _space_defences_established(event: Event) -> str:
    return f"{role(event, Role.ACTOR)} established space defences ({region_count(event.attribute('regions'))})"


def _ranking_changed(event: Event) -> str:
    """``<entrants> entered the top <n> by <metric>[; <leavers> left it]``; the bare change when nobody is named."""
    scope = f"the top {attribute_label(event, 'top')} by {attribute_text(event, 'metric')}"
    entered = has_role(event, Role.BENEFICIARY)
    left = has_role(event, Role.LOSER)
    if entered and left:
        return f"{role(event, Role.BENEFICIARY)} entered {scope}; {role(event, Role.LOSER)} left it"
    if entered:
        return f"{role(event, Role.BENEFICIARY)} entered {scope}"
    if left:
        return f"{role(event, Role.LOSER)} left {scope}"
    return f"Top {attribute_label(event, 'top')} by {attribute_text(event, 'metric')} changed"


EXPANSION = EventKind(
    "nation.expansion",
    _expansion,
    required=frozenset({"losers", "regions", "region_count", "conquered_on", "mode", "metric_shifts"}),
    base=Significance.MAJOR,
    reason=UNEXAMINED,
    share=ShareOf.REGIONS,
    scaling=Scaling.POPULATION,
    exclusive_constituents=True,
    split_roles=frozenset({Role.TARGET}),
    narrative=True,
)
CESSION = EventKind(
    "nation.cession",
    _cession,
    required=frozenset({"regions", "region_count", "allied", "shared_federation", "metric_shifts"}),
    base=Significance.MINOR,
    reason=Reason(
        Principle.THE_ORDINARY_INSTANCE,
        "a border region passing from one nation to another without a war, news to its neighbours more than the world",
        revision=1,
    ),
    share=ShareOf.REGION_WEIGHT,
    scaling=Scaling.NATION_CESSION,
    exclusive_constituents=True,
    narrative=True,
)
CONQUEST = EventKind(
    "nation.conquest",
    _conquest,
    required=frozenset({"acquisitions", "regions", "region_count", "conquered_on"}),
    optional=frozenset({"inherited_warheads", "arsenal_before", "arsenal_after"}),
    base=Significance.MAJOR,
    reason=Reason(
        Principle.THE_ORDINARY_INSTANCE,
        "the conquest of a regional power removes an independent government and redraws its neighbours’ borders",
        revision=1,
    ),
    share=ShareOf.TARGETS,
    scaling=Scaling.POWER,
    exclusive_constituents=True,
    split_roles=frozenset({Role.ACTOR}),
    narrative=True,
)
MERGER = EventKind(
    "nation.merger",
    _merger,
    required=frozenset(
        {"absorbed", "regions", "region_count", "unifying_faction", "bases", "executive_since", "metric_shifts"}
    ),
    base=Significance.MAJOR,
    reason=UNEXAMINED,
    share=ShareOf.TARGETS,
    scaling=Scaling.POWER,
    exclusive_constituents=True,
    split_roles=frozenset({Role.TARGET}),
    narrative=True,
)
_INDEPENDENCE = frozenset({"parents", "releasing_nation", "executive_faction", "metric_shifts"})
_FOUNDING = frozenset({"claims"})
"""The regions a nation was formed claiming: its claims changes while it held no regions, up to its independence."""
RELEASE = EventKind(
    "nation.release",
    _release,
    required=_INDEPENDENCE,
    optional=_FOUNDING,
    base=Significance.TRIVIAL,
    reason=Reason(
        Principle.ONE_JUDGE_PER_FACT,
        "it retells the independence it cites, with the releasing nation and the founding claims",
        revision=1,
    ),
    narrative=True,
)
BREAKAWAY = EventKind(
    "nation.breakaway",
    _breakaway,
    required=_INDEPENDENCE,
    optional=_FOUNDING,
    base=Significance.TRIVIAL,
    reason=Reason(
        Principle.ONE_JUDGE_PER_FACT,
        "it retells the independence it cites, with the parents left behind and the founding claims",
        revision=1,
    ),
    split_roles=frozenset({Role.TARGET}),
    narrative=True,
)
CLAIMS_DECLARED = EventKind(
    "nation.claims_declared",
    _claims_declared,
    required=frozenset({"regions", "metric_shifts"}),
    base=Significance.MINOR,
    reason=Reason(
        Principle.THE_ORDINARY_INSTANCE,
        "a nation laying claim to a few neighbouring regions that others hold, an ambition nothing has yet acted on",
        revision=1,
    ),
    share=ShareOf.REGIONS,
    scaling=Scaling.NATION_CLAIMS_DECLARED,
    split_roles=frozenset({Role.TARGET}),
    narrative=True,
)

_BAND_SHIFT = SHIFTED | {"statistic", "before", "after", "from_band", "to_band", "bands_crossed"}
BAND_SHIFTS: Mapping[str, EventKind] = MappingProxyType(
    {
        statistic: EventKind(
            event_type,
            _band_shift,
            required=_BAND_SHIFT,
            optional=frozenset({"causes"}),
            base=Significance.MINOR,
            reason=UNEXAMINED,
            rule=Rule.BAND_SHIFT,
            share=ShareOf.ACTOR,
            scaling=Scaling.POWER,
            narrative=True,
        )
        for statistic, event_type in (
            ("unrest", "nation.unrest_shift"),
            ("democracy", "nation.government_shift"),
            ("education", "nation.education_shift"),
            ("cohesion", "nation.cohesion_shift"),
            ("inequality", "nation.inequality_shift"),
            ("militaryTechLevel", "nation.miltech_shift"),
        )
    }
)
"""The band-shift kind of each banded statistic."""

POPULATION_COLLAPSE = EventKind(
    "nation.population_collapse",
    _population_collapse,
    required=SHIFTED | {"before", "after", "residual", "relative_change", "nuked_regions", "nuclear_strikes", "causes"},
    base=Significance.MAJOR,
    reason=UNEXAMINED,
    rule=Rule.COLLAPSE_AFTER_STRIKES,
    narrative=True,
)
ECONOMIC_TRAJECTORY = EventKind(
    "nation.economic_trajectory",
    _economic_trajectory,
    required=frozenset(
        {
            "direction",
            "start_quarter",
            "window_start",
            "end_quarter",
            "first_value",
            "last_value",
            "ratio",
            "before_sequence",
            "gdp_rank",
        }
    ),
    base=Significance.MAJOR,
    reason=UNEXAMINED,
    share=ShareOf.ACTOR,
    scaling=Scaling.POWER,
    narrative=True,
)
POLLUTION_DECLINE = EventKind(
    "nation.pollution_decline",
    _pollution_decline,
    required=frozenset({"first_value", "last_value", "gdp_rank"}),
    base=Significance.MAJOR,
    reason=Reason(
        Principle.THE_ORDINARY_INSTANCE,
        "a regional power turning its economy clean over years is a lasting change in how it lives",
        revision=1,
    ),
    share=ShareOf.ACTOR,
    scaling=Scaling.POWER,
    narrative=True,
)
EMISSIONS_NEUTRAL = EventKind(
    "nation.emissions_neutral",
    _emissions_neutral,
    required=frozenset({"before", "gdp_rank"}),
    base=Significance.MAJOR,
    reason=Reason(
        Principle.THE_ORDINARY_INSTANCE,
        "a regional power that stops adding greenhouse gases turns from a cause of the warming into a remedy",
        revision=1,
    ),
    share=ShareOf.ACTOR,
    scaling=Scaling.POWER,
    narrative=True,
)
DIPLOMATIC_REVERSAL = EventKind(
    "nation.diplomatic_reversal",
    _diplomatic_reversal,
    required=frozenset({"before", "after", "relation_changes", "observed_days"}),
    optional=frozenset({"accession"}),
    base=Significance.MINOR,
    reason=Reason(
        Principle.THE_ORDINARY_INSTANCE,
        "two regional powers switching sides gives colour to the diplomacy of their region",
        revision=1,
    ),
    share=ShareOf.PAIR_POWER,
    scaling=Scaling.DIPLOMATIC_REVERSAL,
    shared_roles=frozenset({Role.SIDE}),
    narrative=True,
)
DIPLOMATIC_REALIGNMENT = EventKind(
    "nation.diplomatic_realignment",
    _diplomatic_realignment,
    required=SHIFTED
    | {
        "allies_gained",
        "allies_lost",
        "rivals_gained",
        "rivals_lost",
        "reversed_partners",
        "relation_changes",
        "partner_count",
        "executive",
        "strength_rank",
    },
    base=Significance.MAJOR,
    reason=UNEXAMINED,
    share=ShareOf.ACTOR,
    scaling=Scaling.POWER,
    split_roles=frozenset({Role.TARGET}),
    narrative=True,
)
_ARSENAL = frozenset({"before", "after", "gdp_rank", "strength_rank"})
_SPENT = frozenset({"spent"})
"""The warheads the nation's nuclear strikes used, or may have used where a strike names no launcher: part of the
fall, not dismantled; omitted when none."""
NUCLEAR_ARMAMENT = EventKind(
    "nation.nuclear_armament",
    _nuclear_arsenal("armed with nuclear weapons"),
    required=_ARSENAL,
    optional=TRANSFERRED | _SPENT,
    base=Significance.MAJOR,
    reason=UNEXAMINED,
    share=ShareOf.NUCLEAR_ARC,
    scaling=Scaling.NUCLEAR,
    narrative=True,
)
NUCLEAR_BUILDUP = EventKind(
    "nation.nuclear_buildup",
    _nuclear_arsenal("built up its nuclear arsenal"),
    required=_ARSENAL,
    optional=TRANSFERRED | _SPENT,
    base=Significance.MAJOR,
    reason=UNEXAMINED,
    share=ShareOf.NUCLEAR_ARC,
    scaling=Scaling.NUCLEAR,
    narrative=True,
)
NUCLEAR_DISARMAMENT = EventKind(
    "nation.nuclear_disarmament",
    _nuclear_arsenal("dismantled its nuclear arsenal"),
    required=_ARSENAL,
    optional=TRANSFERRED | _SPENT,
    base=Significance.MAJOR,
    reason=UNEXAMINED,
    share=ShareOf.NUCLEAR_ARC,
    scaling=Scaling.NUCLEAR,
    narrative=True,
)
NUCLEAR_STRIKE = EventKind(
    "nation.nuclear_strike",
    _nuclear_strike,
    required=frozenset({"detonations", "wars"}),
    optional=frozenset({"defensive", "candidates"}),
    base=Significance.CAMPAIGN_DEFINING,
    reason=Reason(
        Principle.CAMPAIGN_DEFINING_BY_CONSEQUENCE,
        "a nuclear weapon fired at a region shakes the world whoever fires it and wherever it lands",
        revision=1,
    ),
    narrative=True,
)
SPACE_PROGRAM_GROWTH = EventKind(
    "nation.space_program_growth",
    _space_program_growth,
    required=frozenset(
        f"{metric}_{measure}"
        for metric in ("boost", "mission_control")
        for measure in ("before", "after", "territory_share", "rank")
    )
    | {"entered_top"},
    optional=frozenset({"boost_transferred", "mission_control_transferred"}),
    base=Significance.MINOR,
    reason=Reason(
        Principle.THE_ORDINARY_INSTANCE,
        "a spacefaring nation adding some launch sites and control centres, a step every such nation keeps taking",
        revision=1,
    ),
    share=ShareOf.SPACE_PROGRAM,
    scaling=Scaling.NATION_SPACE_PROGRAM_GROWTH,
    narrative=True,
)
SPACE_DEFENCES_ESTABLISHED = EventKind(
    "nation.space_defences_established",
    _space_defences_established,
    required=frozenset({"regions"}),
    optional=TRANSFERRED,
    base=Significance.MAJOR,
    reason=UNEXAMINED,
    narrative=True,
)
RANKING_CHANGED = EventKind(
    "world.ranking_changed",
    _ranking_changed,
    required=frozenset({"metric", "top", "entrants", "leavers"}),
    base=Significance.MAJOR,
    reason=UNEXAMINED,
    shared_roles=frozenset({Role.BENEFICIARY, Role.LOSER}),
    narrative=True,
)

KINDS = (
    REGION_NATION_CHANGED,
    CAPITAL_CHANGED,
    RELATION_CHANGED,
    BREAKAWAY_PARENT_CHANGED,
    EXECUTIVE_CHANGE_RECORDED,
    APPEARED,
    DISAPPEARED,
    CLAIMS_CHANGED,
    HOSTILE_CLAIMS_CHANGED,
    RENAMED,
    UNREST_ATTEMPTS_CHANGED,
    NEW_GOVERNMENT_RECORDED,
    NUCLEAR_PROGRAM_CHANGED,
    POLICY_CHANGED,
    *LIST_CHANGED.values(),
    BAND_CROSSED,
    PCGDP_TREND,
    STATISTIC_SHIFTED,
    SUSTAINABILITY_MOVED,
    POPULATION_CHANGED,
    SPACE_ASSETS_CHANGED,
    RANK_CHANGED,
    TERRITORY_GAINED,
    TERRITORY_LOST,
    INDEPENDENCE,
    UNIFICATION,
    ANNEXATION,
    EXPANSION,
    CESSION,
    CONQUEST,
    MERGER,
    RELEASE,
    BREAKAWAY,
    CLAIMS_DECLARED,
    *BAND_SHIFTS.values(),
    POPULATION_COLLAPSE,
    ECONOMIC_TRAJECTORY,
    POLLUTION_DECLINE,
    EMISSIONS_NEUTRAL,
    DIPLOMATIC_REVERSAL,
    DIPLOMATIC_REALIGNMENT,
    NUCLEAR_ARMAMENT,
    NUCLEAR_BUILDUP,
    NUCLEAR_DISARMAMENT,
    NUCLEAR_STRIKE,
    SPACE_PROGRAM_GROWTH,
    SPACE_DEFENCES_ESTABLISHED,
    RANKING_CHANGED,
)
