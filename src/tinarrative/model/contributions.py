"""Contributions: what each source of variation adds to or takes from an event's own score (ADR-0036)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class Source(StrEnum):
    """A source of variation an event's own score has at most one contribution for."""

    SIZE = "size"
    """How large the event is: its share, through its kind's scaling."""
    PLACE = "place"
    """Where it happened: the body significance of its most significant theatre, through its kind's body adjustment."""
    NOVELTY = "novelty"
    """How early it came: its occurrence, through its kind's novelty."""

    @property
    def moves_trivial(self) -> bool:
        """Whether the source moves an event that starts trivial: only its size does, as a trivial event is never moved
        for where or when it happened."""
        return self is Source.SIZE


ContributionInput = float | int | str
"""What a contribution reads from the event: a share, an occurrence or a tier."""


@dataclass(frozen=True)
class Contribution:
    """One source's contribution to an event's own score: the ``input`` it read and the ``points`` its kind's declared
    values turn it into, before the own score's floor and cap."""

    source: Source
    input: ContributionInput
    points: int

    def to_dict(self) -> dict[str, Any]:
        value = float(f"{self.input:.6g}") if isinstance(self.input, float) else self.input
        return {"source": self.source.value, "input": value, "points": self.points}
