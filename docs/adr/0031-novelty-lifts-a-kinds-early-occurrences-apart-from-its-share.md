# Novelty lifts a kind's early occurrences, apart from its share

The first occurrence of something matters more to a campaign history than the tenth: the first megafauna on Earth,
the first battle in space. Significance ([ADR-0011](0011-significance-is-judged-once-and-scaled-by-share.md)) knew
size, through a share, and cause, through a context rule, and gave every instance of a kind the same start. Novelty
is the third lever:

- **A lever of its own.** A kind declares its novelty beside its base level, with a reason of its own. A kind's
  share, scaling and context rule are judged as before, and a kind without a novelty is never lifted.
- **Only a lift.** The base level stays the level of the kind's ordinary instance, which is a late repeat. A novelty
  never lowers an event. Where the repeats should rest lower, the base level moves.
- **One level at the first, falling evenly.** The first occurrence rises one level and each repeat an even step
  less, until the novelty has lasted and an event scores as any other of its kind. A kind declares one number: how
  many occurrences its novelty lasts. Its reason says, in game terms, how many times the thing stays news.
- **Into the own score.** The lift is added to the event's own score beside its share, before the highest score it
  cites is taken again, and never on top of that cited score
  ([ADR-0036](0036-an-events-own-score-is-the-sum-of-its-contributions.md)). A share orders a kind's events by size
  and a novelty raises the early ones, so neither is tuned against the other. A first that is also large can rise
  two levels, for its size and its novelty together. No first is campaign-defining by rule.
- **One count per kind, by occurrence alone.** An occurrence is counted over the whole line of a campaign, not per
  faction, nation or body. Time since the first never restores a novelty, so an event's lift depends only on what
  came before it.
- **The history's own order.** Events that no date tells apart take the order the campaign's history holds them
  in. The pick between them states nothing false, because a novelty only ranks.
- **A trivial event is no occurrence.** Trivial is a role: an event that is only evidence is neither counted nor
  lifted, so it cannot use up a kind's first.
- **Lifted before anything reads it.** An event is lifted once every event of its kind exists and before any
  narrative rule cites it or admits it as a member. Nothing is scored a second time, and an interval is still
  analysed without the campaign around it
  ([ADR-0012](0012-saves-are-ordered-by-game-time-and-analysed-per-interval.md)).
- **A novelty ranks and never tells.** It creates no event and no attribute, and the narrator is not told an
  occurrence. A first that is a fact of its own, such as a campaign milestone or a faction's first presence on a
  body, stays a kind of its own and declares no novelty.
- **A novelty is a value.** Every event's occurrence is known whether or not its kind declares a novelty, so a
  calibration state can try one on any event type before any code changes.

## Considered options

- **A context rule.** It was rejected because a context rule reads only the event itself, and an interval is scored
  without the campaign before it.
- **A share of occurrences.** It was rejected because an occurrence is not a fraction of a world total, and it would
  tie novelty to measures and scalings.
- **More kinds for curated firsts.** It was rejected because each first needs a kind and a rule, and the repeats
  never fade.
- **A registry of named novelties, as scalings have.** It was rejected because the count is per kind, so two kinds
  have nothing to share.
- **The stronger of the share and the novelty.** It was rejected because a lift would show only where it beats the
  share's move, so each novelty would be tuned against its kind's spread of shares.
- **Repeats sinking below the base level.** It was rejected because the base would then be the first's level, not
  the ordinary instance's.
- **A lift of several levels.** It was rejected because one level leaves a kind a single number to judge, and a
  large first already rises further through its share.
- **A fade even in log occurrence, or a full lift for the first few.** The first was rejected because levels matter
  more than exact scores, and an even step is easier to state in game terms. The second was rejected because the
  first would no longer outrank the second.
- **Fading with time.** It was rejected because the world gets used to a thing by seeing it again, not by waiting.
- **A count per faction, nation or body.** It was rejected because no must-tell list holds such a first, and a first
  presence on a body is already a kind of its own.
- **A shared place for events no date tells apart.** It was rejected because the number of lifted events would grow
  as saves get sparser.
- **Lifting after aggregation.** It was rejected because a rule that admits members by level would have judged an
  event before its lift.
- **Counting trivial events.** It was rejected because events kept only as evidence, such as a staked hab site,
  would take the first place from the event a history tells.

## Consequences

The first has the highest score among its repeats only between events of equal share: a later decisive battle may
outrank the first skirmish. A kind that gains a novelty has its base level judged again, since the base now stands
for a late repeat. The calibration table holds each occurrence as the code scores it, so a calibration state that
moves events into or out of trivial keeps that count and its lifts are approximate.

Tracked in #569.
