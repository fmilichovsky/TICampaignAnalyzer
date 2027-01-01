"""Space reconstruction: synthetic habs, fleets, destruction logs, kill lists, combat logs and notifications."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace

import pytest

from tests.analyzers.support import (
    AFTER,
    BEFORE,
    by_type,
    faction_ref,
    fleet_ref,
    hab_ref,
    named,
    pair,
    ranked,
    record_set,
    ship_ref,
    snapshot,
    state,
)
from tests.reconstruction.support import Scenario, assert_traceable, lines_of, only, run
from tinarrative.kinds import describe_event
from tinarrative.kinds.space import FACTION_SPACE_LOSSES
from tinarrative.model.entities import EntityDomain, EntityId, EntityRef, IdentityConfidence
from tinarrative.model.events import Confidence, DateBasis, Event, Significance, SourceRole
from tinarrative.model.records import (
    CombatEntry,
    DestructionEntry,
    KeyedEntry,
    LedgerEntry,
    NotificationEntry,
    RecordEntry,
    RecordKind,
    RecordSet,
)
from tinarrative.model.snapshot import EntityState, SaveSnapshot
from tinarrative.model.values import FrozenMap, Observed
from tinarrative.reconstruction import FIRST_HAB_ON_BODY, HAB_DESTROYED, HAB_ESTABLISHED, SPACE_LOSSES

FACTION = EntityDomain.FACTION
HAB = EntityDomain.SPACE_OBJECT
PLAYER = faction_ref("15")
ENEMY = faction_ref("16")
THIRD = faction_ref("17")
QUEUE_KEY = "80"
GLOBAL_KEY = "70"
ESCORTS = FrozenMap((("FixtureEscort", 2),))
IN_INTERVAL = "2031-04-10T08:30:00.125000"
LATER_IN_INTERVAL = "2031-05-02T11:00:00"
BEFORE_INTERVAL = "2031-01-15T00:00:00"
AFTER_INTERVAL = "2031-08-20T00:00:00"

Core = Mapping[str, Observed]
"""A hab's ``anyCoreCompleted`` and ``core*`` fields."""
WORKING: Core = {"anyCoreCompleted": True}
"""A working core, the default: no dates (a hab created from a template)."""
PENDING: Core = {
    "anyCoreCompleted": False,
    "coreConstructionCompleted": False,
    "coreStartBuildDate": "2031-07-30T00:00:00",
    "coreCompletionDate": AFTER_INTERVAL,
    "corePriorCompletionDate": None,
}
"""A launched core still in transit: projected to arrive and complete after the later save."""


def built(completion: str, *, upgrade: str | None = None, prior: str | None = None) -> Core:
    """A core completed on ``completion``; with ``upgrade`` it is being replaced, due then (``prior`` is set)."""
    return {
        "anyCoreCompleted": True,
        "coreConstructionCompleted": upgrade is None,
        "coreStartBuildDate": "2031-04-20T00:00:00" if upgrade or prior else "2031-03-20T00:00:00",
        "coreCompletionDate": completion if upgrade is None else upgrade,
        "corePriorCompletionDate": completion if upgrade is not None else prior,
    }


Ship = tuple[str, str | None]
"""A ship's fleet key and, optionally, its display name (ships share names in the game)."""

Hab = tuple[str, str, str | EntityRef] | tuple[str, str, str | EntityRef, Core]
"""Owning faction key, hab type, body key (or another place) and, optionally, the core (``WORKING`` by default)."""


def body(key: str) -> EntityRef:
    """A space body (``TISpaceBodyState``)."""
    return EntityRef(
        EntityId(EntityDomain.SPACE_BODY, key), IdentityConfidence.IN_SAVE_ID, state_type="TISpaceBodyState"
    )


def lagrange(key: str) -> EntityRef:
    """A Lagrange point (``TILagrangePointState``), named as ``space_pair(lagrange_points=...)`` builds it."""
    return EntityRef(
        EntityId(HAB, key), IdentityConfidence.IN_SAVE_ID, state_type="TILagrangePointState", name=f"Fixture L{key}"
    )


def space_pair(
    habs_before: Mapping[str, Hab],
    habs_after: Mapping[str, Hab],
    *,
    lagrange_points: tuple[str, ...] = (),
    fleets_before: Mapping[str, str] | None = None,
    fleets_after: Mapping[str, str] | None = None,
    ships_before: Mapping[str, Ship] | None = None,
    ships_after: Mapping[str, Ship] | None = None,
    records_before: tuple[RecordSet, ...] = (),
    records_after: tuple[RecordSet, ...] = (),
) -> Scenario:
    """Factions 15, 16 and 17, a notification queue, the global values singleton and the given Lagrange points, habs,
    fleets and ships."""

    def states(
        save: str, habs: Mapping[str, Hab], fleets: Mapping[str, str] | None, ships: Mapping[str, Ship] | None
    ) -> list[EntityState]:
        found = [
            state(FACTION, "15", save),
            state(FACTION, "16", save),
            state(FACTION, "17", save),
            state(EntityDomain.NOTIFICATION_QUEUE, QUEUE_KEY, save),
            state(EntityDomain.GLOBAL_VALUES, GLOBAL_KEY, save),
            *(replace(state(HAB, key, save, "TILagrangePointState"), ref=lagrange(key)) for key in lagrange_points),
        ]
        for key, hab in sorted(habs.items()):
            faction, hab_type, place = hab[:3]
            core = hab[3] if len(hab) == 4 else WORKING
            where = place if isinstance(place, EntityRef) else body(place)
            fields = {"faction": faction_ref(faction), "habType": hab_type, "barycenter": where, **core}
            found.append(state(HAB, key, save, **fields))
        for key, faction in sorted((fleets or {}).items()):
            found.append(state(EntityDomain.FLEET, key, save, faction=faction_ref(faction)))
        for key, (fleet, name) in sorted((ships or {}).items()):
            ship = state(EntityDomain.SHIP, key, save, fleet=fleet_ref(fleet))
            found.append(ship if name is None else replace(ship, ref=replace(ship.ref, name=name)))
        return found

    return pair(
        snapshot(BEFORE, *states(BEFORE, habs_before, fleets_before, ships_before), records=records_before),
        snapshot(AFTER, *states(AFTER, habs_after, fleets_after, ships_after), records=records_after),
    )


def destruction_log(save: str, owner: EntityRef, *entries: DestructionEntry) -> RecordSet:
    return record_set(save, owner, "HabDestructionLog", RecordKind.DESTRUCTION_LOG, entries)


def destruction(index: int, hab_type: str, place: str, date: str, destroyer: EntityRef = PLAYER) -> DestructionEntry:
    return DestructionEntry(index, hab_type, body(place), date, destroyer)


def kills(save: str, killer: EntityRef, *victims: tuple[EntityRef, tuple[str, ...]]) -> RecordSet:
    """``Kills`` listing the given display names per victim."""
    entries: tuple[RecordEntry, ...] = tuple(
        KeyedEntry(index, victim, names) for index, (victim, names) in enumerate(victims)
    )
    return record_set(save, killer, "Kills", RecordKind.REFERENCE_VALUES, entries)


