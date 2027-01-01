"""Reconstruction rules for space: hab established, first hab on a body, hab destroyed, space losses.

The space analyzers only report presence and log entries; these rules name the narrative event. The joins and their
evidence are in ``docs/game-data-notes/higher-level-event-sources.md`` (space joins, hab lifecycle).

- ``hab.established``: a hab's core completed (a hab appears at launch, long before); high, dated by the core's
  completion when that falls inside the interval.
- ``faction.first_hab_on_body``: habs of a faction are established on a body where it had no working hab; high.
- ``hab.destroyed``: a vanished hab joined to destruction log entries by faction, hab type and body and tied to
  the one destroyer they name, or that alone gained its name in ``Kills``; else medium (``ambiguous``) or low. A
  ``LogHabDestroyed`` dated like an entry is only cited. A hab whose core never completed was never established
  and is dropped once the entries are matched.
- ``faction.space_losses``: the victim's vanished ships whose names its destroyer's ``Kills`` gained, and the habs
  of non-ambiguous ``hab.destroyed``; high (ADR-0023). One per theatre, with the ships that fought (ADR-0034).
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

from ..analyzers.campaign.global_values import MILESTONE_RECORDED
from ..analyzers.campaign.notifications import PREFIX as NOTIFICATION_PREFIX
from ..analyzers.common import EventBuilder, Lookup, Side
from ..kinds import space
from ..kinds.faction import TRANSACTION_RECORDED
from ..model.changes import ChangeKind, RecordsDetail, StateChange, StateDiff
from ..model.colonisation import REGION_BY_TEMPLATE
from ..model.entities import EntityDomain, EntityId, EntityRef
from ..model.events import Confidence, Event, EventSource, SourceRole
from ..model.records import KeyedEntry
from ..model.snapshot import CORE_COMPLETED, SaveSnapshot, is_established
from ..model.theatres import Theatres
from ..model.values import Observed
from .common import ObjectiveIndex, Support, inferred

HAB_ESTABLISHED = space.HAB_ESTABLISHED.event_type
FIRST_HAB_ON_BODY = space.FACTION_FIRST_HAB_ON_BODY.event_type
HAB_DESTROYED = space.HAB_DESTROYED.event_type
SPACE_LOSSES = space.FACTION_SPACE_LOSSES.event_type
RULE_TYPES = (HAB_ESTABLISHED, FIRST_HAB_ON_BODY, HAB_DESTROYED, SPACE_LOSSES)
__all__ = ["FIRST_HAB_ON_BODY", "HAB_DESTROYED", "HAB_ESTABLISHED", "RULE_TYPES", "SPACE_LOSSES", "space_events"]

CORE_DATES = ("corePriorCompletionDate", "coreCompletionDate")
"""Candidate completion dates for the current core and the one it replaced."""

HAB_DESTROYED_NOTIFICATION = NOTIFICATION_PREFIX + "LogHabDestroyed"
KILLS_FIELD = "Kills"
"""``TIFactionState.Kills``: victim faction -> display names of destroyed assets (compared, never copied)."""
SHIP_KILLS_FIELD = "kills"
"""``TISpaceShipState.kills``: the hull classes of the ships it destroyed."""
FIRST_BASE = re.compile(r"First(?:BaseOn(?P<on>.+)|(?P<place>.+?)(?P<system>System)?Base)")


DestructionKey = tuple[EntityId, str, EntityId]
"""Owning faction, hab type and body: what a destruction log entry and a vanished hab share."""


class SpaceContext:
    """The interval's objective events indexed for the space rules, with the diff and snapshot lookups."""

    def __init__(self, events: Iterable[Event], before: SaveSnapshot, after: SaveSnapshot, diff: StateDiff) -> None:
        self.objective = ObjectiveIndex(events)
        self.index = diff.index
        self.lookup = Lookup(before, after)
        self.build = EventBuilder(before, after, self.lookup)
        self.before = before
        self.after = after
        self.theatres = Theatres(after)

    def of_type(self, event_type: str) -> tuple[Event, ...]:
        return self.objective.of_type(event_type)

    def faction_of(self, entity_id: EntityId, side: Side) -> EntityId | None:
        faction = self.lookup.ref_field(entity_id, "faction", side)
        return faction.entity_id if faction is not None else None

    def ref(self, entity_id: EntityId, fallback: EntityRef | None = None) -> EntityRef | None:
        return self.lookup.ref(entity_id) or fallback


def space_events(events: Iterable[Event], before: SaveSnapshot, after: SaveSnapshot, diff: StateDiff) -> list[Event]:
    """Every space inference of one interval (unsorted)."""
    context = SpaceContext(events, before, after, diff)
    foundings = _foundings(context)
    links = _first_bases(context, foundings)
    surface = _surface_evidence(context, foundings)
    gained = _gained(context)
    destroyed = _destroyed_habs(context, gained)
    return [
        *(
            _established(
                context, founding, links.get(founding.hab.entity_id, ()), surface.get(founding.hab.entity_id, ())
            )
            for founding in foundings
        ),
        *_first_habs(context, foundings),
        *destroyed,
        *_space_losses(context, destroyed, gained),
    ]


