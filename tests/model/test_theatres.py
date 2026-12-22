"""Theatres from a synthetic body hierarchy: Sol, planets, moons, an asteroid and Lagrange points of each class."""

from __future__ import annotations

from dataclasses import replace

import pytest

from tests.analyzers.support import BEFORE, snapshot, state
from tinarrative.model.entities import EntityDomain, EntityRef
from tinarrative.model.snapshot import EntityState
from tinarrative.model.theatres import Theatres
from tinarrative.model.values import Unknown
from tinarrative.narrative.shares import theatre_places

BODY = EntityDomain.SPACE_BODY
POINT = EntityDomain.SPACE_OBJECT
POINT_TYPE = "TILagrangePointState"

BODIES = {"1": None, "2": "1", "3": "2", "4": "1", "5": "1", "6": "4"}
"""Sol (1); Earth (2) and its moon (3); Jupiter (4) and its moon (6); an asteroid (5)."""

POINTS = {
    "10": ("EarthLunaL1", "2", "3"),
    "11": ("EarthLunaL4", "2", "3"),
    "12": ("SunEarthL1", "1", "2"),
    "13": ("SunEarthL2", "1", "2"),
    "14": ("SunJupiterL3", "1", "4"),
    "15": ("SunJupiterL4", "1", "4"),
    "16": ("SunJupiterL5", "1", "4"),
    "17": ("JupiterEuropaL5", "4", "6"),
}
"""Template name, primary body and secondary body of each Lagrange point."""


def body_ref(key: str) -> EntityRef:
    return state(BODY, key, BEFORE).ref


def point_ref(key: str) -> EntityRef:
    return point(key).ref


def point(key: str) -> EntityState:
    template, primary, secondary = POINTS[key]
    fields = {"templateName": template, "barycenter": body_ref(primary), "secondaryObject": body_ref(secondary)}
    return state(POINT, key, BEFORE, POINT_TYPE, **fields)


def theatres() -> Theatres:
    bodies = [
        state(BODY, key, BEFORE, barycenter=body_ref(parent) if parent is not None else None)
        for key, parent in BODIES.items()
    ]
    return Theatres(snapshot(BEFORE, *bodies, *(point(key) for key in POINTS)))


@pytest.mark.parametrize(
    ("place", "anchor"),
    [
        pytest.param("2", "2", id="a planet anchors its own theatre"),
        pytest.param("3", "2", id="a moon is in its planet's theatre"),
        pytest.param("6", "4", id="another planet's moon is in that planet's theatre"),
        pytest.param("5", "5", id="an asteroid is a theatre of its own"),
    ],
)
def test_a_body_is_in_the_theatre_of_the_planet_it_orbits_or_its_own(place: str, anchor: str) -> None:
    assert theatres().of(body_ref(place)) == body_ref(anchor)


def test_sol_is_never_a_theatre() -> None:
    assert theatres().of(body_ref("1")) is None


@pytest.mark.parametrize(
    ("place", "anchor"),
    [
        pytest.param("10", "2", id="planet-moon L1"),
        pytest.param("11", "2", id="planet-moon L4"),
        pytest.param("17", "4", id="another planet-moon L5"),
        pytest.param("12", "2", id="Sun-planet L1"),
        pytest.param("13", "2", id="Sun-planet L2"),
    ],
)
def test_a_lagrange_point_near_a_planet_is_in_the_planets_theatre(place: str, anchor: str) -> None:
    assert theatres().of(point_ref(place)) == body_ref(anchor)


@pytest.mark.parametrize("place", ["14", "15", "16"])
def test_a_sun_planet_l3_l4_or_l5_is_a_theatre_of_its_own_named_after_the_point(place: str) -> None:
    found = theatres().of(point_ref(place))

    assert found == point_ref(place)
    assert found is not None and found.name == point_ref(place).name


def test_a_place_the_save_does_not_place_gives_no_theatre() -> None:
    orphan = state(BODY, "7", BEFORE, barycenter=Unknown())
    unnamed = replace(point("15"), fields=(("barycenter", body_ref("1")), ("secondaryObject", body_ref("4"))))
    found = Theatres(snapshot(BEFORE, state(BODY, "1", BEFORE, barycenter=None), orphan, unnamed))

    assert found.of(orphan.ref) is None
    assert found.of(unnamed.ref) is None
    assert found.of(body_ref("99")) is None
    assert found.of("not a place") is None


def test_the_save_shares_place_each_body_and_point_in_the_theatre_it_lies_in() -> None:
    bodies = [
        state(BODY, key, BEFORE, barycenter=body_ref(parent) if parent is not None else None)
        for key, parent in BODIES.items()
    ]
    save = snapshot(BEFORE, *bodies, *(point(key) for key in POINTS))
    found = Theatres(save)
    expected = {
        ref.entity_id: theatre.entity_id
        for ref in (*(body.ref for body in bodies), *(point_ref(key) for key in POINTS))
        if (theatre := found.of(ref)) is not None
    }
    assert theatre_places(save) == expected and body_ref("1").entity_id not in expected