def combat_log(save: str, owner: EntityRef, *winners: EntityRef) -> RecordSet:
    entries: tuple[RecordEntry, ...] = tuple(
        CombatEntry(index, None, ((PLAYER, ESCORTS), (ENEMY, ESCORTS)), None, winner, (), "No")
        for index, winner in enumerate(winners)
    )
    return record_set(save, owner, "CombatLogs", RecordKind.COMBAT_LOG, entries)


def notifications(save: str, *entries: tuple[str, str, EntityRef]) -> RecordSet:
    """The notification log with (template, date, subject) entries."""
    owner = state(EntityDomain.NOTIFICATION_QUEUE, QUEUE_KEY, save).ref
    decoded: tuple[RecordEntry, ...] = tuple(
        NotificationEntry(index, template, date, "Fixture summary.", "None", subject, False, (), ())
        for index, (template, date, subject) in enumerate(entries)
    )
    return record_set(save, owner, "notificationSummaryQueue", RecordKind.NOTIFICATION_LOG, decoded)


def milestones(save: str, *labels: tuple[str, EntityRef]) -> RecordSet:
    owner = state(EntityDomain.GLOBAL_VALUES, GLOBAL_KEY, save).ref
    entries: tuple[RecordEntry, ...] = tuple(
        KeyedEntry(index, label, faction) for index, (label, faction) in enumerate(labels)
    )
    return record_set(save, owner, "globalMilestones", RecordKind.LABELLED_REFERENCES, entries)


def ids(refs: object) -> list[str]:
    assert isinstance(refs, tuple)
    return [str(ref.entity_id) for ref in refs]


# --- Scenarios: first hab on a body -----------------------------------------------------------------------------


def new_body() -> Scenario:
    """Faction 15 builds two habs on body 900, where faction 16 already had one; it already held body 901."""
    return space_pair(
        {"50": ("15", "Base", "901"), "60": ("16", "Base", "900")},
        {
            "50": ("15", "Base", "901"),
            "60": ("16", "Base", "900"),
            "51": ("15", "Base", "900"),
            "52": ("15", "Station", "900"),
        },
    )


def first_of_any_faction(*, second_body: bool = False) -> Scenario:
    """Faction 15 builds the first hab of any faction on body 902 (and on 903) and records a first-base milestone."""
    after = {"53": ("15", "Base", "902")}
    if second_body:
        after["54"] = ("15", "Base", "903")
    return space_pair(
        {},
        after,
        records_before=(milestones(BEFORE),),
        records_after=(milestones(AFTER, ("FirstBaseOnMars", PLAYER), ("FirstWarship", PLAYER)),),
    )


# --- Scenarios: hab lifecycle -----------------------------------------------------------------------------------


def launched() -> Scenario:
    """Faction 15 launches hab 56 to body 904, new to every faction; its core is still in transit."""
    return space_pair({}, {"56": ("15", "Base", "904", PENDING)})


def landed(core: Core | None = None, *, held: bool = False) -> Scenario:
    """Hab 56, launched before, gets a working core on body 904; with ``held`` faction 15 also had a hab in transit
    there."""
    before: dict[str, Hab] = {"56": ("15", "Base", "904", PENDING)}
    after: dict[str, Hab] = {"56": ("15", "Base", "904", core or built(IN_INTERVAL))}
    if held:
        before["57"] = after["57"] = ("15", "Station", "904", PENDING)
    return space_pair(before, after)


# --- Scenarios: hab destroyed -----------------------------------------------------------------------------------


def destroyed_notice(date: str) -> tuple[str, str, EntityRef]:
    """A ``LogHabDestroyed`` on ``date``; its subject is the destroyer's fleet, as the game writes for stations."""
    return ("LogHabDestroyed", date, fleet_ref("95"))


def unique_destruction(*, notified: bool = False, core: Core = WORKING) -> Scenario:
    """Faction 16's Base 70 on body 900 (with ``core``) vanishes and its log records one Base destroyed there by
    faction 15."""
    notes = (destroyed_notice(IN_INTERVAL),) if notified else ()
    return space_pair(
        {"70": ("16", "Base", "900", core), "71": ("16", "Station", "900")},
        {"71": ("16", "Station", "900")},
        records_before=(destruction_log(BEFORE, ENEMY), notifications(BEFORE)),
        records_after=(
            destruction_log(AFTER, ENEMY, destruction(0, "Base", "900", IN_INTERVAL)),
            notifications(AFTER, *notes),
        ),
    )


def ambiguous_destruction(
    entries: int,
    *,
    habs: int = 2,
    mixed: bool = False,
    notified: bool = False,
    gained: Mapping[EntityRef, tuple[str, ...]] | None = None,
) -> Scenario:
    """``habs`` Bases of faction 16 on body 900 (72, 73, ...) vanish; the log records ``entries`` Base destructions
    there by faction 15, the second by faction 17 when ``mixed``; each killer's ``Kills`` against faction 16 gains
    the names in ``gained``."""
    dates = (IN_INTERVAL, LATER_IN_INTERVAL)
    destroyers = (PLAYER, THIRD if mixed else PLAYER)
    logged = tuple(destruction(index, "Base", "900", dates[index], destroyers[index]) for index in range(entries))
    notes = (destroyed_notice(LATER_IN_INTERVAL),) if notified else ()
    killers = gained or {}
    return space_pair(
        {str(72 + index): ("16", "Base", "900") for index in range(habs)},
        {},
        records_before=(
            destruction_log(BEFORE, ENEMY),
            notifications(BEFORE),
            *(kills(BEFORE, killer, (ENEMY, (OLD_KILL,))) for killer in killers),
        ),
        records_after=(
            destruction_log(AFTER, ENEMY, *logged),
            notifications(AFTER, *notes),
            *(kills(AFTER, killer, (ENEMY, (OLD_KILL, *names))) for killer, names in killers.items()),
        ),
    )


def mismatched_destruction() -> Scenario:
    """The vanished hab is a Station and on another body than the recorded Base."""
    return space_pair(
        {"74": ("16", "Station", "900"), "75": ("16", "Base", "901")},
        {},
        records_before=(destruction_log(BEFORE, ENEMY),),
        records_after=(destruction_log(AFTER, ENEMY, destruction(0, "Base", "900", IN_INTERVAL)),),
    )


# --- Scenarios: space losses -------------------------------------------------------------------------------------

OLD_KILL = "Fixture earlier kill"
HAB_73 = "Fixture space object 73"
"""The display name the fixture gives hab 73."""