def _subject(event: Event) -> EntityRef:
    return event.entities[0]


# --- hab.established --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Founding:
    """A hab whose core began to work in the interval; ``evidence`` is the objective event both space rules cite."""

    evidence: Event
    date: str | None
    """The core's completion date, or ``None`` when it falls outside the interval."""

    @property
    def hab(self) -> EntityRef:
        return _subject(self.evidence)


def _foundings(context: SpaceContext) -> list[_Founding]:
    """A core completed on a hab seen before, or a hab appeared with a working core (launched and built in one go)."""
    evidence = [
        event
        for event in context.of_type(space.HAB_CORE_COMPLETED_CHANGED.event_type)
        if event.attribute("before") is False and event.attribute("after") is True
    ]
    for event in context.of_type(space.HAB_APPEARED.event_type):
        if is_established(context.lookup.state(_subject(event).entity_id, Side.AFTER)):
            evidence.append(event)
    return [_Founding(event, _completion_date(context, _subject(event).entity_id)) for event in evidence]


@dataclass(frozen=True)
class _Base:
    founding: _Founding
    body: EntityRef
    theatre: EntityRef | None


def _matching_bases(context: SpaceContext, bases: list[_Base], label: re.Match[str], charge: str | None) -> list[_Base]:
    """Narrow a tie by the named body or system. A region such as the Kuiper belt has no body template."""
    if charge:
        try:
            previous = (date.fromisoformat(charge[:10]) - timedelta(days=1)).isoformat()
        except (ValueError, OverflowError):
            previous = None
        dated = [base for base in bases if base.founding.date and base.founding.date[:10] == previous]
        if dated:
            bases = dated
    if len({base.body.entity_id for base in bases}) > 1:
        named = []
        for base in bases:
            place = base.theatre if label["system"] else base.body
            state = context.lookup.state(place.entity_id, Side.AFTER) if place else None
            if state and state.get("templateName") == (label["on"] or label["place"]):
                named.append(base)
        bases = named
    return bases if len({base.body.entity_id for base in bases}) == 1 else []


def _first_bases(context: SpaceContext, foundings: Sequence[_Founding]) -> dict[EntityId, list[Event]]:
    """Link campaign firsts to surface bases, even where an earlier station already established presence."""
    links: dict[EntityId, list[Event]] = defaultdict(list)
    milestones = context.of_type(MILESTONE_RECORDED)
    if not milestones:
        return links
    bases: dict[EntityId, list[_Base]] = defaultdict(list)
    for founding in foundings:
        key = founding.hab.entity_id
        state = context.lookup.state(key, Side.AFTER)
        if state is None or state.get("habType") != "Base":
            continue
        owner = context.faction_of(key, Side.AFTER)
        body = context.lookup.ref_field(key, "barycenter", Side.AFTER)
        if owner and body:
            bases[owner].append(_Base(founding, body, context.theatres.of(body)))

    # The analyzer already restricts transactions to this interval. Keep ADR-0010's single-faction bound.
    charges = [
        e for e in context.of_type(TRANSACTION_RECORDED.event_type) if e.attribute("label") == "Global Milestone"
    ]
    owners = {_subject(e).entity_id for e in charges}
    dates = {e.date for e in charges if isinstance(e.date, str)}
    for event in milestones:
        label, faction = event.attribute("milestone"), event.attribute("faction")
        if not isinstance(label, str) or not isinstance(faction, EntityRef):
            continue
        match = FIRST_BASE.fullmatch(label)
        if match:
            charge = next(iter(dates)) if owners == {faction.entity_id} and len(dates) == 1 else None
            for base in _matching_bases(context, bases[faction.entity_id], match, charge):
                links[base.founding.hab.entity_id].append(event)
    return links


@dataclass
class _Surface:
    owners: set[EntityId] = field(default_factory=set)
    working: set[EntityId] = field(default_factory=set)
    uncertain: bool = False


def _surfaces(snapshot: SaveSnapshot) -> dict[EntityId, _Surface]:
    surfaces: dict[EntityId, _Surface] = defaultdict(_Surface)
    for hab in snapshot.habs:
        body, owner, site = hab.get("barycenter"), hab.get("faction"), hab.get("habSite")
        if not isinstance(body, EntityRef) or hab.get("habType") != "Base":
            continue
        surface = surfaces[body.entity_id]
        if not is_established(hab):
            if hab.get(CORE_COMPLETED) is not False:
                surface.uncertain = True
            continue
        if isinstance(owner, EntityRef):
            surface.owners.add(owner.entity_id)
        if isinstance(site, EntityRef) and site.state_type == "TIHabSiteState":
            surface.working.add(site.entity_id)
        else:
            surface.uncertain = True
    return surfaces


def _inventory(context: SpaceContext, place: EntityId, side: Side) -> set[EntityId]:
    state = context.lookup.state(place, side)
    sites = state.get("habSites") if state else None
    if not isinstance(sites, tuple):
        return set()
    inventory = set()
    for site in sites:
        if not isinstance(site, EntityRef) or site.state_type != "TIHabSiteState":
            return set()
        inventory.add(site.entity_id)
    return inventory


