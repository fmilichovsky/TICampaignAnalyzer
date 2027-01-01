"""The space narrative rules over synthetic qualified streams."""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import replace

import pytest

from tests.narrative.support import aggregated, atomic, faction, ref, situation
from tinarrative.config import NarrativeSettings, SpaceSettings
from tinarrative.kinds import describe_event
from tinarrative.model.entities import EntityDomain, EntityRef
from tinarrative.model.events import DateBasis, Event, EventStatus, Role, Significance
from tinarrative.model.values import FrozenMap, Observed
from tinarrative.narrative import NARRATIVE_RULES, narrative_rules
from tinarrative.narrative.milestones import MILESTONE_TEMPLATES
from tinarrative.narrative.situation import SituationReport

K0 = "2032-01-01T00:00:00"
K1 = "2032-04-01T00:00:00"
K2 = "2032-07-01T00:00:00"
K2B = "2032-10-01T00:00:00"
K3 = "2034-07-01T00:00:00"
K4 = "2036-07-01T00:00:00"
PREVIOUS = {K1: K0, K2: K1, K2B: K2, K3: K2, K4: K3}
UNION = faction("15", "Union")
ALIENS = faction("16", "Aliens")
ACADEMY = faction("17", "Academy")
LUNA = ref(EntityDomain.SPACE_BODY, "1", "Luna")
MARS = ref(EntityDomain.SPACE_BODY, "2", "Mars")
CERES = ref(EntityDomain.SPACE_BODY, "3", "Ceres")
FLEET = ref(EntityDomain.FLEET, "50")
EARTH = ref(EntityDomain.SPACE_BODY, "5", "Earth")
JUPITER_L4 = ref(EntityDomain.SPACE_OBJECT, "6", "Sun–Jupiter L4")
CORSAIR, RAIDER, FORTRESS = (ref(EntityDomain.SHIP, key) for key in ("70", "71", "72"))


def make(
    raw_id: str,
    key: str,
    entities: Sequence[EntityRef] = (),
    attributes: Sequence[tuple[str, Observed]] = (),
    status: EventStatus = EventStatus.INFERRED,
    **overrides: object,
) -> Event:
    return atomic(
        raw_id,
        key,
        not_before=PREVIOUS[key],
        entities=entities,
        attributes=attributes,
        status=status,
        **overrides,  # type: ignore[arg-type]
    )


def losses(
    key: str,
    destroyer: EntityRef = UNION,
    victim: EntityRef = ALIENS,
    constituents: Sequence[Event] = (),
    theatre: EntityRef | None = EARTH,
    hunters: Sequence[EntityRef] = (),
    survivors: Sequence[EntityRef] = (),
    **counts: int,
) -> Event:
    """Losses at Earth unless ``theatre`` says otherwise; ``hunters`` are the destroyer's ships that fought,
    ``survivors`` the victim's (ADR-0034)."""
    values = {"ships_lost": 1, "habs_lost": 0, **counts}
    placed = f"/{theatre.entity_id}" if theatre is not None else ""
    return replace(
        make(
            f"faction.space_losses/{destroyer.entity_id}/{victim.entity_id}{placed}",
            key,
            [destroyer, victim, *((theatre,) if theatre is not None else ())],
            [
                ("victim", victim),
                ("faction_kinds", FrozenMap(((str(victim.entity_id), "alien" if victim == ALIENS else "human"),))),
                ("ships", ()),
                ("habs", ()),
                *((("theatre", theatre),) if theatre is not None else ()),
                ("destroyer_ships", tuple(hunters)),
                ("victim_ships", tuple(survivors)),
                *values.items(),
            ],
        ),
        constituents=tuple(event.id for event in constituents),
    )


def combat(key: str, number: int, *sides: EntityRef, winner: EntityRef | None = None) -> Event:
    return make(
        f"faction.combat_recorded/{number}",
        key,
        sides,
        [("sides", tuple((side, "") for side in sides)), ("winner", winner)],
    )


IO = ref(EntityDomain.SPACE_BODY, "101", "Io")
EUROPA = ref(EntityDomain.SPACE_BODY, "102", "Europa")
TITAN = ref(EntityDomain.SPACE_BODY, "103", "Titan")


def base(
    key: str,
    body: EntityRef,
    owner: EntityRef = UNION,
    first: bool = False,
    *,
    number: str | None = None,
    new: bool = True,
    region: str = "Jupiter",
) -> Event:
    hab = ref(EntityDomain.SPACE_OBJECT, number or body.entity_id.key)
    return make(
        f"hab.established/{hab.entity_id}",
        key,
        [hab, owner, body],
        [
            ("body", body),
            ("faction", owner),
            ("surface_region", region),
            ("first_surface", new),
            ("first_surface_overall", first),
        ],
    )