def losses(
    *,
    vanished: Mapping[str, Ship] | None = None,
    gained: Mapping[EntityRef, tuple[str, ...]] | None = None,
    victim: EntityRef = ENEMY,
    merged: bool = False,
    hab_destroyed: bool = False,
) -> Scenario:
    """Faction 16's ships ``vanished`` from fleet 90 (``merged``: they move into fleet 91 and fleet 90 goes) while
    each killer's ``Kills`` list against ``victim`` gains the names in ``gained``; ``hab_destroyed`` also loses a
    hab to faction 15's destruction log."""
    ships_before = {**(vanished or {}), "60": ("90", "Fixture survivor")}
    ships_after: dict[str, Ship] = {"60": ("90", "Fixture survivor")}
    fleets_before = {"90": "16", "91": "16"}
    fleets_after = {"91": "16"} if merged else fleets_before
    if merged:
        ships_after.update({key: ("91", name) for key, (_, name) in (vanished or {}).items()})
        ships_after["60"] = ("91", "Fixture survivor")
    habs_before = {"80": ("16", "Base", "900"), "81": ("16", "Station", "901")}
    habs_after = {"81": ("16", "Station", "901")} if hab_destroyed else habs_before
    killers = {PLAYER: (), **(gained or {})}
    log_after = (destruction_log(AFTER, ENEMY, destruction(0, "Base", "900", IN_INTERVAL)),) if hab_destroyed else ()
    return space_pair(
        habs_before,
        habs_after,
        fleets_before=fleets_before,
        fleets_after=fleets_after,
        ships_before=ships_before,
        ships_after=ships_after,
        records_before=(
            *(kills(BEFORE, killer, (victim, (OLD_KILL,))) for killer in killers),
            destruction_log(BEFORE, ENEMY),
        ),
        records_after=(
            *(kills(AFTER, killer, (victim, (OLD_KILL, *names))) for killer, names in killers.items()),
            *log_after,
        ),
    )


def vanished_ships(*names: str) -> dict[str, Ship]:
    """Faction 16's ships 61, 62, ... of fleet 90 with the given display names."""
    return {str(61 + index): ("90", name) for index, name in enumerate(names)}


# --- Scenarios: where a space loss was fought, and by which ships -----------------------------------------------

SOL, EARTH, LUNA, MERCURY, MARS, JUPITER, IO = "1", "2", "3", "4", "5", "6", "7"
BODIES = {SOL: None, EARTH: SOL, LUNA: EARTH, MERCURY: SOL, MARS: SOL, JUPITER: SOL, IO: JUPITER}
"""Space bodies by their parent: Sol, Earth and Jupiter with a moon each, and two other planets."""
FRIGATE, CORVETTE = "Frigate", "Corvette"
DESIGNS = FrozenMap(
    (
        ("FixtureFrigate", FrozenMap((("hullName", FRIGATE),))),
        ("FixtureCorvette", FrozenMap((("hullName", CORVETTE),))),
    )
)
"""Every faction's ship designs, by ``dataName``."""

Fleet = tuple[str, str, str | None] | tuple[str, str, str | None, str]
"""A fleet's faction key, the body it is at, the hab it is docked at (``None`` when not docked) and, when in
transit, the body its trajectory ends at."""
Vessel = tuple[str, str, str, tuple[str, ...]]
"""A ship's fleet key, display name, design (``FixtureFrigate`` or ``FixtureCorvette``) and the hulls it killed."""


def battle(
    fleets: tuple[Mapping[str, Fleet], Mapping[str, Fleet]],
    ships: tuple[Mapping[str, Vessel], Mapping[str, Vessel]],
    *,
    gained: tuple[str, ...] = (),
    habs: tuple[Mapping[str, Hab], Mapping[str, Hab]] = ({}, {}),
    destroyed: tuple[str, str] | None = None,
) -> Scenario:
    """Factions 15 and 16 with ``DESIGNS``, the bodies of ``BODIES`` and the given fleets, ships and habs (each
    before, after); faction 15's ``Kills`` against 16 gains ``gained``, and ``destroyed`` (hab type, body) is a hab
    faction 15 destroyed according to faction 16's destruction log."""

    def states(save: str, side: int) -> list[EntityState]:
        found = [
            state(FACTION, "15", save, shipDesigns=DESIGNS),
            state(FACTION, "16", save, shipDesigns=DESIGNS),
            *(
                state(EntityDomain.SPACE_BODY, key, save, barycenter=body(parent) if parent else None)
                for key, parent in BODIES.items()
            ),
        ]
        for key, (faction, hab_type, place, *_) in sorted(habs[side].items()):
            where = place if isinstance(place, EntityRef) else body(place)
            found.append(
                state(HAB, key, save, faction=faction_ref(faction), habType=hab_type, barycenter=where, **WORKING)
            )
        for key, (faction, place, docked, *heading) in sorted(fleets[side].items()):
            members = tuple(ship_ref(ship) for ship, vessel in sorted(ships[side].items()) if vessel[0] == key)
            found.append(
                state(
                    EntityDomain.FLEET,
                    key,
                    save,
                    faction=faction_ref(faction),
                    barycenter=body(place),
                    dockedLocation=hab_ref(docked) if docked else None,
                    ships=members,
                    destination=body(heading[0]) if heading else None,
                )
            )
        for key, (fleet, name, design, hulls) in sorted(ships[side].items()):
            ship = state(EntityDomain.SHIP, key, save, fleet=fleet_ref(fleet), templateName=design, kills=hulls)
            found.append(replace(ship, ref=replace(ship.ref, name=name)))
        return found

    log = (destruction(0, destroyed[0], destroyed[1], IN_INTERVAL),) if destroyed else ()
    return pair(
        snapshot(
            BEFORE,
            *states(BEFORE, 0),
            records=(kills(BEFORE, PLAYER, (ENEMY, (OLD_KILL,))), destruction_log(BEFORE, ENEMY)),
        ),
        snapshot(
            AFTER,
            *states(AFTER, 1),
            records=(kills(AFTER, PLAYER, (ENEMY, (OLD_KILL, *gained))), destruction_log(AFTER, ENEMY, *log)),
        ),
    )


def skirmish(
    victim: tuple[str, str],
    destroyer: tuple[str, str],
    *,
    credited: bool = True,
    survivor: bool = True,
    heading: str | None = None,
) -> Scenario:
    """Faction 15's ship 50 (fleet 80) destroys faction 16's frigate 61 ``Alpha`` of fleet 90 (with ship 60, which
    survives unless not ``survivor``). Each fleet is at the bodies given (before, after), and fleet 90's trajectory
    ends at ``heading`` before; ship 50's kills gain the frigate's hull when ``credited``."""
    hunter: Vessel = ("80", "Hunter", "FixtureCorvette", ())
    victim_before: Fleet = ("16", victim[0], None, heading) if heading else ("16", victim[0], None)
    return battle(
        (
            {"80": ("15", destroyer[0], None), "90": victim_before},
            {"80": ("15", destroyer[1], None), **({"90": ("16", victim[1], None)} if survivor else {})},
        ),
        (
            {"50": hunter, "60": ("90", "Mate", "FixtureFrigate", ()), "61": ("90", "Alpha", "FixtureFrigate", ())},
            {
                "50": (*hunter[:3], (FRIGATE,) if credited else ()),
                **({"60": ("90", "Mate", "FixtureFrigate", ())} if survivor else {}),
            },
        ),
        gained=("Alpha",),
    )


def theatre_of(event: Event) -> list[str]:
    """The ID of the event's theatre, or nothing when it has none."""
    theatre = event.attribute("theatre")
    return [str(theatre.entity_id)] if isinstance(theatre, EntityRef) else []