def _surface_evidence(
    context: SpaceContext, foundings: Sequence[_Founding]
) -> dict[EntityId, list[tuple[str, Observed]]]:
    """Mark the first working base per faction and body, and the establishments filling the last vacant sites."""
    if not foundings:
        return {}
    before, after = _surfaces(context.before), _surfaces(context.after)
    evidence: dict[EntityId, list[tuple[str, Observed]]] = {}
    closing: dict[EntityId, dict[EntityId, EntityId]] = defaultdict(dict)
    arrivals: set[tuple[EntityId, EntityId]] = set()
    seen: set[EntityId] = set()
    for founding in sorted(foundings, key=lambda item: (item.date or "", item.hab.entity_id.sort_key)):
        key = founding.hab.entity_id
        state = context.lookup.state(key, Side.AFTER)
        if state is None or state.get("habType") != "Base":
            continue
        body = context.lookup.ref_field(key, "barycenter", Side.AFTER)
        if body is None or body.entity_id.domain is not EntityDomain.SPACE_BODY:
            continue
        place = body.entity_id
        system = context.theatres.of(body) or body
        template = context.lookup.template_name(system.entity_id, Side.AFTER)
        region = REGION_BY_TEMPLATE.get(template or "", str(system.entity_id))
        prior = before[place]
        attrs: list[tuple[str, Observed]] = [("surface_region", region)]
        evidence[key] = attrs
        owner_id = context.faction_of(key, Side.AFTER)
        if owner_id is not None:
            attrs.append(("first_surface", owner_id not in prior.owners and (owner_id, place) not in arrivals))
            arrivals.add((owner_id, place))
        attrs.append(("first_surface_overall", not prior.working and place not in seen and not prior.uncertain))
        seen.add(place)
        site = state.get("habSite")
        if isinstance(site, EntityRef) and site.entity_id not in prior.working:
            closing[place][site.entity_id] = key

    for place, additions in closing.items():
        inventory = _inventory(context, place, Side.AFTER)
        if before[place].uncertain or len(inventory) < 3 or _inventory(context, place, Side.BEFORE) != inventory:
            continue
        vacant = inventory - before[place].working
        if inventory <= after[place].working and vacant <= additions.keys():
            for site_id in vacant:
                evidence[additions[site_id]].append(("saturated_sites", len(inventory)))
    return evidence


def _established(
    context: SpaceContext, founding: _Founding, milestones: Sequence[Event], surface: Sequence[tuple[str, Observed]]
) -> Event:
    hab = founding.hab
    faction = context.lookup.ref_field(hab.entity_id, "faction", Side.AFTER)
    body = context.lookup.ref_field(hab.entity_id, "barycenter", Side.AFTER)
    attributes: list[tuple[str, Observed]] = [("faction", faction), ("body", body), *surface]
    if milestones:
        attributes.append(("theatre", context.theatres.of(body)))
    return inferred(
        context.build,
        space.HAB_ESTABLISHED,
        id_parts=(hab.entity_id,),
        primary=(founding.evidence,),
        support=Support(events=tuple(milestones)),
        entities=(hab, faction, body),
        attributes=attributes,
        confidence=Confidence.HIGH,
        recorded_on=founding.date,
    )


def _completion_date(context: SpaceContext, hab_id: EntityId) -> str | None:
    """The earliest core completion date inside the interval; ``None`` dates the event by the interval."""
    state = context.lookup.state(hab_id, Side.AFTER)
    low, high = context.build.not_before, context.build.observed
    if state is None or not isinstance(high, str):
        return None
    start = state.get("coreStartBuildDate")
    dates = []
    for name in CORE_DATES:
        value = state.get(name)
        # An upgrade begun before the prior date replaced a projection.
        if name == "corePriorCompletionDate" and isinstance(start, str) and isinstance(value, str) and start < value:
            continue
        if name == "coreCompletionDate" and state.get("coreConstructionCompleted") is not True:
            continue
        if isinstance(value, str) and value <= high and (not isinstance(low, str) or value > low):
            dates.append(value)
    return min(dates, default=None)


# --- faction.first_hab_on_body ---------------------------------------------------------------------------------


