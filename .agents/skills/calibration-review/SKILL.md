---
name: calibration-review
description: Review the narrator package's base levels, scalings and spread of levels against the sample campaigns, from one known seed (a theme, or a calibration item such as a request). Use when the dev names that seed; not for an open-ended ask (calibration), a new sample or must-tell list (calibration-survey), one kind's values, or code work.
argument-hint: "<theme | calibration issue number>"
---

# Calibration review

Judge, for one **seed**, whether the narrator packages of every reviewable sample campaign state what the editorial
direction asks, and turn each **smell** into a value proposal, a scoring proposal, a structural finding, or a reason
to leave it alone. A review decides that an event kind needs a change; `kind-calibration` works the change out. The
dev starts every review. Beyond taking the seed, nothing is filed before the triage checkpoint.
For a held seed or conflicting change, use a [single selection](../../../docs/agents/asking-questions.md).

Read first, every run, in this order: [the editorial direction](../../../docs/editorial-direction.md) (what each
level means to a reader), then [the calibration principles](../../../docs/calibration-principles.md) (how a level
and a scaling are judged), then [skill friction](../../../docs/agents/skill-friction.md) (noting what slows the
run). `CONTEXT.md`, `benchmarks/themes.toml` and ADR-0011 are for lookup. The views are documented on
[the command page](../../../docs/commands/benchmark.md#views); read a view's section there before acting on what it
prints.

Every issue, PR description and comment you post ends with this line, in italics and on a line of its own:

```markdown
> _Generated during agent-driven calibration review_
```

## Seed and scope

Exactly one seed, named by the dev:

| Seed | Seed filter |
| --- | --- |
| **Theme** | `--theme "<theme>"` |
| **Calibration item** (a request, a scoring proposal, a finding) | its Touches line: `types=` as `--type`, `themes=` as `--theme` |

A request whose Touches line says `unknown` has no filter yet: name the event types it is about from its text, and
use those. A request a calibration survey raised lists its smell rows and entries at stake: step 4 starts from them
and checks each against the views at your commit.

- The scope is **every reviewable campaign**: each campaign in `benchmarks/samples/samples.json` without
  `prefix_of`. A campaign without a must-tell list gives views and smells, never verdicts.
- The seed bounds the **smells**, not the kinds. A smell inside the seed is followed to the kind that decides its
  level, even one outside the theme's type list (a cited atomic kind, a war arc holding the theme's outcome).
- A smell outside the seed is noted in the record as examined and left alone, or commented on an existing
  item. It is never chased.

## Steps

### 1. Take the seed

Taking it comes before any view: it tells every other session the seed is in review. Write the record's first
version: the seed, the campaigns, the commit (`git rev-parse HEAD`) and the calibration state, which is the code's
(no `--state` hash).

- **A calibration item**: the review works in the item itself. Take it, which labels it `in-review` and puts the
  record on it as a comment of its own:

  ```sh
  python scripts/calibration_registry.py record <item> --body-file record.md --take
  ```

  It is refused when the item is already in review. **Stop** and ask the dev: another session holds it, live or
  stale. To resume a stale review the dev hands you, record without `--take`.
- **A theme**: open a review issue, filed `in-review`, whose body is the record, with the seed filter as its Touches
  line:

  ```sh
  python scripts/calibration_registry.py file --kind review --title "Calibration review: <seed>" \
      --body-file body.md --theme "<theme>"
  ```

From here on the record is the review's whole account. Rewrite it with
`python scripts/calibration_registry.py record <number> --body-file record.md` as each step ends, where `<number>`
is the item or the review issue; never edit the issue body by hand, which can drop its two lines.

Done when the script prints the item's or the issue's URL.

### 2. The registry

```sh
python scripts/calibration_registry.py --theme "<theme>"
```

Give it the seed filter (`--type <types>` for an item). Name every item it lists in the record as related or
unrelated, including each unsorted request and each other item **in review**. Another review sharing your theme or
event types is no overlap: the two divide the work by handing kinds over (step 5). Two reviews overlap only when both
would judge the same deciding kind; that shows in step 5, not here.

Done when every listed item is named in the record.

### 3. The scope

Read, for the record:

- the theme's entry in `themes.toml`: its description and event types;
- each reviewable campaign's `profile` in `samples.json` (`player_faction`, `non_standard`, `longest_gap_days`), and
  whether it has a must-tell list.