SCENARIOS: dict[str, Callable[[], Scenario]] = {
    "landed": landed,
    "upgraded": lambda: landed(built(IN_INTERVAL, upgrade=AFTER_INTERVAL)),
    "new_body": new_body,
    "first_of_any_faction": first_of_any_faction,
    "unique_destruction": unique_destruction,
    "ambiguous_destruction": lambda: ambiguous_destruction(2),
    "short_destruction": lambda: ambiguous_destruction(1),
    "mixed_destruction": lambda: ambiguous_destruction(2, mixed=True),
    "notified_destruction": lambda: ambiguous_destruction(2, mixed=True, notified=True),
    "kills_tied_destruction": lambda: ambiguous_destruction(2, mixed=True, gained={THIRD: (HAB_73,)}),
    "ship_losses": lambda: losses(vanished=vanished_ships("Alpha"), gained={PLAYER: ("Alpha",)}),
    "ship_and_hab_losses": lambda: losses(
        vanished=vanished_ships("Alpha"), gained={PLAYER: ("Alpha",)}, hab_destroyed=True
    ),
    "placed_ship_losses": lambda: skirmish((LUNA, LUNA), (EARTH, EARTH)),
}


# --- hab.established --------------------------------------------------------------------------------------------


def test_a_launch_is_a_trivial_appearance_with_projected_dates_and_establishes_nothing() -> None:
    scenario = launched()
    objective, inferred = run(scenario)
    assert inferred == []
    (appeared,) = ranked(by_type(list(objective), "hab.appeared"), scenario[0], scenario[1])
    assert appeared.attribute("core_completed") is False
    assert appeared.attribute("projected_arrival") == "2031-07-30T00:00:00"
    assert appeared.attribute("projected_completion") == AFTER_INTERVAL
    assert appeared.significance is Significance.TRIVIAL  # a staked site: nothing is established yet
    assert appeared.significance_basis is None
    assert describe_event(appeared) == (
        "Fixture space object 56 (space object:56) appeared (faction Fixture faction 15 (faction:15)); "
        f"core projected to arrive 2031-07-30T00:00:00 and complete {AFTER_INTERVAL}"
    )


def test_a_completed_core_establishes_the_hab_on_its_completion_date() -> None:
    _, inferred = run(landed())
    event = only(inferred, HAB_ESTABLISHED)
    assert event.id == "hab.established/space object:56"
    assert (event.date, event.date_basis, event.confidence) == (IN_INTERVAL, DateBasis.RECORD, Confidence.HIGH)
    assert event.attribute("faction") == named(PLAYER)
    assert ids((event.attribute("body"),)) == ["space body:904"]
    assert event.constituents == ("hab.core_completed_changed/space object:56",)
    assert lines_of(landed())["hab.established/space object:56"] == (
        "Fixture space object 56 (space object:56) became operational at "
        "space body:904 (faction Fixture faction 15 (faction:15))",
        Significance.MAJOR,
    )


@pytest.mark.parametrize(
    ("core", "date"),
    [
        (built(IN_INTERVAL, upgrade=AFTER_INTERVAL), IN_INTERVAL),  # upgrade under way: the replaced core's date
        (built(LATER_IN_INTERVAL, prior=IN_INTERVAL), IN_INTERVAL),  # upgrade finished: the earlier date
        (
            {**built(LATER_IN_INTERVAL, prior=IN_INTERVAL), "coreStartBuildDate": "2031-04-01T00:00:00"},
            LATER_IN_INTERVAL,
        ),
        (
            {**built(IN_INTERVAL, upgrade=AFTER_INTERVAL), "coreStartBuildDate": "2031-04-01T00:00:00"},
            "2031-06-01T00:00:00",
        ),
        (built(BEFORE_INTERVAL), "2031-06-01T00:00:00"),  # outside the interval: interval-dated
    ],
)
def test_an_establishment_is_dated_by_the_earliest_core_completion_inside_the_interval(core: Core, date: str) -> None:
    _, inferred = run(landed(core))
    event = only(inferred, HAB_ESTABLISHED)
    basis = DateBasis.INTERVAL if date == "2031-06-01T00:00:00" else DateBasis.RECORD
    assert (event.date, event.date_basis) == (date, basis)


def test_a_hab_that_appears_with_a_working_core_is_established_by_its_appearance() -> None:
    _, inferred = run(space_pair({}, {"58": ("15", "Station", "904", built(IN_INTERVAL))}))
    event = only(inferred, HAB_ESTABLISHED)
    assert (event.date, event.constituents) == (IN_INTERVAL, ("hab.appeared/space object:58",))


@pytest.mark.parametrize("core", [WORKING, built(IN_INTERVAL)])
def test_a_hab_that_appears_with_a_working_core_is_not_a_staked_site(core: Core) -> None:
    scenario = space_pair({}, {"58": ("15", "Station", "904", core)})
    objective, _ = run(scenario)
    (appeared,) = ranked(by_type(list(objective), "hab.appeared"), scenario[0], scenario[1])
    assert appeared.significance is not Significance.TRIVIAL


@pytest.mark.parametrize(("core", "staked"), [(PENDING, True), (WORKING, False)])
def test_a_staked_site_changing_hands_or_tier_is_trivial(core: Core, staked: bool) -> None:
    scenario = space_pair({"59": ("15", "Base", "904", core)}, {"59": ("16", "Station", "904", core)})
    objective, _ = run(scenario)
    changes = ranked(
        [event for event in objective if event.event_type in ("hab.faction_changed", "hab.type_changed")],
        scenario[0],
        scenario[1],
    )
    assert len(changes) == 2
    assert all((event.significance is Significance.TRIVIAL) is staked for event in changes)


def test_a_hab_whose_core_state_is_unknown_is_a_staked_site() -> None:
    scenario = space_pair({}, {"58": ("15", "Station", "904", {})})
    objective, inferred = run(scenario)
    (appeared,) = ranked(by_type(list(objective), "hab.appeared"), scenario[0], scenario[1])
    assert appeared.significance is Significance.TRIVIAL
    assert by_type(inferred, HAB_ESTABLISHED) == []


# --- faction.first_hab_on_body ----------------------------------------------------------------------------------


def test_a_first_presence_waits_for_a_working_core_and_takes_its_date() -> None:
    _, inferred = run(landed(held=True))  # the hab in transit there does not count as presence
    event = only(inferred, FIRST_HAB_ON_BODY)
    assert event.id == "faction.first_hab_on_body/faction:15/space body:904"
    assert (event.date, event.date_basis) == (IN_INTERVAL, DateBasis.RECORD)
    assert event.attribute("first_of_any_faction") is True
    assert event.constituents == ("hab.core_completed_changed/space object:56",)


def test_habs_on_a_body_new_to_their_faction_are_one_high_first_presence() -> None:
    _, inferred = run(new_body())
    event = only(inferred, FIRST_HAB_ON_BODY)
    assert event.id == "faction.first_hab_on_body/faction:15/space body:900"
    assert event.confidence is Confidence.HIGH
    assert ids(event.attribute("habs")) == ["space object:51", "space object:52"]
    assert event.attribute("hab_count") == 2
    assert event.attribute("first_of_any_faction") is False  # faction 16 was there before
    assert set(event.constituents) == {"hab.appeared/space object:51", "hab.appeared/space object:52"}
    assert event.date_basis is DateBasis.INTERVAL  # template-created cores carry no dates
    assert [str(ref.entity_id) for ref in event.entities[:2]] == ["faction:15", "space body:900"]