def _first_habs(context: SpaceContext, foundings: Sequence[_Founding]) -> list[Event]:
    """Keyed on working habs: a hab still in transit or under construction is no presence."""
    held: set[tuple[EntityId, EntityId]] = set()
    occupied: set[EntityId] = set()
    for hab in context.before.established_habs:
        owner, place = hab.get("faction"), hab.get("barycenter")
        if isinstance(place, EntityRef):
            occupied.add(place.entity_id)
            if isinstance(owner, EntityRef):
                held.add((owner.entity_id, place.entity_id))

    groups: dict[tuple[EntityId, EntityId], list[_Founding]] = defaultdict(list)
    bodies: dict[EntityId, EntityRef] = {}
    for founding in foundings:
        hab_id = founding.hab.entity_id
        faction = context.faction_of(hab_id, Side.AFTER)
        body = context.lookup.ref_field(hab_id, "barycenter", Side.AFTER)
        if faction is None or body is None or (faction, body.entity_id) in held:
            continue
        groups[(faction, body.entity_id)].append(founding)
        bodies[body.entity_id] = body

    inferred_events: list[Event] = []
    for (faction, body_id), founded in sorted(
        groups.items(), key=lambda item: (item[0][0].sort_key, item[0][1].sort_key)
    ):
        overall = body_id not in occupied
        habs = tuple(sorted((founding.hab for founding in founded), key=lambda ref: ref.entity_id.sort_key))
        dates = [founding.date for founding in founded if founding.date is not None]
        first = min(dates) if len(dates) == len(founded) else None  # one hab dated only by the interval: so is this
        body = bodies[body_id]
        inferred_events.append(
            inferred(
                context.build,
                space.FACTION_FIRST_HAB_ON_BODY,
                id_parts=(faction, body_id),
                primary=[founding.evidence for founding in founded],
                support=Support(),
                entities=(context.ref(faction), body, *habs),
                attributes=(
                    ("body", body),
                    ("habs", habs),
                    ("hab_count", len(habs)),
                    ("first_of_any_faction", overall),
                ),
                confidence=Confidence.HIGH,
                recorded_on=first,
            )
        )
    return inferred_events


# --- hab.destroyed ----------------------------------------------------------------------------------------------


@dataclass
class _DestructionGroup:
    habs: list[Event] = field(default_factory=list)
    entries: list[Event] = field(default_factory=list)


def _destruction_key(context: SpaceContext, event: Event) -> DestructionKey | None:
    """The key of a vanished hab (read from the earlier snapshot) or of a destruction entry; ``None`` if unknown."""
    if event.event_type == space.HAB_DISAPPEARED.event_type:
        hab_id = _subject(event).entity_id
        faction = context.faction_of(hab_id, Side.BEFORE)
        state = context.lookup.state(hab_id, Side.BEFORE)
        hab_type = state.get("habType") if state is not None else None
        body = context.lookup.ref_field(hab_id, "barycenter", Side.BEFORE)
    else:
        faction = event.sources[0].change.entity_id  # the faction owning the log
        hab_type = event.attribute("hab_type")
        space_body = event.attribute("space_body")
        body = space_body if isinstance(space_body, EntityRef) else None
    if faction is None or not isinstance(hab_type, str) or body is None:
        return None
    return (faction, hab_type, body.entity_id)


def _destroyed_habs(context: SpaceContext, gained: Sequence[_Gained]) -> list[Event]:
    groups: dict[DestructionKey, _DestructionGroup] = defaultdict(_DestructionGroup)
    for event in context.of_type(space.HAB_DISAPPEARED.event_type):
        key = _destruction_key(context, event)
        if key is not None:
            groups[key].habs.append(event)
    for event in context.of_type(space.FACTION_HAB_DESTRUCTION_RECORDED.event_type):
        key = _destruction_key(context, event)
        if key is not None and key in groups:
            groups[key].entries.append(event)
    notifications: dict[str, list[Event]] = defaultdict(list)
    for event in context.of_type(HAB_DESTROYED_NOTIFICATION):
        if isinstance(event.date, str):
            notifications[event.date].append(event)

    inferred_events: list[Event] = []
    for key, group in groups.items():
        if not group.entries:
            continue  # nothing records a destruction: the hab stays ``hab.disappeared``
        habs = sorted(group.habs, key=lambda event: _subject(event).entity_id.sort_key)
        entries = sorted(group.entries, key=lambda event: event.id)
        by_destroyer = _by_destroyer(entries)
        tied = _tied(key[0], habs, by_destroyer, gained)
        for destroyer, (tied_habs, kills) in tied.items():
            tied_entries = by_destroyer[destroyer]
            notes = _corroborating(tied_entries, notifications)
            for hab in tied_habs:
                if _was_established(context, hab):
                    inferred_events.append(_destroyed(context, key, hab, tied_entries, len(tied_habs), notes, kills))
        rest = [hab for hab in habs if not any(hab in tied_habs for tied_habs, _ in tied.values())]
        notes = _corroborating(entries, notifications)
        for hab in rest:
            if _was_established(context, hab):
                inferred_events.append(_ambiguous_destroyed(context, key, hab, entries, len(rest), notes))
    return inferred_events


def _was_established(context: SpaceContext, vanished_hab: Event) -> bool:
    """The vanished hab's core had completed by the earlier save: a staked site destroyed is no loss to the history.

    Checked after matching, so the staked site still takes its own log entry and no other hab is tied to it."""
    return is_established(context.lookup.state(_subject(vanished_hab).entity_id, Side.BEFORE))


def _by_destroyer(entries: Sequence[Event]) -> dict[EntityId, list[Event]]:
    """``entries`` by the destroyer they name; empty when any names none, so no hab is tied to a destroyer."""
    found: dict[EntityId, list[Event]] = defaultdict(list)
    for entry in entries:
        destroyer = entry.attribute("destroyer")
        if not isinstance(destroyer, EntityRef):
            return {}
        found[destroyer.entity_id].append(entry)
    return found