def ship(key: str, number: int, hull: str | None = "Frigate", owner: EntityRef = UNION) -> Event:
    attributes = [("side", "after")] + ([("hull", hull)] if hull else [])
    return make(f"ship.appeared/ship:{number}", key, [ref(EntityDomain.SHIP, str(number)), FLEET, owner], attributes)


def charge(key: str, holder: EntityRef, label: str, date: str) -> Event:
    return make(
        f"faction.transaction_recorded/{holder.entity_id}/{label}",
        key,
        [holder],
        [("label", label), ("recorded_on", date)],
        EventStatus.OBJECTIVE,
        date=date,
        date_basis=DateBasis.RECORD,
    )


def plain(*keys: str) -> list[SituationReport]:
    return [situation(key) for key in keys]


def built(stream: Sequence[Event], situations: Sequence[SituationReport] | None = None, **settings: int) -> list[Event]:
    rules = narrative_rules(NarrativeSettings(space=SpaceSettings(**settings))) if settings else NARRATIVE_RULES
    return aggregated(stream, situations or plain(K0, K1, K2, K3, K4), rules)


def of_type(events: Sequence[Event], event_type: str) -> list[Event]:
    return [item for item in events if item.event_type == event_type]


# --- faction.space_operation --------------------------------------------------------------------------------------


def test_losses_and_combats_of_one_pair_form_an_operation_with_summed_counts() -> None:
    hab = ref(EntityDomain.SPACE_OBJECT, "9")
    destroyed = make("hab.destroyed/hab:9", K2, [hab, ALIENS, LUNA, UNION], [("body", LUNA), ("ambiguous", False)])
    forward = losses(K1, ships_lost=2)
    backward = losses(K2, ALIENS, UNION, ships_lost=0, habs_lost=1)
    backward = replace(backward, attributes=tuple((n, (hab,) if n == "habs" else v) for n, v in backward.attributes))
    fought = combat(K1, 1, UNION, ALIENS, winner=UNION)
    stream = [forward, backward, fought, destroyed]

    [operation] = of_type(built(stream), "faction.space_operation")

    assert operation.attribute("sides") == (UNION, ALIENS)
    assert operation.attribute("ships_lost") == (0, 2)
    assert operation.attribute("habs_lost") == (1, 0)
    assert operation.attribute("combat_count") == 1
    assert operation.attribute("combats_won") == (1, 0)
    assert operation.attribute("alien") == (False, True)
    assert [(role, ref_.entity_id.key) for role, ref_ in operation.roles] == [
        (Role.SIDE, "15"),
        (Role.SIDE, "16"),
        (Role.BODY, "1"),
        (Role.THEATRE, "5"),
    ]
    assert set(operation.constituents) == {forward.id, backward.id, fought.id}
    assert "the aliens" in describe_event(operation)


def test_an_operation_lists_its_combats_with_the_named_losses_of_each_in_date_order() -> None:
    hab, ship = ref(EntityDomain.SPACE_OBJECT, "9"), ref(EntityDomain.SHIP, "3")
    destruction = make(
        "faction.hab_destruction_recorded/hab:9",
        K1,
        [ALIENS],
        [("hab", hab), ("owner", ALIENS), ("destroyer", UNION), ("space_body", LUNA), ("recorded_on", "2032-02-01")],
    )
    other = replace(
        destruction,
        id=destruction.id + "/other",
        attributes=tuple(
            (name, "2032-03-01" if name == "recorded_on" else None if name == "hab" else value)
            for name, value in destruction.attributes
        ),
    )
    base = combat(K1, 1, UNION, ALIENS, winner=UNION)
    fought = replace(
        base,
        attributes=(
            *(item for item in base.attributes if item[0] not in ("hab_faction", "recorded_on")),
            ("hab_faction", ALIENS),
            ("recorded_on", "2032-02-01"),
        ),
    )
    taken = replace(losses(K1, UNION, ALIENS, habs_lost=1), constituents=(destruction.id, other.id))
    taken = replace(
        taken,
        attributes=tuple((n, (ship,) if n == "ships" else (hab,) if n == "habs" else v) for n, v in taken.attributes),
    )

    [operation] = of_type(built([taken, destruction, other, fought]), "faction.space_operation")

    entries = [dict(entry.items) for entry in operation.attribute("combats")]  # type: ignore[union-attr]
    named = [[dict(loss.items) for loss in entry["losses"]] for entry in entries]  # type: ignore[union-attr]
    assert [(entry.get("recorded_on"), entry.get("body"), entry.get("winner")) for entry in entries] == [
        ("2032-02-01", LUNA, UNION),
        ("2032-03-01", LUNA, None),
    ]
    assert named[0] == [
        {"type": "hab", "name": hab, "owner": ALIENS, "destroyer": UNION, "theatre": EARTH},
        {"type": "ship", "name": ship, "owner": ALIENS, "destroyer": UNION, "theatre": EARTH},
    ]
    assert named[1] == [{"type": "hab", "name": None, "owner": ALIENS, "destroyer": UNION, "theatre": EARTH}]