def test_a_hab_at_a_lagrange_point_is_established_and_a_first_presence_there() -> None:
    point = lagrange("375")
    unnamed = replace(point, name=None)  # as normalization resolves a reference; the name comes from the snapshot
    _, inferred = run(space_pair({}, {"57": ("15", "Station", unnamed)}, lagrange_points=("375",)))
    assert only(inferred, HAB_ESTABLISHED).attribute("body") == point
    first = only(inferred, FIRST_HAB_ON_BODY)
    assert first.id == "faction.first_hab_on_body/faction:15/space object:375"
    assert "first presence on Fixture L375 (space object:375)" in describe_event(first)


def test_a_hab_on_a_body_the_faction_already_held_is_no_first_presence() -> None:
    scenario = space_pair({"50": ("15", "Base", "901")}, {"50": ("15", "Base", "901"), "55": ("15", "Station", "901")})
    objective, inferred = run(scenario)
    assert by_type(list(objective), "hab.appeared") and by_type(inferred, FIRST_HAB_ON_BODY) == []


def test_only_the_base_milestone_is_cited_by_the_established_base() -> None:
    _, inferred = run(first_of_any_faction())
    event = only(inferred, HAB_ESTABLISHED)
    assert "campaign.global_milestone_recorded/global values:70/FirstBaseOnMars" in event.constituents
    corroborating = [source for source in event.sources if source.role is SourceRole.CORROBORATING]
    assert [source.change.field for source in corroborating] == ["globalMilestones"]


def test_a_regional_first_ignores_stations_and_other_factions_bases() -> None:
    scenario = space_pair(
        {},
        {"51": ("15", "Station", "902"), "52": ("16", "Base", "903"), "53": ("15", "Base", "904")},
        records_before=(milestones(BEFORE),),
        records_after=(milestones(AFTER, ("FirstAsteroidBase", PLAYER)),),
    )
    _, inferred = run(scenario)
    linked = [
        event
        for event in by_type(inferred, HAB_ESTABLISHED)
        if any("FirstAsteroidBase" in key for key in event.constituents)
    ]
    assert [event.attribute("body") for event in linked] == [body("904")]


def test_a_milestone_is_not_attributed_when_the_faction_reached_two_new_bodies() -> None:
    _, inferred = run(first_of_any_faction(second_body=True))
    events = by_type(inferred, HAB_ESTABLISHED)
    assert all(not any("FirstBaseOnMars" in key for key in event.constituents) for event in events)


@pytest.mark.parametrize(
    ("label", "expected"),
    [("FirstBaseOnMars", {"51", "52"}), ("FirstJupiterSystemBase", {"53"}), ("FirstAsteroidBase", set())],
)
def test_a_name_breaks_a_completion_tie_by_body_or_system(label: str, expected: set[str]) -> None:
    def save(name: str) -> SaveSnapshot:
        bodies = [
            replace(
                state(
                    EntityDomain.SPACE_BODY,
                    key,
                    name,
                    templateName=template,
                    barycenter=body(parent) if parent else None,
                ),
                ref=body(key),
            )
            for key, template, parent in [
                ("900", "Sol", None),
                ("901", "Jupiter", "900"),
                ("902", "Mars", "900"),
                ("903", "Callisto", "901"),
            ]
        ]
        habs = [state(HAB, "50", name, faction=PLAYER, habType="Station", barycenter=body("902"), **WORKING)]
        labels = []
        charges = ()
        if name == AFTER:
            labels.append((label, PLAYER))
            charges = (LedgerEntry(0, "Global Milestone", "Money", 1, "2031-04-11T00:00:00"),)
            for key, place, completed in [
                ("51", "902", IN_INTERVAL),
                ("52", "902", IN_INTERVAL),
                ("53", "903", IN_INTERVAL),
                ("54", "902", LATER_IN_INTERVAL),
            ]:
                habs.append(
                    state(HAB, key, name, faction=PLAYER, habType="Base", barycenter=body(place), **built(completed))
                )
        return snapshot(
            name,
            state(FACTION, "15", name),
            state(EntityDomain.GLOBAL_VALUES, GLOBAL_KEY, name),
            *bodies,
            *habs,
            records=(milestones(name, *labels), record_set(name, PLAYER, "Transactions", RecordKind.LEDGER, charges)),
        )

    _, inferred = run(pair(save(BEFORE), save(AFTER)))
    linked = [event for event in by_type(inferred, HAB_ESTABLISHED) if any(label in key for key in event.constituents)]
    assert {event.entities[0].entity_id.key for event in linked} == expected
    if label == "FirstJupiterSystemBase":
        assert linked[0].attribute("theatre") == body("901")


def test_surface_arrivals_follow_systems_even_with_an_earlier_station() -> None:
    def save(name: str) -> SaveSnapshot:
        systems = [
            ("900", "Sol", None),
            ("901", "Jupiter", "900"),
            ("902", "Io", "901"),
            ("903", "Europa", "901"),
            ("904", "Saturn", "900"),
            ("905", "Titan", "904"),
            ("906", "Ceres", "900"),
            ("907", "4Vesta", "900"),
            ("908", "Pluto", "900"),
            ("909", "2060Chiron", "900"),
            ("910", "612243Centaur", "900"),
            ("911", "Unknown", "900"),
            ("912", "Unknown", "900"),
        ]
        bodies = [
            state(
                EntityDomain.SPACE_BODY, key, name, templateName=template, barycenter=body(parent) if parent else None
            )
            for key, template, parent in systems
        ]
        habs = [state(HAB, "50", name, faction=PLAYER, habType="Station", barycenter=body("902"), **WORKING)]
        if name == AFTER:
            habs.extend(
                state(HAB, str(i), name, faction=PLAYER, habType="Base", barycenter=body(key), **WORKING)
                for i, (key, _, _) in enumerate(systems[1:], 51)
            )
            habs.append(state(HAB, "80", name, faction=PLAYER, habType="Station", barycenter=body("903"), **WORKING))
        return snapshot(name, state(FACTION, "15", name), *bodies, *habs)

    _, inferred = run(pair(save(BEFORE), save(AFTER)))
    arrivals = {e.entities[0].entity_id.key: e for e in by_type(inferred, HAB_ESTABLISHED)}
    assert arrivals["52"].attribute("first_surface") is True
    assert all(e.attribute("body") != arrivals["52"].attribute("body") for e in by_type(inferred, FIRST_HAB_ON_BODY))
    regions = {k: e.attribute("surface_region") for k, e in arrivals.items()}
    assert regions["51"] == regions["52"] == regions["53"] != regions["55"]
    assert regions["56"] == regions["57"] == "Main asteroid belt"
    assert regions["58"] == "Kuiper belt"
    assert regions["59"] == "Centaurs"
    assert regions["60"] == "Neptune Trojans"
    assert regions["61"] != regions["62"]
    assert not isinstance(regions["80"], str)