Done when the record names each campaign with its must-tell status and anything non-standard in its profile.

### 4. The headline views

Run at the code's state, every campaign, with the seed filter:

```sh
tinarrative benchmark calibrate report --view period,theme,tiers,smells --theme "<theme>"
tinarrative benchmark calibrate report --view must-tell
tinarrative benchmark calibrate report --view distribution --theme "<theme>"
tinarrative benchmark calibrate report --theme "<theme>"
```

The theme view exists for a theme seed only; an item runs `--view period,tiers,smells` with its own filter. The must-tell view reads every type and refuses a filter: read the entries the theme view or the smells view
names. The readout (the last command) and the theme view give each type's coverage label and reason; the
distribution view gives each scaling's.

Copy to the record, as rows:

- every **smell** raised: the smell, the campaign, where, the types;
- every **stale** or **unexamined** reason on the scope, kind or scaling, beside the smells. A stale reason is
  handed to `kind-calibration`'s stale-reason branch. An unexamined one is judged only when a smell or a must-tell
  verdict leads to its kind;
- every must-tell entry the seed touches, with its verdict, fragmentation and crowd;
- every type on the scope labelled `thin`.

Done when every smell, stale or unexamined reason, entry and thin type the views print for the seed is a row.

### 5. Per smell, the core loop

Take the rows one by one:

