---
name: recollection-dissection
description: Dissect a dev's prose recollection of a sample campaign into that campaign's must-tell list, approved by the dev at one checkpoint. Use when a recollection in docs/game-data-notes/recollection/ should become a must-tell.toml; not for calibration reviews or kind work.
argument-hint: "<sample>"
---

# Recollection dissection

Turn a dev's prose **recollection** of one sample campaign into `benchmarks/samples/<campaign>/must-tell.toml`,
every entry an **episode** with one **outcome**, approved by the dev. It runs after the sample's admission and
before its `calibration-survey` ([admitting a sample](../../../benchmarks/README.md#admitting-a-sample));
it calls neither.

Read first, every run: [the must-tell list format](../../../benchmarks/README.md#must-tell-lists),
[the must-tell view](../../../docs/commands/benchmark.md#the-must-tell-view) and
[drafting a must-tell list](../../../docs/commands/benchmark.md#drafting-a-must-tell-list), the tools this skill
drives, and [skill friction](../../../docs/agents/skill-friction.md) (noting what slows the run). `CONTEXT.md` defines must-tell entry and theme.

The recollection is the dev's own account. In a transcript, only the dev's turns are recollection, and within them
only what the dev says happened: their questions to the other voice, its elaborations and the export's headings are
not. Earlier work on the same campaign (`resist_must_tell_draft.md`) is prior work: its settled decisions win over
this skill's defaults wherever they speak to a case; name the decision on the checkpoint table's row it decides,
and in the PR.

The drafts live in the list file itself, since the views read only that file. Every command takes
`--campaign <campaign>`, and `--format json` carries what the text caps:

```sh
tinarrative benchmark calibrate report --view names --name <name>,<name> --campaign <campaign>
tinarrative benchmark calibrate report --view must-tell --campaign <campaign>
tinarrative benchmark calibrate report --view must-tell --campaign <campaign> --entry "<title>"
tinarrative benchmark calibrate report --view blind-spots --campaign <campaign>
tinarrative benchmark calibrate must-tell finalize --campaign <campaign>
```

A list needs at least one entry and every entry a `note`, or the views stop with exit code 2. Edit the drafts in the
list file itself; keep each draft's passage in its note and its flags for the checkpoint table.

## Steps

### 1. Split the prose into episodes

Read the recollection passage by passage. Each **outcome** is one draft: a paragraph with three outcomes is three
drafts. One actor's campaign towards one result is one outcome however many nations it takes (Europe reunified by
annexation after annexation); different actors doing the same thing are separate outcomes (four nations arming). A
draft has:

- `title`: the outcome, as a reader would name it ("Russia absorbs Ukraine").
- `concerns`: step 2 settles them.
- `recalled_dates`: the prose's date. A year is `[YYYY-01-01, YYYY-12-31]`, "early" its first half, "late" its
  second, a season its three months, a month that month, a span from its first to its last. Undated prose takes
  the span of the dated prose around it, flagged `undated`.
- `floor`: `major`. `campaign_defining` only where the prose treats the episode as world-shaking; flag it.
- `source = "recalled"`, and a `note`: why it matters, then the passage as the recollection's repo path with its
  heading anchor and a few words quoted. The note outlives the run and the package, so it holds campaign facts and
  the passage only; flags, checkpoint decisions, prior-work dates and what the package states go in the checkpoint
  table and the PR.

Three kinds of prose are not drafts. **Process** prose (a sustained trend, something that kept happening) waits for
step 4. **Flavour** (motive, framing, mood) and **non-events** (a nation staying neutral, staying outside) go into
the note of the draft they colour. Flag a split you are unsure of.

Propose the `cutoff`: the last save the recollection clearly covers.

Done when every sentence of the dev's account sits in a draft, a process held for step 4, or a note.

### 2. Resolve names and choose concerns

An event counts for a draft only when one of its statements holds **every** concern
([the role rule](../../../docs/commands/benchmark.md#the-role-rule)). Write the fewest concerns that name the
outcome: its actor, and its target where the outcome has one. A bloc is no entity: name the member that acts. Two
nations taken by one wave, or two partners of one realignment, sit in separate statements, so no event of that kind
states them together; the names view and step 3 show which. An episode about the
**whole world**, such as a global technology no nation or faction holds, has `concerns = []` and `types` naming the
kinds that state it.

Give a concern a role only where the kinds that state the outcome hold it in that role: a takeover's taker is
`actor`, but both factions of a space operation are `side`. A role the kind does not give empties the draft's
candidates; drop it and run again.

Look up every name in one names-view run. Write each concern by a name the entity held, never by one marked
"contains it". Follow no rename yourself: the matcher finds a renamed entity by any name it held.

Done when every concern is a name the names view lists as held, or the draft carries `unresolved name`; a world
episode has none.

### 3. Find each period

Run the must-tell view. For each draft, read its candidates and **judge** the ones that state the outcome itself,
not merely the same actors in the same years; never a stand-in from the same save. Where the text cuts a draft's
candidates, read that draft alone with `--entry "<title>"`. An event may be judged for two drafts. Write them as
`judged`, each by its exact label as printed, or by its id where the view says two candidates share the label, and
run again: the draft prints its period. Where no candidate states it, try
fewer concerns first; still none, it gets `judged = []`, and its period is its snapped recalled dates, flagged
`no candidate`. A draft keeps the shape the recollection gives it whether or not an event states it: an episode
the package leaves untold is a gap in the package, noted as friction (`event-missing`).

Done when every draft prints a period.

### 4. Process prose against the package

For each process held from step 1, look for its events in the theme it belongs to (`benchmarks/themes.toml`),
narrowed to the nations and factions it concerns, one line per event:

```sh
tinarrative benchmark calibrate report --view events --theme "<theme>" --concern "<name>,<name>" --campaign <campaign> --one-line
```

`--concern` keeps the events that link every named entity under the role rule, by any name it held; drop it, or
`--one-line` for `--format json`, when you need what set an event's level.

- **Traceable, ending in an outcome**: an episode. Draft it as in step 1 and run steps 2 and 3 on it. Orbital
  skirmishes may be a battle chain ending in "the Protectorate wins control of Earth orbit".
- **Traceable, no outcome**: a **theme line**, one sentence for that theme's `description`, as general as the
  description's other sentences. The campaign's prose and events are its evidence, shown at step 6, never written
  in the file.
- **Neither**: flavour, into the note of a related draft.

Done when every held process is an episode, a theme line or a note.

### 5. Blind spots

Run the blind-spots view, after every draft is judged: judged events count as matched. It lists the top-level
events no draft tells, over the whole campaign, past the cut-off as a block of their own. Sort every listed event
into exactly one of:

- **A draft's step**: it states part of a drafted episode. Judge it for that draft if it is a candidate there;
  otherwise name it on that draft's row.
- **A candidate episode**: grouped by theme and actor, one outcome each, citing its events' ids. Fifteen war arcs
  of one reunification are one candidate; each faction's takeover waves are one.
- **Set aside**: a counted group with its reason. A whole family by type may go at once (diplomatic realignments,
  ranking changes) when none of it makes an episode; a case prior work settled goes with its decision named.

Other factions' geopolitics is a blind spot of the player's own view, and the likeliest kind to matter. Propose the
candidates past the cut-off the same way, to refresh the dev's memory.

Done when every listed event is a draft's step, cited by a candidate, or counted in a set-aside group.

### 6. The checkpoint

Use the approval table in [Asking questions](../../../docs/agents/asking-questions.md). Give each proposal a
stable ID and a reason. Ask for batch approval of the clear rows. End with separate questions for ambiguous
cases, quoting the relevant passages. Defer proposals that depend on a disputed split or cut-off until it settles.

1. **Drafts**: #, title, concerns, period, floor, passage, flags. The flags: `unsure split`, `no candidate`,
   `far from recalled` (the period over a year from the recalled dates), `unresolved name`, `undated`, and `floor`
   for a floor other than major.
2. **Theme lines**: each proposed sentence with its theme, its passage and its events.
3. **Blind spots up to the cut-off**: #, title, theme, period, top level, the events cited.
4. **Past the cut-off**: the same, as a block of its own.
5. **Set aside**: each group with its count and reason.
6. **The proposed cut-off**, and the save after it.

The dev accepts or rejects drafts, theme lines and candidates, merges drafts, moves the cut-off, and may extend the
recollection. Apply the answer: a rejected draft leaves the list and joins the PR's comparison; drafts merged into
one keep the concerns they share, all their judged events and passages, and recalled dates spanning theirs; an
accepted candidate becomes a draft with `source = "added"`, its cited events judged and its recalled dates their
first to last save. Dissect only new passages, steps 1 to 5; a blind spot the new prose covers becomes a
`recalled` draft from that passage. Show the table again: the rows that changed, and the counts of the rest. The
loop ends when the dev answers without changing anything.

With the dev in the conversation, ask in chat. Otherwise run `python scripts/skill_friction.py post`, open a draft PR
with the drafts as they stand, the table and the printed text in its description, finalizing nothing, and run each
further round on its comments.

### 7. Finalize and open the PR

Run `python scripts/skill_friction.py post` first; its printed text goes into the PR description.

Before finalizing, give each `no candidate` draft `types` naming the kinds that should state it, so its entry reads
`missing` instead of borrowing a verdict from whatever shares its period. Where no kind can tell it yet (a bloc
forming, with no event type for it), give it `known_gap` instead: the link to the issue that will make it tellable,
filed if none exists, with "clear the marker" in its acceptance criteria. A known gap names no `types`, matches no
event and needs no `judged`. Order the drafts by their printed periods, so the list reads chronologically:
finalize keeps the order it finds. Then write the list:

- the drafts, with `benchmark calibrate must-tell finalize --campaign <campaign>`; where it refuses, fix the draft
  it names and run it again;
- the accepted theme lines in `benchmarks/themes.toml`, each appended to its theme's description;
- the cut-off as the dev left it.

Each entry finalize reports as **borrowed** stays as it is and is named in the PR.

Open one PR on a branch of its own: the list, the theme lines, and a description with

- what the list holds: entries per source, the cut-off;
- **where memory and data part**, as in that section of `resist_must_tell_draft.md`: the dates memory moved, what the
  prose leans on that the data cannot carry, and what it leaves out that the package ranks high (the rejected blind
  spots among them);
- each entry left out: still unclear when the loop ended, or past the cut-off, with why;
- each entry whose verdict another event decides.

Tick the campaign's must-tell line in `docs/roadmap.md` if it has one.

## Stops

Whenever the run ends short of step 7, at a stop below or anywhere else, run `python scripts/skill_friction.py post`
while you still have control and put its text in what you leave behind.

Whatever happens, you never:

- merge: the dev's merge approves the list;
- write an `added` entry the dev did not accept, or any `pending` entry;
- edit the recollection, or `resist_must_tell_draft.md`;
- change a theme's name or event types: you propose description sentences only;
- put the memory-against-data comparison in the list: it lives in the PR description.