def test_both_directions_of_a_pair_are_one_operation() -> None:
    stream = [losses(K1, UNION, ALIENS), losses(K1, ALIENS, UNION), losses(K1, ACADEMY, ALIENS)]

    operations = of_type(built(stream), "faction.space_operation")

    assert [operation.attribute("sides") for operation in operations] == [(UNION, ALIENS), (ALIENS, ACADEMY)]


def test_a_pair_that_only_fought_lossless_combats_has_no_operation() -> None:
    assert of_type(built([combat(K1, 1, UNION, ALIENS)]), "faction.space_operation") == []


def test_a_combat_logged_twice_by_index_is_two_combats_and_one_side_alone_is_none() -> None:
    stream = [losses(K1), combat(K1, 1, UNION, ALIENS), combat(K1, 2, UNION, ALIENS), combat(K1, 3, UNION)]

    [operation] = of_type(built(stream), "faction.space_operation")

    assert operation.attribute("combat_count") == 2


def test_a_gap_beyond_the_operation_window_splits_the_operation() -> None:
    operations = of_type(built([losses(K1), losses(K4)]), "faction.space_operation")

    assert len(operations) == 2


@pytest.mark.parametrize(("days", "is_open"), [(140, True), (120, False)])
def test_an_operation_is_open_while_the_gap_from_its_latest_midpoint_reaches_the_last_save(
    days: int, is_open: bool
) -> None:
    # K1's losses stand at its interval's midpoint, 136.5 days before the last save at K2, though K1 is 91 before.
    [operation] = of_type(built([losses(K1)], plain(K0, K1, K2), operation_gap_days=days), "faction.space_operation")

    assert operation.open is is_open


def test_other_pairs_and_raw_destructions_are_not_attached() -> None:
    other = make(
        "hab.destroyed/hab:8",
        K1,
        [ref(EntityDomain.SPACE_OBJECT, "8"), ALIENS, LUNA, ACADEMY],
        [("body", LUNA), ("ambiguous", False)],
    )
    raw = make("fleet.disappeared/fleet:50", K1, [FLEET, ALIENS], [("side", "before")])

    [operation] = of_type(built([losses(K1), other, raw]), "faction.space_operation")

    assert operation.constituents == (losses(K1).id,)


def test_no_operation_without_losses_or_combats() -> None:
    habs = make(
        "hab.destroyed/hab:9", K1, [ref(EntityDomain.SPACE_OBJECT, "9"), ALIENS, LUNA, UNION], [("ambiguous", False)]
    )

    assert of_type(built([habs]), "faction.space_operation") == []


def operations_of(
    stream: Sequence[Event], situations: Sequence[SituationReport] | None = None, **settings: int
) -> list[set[str]]:
    """Each operation's cited event IDs, in operation order."""
    return [
        set(item.constituents) for item in of_type(built(stream, situations, **settings), "faction.space_operation")
    ]


WITH_K2B = plain(K0, K1, K2, K2B)


def test_losses_of_one_pair_in_two_theatres_with_no_shared_ship_are_two_operations() -> None:
    earth = losses(K1, theatre=EARTH, hunters=(CORSAIR,))
    mars = losses(K1, theatre=MARS, hunters=(RAIDER,))

    assert operations_of([earth, mars]) == [{earth.id}, {mars.id}]


def test_a_shared_ship_never_joins_two_theatres_into_one_operation() -> None:
    earth = losses(K1, theatre=EARTH, hunters=(CORSAIR,))
    mars = losses(K2, theatre=MARS, survivors=(CORSAIR,))
    later_earth = losses(K2B, ALIENS, UNION, theatre=EARTH)
    later_mars = losses(K2B, theatre=MARS, hunters=(RAIDER,))

    first, second = of_type(built([earth, mars, later_earth, later_mars], WITH_K2B), "faction.space_operation")

    assert set(first.constituents) == {earth.id, later_earth.id}
    assert set(second.constituents) == {mars.id, later_mars.id}
    assert [item.attribute("theatre") for item in (first, second)] == [EARTH, MARS]
    assert [[ref_ for role, ref_ in item.roles if role is Role.THEATRE] for item in (first, second)] == [
        [EARTH],
        [MARS],
    ]
    assert "Earth" in describe_event(first) and "Mars" not in describe_event(first)


def test_a_loss_without_a_theatre_joins_the_nearest_operation_its_ships_fought_in() -> None:
    earth = losses(K1, theatre=EARTH, hunters=(CORSAIR,))
    mars = losses(K2, theatre=MARS, survivors=(CORSAIR,))
    unplaced = losses(K2B, theatre=None, hunters=(CORSAIR,), ships_lost=3)

    first, second = of_type(built([earth, mars, unplaced], WITH_K2B), "faction.space_operation")

    assert set(first.constituents) == {earth.id}
    assert set(second.constituents) == {mars.id, unplaced.id}
    assert second.attribute("ships_lost") == (0, 4)
    assert second.attribute("theatre") == MARS


