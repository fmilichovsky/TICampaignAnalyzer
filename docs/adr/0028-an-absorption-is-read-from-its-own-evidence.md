# An absorption is read from its own evidence

A nation that loses its last region was absorbed, either peacefully by a unification or by an annexation. Before
this decision, a unification was read only when the earlier save showed the game's published conditions, and an
annexation only when there was a war or an annexation flag. Many absorbed nations matched neither and were told as
cessions, or not at all ([observations](../game-data-notes/higher-level-event-sources.md)). A nation absorbed whole
is now also read from the evidence the absorption itself leaves:

- **The game's conquest log entry is evidence of an annexation.**
- **The game's merge log entry, or the faction that held the absorbed nation's last control point at the
  absorption, is evidence of a unification.** Both are weaker than the published conditions in the earlier save,
  so such a unification reads at a lower confidence. The holder alone is the weakest evidence and needs the whole
  nation to have gone to one gainer.
- **A sign of hostility rules a unification out.** A war, an annexation flag or a conquest entry makes the
  absorption hostile.
- **Each absorbed nation gets its own reading**, and one gainer's absorptions in one interval are told as one
  merger.
- **A reading explains only the transfers between its own nations.** A gainer's other transfers in that interval
  can still be cessions.
- **No evidence, no reading.** An absorbed nation that the save gives no evidence for stays unread. This holds even
  when every comparable case with evidence was a conquest.

The free text of a log entry is never read. The nations it names follow who sent the armies and who leads each side
of a war, not who gained the territory.

## Considered options

- **A new event kind for an absorption of unknown cause.** It was rejected because the log and the loss records
  explain nearly every absorption. A kind for the rest would tell the reader nothing the lost regions do not.
- **Reading the unexplained absorptions as conquests from their profile.** It was rejected because data we cannot
  explain is not used, the same line ADR-0023 holds. These quick conquests are mostly of minor nations.
- **Replacing the earlier save's conditions with the absorption's evidence.** It was rejected because the conditions
  are the game's published rule. Where they hold, they stay the strongest reading.

## Consequences

The log is pruned, so an absorption whose entries were pruned reads as less certain, or not at all. A gainer can now
have a merger and cessions in the same interval. A hostile absorption can take the loser's arsenal just as a
peaceful one does, but that is not decided here.

Tracked in #849.
