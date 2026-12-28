---
name: calibration-survey
description: Survey the whole narrator package against every sample campaign and hand what needs calibrating on as calibration requests, one per set of deciding event kinds, ranked by the must-tell entries at stake. Use when a sample or a must-tell list is newly admitted, or the dev asks for a whole-package survey; not for an open-ended ask (calibration) or a known theme or calibration item.
argument-hint: "[sample | must-tell list | nothing: the whole package]"
---

# Calibration survey

Read the whole narrator package of every reviewable sample campaign only deep enough to name the **deciding kind**
behind each smell and each must-tell entry at stake, then hand each set of deciding kinds to a review of its own as
an open issue. The survey's last word on any row is its deciding kind: why it scores that way, what class of change
would fix it and every try are the work of the `calibration-review` each request seeds. The dev starts every survey.

Read first, every run: [the editorial direction](../../../docs/editorial-direction.md) (what each level means to a
reader, and the rule a structural finding names), then [skill friction](../../../docs/agents/skill-friction.md)
(noting what slows the run). `CONTEXT.md` and `benchmarks/themes.toml` are for lookup. The views are documented on
[the command page](../../../docs/commands/benchmark.md#views); read a view's section there before acting on what it
prints.

Every issue and comment you post ends with this line, in italics and on a line of its own:

```markdown
> _Generated during agent-driven calibration review_
```

## Seed and scope

Exactly one seed, named by the dev: a **newly admitted sample**, a **newly admitted must-tell list**, or **the whole
package** when the dev asks what needs doing most. Every seed reads the same thing; the seed only says why now.

- The scope is **every reviewable campaign**: each campaign in `benchmarks/samples/samples.json` without
  `prefix_of`, every event type, no filter. A campaign without a must-tell list gives smells, never verdicts.
- An **entry at stake** is a must-tell entry whose verdict is `missing` or `member`, that a fragmentation smell
  names, or that an outranked-entry smell names with at least one outranking event at a **higher level** than the
  entry's best candidate. Outranking at the same level is crowding, not a lost entry: list it under the entry's set
  as "same level, not at stake".
- A **row** is one entry at stake, or one group of smells sharing a smell and a type across campaigns.

## Steps

### 1. Open the survey

It comes before any view: it is filed `in-review`, which tells every other session a survey is running. Write the
body: the seed, each reviewable campaign with its must-tell
status and anything non-standard in its `profile`, the commit (`git rev-parse HEAD`) and the calibration state,
which is the code's (no `--state` hash). For a newly admitted sample or must-tell list, add what the campaign's
`as-found.md` reports, when it has one: a late list's verdicts are new evidence on a package read without them. File it
with every theme of `themes.toml`, as its scope is the whole package:

```sh
python scripts/calibration_registry.py file --kind survey --title "Calibration survey: <seed>" \
    --body-file body.md --theme "<theme>,<theme>,…"
```

From here on the body is the survey's record: a lean one, holding the commit and, from step 6, one row per request.
The views can be rerun at the commit, so their output stays off the issue. Rewrite it with
`python scripts/calibration_registry.py record <survey> --body-file body.md`, never by editing the body by hand,
which can drop its two lines.

Done when the script prints the issue's URL.

### 2. The registry

```sh
python scripts/calibration_registry.py --json
```

Keep every open item with its Touches types: step 5 matches requests against them. An item **in review** is never a
stop for a survey: its types are its scope, and any row whose deciding kind it covers is left to it.

Done when the survey's record names each item in review and the types left to it.

### 3. The rows

At the code's state, every campaign:

```sh
tinarrative benchmark calibrate report --view period,tiers,smells
tinarrative benchmark calibrate report --view must-tell
tinarrative benchmark calibrate report
```

Keep the rows in a working file of your own. Group the smells into rows by smell and type; the outranked-entry and
fragmentation smells belong to their entries' rows. A broad-match smell makes its entry a row, at stake or not. Add
each type the readout marks with a **stale** reason as a row of its own.

Done when every smell the views print sits in a row and every entry at stake is a row.

### 4. Name each row's deciding kind

For a smell row, read its events at one period of one campaign that raised it, as JSON:

```sh
tinarrative benchmark calibrate report --view events --type <type> --campaign <campaign> --in-period <period> \
    --format json
```

Count `decided_by.kind` across those events. `share`, `rule` and `base`: the row's own type decides. `cited`: the
cited event decides, and its type is the part of its `id` before the `/`. A row splits into one row per deciding
kind that decides **10% or more** of its events; a kind below that folds into the row's largest decider.

A repeats or flat-scores row on an atomic type is already its own deciding kind: the smell counts only the instances
that decide a narrative event's level, so it needs no events read. Flood and inverted pyramid count narrative events
only.

A flat-scores row on a narrative type none of whose events reach the top-level tier has no reader-visible effect:
note it on the survey's record and give it no deciding kind.

For an entry row, read the entry:

```sh
tinarrative benchmark calibrate report --view must-tell --campaign <campaign> --entry "<title>"
```

An outranked entry's deciding kind is the type of its highest-scoring outranking event at a higher level: that event's
level is what to question. Any other entry takes its best candidate's deciding kind, read from that candidate's events
as above. An entry a broad-match smell names is first worked by [the three
steps](../../../docs/commands/benchmark.md#working-a-broad-match); what they find decides where the row goes. A concern
is a name the entity held; look it up with `--view names --name <name> --campaign <campaign>`. Two outcomes take no deciding kind:

- **Absent content**: no event in the package states the entry: no candidate, and nothing in its crowd states it.
- **Data limit**: the episode falls before the first save, or inside a gap between saves too long for them to show
  it.

An entry that names a first (the first landing on Earth, the first battle in space) whose event sits no higher than
the kind's later instances is neither: its deciding kind is the first event's type, and its request says the question
may be the kind's novelty, a value proposal its review judges ("Sources of variation"), not a structural
finding.

A verdict a matcher limit gets wrong is friction (`command-misled`), with the verdict the events support.

Done when every row names its deciding kind, absent content, a data limit or the no-effect note.

### 5. Sets of kinds

Group the rows by deciding kind. Kinds that move together, where one is decided by the other in every row, form one
set. Every kind sits in exactly one set and every row in exactly one place: this is what keeps two later reviews off
the same events.

Each set then goes to exactly one of:

- **Left to an item in review** whose types include its kinds.
- **A comment** on an existing item whose Touches types include **every** kind of the set and which asks the same
  question.
- **A new request**, otherwise. An existing item sharing some of its kinds, or a neighbouring question, is named in
  it as related, not merged; the review it seeds settles how the two relate.

Absent-content rows become **structural findings**, one per missing thing (three entries missing for want of one
statistic are one finding). Data limits and no-effect rows are noted in the survey's record and go nowhere else.

**Rank** the requests, comments and findings by their entries at stake, most first, then by their smell rows.

Done when every row sits in exactly one request, comment, finding, item in review or note, and each has a rank.

### 6. The checkpoint

Once, before filing outcomes. Use the approval table in [Asking questions](../../../docs/agents/asking-questions.md).
Show a stable set ID separate from rank, kinds, rows (smells counted per campaign, entries at stake by title),
and where each set goes and why (new request, comment on #N, finding, left to #N). Sort by rank.
End with a separate questionnaire limited to the review's
[three live questions](../calibration-review/SKILL.md#6-the-triage-checkpoint). Every other cell is your call.
The table lets the dev revise sets without requiring a vote on each one.

The dev judges a set by the events it touches, so write it **legibly**: each entry at stake by its title with the
event that tells it and, for an outranked entry, the events above it, each event by its label and level. A score,
an event id or a type name stands only beside the label it qualifies.

With the dev in the conversation, ask in chat. Each answer goes into the body of the request or finding it bears on,
in the dev's words. The dev may move a row, merge or drop a set; redo the ranks after. A request is filed ready for a
review, whose own checkpoint asks the dev what the set raises; only a set the dev is unsure is worth acting on at
all is filed `--triage`.

Otherwise, post the table in the survey's record and file every set ready, each open live question in the body of
the request it bears on.

Done when every live question has the dev's answer or sits in a request body, and every set is filed, dropped or
filed `--triage`.

### 7. File

Run `python scripts/skill_friction.py post` first; its printed text goes in the survey's record.

**A request** per set, under the survey, which keeps it in the survey's queue:

```sh
python scripts/calibration_registry.py file --kind request --parent <survey> [--triage] \
    --title "<kinds>: <what the rows show>" --body-file body.md --type <kinds> --theme <themes>
```

The body is facts, legible as the checkpoint's, in this order: one sentence on what the rows show; the smell rows
(smell, campaign, where, count); the entries at stake (entry, campaign, verdict, the event telling it with its level,
the higher-level events above it, its best candidate's `decided_by`), then the same-level outranking, marked not at
stake; the `decided_by` counts read in step 4; the dev's answers, quoted; related items, not merged; the rank (`<rank>
of <n>: <entries> entries at stake, <rows> smell rows`) under a `## Rank` heading, which orders the ready requests in
the registry's status. The script closes the body with how to pick the request up.

**A structural finding** per absent thing, under the survey:

```sh
python scripts/calibration_registry.py file --kind "structural finding" --parent <survey> --title "…" \
    --body-file body.md --type <types the entries name> --principle <id>
```

The body: the entries it leaves missing, what the package lacks to state them, the direction rule it breaks, and the
dev's answers, quoted. Findings stay `needs-triage`: the dev plans each one further.

**A comment** on each existing item a set goes to: its rows, its entries at stake and the survey's link.

**The survey's record** then gets the ranked list, each line a link to its request, finding or comment with its
entries at stake, then the rows left to items in review, the data limits and the no-effect rows. End the survey; it
stays open as the queue of its wave until every request and finding under it is closed, and whoever closes the last
closes it:

```sh
python scripts/calibration_registry.py record <survey> --body-file body.md --end
```

Done when every set is a filed request, finding or comment, the ranked list is in the record, and the survey has
ended.

## Friction

Note friction as `docs/agents/skill-friction.md` says, at the moment it happens. A fault a hard rule could forbid
("a package never…") is friction; one that takes the editorial direction to call a fault is a structural finding.

## Stops

Whenever the run ends short of step 7, at a stop or anywhere else, run `python scripts/skill_friction.py post`
while you still have control and put its text in what you leave behind.

Whatever the seed, you never:

- merge, or edit `docs/editorial-direction.md`; a gap in it is a structural finding ("the direction is missing a
  rule");
- turn a `pending` must-tell entry into `added`;
- change a smell threshold, a share, a base level or `docs/calibration-principles.md`.