def test_a_loss_without_a_theatre_equally_near_two_operations_joins_neither() -> None:
    earth = losses(K1, theatre=EARTH, hunters=(CORSAIR,))
    mars = losses(K1, theatre=MARS, hunters=(CORSAIR,))
    unplaced = losses(K2, theatre=None, hunters=(CORSAIR,))

    assert operations_of([earth, mars, unplaced]) == [{earth.id}, {mars.id}, {unplaced.id}]


def test_a_placed_loss_is_no_link_for_another_loss_without_a_theatre() -> None:
    earth = losses(K1, theatre=EARTH, hunters=(CORSAIR,))
    placed = losses(K2, theatre=None, hunters=(CORSAIR, RAIDER))
    stranger = losses(K2B, theatre=None, hunters=(RAIDER,))

    assert operations_of([earth, placed, stranger], WITH_K2B) == [{earth.id, placed.id}, {stranger.id}]


@pytest.mark.parametrize("placed_key", [K1, K2B])
def test_a_placed_loss_never_moves_the_span_of_its_operation(placed_key: str) -> None:
    earth = losses(K2, theatre=EARTH, hunters=(CORSAIR,))
    placed = losses(placed_key, theatre=None, hunters=(CORSAIR,))
    beside = combat(placed_key, 1, UNION, ALIENS)

    [operation] = of_type(built([earth, placed, beside], WITH_K2B), "faction.space_operation")

    assert set(operation.constituents) == {earth.id, placed.id}
    assert operation.attribute("ships_lost") == (0, 2)
    assert (operation.attribute("span_from"), operation.attribute("span_to")) == (K1, K2)
    assert (operation.start, operation.end, operation.not_before) == (K1, K2, K1)
    assert operation.id.endswith(f"@{K2}")
    assert all(standing.interval != K1 for standing in operation.standings)


def test_a_placed_loss_does_not_keep_its_operation_open() -> None:
    earth = losses(K1, theatre=EARTH, hunters=(CORSAIR,))
    placed = losses(K2, theatre=None, hunters=(CORSAIR,))

    # The last save is 137 days after the operation's own loss and 46 after the placed one.
    [operation] = of_type(built([earth, placed], plain(K0, K1, K2), operation_gap_days=120), "faction.space_operation")

    assert placed.id in operation.constituents
    assert operation.open is False


def sweeps(operation: Event) -> list[dict[str, object]]:
    links = operation.attribute("sweep")
    return [dict(link.items) for link in links] if isinstance(links, tuple) else []  # type: ignore[union-attr]


def test_an_operation_names_the_operations_its_ships_fought_in_before_and_none_after() -> None:
    earth = losses(K1, theatre=EARTH, hunters=(CORSAIR,))
    mars = losses(K2, theatre=MARS, survivors=(CORSAIR,))
    ceres = losses(K2, theatre=CERES, hunters=(RAIDER,))

    operations = of_type(built([earth, mars, ceres]), "faction.space_operation")
    links = {str(item.attribute("theatre").entity_id.key): sweeps(item) for item in operations}  # type: ignore[union-attr]

    assert links == {"5": [], "2": [{"theatre": EARTH, "start": K0}], "3": []}


def test_operations_of_the_same_ships_starting_at_one_save_name_each_other() -> None:
    stream = [losses(K1, theatre=place, hunters=(CORSAIR,)) for place in (EARTH, MARS)]

    operations = of_type(built(stream), "faction.space_operation")

    assert [[link["theatre"] for link in sweeps(item)] for item in operations] == [[MARS], [EARTH]]


def test_a_sweep_rests_on_nothing_after_the_operations_own_last_save() -> None:
    earth = losses(K1, theatre=EARTH, hunters=(CORSAIR,))
    mars = losses(K1, theatre=MARS, hunters=(RAIDER,))
    moved_on = losses(K2, theatre=MARS, hunters=(CORSAIR,))

    operations = of_type(built([earth, mars, moved_on]), "faction.space_operation")

    [ended] = [item for item in operations if item.attribute("theatre") == EARTH]
    assert sweeps(ended) == []


def test_a_sweep_names_no_placeless_operation() -> None:
    earth, mars = (losses(K1, theatre=place, hunters=(CORSAIR,)) for place in (EARTH, MARS))
    tied = losses(K2, theatre=None, hunters=(CORSAIR, RAIDER))
    later = losses(K2B, theatre=CERES, hunters=(RAIDER,))

    operations = of_type(built([earth, mars, tied, later], WITH_K2B), "faction.space_operation")

    assert [set(item.constituents) for item in operations] == [{earth.id}, {mars.id}, {tied.id}, {later.id}]
    assert [link["theatre"] for link in sweeps(operations[2])] == [MARS, EARTH]
    assert sweeps(operations[3]) == []


