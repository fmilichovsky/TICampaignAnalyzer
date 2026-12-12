# The narrator reads only narrative events

[ADR-0014](0014-the-llm-narrates-and-never-reconstructs.md) put the constituent events of the narrative events in
front of the model for drill-down, and each event kind declared whether its events were narrator evidence. That
stream cost more than its share of the request. Every chapter repeats its continuity and save context, so the stream
cost most through the extra chapters it forced. Most of it was dated only by its interval, and much of it restated a
development that already summed it up. The model cited little of it, and what it did cite was facts a narrative
event could carry. So the narrator reads only narrative events:

- **No request carries an atomic event.** No kind is treated differently: whatever the package holds, a chapter
  request carries its narrative events, its continuity, its save context and its glossary, and nothing below them.
  A footnote cites narrative events and situations, never an atomic event.
- **To be told, something needs a narrative event.** A fact the history needs from an atomic event is lifted into
  the narrative event that cites it first, as an attribute dated by its own record. A kind that no narrative event
  cites, such as a councilor's, leaves the prose until a narrative event tells it.
- **Kinds declare no evidence role.** Whether an event is told is a narrative rule's choice, not the kind's.
- **The package keeps the atomic events for audit.** With every constituent listed, a reader can drill down from a
  narrative event to what it rests on. A narrative event below the cut that a listed one cites is always listed:
  it is a narrative event, so the model reads it.
- **A development continues where it has something to tell.** A development from an earlier chapter continues in a
  chapter when a development that the chapter tells is part of it, or when something of its own happens there and
  it has figures to tell. A development without figures in the chapter is recalled, not continued.
- **Over budget, the plan splits at saves, then stops.** There is no stream left to drop, so an interval that does
  not fit alone is reported with the budget it needs, and nothing is sent.
- **A buried must-tell episode is missing.** An episode the package reaches only through a cited or explained event
  is never told. It counts as missing, though its verdict keeps its label, so that a review still finds the data the
  package holds.

This supersedes ADR-0014's constituent events in front of the model, the reduction order of
[ADR-0025](0025-a-chapter-carries-only-what-it-tells.md), and
[ADR-0021](0021-chapter-length-follows-narrative-weight-within-an-output-budget.md)'s output split that keeps the
stream.

## Considered options

- **Keeping the evidence role and trimming its events further.** It was rejected because most of the cost was the
  chapters the stream forced, not the size of each event, and a trimmed event still carries only its interval as a
  date.
- **Keeping only record-dated kinds.** It was rejected because it keeps a second, kind-based rule of what is told
  beside the narrative rules, and a record date is a fact the citing development can carry.
- **Lowering the significance of atomic kinds.** It was rejected because the listing keeps a cited constituent
  whatever its level: calibration lists fewer narrative events, and never shrinks the stream.
- **A continuing development needing a narrative constituent in the chapter.** It was rejected because a war arc or
  a campaign whose part in a chapter is all atomic would then reach that chapter only as a recalled digest, though
  its standing has the figures to tell.

Tracked in #416.
