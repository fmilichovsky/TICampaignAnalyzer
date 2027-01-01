Superseded in part by [ADR-0042](0042-continuing-developments-share-chapter-length.md) and [ADR-0035](0035-the-narrator-reads-only-narrative-events.md)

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
  something of it happens there that the chapter tells: an event the package lists, or a development the chapter
  tells. The chapter carries it as already told, with its constituents inside the chapter's span. An event the
  package leaves out, or a member of a group told earlier, is not enough, so no development continues with nothing
  inside the chapter. An earlier development that is still open but has nothing in the chapter appears only in the
  capped digest of earlier chapters. A chapter that drops its atomic stream still carries a development whose
  events it leaves out when the development has figures there to tell: the missing events are the reduction's
  loss, not the development's.
- **A development that runs past a chapter is carried as its standing at the chapter's closing save.** This holds
  whether the development starts in the chapter or continues there. The standing holds its attributes, who it
  concerns, its end and whether it is open, judged only from its own constituents and the saves up to that one.
  It counts from the development's start, not from the chapter's, because a chapter's cut is a budget's, not the
  story's. The chapter says the view is a standing and as of which save. Only the chapter where a development
  ends gets the whole entry. A digest of an earlier development takes its dates and roles from the same standing.
  So no chapter sees past its own span, and the chapter that first tells a development still has its figures.
- **A standing keeps the whole event's identity.** Its ID, type, significance and start are the whole
  development's. Significance is how much room the history gives a development where it begins, a judgement made
  in hindsight, and the planner needs it to stay fixed. A type chosen from part of a development could differ from
  the whole one's, and the type is part of the ID.
- **A standing is computed from the development's own constituents.** It applies no minimum size and chooses no
  type. A sealed installment ran the narrative rules at its seal instead, so the two can still differ at the
  margins: a development that had not yet reached its minimum size, or that had another type then.
- **The narrator package carries the standings.** The package is built before any chapter is planned, and a
  package is narrated without its saves. So a development carries its standing at every save inside its span, and
  a chapter takes the one at its closing save. A chapter's view is still a selection from its package entry. It
  keeps that entry's ID and never adds to it, so an ID still means the same event everywhere.
- **Kept from ADR-0015.** Continuity comes from the package, never from earlier prose. So chapters can be re-run,
  resumed, reused or sent in parallel. A plan comes from a local, deterministic estimate of request size, never a
  provider's token count.
- **Over budget, facts are never dropped silently.** The reduction order changes:
  1. split at saves;
  2. drop the atomic stream, only for a single interval that does not fit with it;
  3. stop before sending and report the budget needed.

  Narrative events are never dropped, and the significance cut is never raised behind the user's back.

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
- **A development's attributes only in the chapter where it ends.** It was rejected because a development filed by
  its start is often first told in the chapter that knows least about it. A campaign-defining disarmament would
  reach it without figures, a realignment without partners, a boom without direction. A sealed installment would
  have had them, since an open development ends at the seal. So the same span would read differently depending on
  how the campaign was narrated.
- **Only the facts fixed at a development's opening in every chapter.** It was rejected because almost every
  attribute is a running summary: partners gained, a latest value, a total. A boom or a slump would still have no
  direction.
- **The whole development's attributes in every chapter.** It was rejected because a chapter would then see how its
  developments end.
- **Running the narrative rules again over the saves up to a chapter's close.** It was rejected because a
  development that is below its minimum size there, or of another type, then gets no figures at all. That is
  exactly the most significant case: a disarmament not yet past its threshold.
- **Deriving standings in the narrator.** It was rejected for two reasons. Re-deriving from the package would rebuild
  history in rendering ([ADR-0003](0003-pipeline-stages-keep-the-evidence-below-them.md)), and re-deriving from the
  saves would not work for a package narrated on its own.
- **A standing counted from the chapter's opening.** It was rejected because chapter cuts follow the budget. What
  changed since one has no meaning to a reader.
- **Significance as of each chapter's close.** It was rejected because a development's weight would change from
  chapter to chapter, and the plan's narrative weight with it.
- **Capping an episode's span while it is still active.** It was rejected because it cuts episodes by the calendar
  again. An episode ends when it goes quiet; that threshold belongs to the narrative rules, not the planner.
- **Dropping the atomic stream before splitting.** It was rejected now that a split costs only cheap continuity:
  splitting keeps every fact, and dropping the atomic stream would leave a continuing development with only its
  constituent IDs.
