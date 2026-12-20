"""Theatres (ADR-0034): the stretch of space around one anchor, derived from one save's body hierarchy."""

from __future__ import annotations

import re

from .entities import EntityId, EntityRef
from .snapshot import EntityState, SaveSnapshot
from .values import Observed

LAGRANGE_NUMBER = re.compile(r"L([1-5])$")
"""A Lagrange point's ``templateName`` ends in its L-number (``EarthLunaL3``, ``SunJupiterL4``)."""
NEAR_PLANET = frozenset({1, 2})
"""The Sun–planet points that lie by the planet; the others are theatres of their own."""


class Theatres:
    """The theatre of each space body and Lagrange point of one save, as its anchor's reference."""

    def __init__(self, snapshot: SaveSnapshot) -> None:
        self._bodies = {state.ref.entity_id: state for state in snapshot.space_bodies}
        self._points = {state.ref.entity_id: state for state in snapshot.lagrange_points}

    def of(self, place: Observed) -> EntityRef | None:
        """The theatre of a body or Lagrange point; ``None`` at Sol, for any other place and where the save is
        unclear."""
        if not isinstance(place, EntityRef):
            return None
        point = self._points.get(place.entity_id)
        if point is not None:
            return self._of_point(point)
        return self._of_body(place.entity_id)

    def _of_body(self, body_id: EntityId) -> EntityRef | None:
        seen: set[EntityId] = set()
        body = self._bodies.get(body_id)
        while body is not None and body.ref.entity_id not in seen:
            seen.add(body.ref.entity_id)
            parent = body.get("barycenter")
            if parent is None:
                return None  # Sol
            if not isinstance(parent, EntityRef):
                return None
            parent_state = self._bodies.get(parent.entity_id)
            if parent_state is not None and parent_state.get("barycenter") is None:
                return body.ref
            body = parent_state
        return None

    def _of_point(self, point: EntityState) -> EntityRef | None:
        primary, secondary = point.get("barycenter"), point.get("secondaryObject")
        if not isinstance(primary, EntityRef) or not isinstance(secondary, EntityRef):
            return None
        primary_state = self._bodies.get(primary.entity_id)
        if primary_state is None:
            return None
        if primary_state.get("barycenter") is not None:
            return self._of_body(primary.entity_id)  # a planet–moon point
        template = point.get("templateName")
        match = LAGRANGE_NUMBER.search(template) if isinstance(template, str) else None
        if match is None:
            return None
        return self._of_body(secondary.entity_id) if int(match.group(1)) in NEAR_PLANET else point.ref
