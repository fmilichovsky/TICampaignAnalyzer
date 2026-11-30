# A chapter carries only what it tells

A long campaign does not fit one model request, so it is cut into chapters, each its own request. This replaces
[ADR-0015](0015-chapters-are-independent-requests.md). ADR-0015 cut chapters at calendar periods, and it re-sent
every earlier development that was still running in full. A development that ran for most of the campaign was
therefore paid for again in every later chapter, at its whole length. Filing such developments by their end piled
them into the final chapter instead. Either way, one chapter could need more than any budget, even though it told
little that was new.

- **Chapters follow what they tell, not the calendar.** A chapter is a run of whole intervals. A plan uses the fewest
  chapters that fit both the input budget and the output budget
  ([ADR-0021](0021-chapter-length-follows-narrative-weight-within-an-output-budget.md)). Its cuts fall at saves,
  placed so the chapters' requests are as even as possible. Calendar periods play no part in planning; how the
  prose is sectioned is the prompt's concern.
- **A development is filed where it starts.** Every narrative event belongs to the chapter holding the interval in
  which it starts.
- **A chapter carries only what it is expected to tell.** An earlier development continues in a chapter only when
  something of it happens there. The chapter carries it as already told: its identity, its dates and its roles,
  plus its constituents inside the chapter's span. An earlier development that is still open but has nothing in the
  chapter appears only in the capped digest of earlier chapters.
- **No chapter sees past its own span.** The chapter an episode starts in also gets only its own part of it.
  Attributes that summarise the whole span, such as a statistic's first and last value, reach only the chapter
  where the episode ends.
- **Kept from ADR-0015.** Continuity comes from the package, never from earlier prose. So chapters can be re-run,
  resumed, reused or sent in parallel. A plan comes from a local, deterministic estimate of request size, never a
  provider's token count.
- **Over budget, facts are never dropped silently.** The reduction order changes:
  1. split at saves;
  2. drop the atomic stream, only for a single interval that does not fit with it;
  3. stop before sending and report the budget needed.

  Narrative events are never dropped, and the significance cut is never raised behind the user's back.

A chapter's view of a development is a selection from the package entry it is drawn from. It keeps that entry's ID
and never adds to it, so an ID still means the same event everywhere. The full entry stays in the narrator package.

## Considered options

- **Continuing developments sent in full, as ADR-0015 had them.** It was rejected because a long development's cost
  then grows with the campaign, not with the chapter.
- **Long developments filed by their end.** It was rejected because every development still open at the last save
  then lands in the final chapter. It would also be told under the period it was last seen in, not the one it began
  in.
- **No continuity for developments from earlier chapters.** It was rejected because the chapter's own part of an
  earlier development would then reach no chapter, and the model would introduce it again as new.
- **Chapter views without roles.** It was rejected because the model would then have to piece together who a
  development is about from the glossary and the constituents.
- **Capping an episode's span while it is still active.** It was rejected because it cuts episodes by the calendar
  again. An episode ends when it goes quiet; that threshold belongs to the narrative rules, not the planner.
- **Dropping the atomic stream before splitting.** It was rejected now that a split costs only cheap continuity:
  splitting keeps every fact, and dropping the atomic stream would leave a continuing development with only its
  constituent IDs.