def _tied(
    owner: EntityId, habs: Sequence[Event], by_destroyer: Mapping[EntityId, Sequence[Event]], gained: Sequence[_Gained]
) -> dict[EntityId, tuple[list[Event], EventSource | None]]:
    """The habs the save ties to one destroyer, with the ``Kills`` entry that tied them (ADR-0023).

    Every hab of a group whose entries all name one destroyer, when they are at least as many as the habs. In a group
    naming several, a hab whose display name one of them alone gained against ``owner``, unique among ``habs``; a
    destroyer tied to more habs than it has entries ties none."""
    if len(by_destroyer) == 1:
        ((destroyer, entries),) = by_destroyer.items()
        return {destroyer: (list(habs), None)} if len(entries) >= len(habs) else {}
    names = Counter(_subject(hab).name for hab in habs)
    gainers: dict[str, set[EntityId]] = defaultdict(set)
    sources: dict[EntityId, EventSource] = {}
    for entry in gained:
        if entry.victim.entity_id != owner:
            continue
        sources[entry.destroyer] = entry.source
        for name in entry.names:
            gainers[name].add(entry.destroyer)
    tied: dict[EntityId, tuple[list[Event], EventSource | None]] = {}
    for hab in habs:
        hab_name = _subject(hab).name
        if hab_name is None or names[hab_name] > 1 or len(gainers[hab_name]) != 1:
            continue  # a name shared in the group or gained by several destroyers ties no one, as for ships
        (destroyer,) = gainers[hab_name]
        if destroyer not in by_destroyer:
            continue
        tied.setdefault(destroyer, ([], sources[destroyer]))[0].append(hab)
    return {destroyer: pair for destroyer, pair in tied.items() if len(pair[0]) <= len(by_destroyer[destroyer])}


def _corroborating(entries: Sequence[Event], notifications: Mapping[str, Sequence[Event]]) -> tuple[Event, ...]:
    """The ``LogHabDestroyed`` notifications dated like one of ``entries``; cited, never used to pick a hab."""
    dates = {date for entry in entries if isinstance(date := entry.attribute("recorded_on"), str)}
    return tuple(sorted((event for date in dates for event in notifications.get(date, ())), key=lambda e: e.id))


def _signals(notes: Sequence[Event], kills: EventSource | None = None) -> tuple[str, ...]:
    return ("destruction_log", *(("kills",) if kills else ()), *(("notification",) if notes else ()))


def _destroyed(
    context: SpaceContext,
    key: DestructionKey,
    hab: Event,
    entries: Sequence[Event],
    vanished: int,
    notes: Sequence[Event],
    kills: EventSource | None,
) -> Event:
    """A hab tied to the one destroyer ``entries`` name: high when they are as many as the habs tied to it, medium
    when more; dated by the entry only when all share one date."""
    faction, hab_type, body_id = key
    destroyer = entries[0].attribute("destroyer")
    body = entries[0].attribute("space_body")
    dates = tuple(sorted(str(entry.attribute("recorded_on")) for entry in entries))
    recorded_on = dates[0] if len(set(dates)) == 1 else None
    several = (
        (("recorded_dates", dates), ("candidates", len(entries)), ("vanished", vanished)) if len(entries) > 1 else ()
    )
    if any(entry.confidence is Confidence.LOW for entry in entries):
        confidence = Confidence.LOW
    else:
        confidence = Confidence.HIGH if len(entries) == vanished else Confidence.MEDIUM
    return inferred(
        context.build,
        space.HAB_DESTROYED,
        id_parts=(_subject(hab).entity_id,),
        primary=(hab,),
        primary_changes=(kills,) if kills else (),
        support=Support(events=(*entries, *notes)),
        entities=(_subject(hab), context.ref(faction), _named(context, body), _named(context, destroyer)),
        attributes=(
            ("hab_type", hab_type),
            ("body", _named(context, body) or body),
            ("destroyer", _named(context, destroyer) or destroyer),
            *((("recorded_on", recorded_on),) if recorded_on is not None else ()),
            *several,
            ("signals", _signals(notes, kills)),
            ("ambiguous", False),
        ),
        confidence=confidence,
        recorded_on=recorded_on,
    )


def _ambiguous_destroyed(
    context: SpaceContext,
    key: DestructionKey,
    hab: Event,
    entries: Sequence[Event],
    vanished: int,
    notes: Sequence[Event],
) -> Event:
    """A hab one of several entries may record: medium when the entries cover every vanished hab, low otherwise."""
    faction, hab_type, body_id = key
    destroyers = _unique_refs(_named(context, entry.attribute("destroyer")) for entry in entries)
    body = entries[0].attribute("space_body")
    dates = tuple(sorted(str(entry.attribute("recorded_on")) for entry in entries))
    return inferred(
        context.build,
        space.HAB_DESTROYED,
        id_parts=(_subject(hab).entity_id,),
        primary=(hab,),
        support=Support(events=(*entries, *notes)),
        entities=(_subject(hab), context.ref(faction), _named(context, body), *destroyers),
        attributes=(
            ("hab_type", hab_type),
            ("body", _named(context, body) or body),
            ("destroyers", destroyers),
            ("recorded_dates", dates),
            ("candidates", len(entries)),
            ("vanished", vanished),
            ("signals", _signals(notes)),
            ("ambiguous", True),
        ),
        confidence=Confidence.MEDIUM if len(entries) >= vanished else Confidence.LOW,
    )


