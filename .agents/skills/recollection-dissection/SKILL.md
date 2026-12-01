---
name: recollection-dissection
description: Dissect a dev's prose recollection of a sample campaign into that campaign's must-tell list, approved by the dev at one checkpoint. Use when a recollection in docs/game-data-notes/recollection/ should become a must-tell.toml; not for calibration reviews or kind work.
---

# Recollection dissection

Turn a dev's prose **recollection** of one sample campaign into `benchmarks/samples/<campaign>/must-tell.toml`,
every entry an **episode** with one **outcome**, approved by the dev. It runs after the sample's admission and
before its survey by `calibration-review` ([admitting a sample](../../../benchmarks/README.md#admitting-a-sample));
it calls neither.

Read first, every run: [the must-tell list format](../../../benchmarks/README.md#must-tell-lists) and
[drafting a must-tell list](../../../docs/commands/benchmark.md#drafting-a-must-tell-list), the three tools this
skill drives. `CONTEXT.md` defines episode, must-tell entry and theme.

The recollection is the dev's own words. In a transcript, only the dev's turns are recollection; the other voice's
elaborations are not. Earlier work on the same campaign (`resist_must_tell_draft.md`) is prior work: read its
settled decisions and its comparison, and carry them over where the prose still agrees.

The drafts live in the list file itself, since the views read only that file. Every command takes
`--campaign <campaign>`:

```sh
tinarrative benchmark calibrate report --view names --name <name>,<name> --campaign <campaign>
tinarrative benchmark calibrate report --view must-tell --campaign <campaign>
tinarrative benchmark calibrate report --view blind-spots --campaign <campaign>
```

A list needs at least one entry and every entry a `note`, or the views stop with exit code 2. `--format json` on
the must-tell view carries every candidate where the text caps them at 15.

## Steps

### 1. Split the prose into episodes

Read the recollection passage by passage. Each **outcome** is one draft entry: a paragraph with three outcomes is
three entries. A draft has:

- `title`: the outcome, as a reader would name it ("Russia absorbs Ukraine").
- `concerns`: the nations and factions it is about, as the prose names them (step 2 fixes them).
- `recalled_dates`: the prose's date. A year is `[YYYY-01-01, YYYY-12-31]`, "early" the first half, "late" the
  second, a span from its first to its last.
- `floor`: `major`. `campaign_defining` only where the prose treats the episode as world-shaking; flag it.
- `source = "recalled"`, and a `note`: why it matters, then the passage as the recollection's repo path with its
  heading anchor and a few words quoted.

Two kinds of passage are not entries yet. **Process** prose (a sustained trend, something that kept happening) waits
for step 4. **Flavour** (motive, framing, mood) goes into the note of the entry it colours. Flag a split you are
unsure of.

Propose the `cutoff`: the last save the recollection clearly covers.

Done when every sentence of the dev's prose sits in a draft, a process held for step 4, or a note.

### 2. Resolve names

Look up every name in every draft's concerns in one names-view run. Write each concern by a name the entity held,
never by one marked "contains it". Follow no rename yourself: the matcher finds a renamed entity by any name it held.

Done when every concern is a name the names view lists as held, or the draft carries `unresolved name`.

### 3. Find each period

Run the must-tell view. For each draft, read its candidates and keep the ones that state the **outcome**, not merely
the same actors in the same years. Write their ids as `judged` and run again: the draft prints its period. A draft
none of whose candidates states it gets `judged = []`, and its period is its snapped recalled dates, flagged
`no candidate`.

Done when every draft prints a period.

### 4. Process prose against the package

For each process held from step 1, look for its events in the theme it belongs to (`benchmarks/themes.toml`):

```sh
tinarrative benchmark calibrate report --view events --theme "<theme>" --campaign <campaign>
```

- **Traceable, ending in an outcome**: an episode. Draft it as in step 1 and run steps 2 and 3 on it. Orbital
  skirmishes may be a battle chain ending in "the Protectorate wins control of Earth orbit".
- **Traceable, no outcome**: a proposed line for that theme's `description` in `benchmarks/themes.toml`, quoting
  the prose. Flag it.
- **Neither**: flavour, into the note of a related entry.

Done when every held process is an episode, a theme line or a note.

### 5. Blind spots

Run the blind-spots view, after step 4's drafts are judged: judged events count as matched. It lists the top-level
events no draft tells, over the whole campaign, past the cut-off as a block of their own. Group them by theme into
**candidate episodes**, one outcome each, citing the ids of their events: fifteen war arcs of one reunification are
one candidate. Events that make no episode (routine takeovers, single milestones of a run already told) are set
aside as a counted group with the reason.

Other factions' geopolitics is a blind spot of the player's own view, and the likeliest kind to matter. Propose the
candidates past the cut-off the same way, to refresh the dev's memory.

Done when every listed event is cited by a candidate or counted in a set-aside group.

### 6. The checkpoint

Show the dev one table, then ask:

1. **Drafts**: #, title, concerns, period, floor, passage, flags. The flags: `unsure split`, `no candidate`,
   `far from recalled` (the period over a year from the recalled dates), `unresolved name`, `theme line`, and
   `floor` for a floor other than major.
2. **Theme lines**: each proposed line with its theme and its passage.
3. **Blind spots up to the cut-off**: #, title, theme, period, top level, the events cited.
4. **Past the cut-off**: the same, as a block of its own.
5. **Set aside**: each group with its count.
6. **The proposed cut-off**, and the save after it.

The dev accepts or rejects drafts, theme lines and candidates, moves the cut-off, and may extend the recollection.
Dissect only the new passages, steps 1 to 5, and show the table again. A blind spot the dev's new prose covers
becomes a `recalled` draft from that passage. The loop ends when the dev answers without changing anything.

With the dev in the conversation, ask in chat. Otherwise open a draft PR with the drafts as they stand and the table
in its description, finalizing nothing, and run each further round on its comments.

### 7. Finalize and open the PR

Write the list:

- each accepted draft: its printed period as `period`, `recalled_dates` and `judged` dropped;
- each accepted blind spot: `source = "added"`, its cited events judged as a draft first to print its period;
- the accepted theme lines in `benchmarks/themes.toml`;
- the cut-off as the dev left it.

Run the must-tell view on the finished list. It exits 0, and each entry's best candidate is one of the events
judged for it; where another event wins, narrow the entry with `types` (the judged events' types) and run again.

Open one PR on a branch of its own: the list, the theme lines, and a description with

- what the list holds: entries per source, the cut-off;
- **where memory and data part**, as in that section of `resist_must_tell_draft.md`: the dates memory moved, what the
  prose leans on that the data cannot carry, and what it leaves out that the package ranks high (the rejected blind
  spots among them);
- each entry still unclear when the loop ended, left out of the list, with why.

Tick the campaign's must-tell line in `docs/roadmap.md` if it has one.

## Stops

Whatever happens, you never:

- merge: the dev's merge approves the list;
- write an `added` entry the dev did not accept, or any `pending` entry;
- edit the recollection, or `resist_must_tell_draft.md`;
- change a theme's name or event types: you propose description lines only;
- put the memory-against-data comparison in the list: it lives in the PR description.
