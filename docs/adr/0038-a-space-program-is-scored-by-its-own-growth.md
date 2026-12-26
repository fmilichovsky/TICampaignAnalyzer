# A space program is scored by its own growth

A growing space program used to rise only when its nation entered the top places by boost or mission control. That
missed the nations already there: a power that tripled its mission control stayed minor, while a small nation that
crossed the boundary rose. A space program growth now scales with what the nation added itself, as a share of the
world's.

- **Own growth.** What the regions a nation gained held before is left out, as it is where the event is built
  (ADR-0029): a conquest or a unification is told by its own event.
- **One composite measure.** Boost and mission control both measure how large a space program is, and two fractions of
  size are one judgement (ADR-0036). The share is their mean, as a faction's space share is the mean of its habs and
  fleets.
- **The world's total after the growth.** The nation's own addition is part of it, so a share never exceeds one, even
  from a near-empty world.
- **A metric that did not grow adds nothing.** Growth in both outranks the same growth in one.

## Considered options

- **The share held before.** It rates who the nation is, not what it did: a leading power's small step outranks a
  rising power's leap. It was rejected.
- **The share held after.** It counts absorbed regions, so a nation that gained a launch site by war reads as one that
  built it. It was rejected.
- **The higher of a boost share and a mission control share.** Each would show only where it beats the other, so the
  two would be tuned against each other. It was rejected.
- **Entry into the top places.** `world.ranking_changed` tells it already. It was rejected.

Tracked in #361.
