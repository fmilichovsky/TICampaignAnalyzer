# Benchmarks

Two things are measured on real campaigns: the size of what `events --narrative --format json` and `narrate` hand to
an LLM (package size, below), and how long `events` takes ([runtime](#runtime)). Pull requests that touch the pipeline
get the first by themselves; both run [on demand](#workflow-runs).

```text
benchmarks/
  samples/<campaign>/*.json.xz   # real saves, one directory per campaign, xz-compressed
  samples/samples.json           # the manifest: size and SHA-256 of every file, a description and a profile per campaign
  matrix.toml                    # the events and narrate runs made against every campaign
  config.toml                    # the settings file every run is given: empty, so the code's defaults apply
  themes.toml                    # the themes a calibration review reads a campaign by
  samples/<campaign>/must-tell.toml  # optional: the episodes a campaign's history has to contain
```

The tool is `tinarrative benchmark metrics`. Its CLI code runs from the current checkout; it runs `events` and
`narrate` with the interpreter it is given (`--python`) and reads their output, so the same checkout can measure any
revision. Progress is shown as one aggregate terminal line while campaigns continue to print their completed run trees.

## What is measured

`measure` decompresses each campaign into a temporary directory and runs every matrix entry against it:

- each `[[events]]` run writes one package, `packages/<campaign>/<id>.json`;
- each `[[narrate]]` run plans the package of the `events` run it names, with `narrate --package`, and writes
  `narrate/<campaign>/<id>/` (the plan and the requests). It never passes `--send`, so nothing is contacted.

`[[events]]` entries whose args match once `--min-significance` and `--constituents` are removed form a group, and
each group is one `events` process that analyses the campaign once and writes every entry's package with
`events --output MIN_SIGNIFICANCE:CONSTITUENTS:PATH`; an entry without either option gets the `events` default. A
failed process records its failure on every entry of its group. A revision whose `events --help` has no `--output`
runs every entry as a process of its own, printing its package.

The campaigns are measured at once. Within a campaign every `events` process starts at once, and each `narrate` run as
soon as the package it plans is written. `--jobs` bounds the commands running together (default: the CPU count). A
grouped process gets `events --jobs max(1, jobs // processes)`, `processes` being the groups times the campaigns; in
the per-entry fallback each process gets `events --jobs 1`, so the runs do not each start workers. Either is passed
only when the revision measured takes `--jobs`. Each `events` process holds a whole campaign in memory, so lower
`--jobs` on a machine with little RAM. The log shows one tree per campaign, `events` processes (named by their entries)
and `narrate` runs with their times, written in one piece when the campaign is done.

Every command is given `--config config.toml`, and `TINARRATIVE_CONFIG` is removed from its environment. A failing
run is recorded with its exit code and the end of its stderr. For an over-budget `narrate` run, the record also holds
the tokens the largest interval needs. `metrics.json` holds, per campaign and run:

| Run | Metrics |
| --- | --- |
| `events` | `bytes` as written; `chars` of the compact JSON a request embeds; `est_tokens` (`chars` ÷ `--chars-per-token`, 2.4 by default, as `narrator.chars_per_token`); `counts` of narrative events (also by significance), atomic and inferred events, glossary entries and saves; `members` |
| `narrate` | `chapters`, `estimate_total` and `estimate_max` from `plan.json`, the request `chars` split into `system`, `block` (request block and framing) and `package`, `members` summed over the chapter packages, `per_chapter`, `prompt_version` |

`members` maps each member path to its compact characters, key included, summed over list elements:
`saves[].situation.nations[].allies` is the allies of every nation of every save. Paths go at most four keys deep. A
mapping keyed by ID (more than 30 keys) is not broken down.

Characters and estimated tokens are exact for what is sent. Real tokens depend on the model's tokenizer, so compare
the estimates with each other, not with a provider's bill.

`measure --campaign NAME` measures only the named campaigns, and `merge` combines per-campaign `metrics.json` files into
the one that `compare` reads; see the [command page](../docs/commands/benchmark.md#benchmark-metrics-merge).

## Workflow runs

| Workflow | On a pull request | On demand |
| --- | --- | --- |
| [`package-metrics.yml`](../.github/workflows/package-metrics.yml) | when it touches `src/tinarrative/` outside `benchmarking/`, and on each push | **Run workflow** |
| [`runtime-metrics.yml`](../.github/workflows/runtime-metrics.yml), [`calibration-metrics.yml`](../.github/workflows/calibration-metrics.yml) | never by themselves | a comment that is exactly `/benchmarks`, by any user, or **Run workflow** |

**Run workflow** compares the selected branch with the default branch; the other triggers compare the pull request's
base and head. A new push cancels the package run of an older one. `/benchmarks` does not start the package workflow,
because that run would cancel the automatic one. Measurements are informational and never fail because of a change.

In these workflows and in calibration evidence below, the base commit is the merge base of the base branch and the
head: where the head's branch left it, or last merged it. With a newer base commit, changes that only the base branch
has would read as undone by the head.

The package workflow reads the campaign list from `samples.json` and runs one measure job per campaign and side
(`fail-fast: false`, so a failing campaign does not cancel the others), so its wall time follows the longest campaign
rather than the number of campaigns. Each job installs only its side and measures its campaign with the head
checkout's CLI, samples, matrix and settings. A final job merges each side's per-campaign results with
`benchmark metrics merge`, installs the base beside the head to `plan` the same packages with both, runs `diff` and
`compare` and uploads both sides' merged outputs and those plans as the `package-metrics` artifact so any package or
request can be diffed locally.

It keeps two comments on the pull request:

- the [package diff](#the-package-diff), on every run, linking the full diff as an artifact of its own;
- the size report, only when a package or a chapter plan differs. When a later push makes them identical again, the
  comment says so. A changed narrator prompt alone does not count, because it leaves the packages as they are:
  **Run workflow** always posts the sizes.

A failed run says so in both, creating only the first. A pull request from a fork has a token that cannot comment, so
there both reports are only in the job summary, where every run writes them.

The size report:

- **Highlights**: the runs whose estimate changed by at least 1%, or that have a member whose change is at least 1% of
  the package, largest first. Each row names the members that changed most. A member's change is shown on the most
  specific member that explains it, so dropping one field reads as that field and not as every mapping above it.
- **Open the charts**: a link at the top of the comment, and of the job summary, to the cost chart page described
  below.
- **Request cost trends**: one Mermaid line chart per campaign, collapsed: the minimum cost of every interval of the
  `default` run's package, from its `costs.json`, as the head's total, the base's total and the `default` run's budget.
  The charts have no titles; one line above them gives each line's colour code, which GitHub shows with a swatch, and
  the colours are mid tones that read on GitHub's light and dark themes. The head is drawn last, so it stays visible
  where the base equals it. A side that wrote no `costs.json`, or whose intervals differ, is named
  as missing, never drawn as zeros. Within the comment's size limit the trends come before the member breakdowns.
- **`events` packages** and **`narrate` plans**: every run, base → head where the two differ.
- **Member changes**: per changed run, the members holding at least 1% of the package and every changed member. When
  nothing changed, the section shows the members of each campaign's first `events` package instead.
- **Notes**: runs that fail on one side only, a changed narrator prompt, or matrices or samples that differ between
  the sides.

### The cost chart page

`compare` also writes `report.html` beside the report
([ADR-0026](../docs/adr/0026-cost-charts-are-drawn-in-python.md)), and the compare job uploads it unzipped as the
`package-metrics.html` artifact, which GitHub opens in the browser for signed-in users. The zipped `package-metrics`
artifact does not hold it. The page holds charts only; the tables stay in the comment. Its header names both sides
and links the run, and each campaign gets:

- the minimum interval costs at full width: the head's parts stacked, against every budget the matrix plans that
  package with. A lane under the chart draws each interval's head total minus its base total, above or below a zero
  line on its own scale, so a change of a few per cent shows that the bars alone would hide. The tooltip gives both
  totals and the difference;
- below it, the base's and the head's planned chapters of the `default` run side by side on one y-scale.

What a side lacks is named under "Missing: …", never drawn as zeros. GitHub Pages previews were rejected: they need
`contents: write`, which a job that runs a pull request's code should not have.

The artifact link redirects to a short-lived signed URL on GitHub's blob storage, which serves the page inline as
`text/html` with no Content-Security-Policy. A probe page checked in November 2026 showed that the page's inline
`<style>`, its `style` attributes and its inline script all work there. The page's own tooltips therefore work, and
the page would still read without its script (ADR-0026). The probe's native SVG title showed no tooltip on hover.
That does not matter while the script runs, because the script replaces native titles with its own tooltip.

## Running it locally

```sh
make package-metrics PYTHON=.venv/bin/python        # this tree → build/package-metrics/
```

To compare with another revision, install that revision into its own environment and measure it with this script:

```sh
git worktree add ../tinarrative-main main
python3 -m venv ../tinarrative-main/.venv && ../tinarrative-main/.venv/bin/python -m pip install -q ../tinarrative-main
    .venv/bin/python -m tinarrative.cli benchmark metrics measure --python ../tinarrative-main/.venv/bin/python \
    --out build/package-metrics-main --label main
.venv/bin/python -m tinarrative.cli benchmark metrics compare build/package-metrics-main/metrics.json \
    build/package-metrics/metrics.json --out build/package-metrics/report.md
```

To see how the packages' content differs, not their size, diff the two output directories:

```sh
.venv/bin/python -m tinarrative.cli benchmark metrics diff build/package-metrics-main build/package-metrics \
    --out build/package-diff/diff.md
```

To add what only the chapters change, plan the packages with both revisions first and pass the plans to `diff`:

```sh
.venv/bin/python -m tinarrative.cli benchmark metrics plan build/package-metrics-main build/package-metrics \
    --base-python ../tinarrative-main/.venv/bin/python --out build/package-plans
.venv/bin/python -m tinarrative.cli benchmark metrics diff build/package-metrics-main build/package-metrics \
    --plans build/package-plans --out build/package-diff/diff.md
```

## The package diff

[`benchmark metrics diff`](../docs/commands/benchmark.md#benchmark-metrics-diff) writes the
[package diff](../CONTEXT.md) of the `major` packages, the ones `narrate` builds by default. It shows effects its
author did not notice, so nothing is left out silently: it checks its totals against its groups and exits with an
error when they differ, and only excerpts are ever cut for length.

- **Edits are grouped by the events they occur in**, not by kind first: one rule applied to every kind would read as
  dozens of near-identical sections. Grouping by everything that happens to an event was rejected too, because
  optional fields multiply the groups.
- **No model writes any part of it.** Nothing would show what a written summary left out.
- **An event is paired by what it centers on when its ID changed**, with the calibration compare's own matching. The
  same type and dates are not enough, and neither is the same actor, because a space campaign has sides and no actor.
  Both sides are read by one set of kind declarations, head's first, so a changed role does not unpair a kind.
- **`trivial-all` says where an event that left went**, and whether an unexercised kind has any event. An event that another one absorbed is
  recognized by its constituents: most of them are now cited by an event that did not cite them before. Fewer do not
  count, because one change is often cited by the events of several nations.
- **The parsed packages are compared**, not their text: a text diff of two long packages takes minutes.
- **Chapters are compared by planning one package with both sides' code.** Comparing each side's own requests would
  repeat every package edit. The prompt is blanked while planning, because its length alone moves the chapter bounds.
  Where the code moves them, head plans once more at base's bounds and that plan is compared, because an event carries
  other fields in a chapter that ends elsewhere. This reaches into the planner's internals; when a revision has
  rebuilt them, only the chapters with equal bounds are compared, and the report says how many are not.
- **It is informational.** No content change fails it. Sizes stay in the package metrics, and verdicts, smells and
  package-level crossings in the calibration evidence.

`measure` also writes `kinds.json`, read with the measured revision's own interpreter, so that the diff can name the
added or changed kinds the samples do not exercise. A revision whose kinds cannot be read gets none, and the diff says
so.

## Adding a run

Add an entry to `matrix.toml`. An `[[events]]` entry needs an `id` and its `args`. A `[[narrate]]` entry also names the
`package` (an `events` id) it plans. Every combination is run against every campaign, so a run that cannot succeed for
one campaign records its failure. That failure is still a measurement: the budget a campaign needs falls as the
package shrinks.

## Runtime

`tinarrative benchmark runtime measure` times one `events` run per campaign: the matrix entry named by `--run`, which
defaults to `major`. It runs commands one at a time, because concurrent runs would slow each other down. With
`--base-python` it measures a second interpreter as the base, alternating with `--python` and reversing the order on
every other repeat, so a machine that slows down during the run slows both sides alike. Each side keeps its fastest of
`--repeats` runs.

Each run sets `TINARRATIVE_TIMING=1`, so `events` adds the stage seconds of its
[timing lines](../docs/debugging.md) to its log: survey, decode, normalize, situation, diff, analyzers,
reconstruction, significance and aggregation. The wall time not covered by any stage is `other`: start-up,
rendering and writing the output. Peak memory is the child process's maximum resident set. `events` runs with its
default worker count, so where it starts workers the stages are CPU seconds summed over them, `other` is not shown
and `total` is the measure to compare. Peak memory then sums the `memory` line of every process, an upper bound. A revision older than
the timing lines reports wall time and peak memory only. The runtime JSON also holds the seconds of every interval
(including loading its later save) and of every narrative rule.

`report` writes the Markdown. It shows base → head per campaign and stage. A change goes in bold, and under
**Highlights**, when it is at least 10% and 0.5 s and more than twice the spread (slowest less fastest) of either
side's runs, because a laptop's timings easily move by 10% from one run to the next. The report also gives each
side's interval growth (the mean seconds of the last third of the intervals over the first third, which stays near
×1 when cost per save is flat) and the slowest narrative rules. Rising growth, or a rule that keeps getting slower,
is the sign of superlinear cost.

[`.github/workflows/runtime-metrics.yml`](../.github/workflows/runtime-metrics.yml) measures each sample campaign in a
separate job. Each job measures the base and head on the same runner, with three repeats, and a final job combines the
results with [`benchmark runtime merge`](../docs/commands/benchmark.md#benchmark-runtime-merge) into the report.
Timings from different runners are not comparable, which is why each campaign's two revisions stay together.

[`.github/workflows/calibration-metrics.yml`](../.github/workflows/calibration-metrics.yml) times the calibration
server (see [Samples](#samples)) in one job, not a per-sample matrix: all sample campaigns go into one table. It
installs base and head in their own environments on one runner and runs head's
[`benchmark calibrate time`](../docs/commands/benchmark.md#benchmark-calibrate-time) with `--base-python`. The base's
interpreter extracts that revision's own table from the samples in the base checkout (`--base-samples`) and answers
the same request list through its own server handler, so a
change to the replay or the server, or to a sample, shows its effect. (The request list is built from head's table; a
request the base's table cannot answer is `n/a`.) An answer type the base cannot give, such as the summary answer
before it exists, is reported as `n/a`. The comment has its own marker and lists, per request type, base and head
median and p95 seconds and answer bytes, with each table's row count. Both sides answer every request once, untimed,
before the first round, so the figures are warm: no timing pays a cache's first use, such as a new choice of switched
base levels.

[`.github/workflows/calibration-evidence.yml`](../.github/workflows/calibration-evidence.yml) shows the full effect of
a calibration pull request, whose description holds only an excerpt. It runs on any pull request labelled
`calibration` from a branch of this repository, on labelling and on each push while labelled, when any user comments
exactly `/calibration` on a pull request, and from **Run workflow**. Base and head run in parallel jobs, as the
package workflow's sides do: each checks out and installs only its own revision, extracts its own table from its own
samples and prints the report's `narrative`, `must-tell`, `smells` and `distribution` views as JSON. A final job's
[`benchmark calibrate compare`](../docs/commands/benchmark.md#benchmark-calibrate-compare), with head's code, diffs
the two view outputs, never the tables, so a table schema change cannot break it. A base too old to print the views
gets a comment saying there is no base to compare; any other failure fails the run. The comment has its own marker;
the `calibration-evidence` artifact holds both sides' JSON. The description names the comment and never copies it.

Locally:

```sh
make runtime-metrics PYTHON=.venv/bin/python          # this tree → build/runtime-metrics/
.venv/bin/python -m tinarrative.cli benchmark runtime measure --python .venv/bin/python \
    --base-python ../tinarrative-main/.venv/bin/python --base-label main --repeats 2 --out build/runtime.json
.venv/bin/python -m tinarrative.cli benchmark runtime measure --samples ~/saves --campaign latest \
    --out build/runtime-long.json                      # any save directory, for a longer campaign
```

The second command needs a base environment, set up as in [Running it locally](#running-it-locally).

## Samples

These are the only real saves the repository holds, and an exception to the fixture rules in
[CONTRIBUTING.md](../CONTRIBUTING.md#fixtures-and-real-data): they are never fixtures. The sample tests
(`make samples`, [testing](../docs/testing.md#sample-tests)) read them, asserting only invariants that hold for any
campaign, and the manifest test hashes them. They are compressed, whole saves, left unedited. Each campaign
directory holds consecutive saves of one campaign, so that grouping finds a single campaign there.

To add or refresh a campaign, run `tinarrative benchmark sample NAME PATH`. Pass a directory to select one of its
detected campaigns with `--campaign SELECTOR` (or the interactive picker), or pass one or more save files directly.
An import replaces the current files for `NAME`; invalid explicitly listed saves reject the import before replacement.
In a terminal, progress on stderr names the current phase and file count.

For example:

```sh
tinarrative benchmark sample protectorate ~/saves --campaign protectorate
```

The utility compresses new or changed saves, reuses unchanged files with the same name, moves them into the sample
directory and refreshes `samples.json`. To add or refresh a campaign manually:

1. Pick saves that differ in what they exercise: game phase, number of narrative events, chapter count. Avoid adding a
   campaign that only repeats an existing one. Every campaign multiplies the run time.
2. Check that none of them carries a machine path or an account identifier. This must print nothing:

   ```sh
   grep -l -i -E '/Users/|/home/|C:\\\\|AppData|steamid|steam_id|"steam' real_saves/<files>
   ```

3. Run `tinarrative benchmark sample <campaign> <save-directory>` (or list the selected save files). Supply
   `--description` to write the campaign description; otherwise add one to `samples.json` if it is missing.
4. Review the campaign's runs in `matrix.toml` and add entries where needed. Run
   `tinarrative benchmark metrics samples` until it reports nothing, then `make samples-fast`.

A pull request that changes the samples or the matrix measures both sides with the new ones, so its report compares
code only. The next pull requests measure against the new samples from then on.

### Admitting a sample

Samples arrive one at a time. Admitting a campaign records what it adds to the coverage and how the calibration so
far carries over to a campaign it was not made on, before any proposal cites it. In order:

1. **Judge that it is ordinary play.** Challenge runs and speedruns are not admitted. The judgement is the dev's and
   is not recorded.
2. **Import it** with `tinarrative benchmark sample`, as above. For a campaign new to `samples.json`, the import
   then refreshes the calibration cache, prints the coverage delta (the event types and measures the campaign stops
   being thin for) and writes `samples/<campaign>/as-found.md`: what
   `benchmark calibrate report --campaign <campaign>` gives at the code's state, with the `period`, `tiers` and
   `smells` views and, if the campaign has a must-tell list, the `must-tell` view, under the commit it was run at.
   The report is written once and never refreshed; a later import of the campaign keeps it, as it keeps the
   must-tell list. Commit it with the sample.
3. **Dissect the recollection**, if there is one, with the `recollection-dissection` skill. A recollection is
   optional; a campaign without one has no must-tell list.
4. **Survey the sample** with the `calibration-survey` skill. A must-tell list that arrives later seeds a survey
   of its own, which records the list's verdicts; the as-found report stays as it is.

A campaign whose [profile](#profile) marks it non-standard is admitted like any other. It counts for the must-tell
checks, the coverage and the as-found report; the distribution view leaves it out unless given
`--include-non-standard`.

The campaigns that were samples before admission existed have no as-found report: the calibration so far was made on
them. None is written for them afterwards, as it would read the calibration on the campaigns it was tuned on.

A campaign that is a leading slice of another carries `"prefix_of": "<other campaign>"` in `samples.json`. A refresh
keeps the field, as it keeps the description, and the calibration table extraction skips such a campaign, because its
events are already in the longer one.

The samples also feed the share calibration: `tinarrative benchmark calibrate open` serves a page that replays their
events at other share references, and `tinarrative benchmark calibrate report` prints the same readout
([command page](../docs/commands/benchmark.md#benchmark-calibrate-open)).

`tinarrative benchmark calibrate time` measures how long the calibration server takes to answer a fixed list of
requests against those samples ([command page](../docs/commands/benchmark.md#benchmark-calibrate-time)). On the two
full campaigns (`protectorate` and `resist-long`, about 118,000 table rows), a full answer takes about 0.95 s at the
median and 1.0 s at p95 and is about 1.46 MB; a sweep request, which asks for full answers, costs the same; a type
filter takes about 1.3 s (p95 1.5 s) and is 1.40 MB. Timings vary with the machine.

### Profile

Every campaign entry carries a `profile`, computed from its saves by `benchmark sample` on import and by
`benchmark metrics samples --update` for the samples already there; `benchmark metrics samples` reports a campaign
without one, or whose profile counts a different number of saves than are listed. Where a save records each setting
is in [campaign settings](../docs/game-data-notes/campaign-settings.md).

| Field | Meaning |
| --- | --- |
| `player_faction` | The human player's faction template name, such as `ResistCouncil`. |
| `difficulty` | The difficulty preset, such as `Normal`. |
| `custom_difficulty` | Whether difficulty modifiers were customized beyond the preset. |
| `scenario` | `master/scenario` template names, such as `FullScenario/2026Scenario`. |
| `mods` | Whether mods were used at any time. |
| `alien_progression_speed`, `research_speed` | The speed settings as multipliers; 1.0 is 100%. |
| `first_save`, `last_save` | The game dates of the earliest and latest saves. |
| `saves` | The number of save files. |
| `longest_gap_days` | The longest stretch of game days between two consecutive saves. |
| `non_standard` | Why the campaign is not a standard game; empty when it is. |

A setting no save carries is `null`, and a setting the saves disagree on is `null` too. `non_standard` names each
setting that departs from a standard game (`STANDARD` in
[`profile.py`](../src/tinarrative/benchmarking/profile.py); the faction set is checked there as `factions` without
being a profile field), as `<field>`, `<field> changes` or `<field> unknown`: an unknown setting never reads as
standard.

## Themes

`themes.toml` lists the [themes](../CONTEXT.md) a calibration review reads a campaign by. Every declared event type
sits in at least one theme or in `[unthemed]`, so a new event type is always a decision
(`tests/benchmarking/test_calibration_themes.py`). A theme is no weight and no quota: a thin theme in a campaign is a
finding to read. `events`, `narrate` and the narrator never read the file.

The dev owns the names and descriptions. An agent proposes the event types under each theme and the dev approves them
in the pull request; later corrections are ordinary pull requests.

## Must-tell lists

`samples/<campaign>/must-tell.toml` is the dev's account of the episodes a sample campaign's history has to contain:
a [must-tell list](../CONTEXT.md). Only `benchmark calibrate report --view must-tell` reads it, afresh on every run,
so editing a list forces no rebuild ([command page](../docs/commands/benchmark.md#the-must-tell-view)). `events`,
`narrate` and the narrator never read it, and nothing fails on it: every verdict is a finding for the dev to read. A
campaign may have no list; a `prefix_of` campaign never has one.

```toml
cutoff = 2033-01-16              # the save past which unlisted episodes are unknown, not missing

[[entries]]
title = "The Resistance takes Japan"   # one line, as a reader would name the episode
period = [2031-02-16, 2031-08-01]      # first and last save the episode spans in the data
concerns = [{ name = "Resistance", role = "actor" }, "Japan"]  # by name, each with the role it must hold or any
floor = "major"                        # lowest level it must reach as a top-level event (default major)
source = "recalled"                    # recalled, added or pending
note = "Japan becomes the bloc's military arm. See recollection/resist.md."
types = ["faction.takeover"]           # optional: only these event types state it
# theme = "Blocs and unions"           # optional instead of types: the event types of a theme in themes.toml
# known_gap = "https://github.com/<owner>/<repo>/issues/<n>"  # optional instead of types: no kind tells it yet

[[entries]]
title = "The Caliphate conquers Yemen and Oman"
period = [2034-11-21, 2037-10-01]
concerns = [{ name = "Caliphate", role = "actor" }]
series = ["Yemen", "Oman"]             # optional: parts told one at a time, each with every concern
floor = "major"
source = "recalled"
note = "One war per neighbour."
types = ["war.arc"]

[[entries]]
title = "The Resistance wins at 391 Ingeborg"
period = [2039-10-16, 2040-10-16]
concerns = ["Resistance", "Aliens"]
where = ["391 Ingeborg"]               # optional: the places it happened at, by name
floor = "major"
source = "recalled"
note = "Humanity's first offensive."
```

| Field | Meaning |
| --- | --- |
| `cutoff` | A save date (`YYYY-MM-DD`) of the campaign. The dev keeps the list complete up to it. |
| `title` | The episode, as a reader would name it. An entry is always an episode with an outcome; a process with none belongs to a theme's description. |
| `period` | The first and last save the episode spans **in the data**, both save dates of the campaign. A recalled date goes in the note. |
| `concerns` | The nations, factions and federations, by any name they held: case does not matter, nor a leading "the", and a renamed entity is found by its old or new name. Each is a name, or `{ name, role }` with the role it must hold in a stating event, in the events' own role names: `actor`, `target`, `side`, `beneficiary`, `loser`, `assisting`, `location` or `body`. An event where it holds another role does not state the entry. Empty (`[]`) for an episode about the whole world, such as a global technology, which then needs `types` or `theme` and matches only events that mention no nation, faction or federation; a known gap about the whole world needs neither. |
| `series` | Optional: the **parts** the episode is told with one at a time, each in the shape of a concern: the neighbours one nation conquers war by war. Every part needs an event that links it with all the concerns, one event telling several parts or one event each. At least two parts, beside at least one concern. |
| `where` | Optional: the places the episode happened at, a list of names read as those of `concerns` are, without a role. A place is any entity events hold as their `location`, `body` or `theatre`: a region, a space body. An event states the entry only when it holds a listed place in one of those roles, and every place needs such an event, one event holding several or one event each. A place is not a concern: it is no party to the episode. |
| `floor` | `major` (default) or `campaign_defining`. |
| `source` | `recalled` (the dev's memory), `added` (one the dev accepted after drafting or a review showed it), `pending` (proposed by an agent; only the dev turns it into `added`). |
| `note` | Why it matters; may link the recollection passage. |
| `types`, `theme` | Optional, one or the other: narrow the candidates to these event types. |
| `known_gap` | Optional: the link to the GitHub issue that will make the episode tellable, when no event kind can tell it yet. Names no `types` or `theme`. |

An entry describes the episode, not what the package states today:

1. **`concerns` name every party the episode involves**, also those that no event carries in a role. An entry the
   package cannot then match reads `missing`, and that is the finding.
2. **`types` name the event types that should state the episode**, not the ones that happen to. An episode no
   event kind can tell yet names none and is marked a [known gap](#must-tell-lists).
3. **Notable parties that are told separately get an entry each.** An episode that is one telling keeps one entry
   and names all its parties.

While a list is drafted, an entry may carry `recalled_dates` (a date, or `[first, last]`; any day, not a save) in
place of `period`, and `judged`, the candidates that state it, each by its event id or its exact label: a **draft**,
which the must-tell view reads as [the command page](../docs/commands/benchmark.md#drafting-a-must-tell-list)
describes. A finished list has no draft and no event id; drafts become entries with
[`benchmark calibrate must-tell finalize`](../docs/commands/benchmark.md#benchmark-calibrate-must-tell-finalize).

An entry pins no event id: it is a selector, matched as [the must-tell view](../docs/commands/benchmark.md#the-must-tell-view)
describes. A list that departs from this format, or a date that is no save of the campaign, stops the report with
exit code 2, naming the entry. Verdicts are recorded on the review, never in the list.

A [known gap](../CONTEXT.md) is the one exception: `known_gap` records that the package cannot tell the episode at
all yet. The entry is a placeholder that matches no event
([the must-tell view](../docs/commands/benchmark.md#the-must-tell-view)), so nothing in the tooling notices when
the gap closes: the issue a marker links carries "clear the marker" in its acceptance criteria, and the pull request
that resolves it removes the marker. A note still never says what the package misses.
