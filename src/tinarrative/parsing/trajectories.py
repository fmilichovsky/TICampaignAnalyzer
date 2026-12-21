"""A fleet's destination, read from the last segment of its ``trajectory``.

The trajectory itself is not normalized: only the barycenter its last segment is centred on reaches the model. A
fleet in transit is centred on Sol until it enters its destination's sphere of influence, and its plan ends there.
"""

from __future__ import annotations

from typing import Any

from ..model.values import Observed, Unknown, UnknownReason, freeze
from .fields import FLEET_DESTINATION_TARGET
from .references import ReferenceIndex
from .unknowns import UnknownCollector

FLEET_STATE_TYPE = "TISpaceFleetState"
TRAJECTORY_FIELD = "trajectory"
SEGMENTS = "segments"
"""``field_shape`` detail for a trajectory that is not an object holding a list of segment objects."""


def fleet_destination(fleet: dict[str, Any], index: ReferenceIndex, collector: UnknownCollector) -> Observed:
    """The barycenter of the fleet's last trajectory segment; ``None`` without a trajectory or segments, as an
    unlaunched plan has none."""
    if TRAJECTORY_FIELD not in fleet:
        return Unknown()
    trajectory = fleet[TRAJECTORY_FIELD]
    if trajectory is None:
        return None
    segments = trajectory.get("Segments", []) if isinstance(trajectory, dict) else None
    if not isinstance(segments, list) or not all(isinstance(segment, dict) for segment in segments):
        collector.field_shape(FLEET_STATE_TYPE, TRAJECTORY_FIELD, SEGMENTS, trajectory)
        return Unknown(UnknownReason.UNPARSEABLE, freeze(trajectory))
    if not segments:
        return None
    return index.resolve(segments[-1].get("barycenter"), FLEET_DESTINATION_TARGET)
