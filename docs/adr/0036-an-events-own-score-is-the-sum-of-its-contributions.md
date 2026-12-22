# An event's own score is the sum of its contributions

An event's level can depend on more than one source of variation. Size moves it through a share
([ADR-0011](0011-significance-is-judged-once-and-scaled-by-share.md)), novelty through its occurrence
([ADR-0031](0031-novelty-lifts-a-kinds-early-occurrences-apart-from-its-share.md)), and place through the body
significance of the theatres it was fought in ([ADR-0034](0034-a-space-campaign-is-held-together-by-theatre-or-ships-and-only-losses-extend-it.md)).
Each was wired on its own, so every new lever meant a field, a scoring step, a table column and a replay step of its
own. One shape now holds them all:

- **A contribution per source.** A contribution is what one source of variation adds to or takes from an event's
  score, in points: its size through the kind's share, its place through the body significance of its theatres,
  its novelty through its occurrence. A kind has at most one for each source. Two fractions that both measure size
  are one judgement, and become one composite measure, as the faction share blends Earth and space. A share keeps
  its meaning, a fraction of a measure; a tier and an occurrence are not shares.
- **One shape for every source.** A contribution names its source, reads an input from the event and turns it into
  points by values its kind declares with a reason. The scoring path, the calibration table and its replay iterate
  over a kind's contributions with no code per source. Size keeps the scaling registry, as kinds share a scaling
  when the same reason holds; a body adjustment and a novelty belong to their kind.
- **Contributions sum.** Each answers its own question, so each value is judged against its own reason. The sum is
  capped at 100.
- **Drops first, floored at minor; then rises.** The drops are summed and held at the bottom of minor, and the rises
  are added after. A tiny outpost destroyed at Saturn, three levels below a major base with a frontier rise of one,
  ends at the bottom of major. The order contributions are declared in never matters.
- **The own score only.** Contributions make the event's own score, and the cited maximum comes after: nothing is
  added on top of it. The maximum stays the only link between events, a wrapper has no contribution of its own, and
  a reading and its constituent that read the same source never count one fact twice.
- **Place moves both ways; novelty only raises.** A body adjustment moves an event by whole levels for the body
  significance of its most significant theatre, and may lower an event whose every theatre is below the tier of the
  kind's ordinary instance, never below minor. The tier of the ordinary instance moves nothing. A novelty never
  lowers, as the base level is the late repeat.
- **The most significant theatre counts.** Where an event names several theatres, the most significant one decides
  its place.
- **A declared reading of place.** A kind reads its place as a share is read: from the event's theatre role holders,
  or from its body attribute resolved to the theatre the body lies in, so an atomic kind can read it too.
- **Trivial is never moved** for where or when it happened: only its size moves an event that starts trivial, and a
  rule that names trivial decides outright.
- **Novelty is read late.** An occurrence is known only over the whole line of a campaign, after an interval is
  scored. So an event keeps its own score apart from its settled one, and the novelty's points go into the own score
  before the cited maximum is taken again.
- **The table records inputs, never outputs.** Each row holds the shares and the occurrence it read and, for a kind
  with a place reading whether or not it declares a body adjustment, the highest tier among its theatres. A
  calibration state can try a body adjustment per type as it tries a novelty. A body adjustment is a value; a place
  reading on a kind without one is code.
- **A contribution ranks and never tells.** The event document records every contribution, its source, input and
  points; the narrator package carries none of them. The theatres stay in the event as facts.

## Considered options

- **The strongest contribution.** It was rejected because a contribution would show only where it beats the others,
  so each would be tuned against its kind's spread of shares.
- **A weighted mix.** It was rejected because nobody can state its weights in game terms.
- **A plain sum floored at the end.** It was rejected because a deep drop would swallow a rise.
- **Contributions on top of the settled score,** as the novelty and the body lift were added. It was rejected
  because a wrapper would gain a judgement of its own, and a reading would count again what its constituent already
  counted.
- **A place counted by how many theatres, or by most of them.** It was rejected because it would rank events by how
  many bodies they list.
- **A field and a scoring step per lever.** It was rejected because no calibration state could try or tune such a
  lever, and each new one repeated the wiring.

## Consequences

A frontier space campaign whose level a cited event decided no longer rises above that event for where it was
fought. A new source of variation is one more contributor, its input one more column of the table.

Tracked in #997.
