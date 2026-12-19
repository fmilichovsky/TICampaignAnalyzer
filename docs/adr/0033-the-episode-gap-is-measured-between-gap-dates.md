# The episode gap is measured between gap dates

An episode, such as a nation's expansion or a faction's space campaign, goes on while its next event comes within
the episode gap of the last. Most events are dated only by the save interval they happened in, so how far apart two
of them are is itself an estimate. It used to be the provable quiet: from the closing save of one event's interval
to the opening save of the next. Two events in consecutive intervals were therefore always 0 days apart, however
rarely the player saved, and one episode chained across years without a save between.

- **Each event stands at its gap date.** An interval-dated event stands at the midpoint of its interval, a
  record-dated event at its record date. The gap is the time from one gap date to the next.
- **A narrative member spans its constituents.** A narrative event grouped into a larger episode, such as a
  federation an expansion holds, counts from the earliest gap date of its constituents to the latest. Its own start
  and end are not used: they are boundaries, not estimates.
- **Every run is measured this way.** A run that can last years measures from the latest gap date of its members
  so far; a bounded run measures from its first member's gap date.
- **The gap date is never stored.** It only decides which events form one episode. No event's dates, and no
  narrative event's start or end, change with it.

## Considered options

- **Provable quiet (the earlier rule).** It never splits what could be one episode, but it merges whatever lies in
  consecutive intervals, so the rarer the saves, the longer the episodes. It was rejected.
- **Closing save to closing save.** It is simple and uses only real save dates, but it counts a whole interval
  against every event, so rare saves split episodes that went on. It was rejected.
- **Interval midpoint.** If events fall evenly inside their intervals, the midpoint gives the expected real gap: it
  leans neither toward merging episodes nor toward splitting them when the player saves rarely. It was chosen.

## Consequences

Episodes over long save intervals split where they used to chain, and the same gap setting means about the same
real time whatever the save cadence. A window that bounds an episode from its first member keeps its length but is
counted from a gap date. Event ordering and run numbering are not decided here. The default episode gap is chosen
from measurements made under this rule.

Tracked in #947.