@pytest.mark.parametrize("case", ["filled", "station", "duplicate", "missing", "small", "transfer", "unfinished"])
def test_saturation_requires_the_last_distinct_working_site(case: str) -> None:
    def save(name: str) -> SaveSnapshot:
        sites = tuple(state(HAB, str(i), name, "TIHabSiteState").ref for i in range(70, 73))
        inventory = sites[1:] if case == "small" else sites
        planet = state(EntityDomain.SPACE_BODY, "900", name, habSites=None if case == "missing" else inventory)
        habs = [
            state(HAB, "50", name, faction=PLAYER, habType="Base", barycenter=body("900"), habSite=sites[0], **WORKING),
            state(HAB, "51", name, faction=PLAYER, habType="Base", barycenter=body("900"), habSite=sites[1], **WORKING),
            state(
                HAB,
                "52",
                name,
                faction=PLAYER if name == AFTER and case == "transfer" else ENEMY,
                habType="Station" if case == "station" else "Base",
                barycenter=body("900"),
                habSite=sites[0] if case == "duplicate" else sites[2],
                **(WORKING if case == "transfer" or (name == AFTER and case != "unfinished") else PENDING),
            ),
        ]
        if case == "small":
            habs = habs[1:]
        return snapshot(name, state(FACTION, "15", name), state(FACTION, "16", name), planet, *habs)

    _, inferred = run(pair(save(BEFORE), save(AFTER)))
    counts = [
        e.attribute("saturated_sites")
        for e in by_type(inferred, HAB_ESTABLISHED)
        if isinstance(e.attribute("saturated_sites"), int)
    ]
    assert counts == ([3] if case == "filled" else [])


# --- hab.destroyed ----------------------------------------------------------------------------------------------


def test_one_vanished_hab_and_one_matching_entry_is_a_high_destruction_dated_by_the_entry() -> None:
    _, inferred = run(unique_destruction())
    event = only(inferred, HAB_DESTROYED)
    assert event.id == "hab.destroyed/space object:70"
    assert event.confidence is Confidence.HIGH
    assert (event.date, event.date_basis) == (IN_INTERVAL, DateBasis.RECORD)
    assert event.attribute("destroyer") == named(PLAYER) and event.attribute("ambiguous") is False
    assert event.attribute("signals") == ("destruction_log",)
    assert set(event.constituents) == {
        "hab.disappeared/space object:70",
        "faction.hab_destruction_recorded/faction:16/0",
    }
    primary = [source for source in event.sources if source.role is SourceRole.PRIMARY]
    assert [source.change.entity_id for source in primary] == [EntityId(HAB, "70")]


def test_a_hab_destroyed_before_its_core_completed_was_never_established_and_is_dropped() -> None:
    scenario = unique_destruction(core=PENDING)
    objective, inferred = run(scenario)
    assert by_type(inferred, HAB_DESTROYED) == [] and by_type(inferred, SPACE_LOSSES) == []
    (recorded,) = ranked(by_type(list(objective), "faction.hab_destruction_recorded"), scenario[0], scenario[1])
    assert recorded.attribute("hab") is not None  # tied to the staked site, so it records no loss
    assert recorded.significance is Significance.TRIVIAL


def test_a_destruction_entry_of_an_established_hab_is_not_trivial() -> None:
    scenario = unique_destruction()
    objective, _ = run(scenario)
    (recorded,) = ranked(by_type(list(objective), "faction.hab_destruction_recorded"), scenario[0], scenario[1])
    assert recorded.significance is not Significance.TRIVIAL


def test_entries_naming_one_destroyer_tie_every_hab_to_it_dated_by_the_interval() -> None:
    _, inferred = run(ambiguous_destruction(2))
    events = sorted(by_type(inferred, HAB_DESTROYED), key=lambda event: event.id)
    assert [event.id for event in events] == ["hab.destroyed/space object:72", "hab.destroyed/space object:73"]
    for event in events:
        assert (event.confidence, event.attribute("ambiguous")) == (Confidence.HIGH, False)
        assert event.attribute("destroyer") == named(PLAYER)
        assert event.date_basis is DateBasis.INTERVAL
        assert event.attribute("recorded_dates") == (IN_INTERVAL, LATER_IN_INTERVAL)
    assert only(inferred, SPACE_LOSSES).attribute("habs_lost") == 2


def test_more_entries_naming_one_destroyer_than_habs_is_medium() -> None:
    _, inferred = run(ambiguous_destruction(2, habs=1))
    event = only(inferred, HAB_DESTROYED)
    assert (event.confidence, event.attribute("ambiguous")) == (Confidence.MEDIUM, False)
    assert event.attribute("destroyer") == named(PLAYER)


def test_entries_naming_several_destroyers_are_medium_and_ambiguous() -> None:
    _, inferred = run(ambiguous_destruction(2, mixed=True))
    events = by_type(inferred, HAB_DESTROYED)
    assert len(events) == 2
    for event in events:
        assert (event.confidence, event.attribute("ambiguous")) == (Confidence.MEDIUM, True)
        assert event.date_basis is DateBasis.INTERVAL
        assert (event.attribute("candidates"), event.attribute("vanished")) == (2, 2)
        assert event.attribute("recorded_dates") == (IN_INTERVAL, LATER_IN_INTERVAL)
        assert ids(event.attribute("destroyers")) == ["faction:15", "faction:17"]
    assert by_type(inferred, SPACE_LOSSES) == []


def test_fewer_entries_than_vanished_habs_is_low() -> None:
    _, inferred = run(ambiguous_destruction(1))
    events = by_type(inferred, HAB_DESTROYED)
    assert len(events) == 2
    assert {event.confidence for event in events} == {Confidence.LOW}
    assert all(event.attribute("ambiguous") is True for event in events)


def test_a_hab_name_one_destroyer_alone_gained_ties_it_to_that_destroyer() -> None:
    _, inferred = run(ambiguous_destruction(2, mixed=True, gained={THIRD: (HAB_73,)}))
    by_id = {event.id: event for event in by_type(inferred, HAB_DESTROYED)}
    tied = by_id["hab.destroyed/space object:73"]
    assert (tied.confidence, tied.attribute("ambiguous")) == (Confidence.HIGH, False)
    assert tied.attribute("destroyer") == named(THIRD)
    assert (tied.date, tied.attribute("signals")) == (LATER_IN_INTERVAL, ("destruction_log", "kills"))
    rest = by_id["hab.destroyed/space object:72"]
    assert (rest.attribute("ambiguous"), rest.attribute("vanished")) == (True, 1)


def test_a_hab_name_several_destroyers_gained_ties_it_to_none() -> None:
    _, inferred = run(ambiguous_destruction(2, mixed=True, gained={PLAYER: (HAB_73,), THIRD: (HAB_73,)}))
    assert all(event.attribute("ambiguous") is True for event in by_type(inferred, HAB_DESTROYED))


def test_a_notification_dated_like_the_entry_is_cited_as_corroboration() -> None:
    _, inferred = run(unique_destruction(notified=True))
    event = only(inferred, HAB_DESTROYED)
    assert event.confidence is Confidence.HIGH
    assert event.attribute("signals") == ("destruction_log", "notification")
    assert "notification.LogHabDestroyed/notification queue:80/0" in event.constituents


def test_a_notification_dated_like_one_entry_never_picks_a_hab() -> None:
    _, plain = run(ambiguous_destruction(2, mixed=True))
    _, notified = run(ambiguous_destruction(2, mixed=True, notified=True))
    for before, after in zip(
        sorted(by_type(plain, HAB_DESTROYED), key=lambda e: e.id),
        sorted(by_type(notified, HAB_DESTROYED), key=lambda e: e.id),
        strict=True,
    ):
        assert (after.confidence, after.attribute("ambiguous")) == (before.confidence, True)
        assert after.attribute("signals") == ("destruction_log", "notification")
        assert "notification.LogHabDestroyed/notification queue:80/0" in after.constituents


