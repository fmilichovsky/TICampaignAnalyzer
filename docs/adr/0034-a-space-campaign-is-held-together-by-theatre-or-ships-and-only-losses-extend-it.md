# A space campaign is held together by theatre or by ships, and only losses extend it

A space campaign used to join any hostile space events between the same two factions within the episode gap, so
fights on opposite sides of the solar system became one story. A campaign is now a targeted operation: fighting in
the same place, or by the same ships moving between places.

- **Still two sides.** A campaign is between one pair of factions. A sweep that hits several factions in one place
  is several campaigns sharing a theatre, not one campaign with many sides; nothing links campaigns transitively.
- **Pair, window, and theatre or ships.** An event extends a campaign only when it is between the same pair, within
  the episode gap (ADR-0033), and either shares a theatre with any member so far or shares a participating ship with
  any member so far. The new tests only narrow what joined before; a theatre or a ship never joins events the gap
  keeps apart.
  A loss that links two campaigns of the same pair, one by theatre and one by ship, joins them into one: the same
  operation was seen from two ends. A loss that places itself by neither joins the pair's one campaign whose span
  it falls within the gap of, and is left out where there are several or none.
- **A theatre is a planet with its moons.** It takes in the Lagrange points between them and the planet's L1 and L2
  with the Sun. Any other body, and each Sun–planet L3, L4 and L5, is a theatre of its own. The Sun is never one:
  a position at the Sun is a fleet in transfer, and counting it would join every transfer orbit.
- **Ships, not fleets.** Fleets merge and split, and a merged fleet's ID vanishes, so continuity is by the ships that
  fought: the destroyer's ships that credit the kill, and the victim's ships that survive the loss. Either side's
  ships link, as a campaign has no attacker or defender.
- **A ship loss is placed where both sides were.** Its theatre is the one theatre both sides' fleets were in at
  either save. A fleet's base is not where it fought: a faction intercepting from one fortress would otherwise tie
  every intercept to it.
- **Or where the victim was going.** Where that finds no one theatre, the victim's lost-ship fleet also counts the
  theatre its trajectory ended at in the earlier save, even when it was destroyed short of that orbit: fleets are
  often intercepted just before they reach it. A fleet in transfer is at the Sun at both saves, so without this the
  probes the aliens destroy on arrival at Jupiter would be placed nowhere. Where this still finds none, or several,
  the loss has no theatre and links through its ships only.
- **Only losses start or extend a campaign.** The combat log names no ship and no place. Most logged combats share
  an interval with other combats of the same pair, so a loss cannot be pinned to one combat. A combat belongs to a
  campaign only when exactly one campaign of its pair covers its interval. Otherwise it is in none, and is not told.
  It never moves a campaign's span. Two factions that only fought combats nobody lost anything in have no campaign.

## Considered options

- **More than two sides.** One aggressor against everyone it hit in one place would read as one sweep, but any
  rule that lets a third faction in also lets campaigns chain through shared enemies. It was rejected.
- **Matching against the latest member only, or the first.** The latest lets a campaign drift from place to place
  without ships to carry it; the first forbids a fleet's sweep. Any member was chosen.
- **Fleet IDs as the link.** Simpler, but a merge breaks the chain. It was rejected.
- **A fleet's position at the earlier save as the loss's place.** It ties sorties to their base. It was rejected.
- **Placing combats by their ships' design names.** Design names are chosen by the player and shared by a whole
  class, so the match is unmeasured. It was set aside, not rejected.
- **Combats with no evidence falling back to the old test.** It restores the wide net for most combats. It was
  rejected.

## Consequences

Campaigns get smaller and more numerous, so the kind's base level and scaling are recalibrated against the sample
campaigns. A losses event is one per theatre, so one interval's fighting in two places is two events. Combats in an
ambiguous interval drop out of the narration and stay atomic events.

Tracked in #908.
