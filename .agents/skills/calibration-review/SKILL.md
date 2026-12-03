---
name: calibration-review
description: Review the narrator package's base levels, scalings and spread of levels against the sample campaigns, from one seed (a theme, a calibration item, or a newly admitted sample or must-tell list). Use when the dev starts a calibration review or asks how the package's levels hold up against the samples; not for one kind's values, ordinary scoring or code work.
---

# Calibration review

Judge, for one **seed**, whether the narrator packages of every reviewable sample campaign state what the editorial
direction asks, and turn each **smell** into a value proposal, a scoring proposal, a structural finding, or a reason
to leave it alone. A review decides that an event kind needs a change; `kind-calibration` works the change out. The
dev starts every review. Beyond the review issue itself, nothing is filed before the triage checkpoint.

Read first, every run, in this order: [the editorial direction](../../../docs/editorial-direction.md) (what each
level means to a reader), then [the calibration principles](../../../docs/calibration-principles.md) (how a level
and a scaling are judged), then [skill friction](../../../docs/agents/skill-friction.md) (noting what slows the
run). `CONTEXT.md`, `benchmarks/themes.toml` and ADR-0011 are for lookup. The views are documented on
[the command page](../../../docs/commands/benchmark.md#views); read a view's section there before acting on what it
prints.

Every issue, PR description and comment you post ends with this line, in italics and on a line of its own:

```markdown
_Generated during agent-driven calibration review_
```

## Seed and scope

Exactly one seed, named by the dev:

| Seed | Seed filter | Ends in |
| --- | --- | --- |
| **Theme** | `--theme "<theme>"` | Proposals and findings |
| **Calibration item** (a request, a scoring proposal, a finding) | its Touches line: `types=` as `--type`, `themes=` as `--theme` | Proposals and findings |
| **Newly admitted sample**, or a sample's newly admitted must-tell list | none: the whole package | A **survey**: no proposals; a ranked list of themes and items to review next, each with the smell that put it there |

A must-tell list that arrives after its sample's admission seeds a survey of that campaign, as its admission did:
the list's verdicts are new evidence on a package already surveyed without them.

A request whose Touches line says `unknown` has no filter yet: name the event types it is about from its text, and
use those.

- The scope is **every reviewable campaign**: each campaign in `benchmarks/samples/samples.json` without
  `prefix_of`. A campaign without a must-tell list gives views and smells, never verdicts.
- The seed bounds the **smells**, not the kinds. A smell inside the seed is followed to the kind that decides its
  level, even one outside the theme's type list (a cited atomic kind, a war arc holding the theme's outcome).
- A smell outside the seed is noted on the review issue as examined and left alone, or commented on an existing
  item. It is never chased.

## Steps

### 1. Open the review issue

It is your claim, so it comes before any view. Write the body: the seed, the campaigns, the commit
(`git rev-parse HEAD`) and the calibration state, which is the code's (no `--state` hash). File it under
"Calibration reviews" with the seed filter as its Touches line; a survey names every theme of `themes.toml`, as its
scope is the whole package:

```sh
python scripts/calibration_registry.py file --kind review --title "Calibration review: <seed>" \
    --body-file body.md --theme "<theme>"
```

A seed that is a registry item adds `--seed <number>`: the item stays under the root, blocked by the review, which
closes it when it ends. From here on the review issue's body is the review's record; edit it as each step ends.

Done when the script prints the issue's URL.

### 2. The registry

```sh
python scripts/calibration_registry.py --theme "<theme>"
```

Give it the seed filter (`--type <types>` for an item; nothing for a survey). Name every listed item on the review
issue as related or unrelated, including each unsorted request. **Stop** if an open review other than yours overlaps
the scope: ask the dev before going on.

Done when every listed item is named on the review issue.

### 3. The scope

Read, for the review issue:

- the theme's entry in `themes.toml`: its description and event types;
- each reviewable campaign's `profile` in `samples.json` (`player_faction`, `non_standard`, `longest_gap_days`), and
  whether it has a must-tell list;
- for a survey, the seeded campaign's `as-found.md` beside its saves.

Done when the review issue names each campaign with its must-tell status and anything non-standard in its profile.

### 4. The headline views

Run at the code's state, every campaign, with the seed filter:

```sh
tinarrative benchmark calibrate report --view period,theme,tiers,smells --theme "<theme>"
tinarrative benchmark calibrate report --view must-tell
tinarrative benchmark calibrate report --view distribution --theme "<theme>"
tinarrative benchmark calibrate report --theme "<theme>"
```

The theme view exists for a theme seed only; an item or a survey runs `--view period,tiers,smells` with its own
filter. The must-tell view reads every type and refuses a filter: read the entries the theme view or the smells view
names. The readout (the last command) and the theme view give each type's coverage label and reason; the
distribution view gives each scaling's.