# --- faction.space_losses ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Gained:
    """What one destroyer's ``Kills`` list gained against one victim in the interval, with the citation."""

    destroyer: EntityId
    victim: EntityRef
    names: Counter[str]
    """Display names by count; compared in memory only, never copied (free text)."""
    source: EventSource


def _gained(context: SpaceContext) -> list[_Gained]:
    found: list[_Gained] = []
    for change in context.index.fields(EntityDomain.FACTION, KILLS_FIELD):
        if change.kind is not ChangeKind.RECORDS or not isinstance(change.detail, RecordsDetail):
            continue
        destroyer = change.entity_id
        assert destroyer is not None
        record_set = context.lookup.record_set(destroyer, KILLS_FIELD, Side.AFTER)
        grown: list[tuple[KeyedEntry, Counter[str]]] = [
            (entry, Counter(_names(entry.value)))
            for entry in change.detail.added
            if isinstance(entry, KeyedEntry) and isinstance(entry.value, tuple)
        ]
        for old, new in change.detail.changed:
            if isinstance(old, KeyedEntry) and isinstance(new, KeyedEntry):
                if isinstance(old.value, tuple) and isinstance(new.value, tuple):
                    grown.append((new, Counter(_names(new.value)) - Counter(_names(old.value))))
        for entry, names in grown:
            victim = entry.key
            if not names or not isinstance(victim, EntityRef) or victim.entity_id == destroyer:
                continue
            location = record_set.entry_location(entry) if record_set is not None else None
            found.append(_Gained(destroyer, victim, names, EventSource(change, SourceRole.PRIMARY, victim, location)))
    return found


def _names(value: tuple[Observed, ...]) -> list[str]:
    return [item for item in value if isinstance(item, str)]


@dataclass(frozen=True)
class _HullGains:
    """The hull classes one ship's own ``kills`` gained in the interval (``TISpaceShipState.kills`` names hulls)."""

    ship: EntityRef
    hulls: Counter[str]
    change: StateChange | None
    """The ``kills`` change to cite; ``None`` for a ship that appeared in the interval."""


@dataclass
class _Losses:
    """What one destroyer took from one victim in one theatre, the ships that fought it and what ties them."""

    theatre: EntityRef | None
    ships: list[Event] = field(default_factory=list)
    habs: list[Event] = field(default_factory=list)
    kills: list[EventSource] = field(default_factory=list)
    destroyer_ships: dict[EntityId, EntityRef] = field(default_factory=dict)
    victim_ships: dict[EntityId, EntityRef] = field(default_factory=dict)
    ship_kills: list[StateChange] = field(default_factory=list)