def test_a_sweep_reaches_no_operation_beyond_the_gap_or_of_another_pair() -> None:
    before = losses(K1, theatre=EARTH, hunters=(CORSAIR,))
    after = losses(K3, theatre=MARS, hunters=(CORSAIR,))
    other = losses(K3, UNION, ACADEMY, theatre=EARTH, hunters=(CORSAIR,))

    operations = of_type(built([before, after, other]), "faction.space_operation")

    assert len(operations) == 3
    assert all(sweeps(item) == [] for item in operations)


def test_a_standing_names_only_the_sweep_known_by_its_save() -> None:
    earth = losses(K1, theatre=EARTH, hunters=(CORSAIR,))
    mars = losses(K1, theatre=MARS, hunters=(RAIDER,))
    joined = losses(K2, theatre=MARS, hunters=(CORSAIR,))

    operations = of_type(built([earth, mars, joined]), "faction.space_operation")

    [operation] = [item for item in operations if item.attribute("theatre") == MARS]
    [standing] = operation.standings
    assert "sweep" not in dict(standing.attributes)
    assert sweeps(operation) == [{"theatre": EARTH, "start": K0}]


def test_losses_in_one_theatre_further_apart_than_the_gap_are_two_operations() -> None:
    first, second = losses(K1, theatre=EARTH, hunters=(CORSAIR,)), losses(K3, theatre=EARTH, hunters=(CORSAIR,))

    assert operations_of([first, second]) == [{first.id}, {second.id}]


def test_a_third_faction_never_joins_an_operation() -> None:
    union = losses(K1, theatre=EARTH)
    academy = losses(K1, ACADEMY, ALIENS, theatre=EARTH)

    operations = of_type(built([union, academy]), "faction.space_operation")

    assert [operation.attribute("sides") for operation in operations] == [(UNION, ALIENS), (ALIENS, ACADEMY)]


@pytest.mark.parametrize("split", [False, True])
def test_a_combat_of_three_factions_attaches_to_each_pairs_only_operation_covering_it(split: bool) -> None:
    def pair(destroyer: EntityRef, victim: EntityRef) -> list[Event]:
        found = [losses(K1, destroyer, victim, theatre=EARTH)]
        return [*found, losses(K1, destroyer, victim, theatre=MARS)] if split else found

    fought = combat(K1, 1, UNION, ALIENS, ACADEMY)
    stream = [*pair(UNION, ALIENS), *pair(UNION, ACADEMY), *pair(ALIENS, ACADEMY), fought]

    operations = of_type(built(stream), "faction.space_operation")

    assert len(operations) == (6 if split else 3)
    assert [operation.attribute("combat_count") for operation in operations] == ([0] * 6 if split else [1, 1, 1])
    assert all((fought.id in operation.constituents) is not split for operation in operations)


def test_a_combat_never_extends_or_bridges_an_operation() -> None:
    first, second = losses(K1, theatre=EARTH), losses(K3, theatre=EARTH)
    between = combat(K2, 1, UNION, ALIENS)

    operations = of_type(built([first, second, between], operation_gap_days=450), "faction.space_operation")

    assert [set(operation.constituents) for operation in operations] == [{first.id}, {second.id}]
    assert operations[0].attribute("span_to") == K1


def test_a_combat_inside_an_operation_counts_but_leaves_its_span() -> None:
    first, second = losses(K1, theatre=EARTH), losses(K2B, theatre=EARTH)
    inside = combat(K2, 1, UNION, ALIENS, winner=ALIENS)

    [operation] = of_type(built([first, second, inside], WITH_K2B), "faction.space_operation")

    assert inside.id in operation.constituents
    assert operation.attribute("combats_won") == (0, 1)
    assert (operation.attribute("span_from"), operation.attribute("span_to")) == (K0, K2B)


def test_losses_without_theatre_or_ships_join_the_pairs_only_operation_in_the_window_and_start_none() -> None:
    placed, bare = losses(K1, theatre=EARTH), losses(K2, ALIENS, UNION, theatre=None)
    elsewhere = losses(K1, theatre=MARS)

    assert operations_of([placed, bare]) == [{placed.id, bare.id}]
    assert operations_of([placed, elsewhere, bare]) == [{placed.id}, {elsewhere.id}]
    assert operations_of([bare]) == []
    assert operations_of([placed, losses(K4, ALIENS, UNION, theatre=None)]) == [{placed.id}]


def test_losses_without_a_theatre_no_operation_claims_form_placeless_operations_by_ships() -> None:
    sortie = losses(K1, theatre=None, hunters=(FORTRESS,))
    elsewhere = losses(K2, theatre=EARTH, hunters=(CORSAIR,))
    stranger = losses(K2, theatre=None, hunters=(RAIDER,))
    again = losses(K2B, theatre=None, hunters=(FORTRESS,), ships_lost=2)

    assert operations_of([sortie, elsewhere, stranger, again], WITH_K2B) == [
        {sortie.id, again.id},
        {stranger.id},
        {elsewhere.id},
    ]