def test_a_vanished_hab_of_another_type_or_body_is_not_joined() -> None:
    objective, inferred = run(mismatched_destruction())
    assert len(by_type(list(objective), "hab.disappeared")) == 2
    assert by_type(inferred, HAB_DESTROYED) == []


# --- faction.space_losses ---------------------------------------------------------------------------------------


def test_a_vanished_ship_whose_name_the_destroyer_gained_is_a_space_loss() -> None:
    _, inferred = run(losses(vanished=vanished_ships("Alpha", "Beta"), gained={PLAYER: ("Alpha",)}))
    event = only(inferred, SPACE_LOSSES)
    assert event.id == "faction.space_losses/faction:15/faction:16"
    assert event.confidence is Confidence.HIGH
    assert (event.attribute("ships_lost"), event.attribute("habs_lost")) == (1, 0)
    assert ids(event.attribute("ships")) == ["ship:61"]
    kills_source = next(source for source in event.sources if source.change.field == "Kills")
    assert kills_source.role is SourceRole.PRIMARY and kills_source.member == ENEMY
    assert kills_source.entry is not None and kills_source.entry.path.endswith("/Kills/0")


def test_names_from_kills_are_never_copied_into_the_event() -> None:
    def strings(value: object) -> list[str]:
        if isinstance(value, tuple):
            return [text for item in value for text in strings(item)]
        return [value] if isinstance(value, str) else []

    _, inferred = run(losses(vanished=vanished_ships("Alpha"), gained={PLAYER: ("Alpha",)}))
    event = only(inferred, SPACE_LOSSES)
    assert not any("Alpha" in text for _, value in event.attributes for text in strings(value))


def test_a_name_gained_by_two_destroyers_is_credited_to_neither() -> None:
    _, inferred = run(losses(vanished=vanished_ships("Alpha"), gained={PLAYER: ("Alpha",), THIRD: ("Alpha",)}))
    assert by_type(inferred, SPACE_LOSSES) == []


def test_duplicate_names_tie_the_smaller_of_vanished_ships_and_gained_entries() -> None:
    twins = vanished_ships("Twin", "Twin", "Twin")
    _, inferred = run(losses(vanished=twins, gained={PLAYER: ("Twin", "Twin")}))
    assert only(inferred, SPACE_LOSSES).attribute("ships_lost") == 2
    _, inferred = run(losses(vanished=vanished_ships("Twin", "Twin"), gained={PLAYER: ("Twin", "Twin", "Twin")}))
    assert only(inferred, SPACE_LOSSES).attribute("ships_lost") == 2


def test_a_fleet_merge_with_kills_growth_is_no_space_loss() -> None:
    _, inferred = run(losses(vanished=vanished_ships("Alpha"), gained={PLAYER: ("Alpha",)}, merged=True))
    assert by_type(inferred, SPACE_LOSSES) == []


def test_kills_that_match_no_vanished_ship_are_no_space_loss() -> None:
    _, inferred = run(losses(vanished=vanished_ships("Alpha"), gained={PLAYER: ("A councilor", "A megafauna army")}))
    assert by_type(inferred, SPACE_LOSSES) == []


def test_vanished_ships_nobody_names_are_credited_to_no_one() -> None:
    _, inferred = run(losses(vanished=vanished_ships("Alpha")))
    assert by_type(inferred, SPACE_LOSSES) == []


def test_a_hab_destroyed_by_the_destroyer_is_a_space_loss_without_any_kills() -> None:
    _, inferred = run(losses(hab_destroyed=True))
    event = only(inferred, SPACE_LOSSES)
    assert (event.attribute("ships_lost"), event.attribute("habs_lost")) == (0, 1)
    assert ids(event.attribute("habs")) == ["space object:80"]
    assert describe_event(event).endswith("destroyed 1 hab of Fixture faction 16 (faction:16)")


def test_a_hab_destroyed_by_its_own_faction_is_no_space_loss() -> None:
    scenario = space_pair(
        {"70": ("16", "Base", "900")},
        {},
        records_before=(destruction_log(BEFORE, ENEMY),),
        records_after=(destruction_log(AFTER, ENEMY, destruction(0, "Base", "900", IN_INTERVAL, ENEMY)),),
    )
    _, inferred = run(scenario)
    assert by_type(inferred, HAB_DESTROYED) and by_type(inferred, SPACE_LOSSES) == []


def test_ships_and_habs_of_one_pair_are_one_event() -> None:
    _, inferred = run(losses(vanished=vanished_ships("Alpha"), gained={PLAYER: ("Alpha",)}, hab_destroyed=True))
    event = only(inferred, SPACE_LOSSES)
    assert (event.attribute("ships_lost"), event.attribute("habs_lost")) == (1, 1)
    assert "1 ship and 1 hab" in describe_event(event)


def test_kills_keyed_by_the_destroyer_itself_are_ignored() -> None:
    _, inferred = run(losses(vanished=vanished_ships("Alpha"), gained={PLAYER: ("Alpha",)}, victim=PLAYER))
    assert by_type(inferred, SPACE_LOSSES) == []


def test_a_space_loss_names_the_victim_in_its_entities_and_attribute() -> None:
    _, inferred = run(losses(vanished=vanished_ships("Alpha"), gained={PLAYER: ("Alpha",)}))
    event = only(inferred, SPACE_LOSSES)
    victim = event.attribute("victim")
    assert isinstance(victim, EntityRef) and victim.entity_id == ENEMY.entity_id and victim.name is not None
    assert all(ref.name is not None for ref in event.entities)
    assert len({ref.entity_id for ref in event.entities}) == len(event.entities)


def test_a_ship_loss_where_both_sides_were_is_in_that_theatre_with_the_ships_that_fought_it() -> None:
    _, inferred = run(skirmish((LUNA, LUNA), (EARTH, EARTH)))
    event = only(inferred, SPACE_LOSSES)
    assert event.id == "faction.space_losses/faction:15/faction:16/space body:2"
    assert theatre_of(event) == ["space body:2"]
    assert ids(event.attribute("destroyer_ships")) == ["ship:50"]
    assert ids(event.attribute("victim_ships")) == ["ship:60"]
    assert any(source.change.field == "kills" and str(source.change.entity_id) == "ship:50" for source in event.sources)


@pytest.mark.parametrize(
    ("victim", "destroyer", "theatre"),
    [
        pytest.param((MARS, MARS), (MERCURY, MERCURY), [], id="interceptors from a fortress elsewhere"),
        pytest.param((MARS, MARS), (MERCURY, MARS), ["space body:5"], id="a destroyer that went to the victim"),
        pytest.param((SOL, SOL), (SOL, MERCURY), [], id="a victim in transit"),
        pytest.param((EARTH, MARS), (EARTH, MARS), [], id="both sides in the same two theatres"),
    ],
)
def test_a_ship_loss_is_placed_only_in_the_one_theatre_both_sides_were_in(
    victim: tuple[str, str], destroyer: tuple[str, str], theatre: list[str]
) -> None:
    _, inferred = run(skirmish(victim, destroyer))
    event = only(inferred, SPACE_LOSSES)
    assert theatre_of(event) == theatre
    assert event.id == "/".join(("faction.space_losses/faction:15/faction:16", *theatre))


