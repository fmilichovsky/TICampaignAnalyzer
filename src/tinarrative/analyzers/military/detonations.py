"""A region's ``nuclearDetonations`` count changing, with the region's nation in either save; who launched is the
narrative stage's reading."""

from __future__ import annotations

from ...kinds.military import NUCLEAR_DETONATIONS_CHANGED
from ...model.changes import StateDiff
from ...model.entities import EntityDomain
from ...model.events import Event
from ...model.snapshot import SaveSnapshot
from ..common import EventBuilder, Lookup, Side, value_transition_event
from ..politics.nation_population import DETONATIONS


class DetonationAnalyzer:
    def analyze(self, before: SaveSnapshot, after: SaveSnapshot, diff: StateDiff) -> list[Event]:
        lookup = Lookup(before, after)
        build = EventBuilder(before, after, lookup)
        events: list[Event] = []
        for change in diff.index.fields(EntityDomain.REGION, DETONATIONS):
            if change.entity_id is None:
                continue
            earlier, later = (lookup.ref_field(change.entity_id, "nation", side) for side in (Side.BEFORE, Side.AFTER))
            moved = earlier is not None and (later is None or later.entity_id != earlier.entity_id)
            event = value_transition_event(
                NUCLEAR_DETONATIONS_CHANGED,
                change,
                lookup,
                build,
                context=(later, earlier if moved else None),
                attributes=(("nation_before", earlier), ("nation_after", later)),
            )
            if event is not None:
                events.append(event)
        return events