def test_each_loss_and_combat_entry_names_its_theatre_when_known() -> None:
    lost = ref(EntityDomain.SHIP, "3")
    placed = losses(K1, theatre=EARTH)
    earth = replace(placed, attributes=tuple((n, (lost,) if n == "ships" else v) for n, v in placed.attributes))
    fought = combat(K1, 1, UNION, ALIENS)

    [operation] = of_type(built([earth, fought]), "faction.space_operation")

    [entry] = [dict(item.items) for item in operation.attribute("combats")]  # type: ignore[union-attr]
    assert entry["theatre"] == EARTH
    assert [dict(loss.items)["theatre"] for loss in entry["losses"]] == [EARTH]  # type: ignore[union-attr]


# --- faction.colonisation_wave -----------------------------------------------------------------------------------


def test_two_bodies_within_the_window_are_a_wave() -> None:
    stream = [base(K1, IO, first=True), base(K2, EUROPA)]

    [wave] = of_type(built(stream), "faction.colonisation_wave")

    assert wave.attribute("bodies") == (IO, EUROPA)
    assert wave.attribute("hab_count") == 2
    assert wave.attribute("first_of_any_faction") == (True, False)
    assert "Io" in describe_event(wave) and "Europa" in describe_event(wave)


def test_a_wave_lists_its_habs_with_the_record_date_of_their_founding_in_date_order() -> None:
    io_hab, europa_hab = ref(EntityDomain.SPACE_OBJECT, "60"), ref(EntityDomain.SPACE_OBJECT, "61")
    stream = [
        replace(base(K1, IO, number="60"), date="2032-03-01T00:00:00", date_basis=DateBasis.RECORD),
        base(K2, EUROPA, number="61"),
    ]

    [wave] = of_type(built(stream), "faction.colonisation_wave")

    habs = wave.attribute("habs")
    assert isinstance(habs, tuple)
    assert [dict(item.items) for item in habs] == [  # type: ignore[union-attr]
        {"hab": io_hab, "body": IO, "established_on": "2032-03-01T00:00:00"},
        {"hab": europa_hab, "body": EUROPA},
    ]


def test_a_wave_attaches_the_establishment_of_its_habs_not_their_launch() -> None:
    europa_hab = ref(EntityDomain.SPACE_OBJECT, "61")
    stream = [
        base(K1, IO, number="60"),
        base(K2, EUROPA, number="61"),
        make("hab.appeared/space object:61", K1, [europa_hab, UNION], status=EventStatus.OBJECTIVE),
    ]

    [wave] = of_type(built(stream), "faction.colonisation_wave")

    attached = [event_id for event_id in wave.constituents if event_id.startswith("hab.")]
    assert sorted(attached) == [
        f"hab.established/space object:60@{K1}",
        f"hab.established/space object:61@{K2}",
    ]


@pytest.mark.parametrize(("days", "is_open"), [(140, True), (120, False)])
def test_a_wave_is_open_while_the_window_from_its_first_midpoint_reaches_the_last_save(
    days: int, is_open: bool
) -> None:
    # K1's habs stand at its interval's midpoint, 136.5 days before the last save at K2, though K1 is 91 before.
    stream = [base(K1, IO), base(K1, EUROPA)]

    [wave] = of_type(built(stream, plain(K0, K1, K2), colonisation_window_days=days), "faction.colonisation_wave")

    assert wave.open is is_open


def test_a_single_body_or_a_distant_second_is_no_wave() -> None:
    assert of_type(built([base(K1, IO)]), "faction.colonisation_wave") == []
    assert of_type(built([base(K1, IO), base(K4, EUROPA)]), "faction.colonisation_wave") == []


def test_the_wave_window_is_configurable() -> None:
    stream = [base(K1, IO), base(K4, EUROPA)]

    assert len(of_type(built(stream, colonisation_window_days=2000), "faction.colonisation_wave")) == 1


def test_two_waves_starting_in_one_long_interval_get_distinct_ids_and_the_first_keeps_its_own() -> None:
    def on(body: EntityRef, date: str) -> Event:
        return replace(base(K3, body), date=date, date_basis=DateBasis.RECORD)

    callisto = ref(EntityDomain.SPACE_BODY, "4", "Callisto")
    ganymede = ref(EntityDomain.SPACE_BODY, "7", "Ganymede")
    stream = [
        on(IO, "2032-08-01T00:00:00"),
        on(EUROPA, "2032-09-01T00:00:00"),
        on(ganymede, "2034-03-01T00:00:00"),
        on(callisto, "2034-04-01T00:00:00"),
    ]

    waves = of_type(built(stream), "faction.colonisation_wave")

    assert [wave.attribute("bodies") for wave in waves] == [(IO, EUROPA), (ganymede, callisto)]
    assert [wave.id for wave in waves] == [
        f"faction.colonisation_wave/{UNION.entity_id}/Jupiter@{K3}",
        f"faction.colonisation_wave/{UNION.entity_id}/Jupiter/run2@{K3}",
    ]