class _Battlefield:
    """Where each side of a loss was and which of its ships fought it (ADR-0034)."""

    def __init__(self, context: SpaceContext) -> None:
        self.context = context
        self.theatres = {Side.BEFORE: Theatres(context.before), Side.AFTER: context.theatres}
        self.gains: dict[EntityId, list[_HullGains]] = defaultdict(list)
        changes = {change.entity_id: change for change in context.index.fields(EntityDomain.SHIP, SHIP_KILLS_FIELD)}
        for ship in context.after.ships:
            ship_id = ship.ref.entity_id
            earlier = context.lookup.state(ship_id, Side.BEFORE)
            hulls = Counter(_hulls(ship.get(SHIP_KILLS_FIELD)))
            hulls -= Counter(_hulls(earlier.get(SHIP_KILLS_FIELD) if earlier is not None else None))
            faction = self._faction_of_ship(ship_id, Side.AFTER)
            if hulls and faction is not None:
                self.gains[faction].append(_HullGains(ship.ref, hulls, changes.get(ship_id)))

    def _fleet(self, ship_id: EntityId, side: Side) -> EntityRef | None:
        return self.context.lookup.ref_field(ship_id, "fleet", side)

    def _faction_of_ship(self, ship_id: EntityId, side: Side) -> EntityId | None:
        fleet = self._fleet(ship_id, side)
        return self.context.faction_of(fleet.entity_id, side) if fleet is not None else None

    def _own(self, ref: EntityRef) -> EntityRef:
        """``ref`` with its entity's display name when the entity is normalized."""
        return self.context.ref(ref.entity_id, ref) or ref

    def _fleet_theatre(self, fleet: EntityRef | None, side: Side) -> dict[EntityId, EntityRef]:
        """The theatre ``fleet`` was in at ``side``, by ID; empty at Sol or when unknown."""
        state = self.context.lookup.state(fleet.entity_id, side) if fleet is not None else None
        theatre = self.theatres[side].of(state.get("barycenter")) if state is not None else None
        return {theatre.entity_id: self._own(theatre)} if theatre is not None else {}

    def _ships_theatres(self, ships: Iterable[EntityId]) -> dict[EntityId, EntityRef]:
        """The theatres of the fleets ``ships`` were in at either save, by ID."""
        found: dict[EntityId, EntityRef] = {}
        for ship_id in ships:
            for side in (Side.BEFORE, Side.AFTER):
                found.update(self._fleet_theatre(self._fleet(ship_id, side), side))
        return found

    def destroyer_ships(self, destroyer: EntityId, lost: Event) -> list[_HullGains]:
        """The destroyer's ships whose own ``kills`` gained the lost ship's hull class."""
        hull = lost.attribute("hull")
        return [gain for gain in self.gains.get(destroyer, ()) if isinstance(hull, str) and gain.hulls[hull]]

    def victim_ships(self, lost: Event) -> tuple[EntityRef | None, list[EntityRef]]:
        """The lost ship's fleet in the earlier save and its ships that survive into the later one."""
        fleet = lost.entities[1] if len(lost.entities) > 1 else None
        state = self.context.lookup.state(fleet.entity_id, Side.BEFORE) if fleet is not None else None
        members = state.get("ships") if state is not None else None
        mates = [
            ref
            for ref in (members if isinstance(members, tuple) else ())
            if isinstance(ref, EntityRef) and self.context.lookup.state(ref.entity_id, Side.AFTER) is not None
        ]
        return fleet, [self._own(ref) for ref in mates]

    def docked_ships(self, victim: EntityId, hab: EntityRef) -> list[EntityRef]:
        """The ships of the victim's fleets docked at ``hab`` in the earlier save."""
        found: list[EntityRef] = []
        for fleet in self.context.before.fleets:
            docked = fleet.get("dockedLocation")
            if not isinstance(docked, EntityRef) or docked.entity_id != hab.entity_id:
                continue
            if self.context.faction_of(fleet.ref.entity_id, Side.BEFORE) != victim:
                continue
            members = fleet.get("ships")
            found.extend(
                self._own(ref) for ref in (members if isinstance(members, tuple) else ()) if isinstance(ref, EntityRef)
            )
        return found

    def ship_theatre(
        self, fleet: EntityRef | None, mates: Sequence[EntityRef], destroyers: Sequence[_HullGains]
    ) -> EntityRef | None:
        """The one theatre both sides' fleets were in at either save; one side's alone when the other is unknown.

        The victim's side counts its lost ship's fleet in the earlier save, so a fleet wiped out is still placed.
        Where that finds no one theatre, the victim's fleet also counts the theatre its trajectory ended at in the
        earlier save, so a fleet intercepted on its way is placed where it was going (ADR-0034)."""
        victim: dict[EntityId, EntityRef] = {}
        if fleet is not None or mates:
            victim = {**self._fleet_theatre(fleet, Side.BEFORE), **self._ships_theatres(ref.entity_id for ref in mates)}
        destroyer = self._ships_theatres(gain.ship.entity_id for gain in destroyers) if destroyers else None
        found = _one_shared(victim if fleet is not None or mates else None, destroyer)
        if found is None:
            heading = self._destination_theatre(fleet)
            if heading:
                found = _one_shared({**victim, **heading}, destroyer)
        return found

    def _destination_theatre(self, fleet: EntityRef | None) -> dict[EntityId, EntityRef]:
        """The theatre ``fleet``'s trajectory ended at in the earlier save, by ID; empty when it had none."""
        state = self.context.lookup.state(fleet.entity_id, Side.BEFORE) if fleet is not None else None
        theatre = self.theatres[Side.BEFORE].of(state.get("destination")) if state is not None else None
        return {theatre.entity_id: self._own(theatre)} if theatre is not None else {}

    def hab_theatre(self, hab: Event) -> EntityRef | None:
        body = hab.attribute("body")
        theatre = self.theatres[Side.BEFORE].of(body) or self.theatres[Side.AFTER].of(body)
        return self._own(theatre) if theatre is not None else None


def _one_shared(*sides: dict[EntityId, EntityRef] | None) -> EntityRef | None:
    """The one theatre every known side was in; ``None`` without a known side or with none or several shared."""
    known = [side for side in sides if side is not None]
    shared = set.intersection(*(set(side) for side in known)) if known else set()
    return known[0][next(iter(shared))] if len(shared) == 1 else None


def _hulls(value: Observed) -> list[str]:
    return _names(value) if isinstance(value, tuple) else []


