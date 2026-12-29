---
name: kind-calibration
description: Calibrate one event kind's measure, base level, rise and drop shares, novelty, and reasons against the sample campaigns. Use when a calibration review hands over a kind, on an open calibration item about one kind, in the feature PR that adds an event kind, or when a kind's reason is stale; not for ordinary scoring or code work.
argument-hint: "<event type> [review or issue number]"
---

# Kind calibration

Judge **one event kind**: what separates its instances, its measure, its base level with its rise and drop shares, its
novelty, and their reasons. The result is a **value proposal** (a PR), a **scoring proposal** (an issue, then a draft
share), or the kind's reason itself.

Read first, every run: [the editorial direction](../../../docs/editorial-direction.md) (what each level means to a
reader), then [the calibration principles](../../../docs/calibration-principles.md) (how a base level, a scaling and a
novelty are judged), then [skill friction](../../../docs/agents/skill-friction.md) (noting what slows the run).
`CONTEXT.md`, ADR-0011 and ADR-0031 are for lookup. The views are documented on [the command
page](../../../docs/commands/benchmark.md#benchmark-calibrate-report); read a view's section there before acting on what
it prints.

Every PR description, issue and comment you post ends with this line, in italics and on a line of its own:

```markdown
> _Generated during agent-driven calibration review_
```

## Entry

You arrive with exactly one of these. Write down the commit you start from before anything else; every output of
step 5 names it.

- **A smell handed over by `calibration-review`**: the item in review, the kind, the smell and the reason the review
  wrote about the class of events before any try. Keep that reason; refine it, and never replace it with one fitted
  to a state you tried. Run the steps.
- **An existing calibration item**, a registry seed such as a scoring proposal filed earlier: what it states is
  the smell and its class is given. Run the steps; the output goes on that item (step 5), never in a new issue.
- **A new kind's feature PR**: the new kind's types, on the PR's branch. Run the steps; the kind merges with a
  reason, not `unexamined`.
- **A stale reason**: the kind's reason was judged under an earlier revision of its principle. Go to
  [Stale reason](#stale-reason).

Then read what is already open on the kind, so you comment on an item instead of duplicating it:

```sh
python scripts/calibration_registry.py --type <type>
```

## Steps

`<type>` is the kind's event type. A **tried state** is the flags you are trying, given to every command of step 4:
`--base <type>=<level>` for a base level; `--scaling <type>=<type>` to split the kind off its shared scaling, then
`--rise <type>=<share>` and `--drop <type>=<share>` on it; `--rule-off <type>` to retire the kind's context rule, so its
events score by the base level and shares; `--novelty <type>=<occurrences>` to lift the kind's first occurrences, or
`--novelty <type>=none` to try none on a kind that declares one; `--body-adjustment <type>=<tier>+<levels>/...`
(`frontier+1`, `ordinary-1`) to move a kind with a place reading by the tier of its theatres, or
`--body-adjustment <type>=none` to try none on a kind that declares one. A shared scaling's shares move every kind on it, so a
kind's own shares are tried on a split-off scaling ("A scaling belongs to the kind"). An unscaled kind skips step 2 and
the shares of step 3.

### 1. The instances and what separates them

If a measure depends on what a game quantity actually counts and the notes leave it open, use
[game-mechanics](../game-mechanics/SKILL.md) for that question. Judge its distribution on the sample campaigns.

```sh
tinarrative benchmark calibrate report --view tiers --type <type>
tinarrative benchmark calibrate report --view events --type <type> --tier all --one-line
```

For an atomic or reconstructed kind, add `--include-atomic` to both: the views list narrative events only by default.
The tiers view counts the kind's instances by level and tier; the events view with `--tier all` lists every one it
counts, with its label, level, tier and score. Drop `--one-line` to see what
decided each level. Name what makes one instance deserve more than another (who it happens to, how much
moved, why) and quote real events for each side.

Where the tiers view shows most instances `cited only`, they are steps of a larger narrative event. Find it with the
events view of the narrative types in the kind's theme (`benchmarks/themes.toml`), and judge each instance by what
that event already tells.

Done when that difference is one sentence a game quantity could test, or you can say that nothing separates the
instances. Instances that deserve different levels with nothing in the event to tell them apart are "No compromise
level": a scoring proposal or a structural finding, and the base stays where it is. Where what separates them is
being first (the first landing is recalled, the fifth is not), that is novelty, a value: step 3 gives the kind one
("Sources of variation") and judges the base on its late repeats. Where what separates them is where it happened (a
fight at Jupiter is recalled, one at a small rock is not), that is a body adjustment, a value on a kind with a place
reading: step 3 judges it under "Where it happened".

### 2. The measure

Does a measure the kind reads, or could read, test step 1's sentence?

- **Yes, and the kind reads it**: a value question, even where a context rule overrides it and should be retired.
  Go to step 3.
- **No, or it reads the wrong quantity**: a scoring question. First write the **quantity sentence**: the share
  held before, held after or moved, and of which world total, exactly. No number is tried before that sentence is
  settled. When you cannot settle it, put the question in the proposal. In conversation use
  [interactive grilling](../../../docs/agents/asking-questions.md) with events the measures would judge
  differently. Continue independent draft work. Then size the change:
  - **Straightforward**: a share of one quantity on the kind's own entities, with no context rule involved. Add a
    **draft share** ([Adding a draft](../../../docs/commands/benchmark.md#adding-a-draft)): a new `Measure` and its
    share function if needed, a `DraftShare` with custom `ShareReading` selectors where a reading must skip
    candidates, and the updated golden. This code is yours to write without the dev's go: a draft changes no real
    score. A draft is tried on existing narrative types only.

    ```sh
    make update-goldens TESTS=tests/benchmarking/test_calibration_golden.py
    ```

  - **Anything more**: it reshapes a context rule, or the quantity sentence is still open. No draft and no code
    before the dev's go on the proposal; its implementation then follows step 5, and calibration resumes on it as a
    value question once it lands.

Done when the measure is named and, for a scoring question, the quantity sentence is written.

### 3. Base level, rise and drop shares, novelty, reasons

```sh
tinarrative benchmark calibrate report --view distribution --type <type>
```

Judge them together: the **ordinary instance** is the one between the rise and drop shares, so neither is set
alone. Name the ordinary instance in game terms and judge it against the level meanings; that level is the base.
State the rise share as the smallest thing in the game whose instance still deserves one level more, and a drop
share only where the default width is wrong; the fraction is read from how the game distributes the quantity. On a
minor base nothing drops, so the drop share only sets how far apart the levels above are. Where the view cannot show
the quantity at the size you state it (a nation's total on a measure the view spreads per region), say where the
fraction came from; that is an open question for the proposal.

**Novelty.** Where step 1 found that a first deserves more than its repeats, or the kind already declares a
novelty, judge how many occurrences it lasts ("How long a novelty lasts"): name, in game terms, how many of the
thing stay news, and take the number from that. A novelty counts every occurrence of the kind alike, so a length that
depends on who the thing happens to or where cannot be declared; state the count it comes to. The evidence is a must-tell entry that names a first, or the plain sense
that the world met the thing as new only so many times. The base level is then judged again as the level of a late
repeat, not of the first: a novelty only lifts, so where the repeats should rest lower the base moves. A first that
is a fact of its own (a campaign milestone, a first presence on a body) has a kind of its own; its kind declares no
novelty, and neither does a kind whose every event is a first by nature.

**Body adjustment.** Where step 1 found that where it happened separates the instances, or the kind already declares
an adjustment, judge it under "Where it happened": say in game terms why the place matters to the kind, and name
only the tiers above or below its ordinary instance's. A kind without a place reading needs one first, a scoring
proposal. An adjustment for what the share already measures is a second share under another name.

Draft the reasons now as text; they go into the code in step 5, after the evidence block. Each names one principle
at its current revision (the marker on the principles page):

- the kind's `reason=Reason(Principle.<NAME>, "<what applies it>", revision=<n>)`, under "The ordinary instance" or
  "No compromise level";
- the scaling's `reason=` on its `ScalingSpec`, under "A share is a game quantity": the quantity the shares stand
  for. A split-off scaling becomes a `Scaling` member with its `SCALINGS` entry, as the readout's snippet writes it;
- the novelty's `novelty=Novelty(<occurrences>, Reason(Principle.HOW_LONG_A_NOVELTY_LASTS, "<how many stay
  news>", revision=<n>))`, beside the kind's base, under "How long a novelty lasts";
- the body adjustment's `body_adjustment=BodyAdjustment(((BodySignificance.<TIER>, <levels>),), Reason(
  Principle.WHERE_IT_HAPPENED, "<why the place matters>", revision=<n>))`, as the readout's snippet writes it, under
  "Where it happened".

`because` says what applies the principle in game terms: one line, no digit, no issue number, never the
principle's name or the level.

Done when every share has a game-quantity reason, the base has its reason, and a novelty, if any, has its length
and reason.

### 4. The check

Replay the tried state on every campaign:

```sh
tinarrative benchmark calibrate report --type <type> <tried state>
tinarrative benchmark calibrate report --type <type> --format json <tried state>
tinarrative benchmark calibrate report --view events,crowding --type <type> <tried state>
tinarrative benchmark calibrate report --view must-tell <tried state>
```

For an atomic or reconstructed kind, the events view lists its instances only with `--include-atomic`, which the
crowding view refuses: run `--view events --type <type> --include-atomic <tried state>` on its own.

Read three things one by one:

- the **movers**: every event that changes level (the JSON readout's `moved`, with labels; the events view marks
  `(code: …)`; the crowding view adds what each crowds out);
- the events **nearest each share**: the readout's Cut-offs section;
- every **must-tell candidate** of the kind: each candidate marked `*` in the must-tell view. A campaign without a
  must-tell list has none to read: it gives views, never verdicts, and the evidence block's "no verdict changes"
  then means nothing was checked there.

Everything else you read as counts: the readout's level counts per campaign. A worsened must-tell verdict is listed
first, never hidden; it may mean the entry is wrong rather than the state. Repeat steps 3 and 4 until the check
holds, recording each rejected try with its reason.

For a tried or declared novelty, read the novelty view too:

```sh
tinarrative benchmark calibrate report --view novelty --type <type> <tried state>
```

It gives, per campaign, the count of the kind's occurrences and the level each lifted occurrence reached. Read the
first of each campaign against any must-tell entry that names it, and the last lifted one against the level of a
repeat. A novelty marked **outlasts** lifts every event of the kind in every campaign: the samples cannot show where
it ends, and if you meant to lift them all, it is the base level that is wrong. Shorten the novelty or raise the
base instead. A novelty that outlasts only some campaigns is fine where its reason holds there.

For a tried or declared body adjustment, read the place view (`--view place`): per campaign, the kind's events at
each tier and their levels at the tried state and the code's. One marked as moving every placed event is a base
level under another name: raise or lower the base instead.

Done when each event read sits at the level it deserves, or is listed with why not.

### 5. The proposal

Run `python scripts/skill_friction.py post` first; its printed text goes into the PR description, issue or comment
below.

Every PR description follows [the template](../../../.github/pull_request_template.md) and
[its standard](../../../CONTRIBUTING.md#pull-requests): the reason goes under **Why**, and **Before / after** holds the
few events and verdicts from step 4 that show the effect. Never paste a generated evidence block or compare; the CI
evidence job posts the full effect as a comment.

- **Value proposal**: one PR, labelled `calibration`. Where no flag of the tried state expresses the change (a wrapper
  stripped of its scaling, a reason recorded on unchanged values), write it from a compare, as
  [below](#a-change-no-state-expresses). Otherwise generate the evidence block from the tried state *before*
  changing the code, since on the changed code that state is the code's and the block shows no effect:

  ```sh
  tinarrative benchmark calibrate report --format markdown --principle <id> <tried state>
  ```

  `--principle` names each principle your reasons apply, comma-separated. Then apply the readout's snippet and the
  reasons to the code; the snippet leaves a new scaling's `reason=` and a novelty's reason to you, for a retired rule
  says to remove the kind's `rule=`, and for a novelty tried as none says to remove the kind's `novelty=`. Regenerate
  the goldens and read their diff, then run `make check`:

  ```sh
  make update-goldens
  ```

  Update the tests that test the kind itself to its new values. A test that still fails uses the kind as a stand-in
  for something general, which a test should do on a synthetic kind: list it as an open question and leave it.

  Write the description from the block:

  - its `Calibration:` and `Touches:` lines, with `principles=`, copied as they are, outside any code block: the
    registry reads them;
  - under **Why**, the reason, about the class of events, standing on its own;
  - under **For reviewers**, the command that replays the tried state on the base commit, and the coverage where it
    is thin:

    ```sh
    # at <base commit>
    tinarrative benchmark calibrate report --state '<state hash>'
    ```

  Open it as a draft PR when a must-tell verdict worsened, when coverage is thin on everything it touches,
  or when an open question is left from step 3 or the tests. End with the questions needing input.
- **Scoring proposal, new**: an issue with the reason, the event types, the quantity sentence, the measure, and
  example events from the events view, filed with the registry script, which writes its two lines, labels it and
  links it; add `--parent <number>`, the item in review or the review issue, when a review handed the kind over:

  ```sh
  python scripts/calibration_registry.py file --kind "scoring proposal" --title "…" --body-file body.md \
      --type <type> --measure <measure> --principle <id>
  ```

  For a straightforward candidate the add-draft PR follows at once; once a draft is declared, the evidence block
  carries its section.
- **Scoring proposal, existing item**: a comment on the item with the reason, the quantity sentence or the question
  that blocks it, and the draft's numbers if there is a draft; then the add-draft PR. **Stop**: graduating or
  implementing waits for the dev's go on the item.
- **Reshaped context rule, implemented** after the dev's go: one PR, labelled `calibration`, written from a compare, as
  [below](#a-change-no-state-expresses).
- **New kind's feature PR**: the values and the reasons go into the kind's declaration in the PR itself, and its
  description gets the reason and what step 4 read. A `/calibration` comment on the PR runs the CI evidence job,
  which shows the new kind's effect between base and head.
- **From a review**: link the result in the review's record and record each rejected try there with its reason.
  Called on its own, record them in the PR or issue.

#### A change no state expresses

A compare of the reports before and after the change stands in for the evidence block:

```sh
# before changing the code
tinarrative benchmark calibrate report --view narrative,must-tell,smells,distribution,novelty,place --format json > base.json
# after changing it
tinarrative benchmark calibrate report --view narrative,must-tell,smells,distribution,novelty,place --format json > head.json
tinarrative benchmark calibrate compare base.json head.json --out compare.md
```

The description has the reason, an excerpt of `compare.md`, and two lines written by hand: `Calibration: value proposal`
or `Calibration: scoring proposal`, and a `Touches:` line that names the changed event types under `types=`, plus
`principles=`. The label runs the CI evidence job; a `/calibration` comment reruns it.

## Stale reason

The principle's revision rose, so its text may now say something the reason was not judged against. A kind's
base, a scaling's shares and a novelty's length each have a reason of their own and go stale apart; the list a
raised revision prints names each as `kind`, `scaling` or `novelty`. Read the
principle's current text and the change that raised it (`git log -p docs/calibration-principles.md`), then
re-judge the kind under the new text:

- **Restated**: the reason still holds. Raise its `revision=` to the principle's current one, rewording `because`
  only if the new text asks it. This changes no level and needs no evidence block: a PR whose description names the
  principle, both revisions and why the reason still holds.
- **Replaced**: another principle or another `because` fits. While the level and shares still stand, the PR is as
  for a restatement. When they no longer do, run the steps from step 1.
- **Returned to `unexamined`**: you cannot judge it under the new text. Set `reason=UNEXAMINED` and say what is
  missing.

## Stops

Whenever the run ends short of step 5, at a stop below or anywhere else, run `python scripts/skill_friction.py post`
while you still have control and put its text in what you leave behind.

Whatever the entry, you never:

- merge;
- edit `docs/editorial-direction.md`; a gap in it is a structural finding ("the direction is missing a rule");
- turn a `pending` must-tell entry into `added`;
- graduate a draft share, or reshape a context rule, without the dev's go on the issue;
- change `docs/calibration-principles.md` except by draft PR.
