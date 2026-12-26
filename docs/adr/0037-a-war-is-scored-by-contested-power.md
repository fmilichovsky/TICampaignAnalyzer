# A war is scored by its contested power

A war arc used to scale with the summed power of its two sides (ADR-0011). That sum says how strong the participants
are, not how much the war contests: a coalition of great powers crushing a defenceless nation outranked a war between
equals. A war arc now scales with its contested power.

- **The battle's formula, on nation power.** The weaker side's power share counts in full, and the stronger side's up
  to the multiple of the weaker one that a battle uses (ADR-0011). Neither who attacked nor who won changes it.
- **Power, not military strength.** A nation's power share already holds its strength, beside its economy and
  population, which decide what a long war can draw on.
- **A side of unknown power leaves the war unscaled.** Absent is not zero (ADR-0005), so the war keeps its base level.
- **A scaling of its own.** A share of contested power is far smaller than a sum over both sides, so no reason for a
  share of the one holds for the other.

## Considered options

- **Moving the rise share of the summed power.** It lowers every large war along with the one-sided ones. It was
  rejected.
- **Military strength alone.** The strength estimate jumps with a nation's first nuclear weapon and falls to nothing in
  severe unrest, so a war's level would follow those two. It was rejected.
- **The weaker side's power alone.** It scores a war between equals like one against an opponent twice as strong. The
  battle's formula tells them apart and keeps one idea for both kinds of fighting.
- **Territory changed hands.** It measures the outcome, which the territorial events already tell. It was rejected.

Tracked in #488.