1. **Read the events** behind the smell:

   ```sh
   tinarrative benchmark calibrate report --view events --type <type> --campaign <campaign> --in-period <period>
   tinarrative benchmark calibrate report --view must-tell --campaign <campaign> --entry "<title>"
   ```

   Add `--concern <name>` for a repeats smell, `--tier all` for evidence and `--include-atomic` for atomic evidence or
   a smell on an atomic kind (the views list narrative events only by default); `--one-line` to scan, without it to
   see what decided each level. Where the row turns on a first (an entry names one, or a kind's early instances
   deserve more than its later ones) or the kind declares a novelty, read `--view novelty --type <type>` too: it gives
   each campaign's count of occurrences and the level each lifted one reached. A broad-match smell questions the entry
   before any level: work [its three steps](../../../docs/commands/benchmark.md#working-a-broad-match) first, then go on
   here only with what the entry reads once they are done. A concern is a name the entity held (`United States of America`, not `USA`); look it up with
   `--view names --name <name> --campaign <campaign>`.
2. **Name the judge**: for each event, what decided its level, from its `decided by`: its own share, a context rule,
   or a cited event. When another item in review is working that deciding kind, the row is theirs: comment your
   reading on that item and mark the row left to it. **Stop** and ask the dev only when you both mean to change it. A wrapper, or a reading pinned by its evidence, is judged at the deciding kind; a change to the
   visible kind's base would move nothing.
3. **Write why** they landed there, about the class of events, not the instances.
4. **Classify** against the direction's level meanings:
   - **Value proposal**: the deciding kind's measure orders the instances right; only a base level or a share sits
     wrong, or a context rule overrides them that should be retired. A first that deserves more than its repeats is
     one too: a novelty for the kind, or a different length for the one it declares ("Sources of
     variation"), never a structural finding.
   - **Scoring proposal**: nothing the deciding kind reads tells the instances apart, or it reads the wrong quantity,
     or a context rule decides them that should be reshaped.
   - **Structural finding**: what exists to be scored is wrong: an event kind, a narrative rule, a catalog line,
     missing content. An episode stated by many top-level events through a shared constituent (Europe reunified
     under a dozen war arcs) is the case of
     [Narrative events: arcs wider than one war or merger](https://github.com/fmilichovsky/TICampaignAnalyzer/issues/573).
   - **Left alone**: it fits the direction.

   If a structural finding turns on an uncertain mechanic, hand that question to
   [game-mechanics](../game-mechanics/SKILL.md). Keep the finding and its editorial judgement in this review.

5. **Write the reason** about the class before trying any state. A `--base` try that tests the class (does lowering
   the evidence move any reading?) is yours, and so is a `--novelty <type>=<occurrences>` try that tests whether
   lifting the firsts settles the entry; the values are `kind-calibration`'s. A class a context rule decides is
   tested with `--rule-off <type>`. A reshaped rule is a test that state cannot express: for it alone, edit the
   rule's code (`src/tinarrative/narrative/significance.py` and what it reads) on a clean `src/`, read the views on
   a cache of their own, then revert every file and delete the cache:

   ```sh
   tinarrative benchmark calibrate report --out build/calibration-rule-edit --view events --type <type>
   git checkout -- src/tinarrative && rm -rf build/calibration-rule-edit
   ```

   That edit is a class test only: never committed, never offered as a value.
6. **Hand over** a value or scoring question to `kind-calibration`, with the item in review, the deciding kind, the
   smell and the reason. A change the engine cannot express yet is recorded as **waiting on** its build issue, not
   tried around, and marked so the status shows when it lands:
   `python scripts/calibration_registry.py wait <number> --on <build issue>`.
7. **Record** each rejected try in the record with its reason, and each local rule edit as a local rule edit,
   naming the rule and what the views showed it moved.

Done when every row has a deciding kind, a class and a reason, and every row outside the seed reads left alone or
names the item it was commented on.

### 6. The triage checkpoint

Once, before filing outcomes. Show one table of smells, deciding kinds, classes, proposed changes and the
must-tell verdicts they would change. Reference question IDs on affected rows. Use a
[questionnaire](../../../docs/agents/asking-questions.md) for these three kinds of **live question**:

1. a thin theme: playstyle, or a fault?
2. a crowd event matching no entry: a blind spot of the list (`pending`), or noise to push down?
3. an episode stated by many events: acceptable as told, or a structural finding?

Every other cell is your call under this skill. A procedural question you want to ask
here is a gap in the skill: note it as friction (`instruction-silent`) and decide.

- **No live question**: show the table, in chat or in the record, and go on to step 7 without waiting.
- **Any live question, however marginal, with the dev in the conversation**: ask in chat and wait for the answer.
- **Any live question, without the dev**: run `python scripts/skill_friction.py post`, post the table and its printed
  text in the record, and file only what no answer bears on.

Done when the table is shown or posted, and every live question it raises has the dev's answer or is posted.

### 7. File

Run `python scripts/skill_friction.py post` first; its printed text goes in the record.

Everything filed goes under the item in review, or under the review issue for a theme, as `<number>`:

- **Value and scoring proposals** come from `kind-calibration`: a value proposal as a PR linking `<number>`, a
  scoring proposal as an issue with `--parent <number>`.
- **Structural findings**, one per issue, labelled `needs-triage` by the script:

  ```sh
  python scripts/calibration_registry.py file --kind "structural finding" --parent <number> --title "…" \
      --body-file body.md --type <type> --principle <id>
  ```

  The body: what the package shows, the direction rule it breaks, why no value or scoring proposal fixes it, and
  options at most. `--principle` names each principle the item stands on. A fragmented episode links #573.
- **A finding the dev decided at the checkpoint** is no longer a finding but build work: file it as above, then take
  it out of the registry with `gh issue edit <n> --remove-label calibration,needs-triage --add-label ready-for-agent`,
  its body saying what was decided. Its PR carries the `calibration` label for the evidence job. No review reads it
  again.
- **The record** lists what was examined and left alone, what was tried and rejected, what waits on which build
  issue, and every proposal and finding with its link.

End the review: `python scripts/calibration_registry.py record <number> --body-file record.md --end`. The item stays
open while anything it led to is open; whoever lands or declines the last of them closes it by hand with
`gh issue close <number>`, since no single PR knows it is the last. The record ends on a **Closing** line naming the
open items it waits on and that command, and your final message to the dev repeats it. With nothing left open, close
the item yourself.

Done when every row of the triage table is filed, commented, waiting or left alone in the record, the review has
ended, and the item is closed or its Closing line is in the record and your final message.

## Friction

Note friction as `docs/agents/skill-friction.md` says, at the moment it happens. A fault a hard rule could forbid
("a package never…") is friction. A fault that takes the editorial direction to call a fault is a structural finding.

## Stops

Whenever the run ends short of step 7, at a stop or anywhere else, run `python scripts/skill_friction.py post`
while you still have control and put its text in the record, which stays `in-review` so the status shows it as
unfinished.

Whatever the seed, you never:

- merge;
- edit `docs/editorial-direction.md`; a gap in it is a structural finding ("the direction is missing a rule");
- turn a `pending` must-tell entry into `added`; an unclear candidate is recorded as verdict unsettled;
- graduate a draft share, or commit context-rule code, without the dev's go on the issue;
- change `docs/calibration-principles.md` except by draft PR;
- change a smell threshold, except in a PR of its own with a reason about noise.
