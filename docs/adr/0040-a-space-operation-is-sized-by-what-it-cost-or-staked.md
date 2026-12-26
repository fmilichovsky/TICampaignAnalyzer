# A space operation is sized by what it cost or staked

A space operation used to scale with its losses alone. A save does not always record what a battle cost, and a base can
fall after the fleet guarding it was beaten, so a decisive fight could count for no more than two lost outposts. Its
level then came from the battle it cited, and a constituent outranked its reading. An operation now scales with the
larger of its losses and its largest battle's stake.

- **The stake is the smaller side's fleet.** It is what the battle could cost at most in an even fight, so it is in the
  unit of a loss and one rise share holds for both. A fleet that is wiped out loses what it staked.
- **Over the human total.** Losses are already read over what humanity has in space, and the stake is read over the
  same ships.
- **The larger of the two, never the sum.** The ships a battle destroyed were staked in it, so a sum would count them
  twice.
- **The largest battle, not all of them.** The same fleet fights again and again in one theatre, and adding its battles
  up would count it each time.
- **A battle of unknown mass stakes nothing.** Absent is not zero (ADR-0005), so the operation keeps its losses.

## Considered options

- **Contested mass, as a battle uses.** It counts both sides, so a fleet that is wiped out would score up to three times
  its own loss, and no one rise share would hold for both readings. A war rejects the weaker side alone (ADR-0037)
  because it is compared only with other wars; an operation compares a battle with a loss.
- **The world's ships as the total.** It counts alien ships twice, so the same fleet would weigh less when staked than
  when lost. It was rejected.
- **Leaving the level to the cited battle.** It makes the operation's level follow the battle's scaling, which was
  reasoned for a battle. It was rejected.
- **A lower rise share.** It raises the loss of a single hab along with the decisive battle. It was rejected.

Tracked in #1113.
