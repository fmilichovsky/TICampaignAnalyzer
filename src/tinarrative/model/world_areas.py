"""The world areas a takeover wave groups by (ADR-0032); the region table is ``narrative.world_areas``."""

from __future__ import annotations

from enum import StrEnum


class WorldArea(StrEnum):
    """The value is the stable key an event carries; ``label`` is the name a sentence uses."""

    EUROPE = "europe"
    RUSSIA_CENTRAL_ASIA = "russia_central_asia"
    MIDDLE_EAST = "middle_east"
    AFRICA = "africa"
    EAST_ASIA = "east_asia"
    SOUTH_SOUTHEAST_ASIA_OCEANIA = "south_southeast_asia_oceania"
    NORTH_AMERICA = "north_america"
    SOUTH_AMERICA = "south_america"

    @property
    def label(self) -> str:
        return _LABELS[self]


_LABELS = {
    WorldArea.EUROPE: "Europe",
    WorldArea.RUSSIA_CENTRAL_ASIA: "Russia and Central Asia",
    WorldArea.MIDDLE_EAST: "the Middle East",
    WorldArea.AFRICA: "Africa",
    WorldArea.EAST_ASIA: "East Asia",
    WorldArea.SOUTH_SOUTHEAST_ASIA_OCEANIA: "South and Southeast Asia and Oceania",
    WorldArea.NORTH_AMERICA: "North America",
    WorldArea.SOUTH_AMERICA: "South America",
}