def _space_losses(context: SpaceContext, destroyed: Sequence[Event], gained: Sequence[_Gained]) -> list[Event]:
    """One event per destroyer, victim and theatre, and one for the losses of the pair no theatre holds."""
    battlefield = _Battlefield(context)
    groups: dict[tuple[EntityId, EntityId, EntityId | None], _Losses] = {}
    victims: dict[EntityId, EntityRef] = {}

    def losses(destroyer: EntityId, victim: EntityId, theatre: EntityRef | None) -> _Losses:
        key = (destroyer, victim, theatre.entity_id if theatre is not None else None)
        return groups.setdefault(key, _Losses(theatre))

    vanished: dict[tuple[EntityId, str], list[Event]] = defaultdict(list)
    for event in context.of_type(space.SHIP_DISAPPEARED.event_type):
        owner = event.entities[2] if len(event.entities) > 2 else None
        name = _subject(event).name
        if owner is not None and name is not None:
            vanished[(owner.entity_id, name)].append(event)

    destroyers: dict[tuple[EntityId, str], set[EntityId]] = defaultdict(set)
    for entry in gained:
        victims[entry.victim.entity_id] = entry.victim
        for name in entry.names:
            destroyers[(entry.victim.entity_id, name)].add(entry.destroyer)
    for entry in gained:
        victim = entry.victim.entity_id
        for name, count in entry.names.items():
            ships = vanished.get((victim, name))
            if not ships or destroyers[(victim, name)] != {entry.destroyer}:
                continue  # nothing vanished under that name, or several destroyers gained it: none is credited
            for ship in sorted(ships, key=lambda event: event.id)[:count]:
                fleet, mates = battlefield.victim_ships(ship)
                hunters = battlefield.destroyer_ships(entry.destroyer, ship)
                group = losses(entry.destroyer, victim, battlefield.ship_theatre(fleet, mates, hunters))
                group.ships.append(ship)
                group.victim_ships.update((ref.entity_id, ref) for ref in mates)
                for hunter in hunters:
                    group.destroyer_ships[hunter.ship.entity_id] = hunter.ship
                    if hunter.change is not None and hunter.change not in group.ship_kills:
                        group.ship_kills.append(hunter.change)
                if entry.source not in group.kills:
                    group.kills.append(entry.source)

    for hab in destroyed:
        by, owner = hab.attribute("destroyer"), hab.entities[1] if len(hab.entities) > 1 else None
        if hab.attribute("ambiguous") is not False or not isinstance(by, EntityRef) or owner is None:
            continue
        if by.entity_id == owner.entity_id:
            continue  # a faction's own hab is no one's loss to credit, as with self-keyed Kills
        group = losses(by.entity_id, owner.entity_id, battlefield.hab_theatre(hab))
        group.habs.append(hab)
        group.victim_ships.update(
            (ref.entity_id, ref) for ref in battlefield.docked_ships(owner.entity_id, _subject(hab))
        )
        victims.setdefault(owner.entity_id, owner)

    def order(key: tuple[EntityId, EntityId, EntityId | None]) -> tuple[object, ...]:
        return (key[0].sort_key, key[1].sort_key, key[2] is not None, key[2].sort_key if key[2] else ())

    return [
        _losses_event(context, destroyer, victims[victim], groups[(destroyer, victim, theatre)])
        for destroyer, victim, theatre in sorted(groups, key=order)
    ]


def _refs_by_id(refs: Mapping[EntityId, EntityRef]) -> tuple[EntityRef, ...]:
    return tuple(refs[key] for key in sorted(refs, key=lambda entity_id: entity_id.sort_key))


def _losses_event(context: SpaceContext, destroyer: EntityId, victim: EntityRef, losses: _Losses) -> Event:
    victim_ref = context.lookup.resolve(victim) or victim
    ships = sorted(losses.ships, key=lambda event: _subject(event).entity_id.sort_key)
    ship_refs = tuple(_subject(event) for event in ships)
    hab_events = [
        context.objective.by_id[item]
        for hab in losses.habs
        for item in hab.constituents
        if item in context.objective.by_id
    ]
    disappeared = [event for event in hab_events if event.event_type == space.HAB_DISAPPEARED.event_type]
    entries = [event for event in hab_events if event.event_type != space.HAB_DISAPPEARED.event_type]
    hab_refs = tuple(sorted((_subject(event) for event in disappeared), key=lambda ref: ref.entity_id.sort_key))
    theatre = losses.theatre
    return inferred(
        context.build,
        space.FACTION_SPACE_LOSSES,
        id_parts=(destroyer, victim.entity_id, *((theatre.entity_id,) if theatre is not None else ())),
        primary=(*ships, *disappeared),
        primary_changes=tuple(losses.kills),
        support=Support(events=tuple(entries), changes=tuple(losses.ship_kills)),
        entities=(context.ref(destroyer), victim_ref, *ship_refs, *hab_refs, theatre),
        attributes=(
            ("victim", victim_ref),
            ("ships_lost", len(ship_refs)),
            ("habs_lost", len(hab_refs)),
            ("ships", ship_refs),
            ("habs", hab_refs),
            *((("theatre", theatre),) if theatre is not None else ()),
            ("destroyer_ships", _refs_by_id(losses.destroyer_ships)),
            ("victim_ships", _refs_by_id(losses.victim_ships)),
        ),
        confidence=Confidence.HIGH,
    )


def _named(context: SpaceContext, value: Observed) -> EntityRef | None:
    """The reference ``value`` carries, with its entity's display name when that entity is normalized."""
    return context.lookup.resolve(value)


def _unique_refs(values: Iterable[Observed]) -> tuple[EntityRef, ...]:
    refs = {value.entity_id: value for value in values if isinstance(value, EntityRef)}
    return tuple(refs[key] for key in sorted(refs, key=lambda entity_id: entity_id.sort_key))