def test_waves_separate_factions_and_systems_and_ignore_stations() -> None:
    stream = [
        base(K1, IO),
        base(K1, TITAN, region="Saturn"),
        base(K1, EUROPA, ACADEMY),
        make("hab.established/space object:70", K1, [FLEET, UNION, EUROPA], [("faction", UNION), ("body", EUROPA)]),
    ]
    assert not of_type(built(stream), "faction.colonisation_wave")


def test_three_bases_on_a_held_body_form_one_wave() -> None:
    stream = [base(K1, IO, number=str(n), new=False) for n in range(3)]
    assert not of_type(built(stream[:2]), "faction.colonisation_wave")
    assert not of_type(built([*stream[:2], base(K1, EUROPA)]), "faction.colonisation_wave")
    [wave] = of_type(built(stream), "faction.colonisation_wave")
    assert wave.attribute("bodies") == (IO,)
    assert wave.attribute("hab_count") == 3


def test_a_wave_meeting_both_thresholds_counts_each_base_once() -> None:
    stream = [
        base(K1, IO),
        base(K1, EUROPA),
        base(K2, IO, number="70", new=False),
        base(K2, IO, number="71", new=False),
    ]
    [wave] = of_type(built(stream), "faction.colonisation_wave")
    assert wave.attribute("hab_count") == len(stream)
    assert wave.attribute("bodies") == (IO, EUROPA)
    assert set(wave.constituents) == {event.id for event in stream}


def test_settlement_of_the_last_sites_is_public_across_owners() -> None:
    stream = [
        replace(e, attributes=(*e.attributes, ("saturated_sites", 3)), date=date, date_basis=DateBasis.RECORD)
        for e, date in [
            (base(K1, IO), "2032-03-01T00:00:00"),
            (base(K1, IO, ACADEMY, number="74"), "2032-02-01T00:00:00"),
        ]
    ]
    [event] = of_type(built(stream), "body.colonisation_saturation")
    assert event.entities == (IO,)
    assert event.attribute("site_count") == 3
    assert event.start == event.end == stream[0].date
    assert "Io" in describe_event(event)


# --- campaign.first_milestone ------------------------------------------------------------------------------------


def milestone(key: str, holder: EntityRef = UNION, label: str = "FirstWarship") -> Event:
    return make(
        f"campaign.global_milestone_recorded/gv:1/{label}",
        key,
        [ref(EntityDomain.GLOBAL_VALUES, "1"), holder],
        [("milestone", label), ("faction", holder)],
        EventStatus.OBJECTIVE,
        significance=Significance.CAMPAIGN_DEFINING,
    )


@pytest.mark.parametrize("paid", [True, False])
def test_first_base_cites_the_landings_and_prefers_the_charge_date(paid: bool) -> None:
    anchor = milestone(K1, label="FirstBaseOnLuna")
    earth = ref(EntityDomain.SPACE_BODY, "5", "Earth")
    bases = [
        replace(
            make(
                f"hab.established/space object:{key}",
                K1,
                [ref(EntityDomain.SPACE_OBJECT, key), UNION, LUNA],
                [("body", LUNA), ("theatre", earth)],
                date=day,
                date_basis=DateBasis.RECORD,
            ),
            constituents=(anchor.id,),
        )
        for key, day in [("60", "2032-02-09T12:00:00"), ("61", "2032-02-09T08:00:00")]
    ]
    payment = charge(K1, UNION, "Global Milestone", "2032-02-10T00:00:00")
    [first] = of_type(built([anchor, *bases] + ([payment] if paid else [])), "campaign.first_milestone")
    assert (Role.BODY, LUNA) in first.roles and (Role.THEATRE, earth) in first.roles
    assert all(base.id in first.constituents for base in bases)
    assert first.date == first.end == (payment.date if paid else bases[1].date)


def test_a_milestone_is_interval_dated_without_a_charge() -> None:
    [first] = of_type(built([milestone(K1)]), "campaign.first_milestone")

    assert first.date == K1 and first.date_basis is DateBasis.INTERVAL
    assert first.significance is Significance.CAMPAIGN_DEFINING


def test_a_single_candidate_charge_dates_the_milestone() -> None:
    stream = [milestone(K1), charge(K1, UNION, "Global Milestone", "2032-02-10T00:00:00")]

    [first] = of_type(built(stream), "campaign.first_milestone")

    assert first.date == "2032-02-10T00:00:00" and first.date_basis is DateBasis.RECORD
    assert len(first.constituents) == 2


def test_a_charge_shared_with_another_faction_does_not_date_it() -> None:
    stream = [
        milestone(K1),
        charge(K1, UNION, "Global Milestone", "2032-02-10T00:00:00"),
        charge(K1, ACADEMY, "Global Milestone", "2032-02-11T00:00:00"),
    ]

    [first] = of_type(built(stream), "campaign.first_milestone")

    assert first.date == K1 and len(first.constituents) == 1


