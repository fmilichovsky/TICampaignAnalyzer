# An absorption is read from its own evidence

A nation that loses its last region was absorbed: by a unification, which is peaceful, or by an annexation. Before
this decision a unification was read only when the earlier save showed the game's conditions, and an annexation only
when there was a war or an annexation flag. A third of the absorbed nations of a long campaign matched neither
reading. A nation absorbed whole is now read from the evidence of that absorption:

- **A conquest entry is an annexation.** The game logs `LogArmyConquersNation` naming the conquered nation's capital
  region. A conquest entry naming a region the loser lost in the interval is an annexation signal (`conquest_log`)
  for each nation that gained the loser's regions.
- **A merge entry is a unification.** The game logs a merge as a `LogPolicyAdopted` entry naming the absorbing
  nation. One dated exactly at the absorbed nation's last control point loss, which is the moment of the
  absorption, is a medium unification.
- **The holder at the absorption is a weaker unification.** Without a merge entry, the faction that held the
  absorbed nation's last control point when it was lost also holding the absorbing nation's executive, in either
  save, is a low unification. It needs every region to have gone to that one nation.
- **A sign of hostility rules a unification out.** A war between the two, an annexation flag or a conquest entry
  makes the absorption hostile, so neither of the weaker unifications is read.
- **Each such unification is its own reading.** It is one per absorbed nation, beside any reading of the earlier
  save's conditions. One gainer's unifications of an interval are told as one merger.
- **A reading explains only its own transfers.** A gainer's transfers from nations no reading covers can still be
  cessions.
- **No evidence, no reading.** An absorbed nation with no log entry and no holder at the absorption stays unread.
  This holds even when every other case of the same profile was a conquest.

The summary text of a log entry is never read. It names the nation whose armies conquered or each side's war leader,
and neither is always the gainer.

## Considered options

- **A new event kind for an absorption of unknown cause.** It was rejected because the log and the loss records
  explain all but a few of these absorptions. A kind for the rest would tell the reader nothing they could not tell
  from the lost regions.
- **Reading the unexplained ones as conquests from their profile.** In the long campaign, 9 nations with no log
  entry matched a profile that was a conquest in all 42 logged cases, and the dev confirmed they were conquests. It
  was rejected because data we cannot explain is not used
  ([ADR-0023](0023-a-space-loss-counts-only-when-the-save-names-who-destroyed-it.md) holds the same line), and these
  quick conquests are mostly of minor nations.
- **Dropping the earlier save's conditions in favour of the absorption.** It was rejected because the conditions are
  the game's published rule. Where they hold, the unification stays high.

## Consequences

The log is pruned, so an absorption whose entries were pruned reads as less certain or not at all. A gainer can now
have a merger and cessions in one interval. A hostile absorption takes the loser's arsenal as a peaceful one does,
but the nuclear arc does not claim it yet.

Tracked in #849.
