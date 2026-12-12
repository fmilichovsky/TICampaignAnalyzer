"""A region's nuclear detonation count changing, with the region's nation at both ends."""

from tests.analyzers.support import AFTER, BEFORE, analyze, nation_ref, snapshot, state
from tinarrative.analyzers.military import DetonationAnalyzer
from tinarrative.kinds import describe_event
from tinarrative.kinds.military import NUCLEAR_DETONATIONS_CHANGED
from tinarrative.model.entities import EntityDomain, EntityRef
from tinarrative.model.events import SourceRole
from tinarrative.model.snapshot import EntityState

ANALYZER = DetonationAnalyzer()
NORTH, SOUTH = nation_ref("20"), nation_ref("21")


def region(key: str, save: str, owner: object, detonations: object) -> EntityState:
    return state(EntityDomain.REGION, key, save, nation=owner, nuclearDetonations=detonations)  # type: ignore[arg-type]


def nations(save: str) -> tuple[EntityState, ...]:
    return (state(EntityDomain.NATION, "20", save), state(EntityDomain.NATION, "21", save))


def test_a_rising_count_names_the_region_and_its_nation_at_both_ends() -> None:
    before = snapshot(BEFORE, *nations(BEFORE), region("40", BEFORE, NORTH, 0))
    after = snapshot(AFTER, *nations(AFTER), region("40", AFTER, SOUTH, 2))

    (event,) = analyze(ANALYZER, before, after)

    assert event.event_type == NUCLEAR_DETONATIONS_CHANGED.event_type
    attributes = dict(event.attributes)
    assert (attributes["before"], attributes["after"]) == (0, 2)
    owners = (attributes["nation_before"], attributes["nation_after"])
    assert [owner.entity_id for owner in owners if isinstance(owner, EntityRef)] == [NORTH.entity_id, SOUTH.entity_id]
    assert event.entities[0].entity_id.domain is EntityDomain.REGION
    assert [source.role for source in event.sources] == [SourceRole.PRIMARY]
    assert "nuclear detonations: 0 -> 2" in describe_event(event)


def test_an_unchanged_count_emits_nothing() -> None:
    before = snapshot(BEFORE, *nations(BEFORE), region("40", BEFORE, NORTH, 1))
    after = snapshot(AFTER, *nations(AFTER), region("40", AFTER, SOUTH, 1))

    assert analyze(ANALYZER, before, after) == []