# --- faction.fleet_buildup ---------------------------------------------------------------------------------------


def test_five_ships_of_one_hull_are_a_buildup_with_corroboration() -> None:
    ships = [ship(K1, number) for number in range(1, 6)]
    stream = [*ships, charge(K1, UNION, "Ship Construction", "2032-02-01T00:00:00")]

    [buildup] = of_type(built(stream), "faction.fleet_buildup")

    assert buildup.attribute("hull") == "Frigate" and buildup.attribute("count") == 5
    assert len(buildup.constituents) == 6
    assert "5 ships" in describe_event(buildup)


def test_fewer_ships_other_hulls_or_unknown_hulls_are_no_buildup() -> None:
    stream = [ship(K1, 1), ship(K1, 2), ship(K1, 3, "Corvette"), ship(K2, 4), ship(K1, 5, None), ship(K1, 6, None)]

    assert of_type(built(stream), "faction.fleet_buildup") == []
    assert len(of_type(built(stream, buildup_min_ships=2), "faction.fleet_buildup")) == 1


# --- technology.milestone ----------------------------------------------------------------------------------------


def completion(name: str) -> Event:
    """A completion as the significance pass ranks it: a technology of its own, a project of ``UNION``."""
    tier = MILESTONE_TEMPLATES[name].significance if name in MILESTONE_TEMPLATES else Significance.MINOR
    if name.startswith("Project_"):
        tier = Significance.TRIVIAL
        return make(
            f"faction.project_completed/faction:15/{name}",
            K1,
            [UNION],
            [("project", name)],
            EventStatus.OBJECTIVE,
            significance=tier,
        )
    return make(
        f"technology.completed/technology:{name}",
        K1,
        [ref(EntityDomain.TECHNOLOGY, name)],
        [("side", "after")],
        significance=tier,
    )


def test_listed_completions_are_milestones_at_their_tier_and_others_are_not() -> None:
    names = ["DeuteriumTritiumFusion", "Project_MalaccaStraitBridge", "PrinciplesofSpaceWarfare", "Project_SpaceTugs"]

    found = of_type(built([completion(name) for name in names]), "technology.milestone")

    assert {str(item.attribute("template")): item.significance for item in found} == {
        "DeuteriumTritiumFusion": Significance.CAMPAIGN_DEFINING,
        "Project_MalaccaStraitBridge": Significance.MAJOR,
        "PrinciplesofSpaceWarfare": Significance.MINOR,
    }
    assert all(
        item.attribute("rationale") == MILESTONE_TEMPLATES[str(item.attribute("template"))].rationale for item in found
    )


def test_only_the_first_faction_to_complete_a_project_makes_a_milestone() -> None:
    later = make(
        "faction.project_completed/faction:17/Project_CivilianFusionReactors",
        K2,
        [ACADEMY],
        [("project", "Project_CivilianFusionReactors")],
        EventStatus.OBJECTIVE,
        significance=Significance.TRIVIAL,
    )

    found = of_type(built([later, completion("Project_CivilianFusionReactors")]), "technology.milestone")

    assert [str(ref.entity_id) for item in found for role, ref in item.roles if role is Role.ACTOR] == ["faction:15"]


def test_factions_completing_one_project_on_the_same_date_make_one_milestone() -> None:
    first = completion("Project_CivilianFusionReactors")
    academy = replace(first, id=first.id.replace("faction:15", "faction:17"), entities=(ACADEMY,))

    once = of_type(built([first, academy]), "technology.milestone")
    reversed_order = of_type(built([academy, first]), "technology.milestone")

    assert len(once) == 1
    assert [item.roles for item in once] == [item.roles for item in reversed_order]


def test_a_project_milestone_names_its_faction_and_a_technology_milestone_has_no_actor() -> None:
    found = of_type(
        built([completion("Project_CivilianFusionReactors"), completion("SpaceNavies")]), "technology.milestone"
    )
    actors = {
        str(item.attribute("template")): [ref for role, ref in item.roles if role is Role.ACTOR] for item in found
    }

    assert actors == {"Project_CivilianFusionReactors": [UNION], "SpaceNavies": []}


# --- All rules ---------------------------------------------------------------------------------------------------


def test_results_do_not_depend_on_stream_order() -> None:
    stream = [
        losses(K1),
        losses(K2),
        base(K1, IO),
        base(K2, EUROPA),
        *(ship(K1, number) for number in range(1, 6)),
        milestone(K1),
    ]
    expected = [item.id for item in built(stream)]
    assert expected
    shuffled = list(stream)
    random.Random(7).shuffle(shuffled)

    assert [item.id for item in built(shuffled)] == expected


def test_every_event_cites_only_stream_events() -> None:
    stream = [losses(K1), base(K1, IO), base(K2, EUROPA), milestone(K1)]
    ids = {item.id for item in stream}

    for item in built(stream):
        assert item.constituents and set(item.constituents) <= ids
