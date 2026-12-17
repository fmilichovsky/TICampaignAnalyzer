# Takeover waves group by world area from a curated region table

A takeover wave used to group one faction's routine takeovers by time alone, so one wave mixed continents: a
reader names "the Servants sweep across Africa" where the wave listed thirty nations from five parts of the world.
The save places no nation or region anywhere on the map
([observations](../game-data-notes/higher-level-event-sources.md#world-geography)), so the grouping is reference
data the repository curates:

- **A takeover wave is one faction's takeovers within one world area.** Each area forms its own runs, with the
  same window and the same minimum of nations as before. A takeover in no area's wave stands as a narrative event
  of its own, at its own level.
- **Eight world areas, about a continent each.** Europe; Russia and Central Asia (the former Soviet Union and its
  closest neighbours); the Middle East; Africa; East Asia; South and Southeast Asia and Oceania; North America with
  Central America and the Caribbean; South America. They are coarse enough that a regional move reaches the
  minimum, and fine enough that a group is a story the reader would name.
- **Regions carry the area, and a nation is in the area of its capital at the takeover.** Regions are fixed map
  places, while nations form, break away and merge. A union spanning several areas still has one, and a new or
  modded nation needs no entry of its own.
- **What the table does not know has no area.** A nation without a capital, or with its capital in a region the
  table lacks, joins no wave. Nothing guesses.
- **The event type stays.** A wave carries its area, and no time-only wave remains to be told apart from it.

## Considered options

- **Grouping by adjacency.** The save's adjacency graph needs no table, but its groups are hard to predict (a sea
  splits Iberia from Italy) and have no name for the reader. It was rejected.
- **Reading the game's template files.** Whether they place a nation anywhere is unknown, and reading them would
  make the program depend on a game installation. It was rejected.
- **Keeping the time wave and grouping its nations by area inside it.** It keeps every level as it is, but a
  regional move would never be a narrative event of its own. It was rejected.
- **A remainder wave for the takeovers no area wave takes.** It would group nations no theme joins. It was
  rejected.
- **A federation as the grouping.** Membership changes during a campaign, and a federation usually forms only once
  one faction holds every founder. It was rejected.
- **A world area as a must-tell concern.** A concern is a party an event involves, and a series already checks
  which nations a wave told. It was rejected.

## Consequences

A smaller wave holds a smaller share of power than the time wave it came from, so a regional wave can score lower
than the wave it replaces; its base level and scaling are calibrated against the sample campaigns, not the
grouping loosened. Wave IDs change with the area. Colonisation waves need a grouping of their own and are not
decided here. A region the game redefines needs a table change.

Tracked in #960.
