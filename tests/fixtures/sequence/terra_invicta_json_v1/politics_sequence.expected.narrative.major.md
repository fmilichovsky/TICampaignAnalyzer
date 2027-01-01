# Save sequence

## Campaign

- key: `fixture-resistance`
- player faction: Fixture Resistance
- scenario: `FixtureMaster/FixtureScenario`
- real-world start: unknown

Grouped by matching human faction, faction name and scenario; no real-world start was found.

## Saves

1. `2032-01-01T00:00:00`: `politics_before.json`
2. `2032-04-01T00:00:00`: `politics_after.json`
3. `2032-07-01T00:00:00`: `politics_reverted.json`

3 saves given; ordered by serialized game time.

## Narrative

Aggregated from the events of every interval below.

### 2032

- `2032-01-01T00:00:00` to `2032-04-01T00:00:00`: Fixture Westland (nation:25) claimed regions of Fixture Northland (nation:20) (objective, confidence `high`, significance `major`)
  - roles: actor: Fixture Westland (nation:25); target: Fixture Northland (nation:20)
  - from `nation.claims_changed/nation:25@2032-04-01T00:00:00`
- `2032-01-01T00:00:00` to `2032-04-01T00:00:00`: Fixture Southland (nation:21) lost its last territory: Fixture Northland (nation:20) annexed Fixture South (region:42) (inferred, confidence `medium`, significance `campaign_defining`)
  - roles: actor: Fixture Northland (nation:20); target: Fixture Southland (nation:21); location: Fixture South (region:42)
  - attributes: region_count: `1`
  - from `nation.annexation/nation:20/nation:21@2032-04-01T00:00:00`
- `2032-04-01T00:00:00` to `2032-07-01T00:00:00`: Fixture Northland (nation:20) ceded 1 region to Fixture Southland (nation:21) (inferred, confidence `low`, significance `campaign_defining`)
  - roles: actor: Fixture Northland (nation:20); beneficiary: Fixture Southland (nation:21); location: Fixture South (region:42)
  - attributes: region_count: `1`
  - from `nation.territory_gained/nation:21@2032-07-01T00:00:00`
  - from `nation.territory_lost/nation:20@2032-07-01T00:00:00`
- `2032-04-01T00:00:00` to `2032-07-01T00:00:00` (open): Fixture Southland (nation:21) entered the top 10 by GDP (objective, confidence `high`, significance `major`)
  - roles: beneficiary: Fixture Southland (nation:21)
  - from `nation.rank_changed/nation:21/GDP@2032-07-01T00:00:00`

2 narrative events below major significance omitted.

## Intervals

- `2032-01-01T00:00:00` to `2032-04-01T00:00:00`: nothing listed (33 state changes; 27 events omitted with --constituents none)
- `2032-04-01T00:00:00` to `2032-07-01T00:00:00`: nothing listed (10 state changes; 7 events omitted with --constituents none)