Copy to the review issue, as rows:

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
   tinarrative benchmark calibrate report --view events --type <type> --campaign <campaign> --periods <period>
   tinarrative benchmark calibrate report --view must-tell --campaign <campaign> --entry "<title>"
   ```

   Add `--concern <name>` for a repeats smell and `--tier all` for evidence; `--one-line` to scan, without it to see
   what decided each level. A concern is a name the entity held (`United States of America`, not `USA`); look it up
   with `--view names --name <name> --campaign <campaign>`.
2. **Name the judge**: for each event, what decided its level, from its `decided by`: its own share, a context rule,
   or a cited event. A wrapper, or a reading pinned by its evidence, is judged at the deciding kind; a change to the
   visible kind's base would move nothing.
3. **Write why** they landed there, about the class of events, not the instances.
4. **Classify** against the direction's level meanings:
   - **Value proposal**: the deciding kind's measure orders the instances right; only a base level or a share sits
     wrong.
   - **Scoring proposal**: nothing the deciding kind reads tells the instances apart, or it reads the wrong quantity,
     or a context rule decides them.
   - **Structural finding**: what exists to be scored is wrong: an event kind, a narrative rule, a catalog line,
     missing content. An episode stated by many top-level events through a shared constituent (Europe reunified
     under a dozen war arcs) is the case of
     [Narrative events: arcs wider than one war or merger](https://github.com/fmilichovsky/TICampaignAnalyzer/issues/573).
   - **Left alone**: it fits the direction.
5. **Write the reason** about the class before trying any state. A `--base` try that tests the class (does lowering
   the evidence move any reading?) is yours; the values are `kind-calibration`'s.
6. **Hand over** a value or scoring question to `kind-calibration`, with the review issue, the deciding kind, the
   smell and the reason. A change the engine cannot express yet is recorded on the review issue as **waiting on**
   its build issue, not tried around.
7. **Record** each rejected try on the review issue with its reason.

A survey takes moves 1 and 2 only, and names the theme or item each smell belongs to.

Done when every row has a deciding kind, a class and a reason, and every row outside the seed reads left alone or
names the item it was commented on.

### 6. The triage checkpoint

Once, before anything is filed. One table: smell, deciding kind, class, proposed change, the must-tell verdicts it
would change, and any of the three **live questions** it raises:

1. a thin theme: playstyle, or a fault?
2. a crowd event matching no entry: a blind spot of the list (`pending`), or noise to push down?
3. an episode stated by many events: acceptable as told, or a structural finding?

Only these three are asked; every other cell is your call under this skill. A procedural question you want to ask
here is a gap in the skill: note it as friction (`instruction-silent`) and decide.

With the dev in the conversation, ask in chat. Otherwise run `python scripts/skill_friction.py post`, post the table
and its printed text on the review issue, and file only what no answer bears on.

Done when every live question has the dev's answer or is posted.

### 7. File

Run `python scripts/skill_friction.py post` first; its printed text goes on the review issue.

- **Value and scoring proposals** come from `kind-calibration`: a value proposal as a PR linking the review, a
  scoring proposal as an issue with `--parent <review>`.
- **Structural findings**, one per issue, under the review; the script labels each `needs-triage`:

  ```sh
  python scripts/calibration_registry.py file --kind "structural finding" --parent <review> --title "…" \
      --body-file body.md --type <type> --principle <id>
  ```

  The body: what the package shows, the direction rule it breaks, why no value or scoring proposal fixes it, and
  options at most. `--principle` names each principle the item stands on. A fragmented episode links #573.
- **A survey** files nothing: it posts the ranked list on the review issue, themes and items most likely to change
  the seeded campaign's package first, each with its smell.
- **The review issue** lists what was examined and left alone, what was tried and rejected, what waits on which
  build issue, and every proposal and finding with its link. It closes when its proposals are merged or declined; a
  survey, once its list is posted.

Done when every row of the triage table is filed, commented, waiting or left alone on the review issue.

## Friction

Note friction as `docs/agents/skill-friction.md` says, at the moment it happens. A fault a hard rule could forbid
("a package never…") is friction. A fault that takes the editorial direction to call a fault is a structural finding.

## Stops

Whenever the run ends short of step 7, at a stop or anywhere else, run `python scripts/skill_friction.py post`
while you still have control and put its text in what you leave behind.

Whatever the seed, you never:

- merge;
- edit `docs/editorial-direction.md`; a gap in it is a structural finding ("the direction is missing a rule");
- turn a `pending` must-tell entry into `added`; an unclear candidate is recorded as verdict unsettled;
- graduate a draft share, or write context-rule code, without the dev's go on the issue;
- change `docs/calibration-principles.md` except by draft PR;
- change a smell threshold, except in a PR of its own with a reason about noise.
