"""An event's own score: its base level moved by the sum of its contributions (ADR-0036).

The scoring path, the calibration table and its replay all score by ``own_score``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from ..model.body_significance import BodySignificance
from ..model.contributions import Source
from ..model.events import SCORE_MAX, Significance
from .scalings import LEVEL_POINTS, floor

__all__ = ["TIERS", "body_points", "counted", "highest_tier", "kept_own", "own_score", "raised"]

TIERS: tuple[BodySignificance, ...] = tuple(BodySignificance)
"""The tiers, least significant first."""


def counted(start: int, sources: Iterable[Source]) -> list[Source]:
    """The ``sources`` whose contribution moves an own score that starts at ``start``: all of them, but only the size
    of a trivial start."""
    trivial = Significance.of(start) is Significance.TRIVIAL
    return [source for source in sources if source.moves_trivial or not trivial]


def own_score(start: int, contributions: Iterable[tuple[Source, int]]) -> int:
    """``start`` moved by its contributions' points: the drops summed and held at the ``floor``, then the rises
    added, never past 100. A trivial start is moved by its size alone, so the order the contributions come in never
    matters."""
    trivial = Significance.of(start) is Significance.TRIVIAL
    drops = rises = 0
    for source, points in contributions:
        if trivial and not source.moves_trivial:
            continue
        if points < 0:
            drops += points
        else:
            rises += points
    return min(SCORE_MAX, max(floor(start), start + drops) + rises)


def raised(own: int, source: Source, points: int) -> int:
    """``own`` with the rise of a contribution read after it was made, as ``own_score`` would have added it: the
    rises come after the floor, so one read late adds the same."""
    if points < 0:
        raise ValueError(f"a contribution of {source} read after the own score only raises, not by {points}")
    if Significance.of(own) is Significance.TRIVIAL and not source.moves_trivial:
        return own
    return min(SCORE_MAX, own + points)


def kept_own(own: int, score: int) -> int | None:
    """``own`` where the cited events raised ``score`` above it, as ``Event.own`` holds it, else ``None``."""
    return own if own < score else None


def body_points(levels: Mapping[str, int], tier: str) -> int:
    """The points a body adjustment of ``levels`` moves an event by whose most significant theatre is of ``tier``; a
    tier is its ``BodySignificance`` value."""
    return levels.get(tier, 0) * LEVEL_POINTS


def highest_tier(tiers: Iterable[BodySignificance]) -> BodySignificance | None:
    """The most significant of ``tiers``; ``None`` for none."""
    return max(tiers, key=TIERS.index, default=None)