@pytest.mark.parametrize(
    ("victim", "theatre"),
    [((LUNA, EARTH), ["space body:2"]), ((EARTH, MARS), []), ((SOL, SOL), [])],
)
def test_without_the_destroyers_ships_the_victims_one_theatre_places_the_loss(
    victim: tuple[str, str], theatre: list[str]
) -> None:
    _, inferred = run(skirmish(victim, (MERCURY, MERCURY), credited=False))
    event = only(inferred, SPACE_LOSSES)
    assert theatre_of(event) == theatre
    assert event.attribute("destroyer_ships") == ()


@pytest.mark.parametrize(
    ("victim", "destroyer", "credited", "theatre"),
    [
        pytest.param((SOL, SOL), (JUPITER, JUPITER), True, ["space body:6"], id="intercepted on arrival"),
        pytest.param((SOL, SOL), (MERCURY, MERCURY), False, ["space body:6"], id="destroyers unknown"),
        pytest.param((MARS, MARS), (IO, JUPITER), True, ["space body:6"], id="left one theatre for another"),
        pytest.param((MARS, MARS), (MARS, JUPITER), True, ["space body:5"], id="caught before it left"),
        pytest.param((SOL, SOL), (MERCURY, MERCURY), True, [], id="destroyers elsewhere"),
    ],
)
def test_a_ship_loss_no_shared_theatre_places_is_placed_at_the_victims_destination(
    victim: tuple[str, str], destroyer: tuple[str, str], credited: bool, theatre: list[str]
) -> None:
    _, inferred = run(skirmish(victim, destroyer, credited=credited, survivor=False, heading=IO))
    assert theatre_of(only(inferred, SPACE_LOSSES)) == theatre


def test_a_wiped_out_fleet_is_still_placed_by_where_it_was() -> None:
    _, inferred = run(skirmish((MARS, MARS), (MERCURY, MERCURY), survivor=False))
    event = only(inferred, SPACE_LOSSES)
    assert theatre_of(event) == [] and event.attribute("victim_ships") == ()


def test_fleet_mates_destroyed_in_the_same_interval_are_not_participants() -> None:
    hunter: Vessel = ("80", "Hunter", "FixtureCorvette", ())
    mates = {key: ("90", name, "FixtureFrigate", ()) for key, name in (("60", "Mate"), ("61", "Alpha"), ("62", "Beta"))}
    scenario = battle(
        ({"80": ("15", EARTH, None), "90": ("16", EARTH, None)},) * 2,
        ({"50": hunter, **mates}, {"50": (*hunter[:3], (FRIGATE, FRIGATE)), "60": mates["60"]}),
        gained=("Alpha", "Beta"),
    )
    _, inferred = run(scenario)
    event = only(inferred, SPACE_LOSSES)
    assert event.attribute("ships_lost") == 2
    assert ids(event.attribute("victim_ships")) == ["ship:60"]


def test_losses_in_two_theatres_in_one_interval_are_two_events() -> None:
    fleets = {"80": ("15", EARTH, None), "81": ("15", MARS, None), "90": ("16", EARTH, None), "91": ("16", MARS, None)}
    survivors: dict[str, Vessel] = {
        "60": ("90", "Mate", "FixtureFrigate", ()),
        "64": ("91", "Other mate", "FixtureCorvette", ()),
    }
    lost: dict[str, Vessel] = {
        "61": ("90", "Alpha", "FixtureFrigate", ()),
        "63": ("91", "Gamma", "FixtureCorvette", ()),
    }
    scenario = battle(
        (fleets, fleets),
        (
            {
                "50": ("80", "Hunter", "FixtureCorvette", ()),
                "51": ("81", "Hound", "FixtureCorvette", ()),
                **survivors,
                **lost,
            },
            {
                "50": ("80", "Hunter", "FixtureCorvette", (FRIGATE,)),
                "51": ("81", "Hound", "FixtureCorvette", (CORVETTE,)),
                **survivors,
            },
        ),
        gained=("Alpha", "Gamma"),
    )
    _, inferred = run(scenario)
    found = {tuple(theatre_of(event)): event for event in by_type(inferred, SPACE_LOSSES)}
    assert sorted(found) == [("space body:2",), ("space body:5",)]
    assert ids(found[("space body:2",)].attribute("ships")) == ["ship:61"]
    assert ids(found[("space body:5",)].attribute("destroyer_ships")) == ["ship:51"]
    assert ids(found[("space body:5",)].attribute("victim_ships")) == ["ship:64"]


def test_a_hab_loss_is_in_its_bodys_theatre_with_the_victims_ships_docked_at_it() -> None:
    fleets = {"90": ("16", LUNA, "70"), "91": ("16", LUNA, None)}
    ships: dict[str, Vessel] = {
        "60": ("90", "Docked", "FixtureFrigate", ()),
        "61": ("91", "Nearby", "FixtureFrigate", ()),
    }
    scenario = battle(
        (fleets, fleets),
        (ships, ships),
        habs=({"70": ("16", "Base", LUNA)}, {}),
        destroyed=("Base", LUNA),
    )
    _, inferred = run(scenario)
    event = only(inferred, SPACE_LOSSES)
    assert theatre_of(event) == ["space body:2"]
    assert ids(event.attribute("victim_ships")) == ["ship:60"]
    assert event.attribute("destroyer_ships") == ()


# --- Invariants and presentation --------------------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_inferred_events_cite_their_constituents_and_trace_to_the_diff(name: str) -> None:
    assert_traceable(SCENARIOS[name]())


def test_lines_name_the_reading_and_significance_ranks_it() -> None:
    assert lines_of(new_body())["faction.first_hab_on_body/faction:15/space body:900"] == (
        "Fixture faction 15 (faction:15) established its first presence on space body:900 (2 habs)",
        Significance.MAJOR,
    )
    assert lines_of(first_of_any_faction())["faction.first_hab_on_body/faction:15/space body:902"][0] == (
        "Fixture faction 15 (faction:15) established its first presence on space body:902 (1 "
        "hab, the first of any faction there)"
    )
    assert lines_of(unique_destruction())["hab.destroyed/space object:70"] == (
        f"Fixture space object 70 (space object:70) was destroyed by Fixture faction 15 (faction:15) "
        f'on {IN_INTERVAL} (type "Base" at space body:900)',
        Significance.MAJOR,
    )
    assert lines_of(ambiguous_destruction(2))["hab.destroyed/space object:72"][0] == (
        "Fixture space object 72 (space object:72) was destroyed by Fixture faction 15 (faction:15) "
        f'between {IN_INTERVAL} and {LATER_IN_INTERVAL} (type "Base" at space body:900)'
    )
    assert lines_of(ambiguous_destruction(2, mixed=True))["hab.destroyed/space object:72"][0] == (
        "Fixture space object 72 (space object:72) was destroyed by Fixture faction 15 (faction:15), Fixture "
        'faction 17 (faction:17) (type "Base" at space body:900): one of 2 recorded destructions for 2 vanished habs'
    )
    assert lines_of(SCENARIOS["ship_and_hab_losses"]())["faction.space_losses/faction:15/faction:16"] == (
        "Fixture faction 15 (faction:15) destroyed 1 ship and 1 hab of Fixture faction 16 (faction:16)",
        FACTION_SPACE_LOSSES.base,
    )
