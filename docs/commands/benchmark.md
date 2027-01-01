# `tinarrative benchmark`

Maintainer tooling for the real sample campaigns in `benchmarks/`: import them, measure how big the narrator
packages are and how long `events` takes, and calibrate the share references against them. Pull requests get both measurements automatically; what they measure is in
[benchmarks/README.md](../../benchmarks/README.md). Run these commands from the repository root.

## `benchmark sample`

<!-- generated: synopsis benchmark sample -->
```
tinarrative benchmark sample [--description TEXT] [--campaign SELECTOR] name PATH [PATH ...]
```
<!-- end generated -->

Adds a campaign to the samples, or replaces it. Afterwards, add a description in `samples.json` if it has none, and
add runs for the campaign to `benchmarks/matrix.toml` if needed. On refresh, unchanged files with the same name are
reused without recompression, and the campaign's other files, such as its must-tell list, are kept. Every import
writes the campaign's [profile](../../benchmarks/README.md#profile).

A campaign new to `samples.json` is also admitted: the command prints the event types and measures it stops being
thin for and writes its as-found report, as [Admitting a sample](../../benchmarks/README.md#admitting-a-sample)
describes. A failed admission leaves the sample imported; remove it and import it again to admit it.

```sh
# Import one campaign from a save directory.
tinarrative benchmark sample protectorate ~/saves --campaign protectorate --description "Protectorate, early game"

# Refresh a sample from chosen saves.
tinarrative benchmark sample resist ~/campaign/save1.json ~/campaign/save2.json
```

<!-- generated: options benchmark sample -->
| Option | Meaning |
| --- | --- |
| `NAME` | The sample campaign's directory name under benchmarks/samples/. |
| `PATH...` | One directory, or save files. |
| `--description TEXT` | Campaign description for samples.json (default: keep the existing one). |
| `--campaign SELECTOR` | The campaign to import from a directory that holds several. |
<!-- end generated -->

<!-- generated: exit-codes benchmark sample -->
| Code | When |
| --- | --- |
| 0 | The sample and samples.json were updated, and a new campaign was admitted. |
| 2 | Usage error, a campaign selector that cannot be resolved without a terminal, or a new campaign whose admission failed: a failed extraction or an invalid must-tell list. The sample stays imported. |
| 4 | A named path cannot be read, or a named directory holds no usable save. |
| 5 | A named file is not a supported save or has no game time. |
| 9 | The sample directory or samples.json cannot be written, or a new campaign's calibration cache or as-found report cannot. |
<!-- end generated -->

## `benchmark metrics samples`

<!-- generated: synopsis benchmark metrics samples -->
```
tinarrative benchmark metrics samples [--samples PATH] [--update]
```
<!-- end generated -->

Checks the sample files against `samples.json`, for example after editing them by hand. `--update` rewrites it from
the files, recomputing every campaign's [profile](../../benchmarks/README.md#profile) without re-importing it.

```sh
tinarrative benchmark metrics samples
```

<!-- generated: options benchmark metrics samples -->
| Option | Meaning |
| --- | --- |
| `--samples PATH` | Benchmark samples directory (default benchmarks/samples). |
| `--update` | Rewrite samples.json from the files, profiles included. |
<!-- end generated -->

<!-- generated: exit-codes benchmark metrics samples -->
| Code | When |
| --- | --- |
| 0 | Every sample matches samples.json. |
| 2 | Usage error, or a sample does not match samples.json. |
| 9 | The samples or samples.json cannot be read or written. |
<!-- end generated -->

## `benchmark metrics measure`

<!-- generated: synopsis benchmark metrics measure -->
```
tinarrative benchmark metrics measure [--python PYTHON] [--samples PATH] [--matrix PATH]
                                      [--config PATH] --out PATH [--label TEXT] [--campaign NAME]
                                      [--chars-per-token FLOAT] [--jobs N]
```
<!-- end generated -->

Runs every matrix entry against every sample campaign and writes the packages, `metrics.json` and `kinds.json`, what the
measured revision declares about its event kinds. `make
package-metrics` runs it for the working tree.

```sh
tinarrative benchmark metrics measure --out build/package-metrics --label "$(git rev-parse --short HEAD)"
```

`--campaign NAME` measures only that sample campaign (repeat it for several); a name `samples.json` does not list is a
usage error. Combine per-campaign results with [`benchmark metrics merge`](#benchmark-metrics-merge).

```sh
tinarrative benchmark metrics measure --campaign protectorate --out build/protectorate --label "$(git rev-parse --short HEAD)"
```

<!-- generated: options benchmark metrics measure -->
| Option | Meaning |
| --- | --- |
| `--python PYTHON` | The interpreter whose tinarrative is measured (default: this one). |
| `--samples PATH` | Benchmark samples directory (default benchmarks/samples). |
| `--matrix PATH` | The run matrix (default benchmarks/matrix.toml). |
| `--config PATH` | Settings file for the measured runs (default benchmarks/config.toml). |
| `--out PATH` | Directory for the packages, plans and metrics.json. |
| `--label TEXT` | What is measured, such as a commit (default working tree). |
| `--campaign NAME` | Measure only this sample campaign; repeat for several (default: every campaign). |
| `--chars-per-token FLOAT` | Characters per estimated token (default 2.4). |
| `--jobs N` | Commands run at once (default: the CPU count). |
<!-- end generated -->

<!-- generated: exit-codes benchmark metrics measure -->
| Code | When |
| --- | --- |
| 0 | Metrics.json was written; failed runs are recorded in it. |
| 2 | Usage error, a sample that does not match samples.json, an invalid matrix or an unknown --campaign. |
| 9 | The outputs cannot be written. |
<!-- end generated -->

## `benchmark metrics merge`

<!-- generated: synopsis benchmark metrics merge -->
```
tinarrative benchmark metrics merge --out PATH METRICS [METRICS ...]
```
<!-- end generated -->

Combines the `metrics.json` files of single campaigns (see `measure --campaign`) into the one file that `compare` reads.
The inputs must agree on everything else `measure` records (tool version, label, matrix, samples hash, characters per
token), and no campaign may be in two of them. Otherwise nothing is written.

```sh
tinarrative benchmark metrics merge build/protectorate/metrics.json build/resist/metrics.json --out build/package-metrics/metrics.json
```

<!-- generated: options benchmark metrics merge -->
| Option | Meaning |
| --- | --- |
| `METRICS...` | A per-campaign metrics.json. |
| `--out PATH` | Write the merged metrics.json here. |
<!-- end generated -->

<!-- generated: exit-codes benchmark metrics merge -->
| Code | When |
| --- | --- |
| 0 | The merged metrics.json was written. |
| 2 | Usage error, metrics files that differ in their metadata, or a campaign in two of them. |
| 4 | A metrics file cannot be read or is not a metrics file. |
| 9 | The merged file cannot be written. |
<!-- end generated -->

## `benchmark metrics compare`

<!-- generated: synopsis benchmark metrics compare -->
```
tinarrative benchmark metrics compare [--out PATH] [--run-url URL] [--threshold PERCENT]
                                      [--charts-url URL] [--plans DIR]
                                      base head
```
<!-- end generated -->

Compares two `metrics.json` files, such as a base and a head, in Markdown. With `--out`, it also writes
`report.html` beside the report: the request cost charts of every campaign, base against head
([ADR-0026](../adr/0026-cost-charts-are-drawn-in-python.md)). The page holds charts only; the tables stay in the
report. `--charts-url` links that page at the top of the report, where CI publishes it.

```sh
tinarrative benchmark metrics compare base/metrics.json head/metrics.json --out compare.md
```

<!-- generated: options benchmark metrics compare -->
| Option | Meaning |
| --- | --- |
| `BASE` | The base metrics.json. |
| `HEAD` | The head metrics.json. |
| `--out PATH` | Write the report here (default: stdout). |
| `--run-url URL` | Link the report to this CI run. |
| `--threshold PERCENT` | Highlight size changes of at least this percentage (default 1.0). |
| `--charts-url URL` | Link the report to where report.html is published. |
| `--plans DIR` | Say in the report when only the chapters differ, read from this output directory of benchmark metrics plan. |
<!-- end generated -->

<!-- generated: exit-codes benchmark metrics compare -->
| Code | When |
| --- | --- |
| 0 | The report, and with --out the cost chart page beside it, were written. |
| 2 | Usage error. |
| 4 | A metrics file cannot be read or is not a metrics file, or the report cannot be written. |
<!-- end generated -->

## `benchmark metrics plan`

<!-- generated: synopsis benchmark metrics plan -->
```
tinarrative benchmark metrics plan --base-python PYTHON [--python PYTHON] --out PATH [--config PATH]
                                   [--max-input-tokens N] [--jobs N]
                                   base head
```
<!-- end generated -->

Plans the chapters of the same `major` packages with the code of two revisions, for
[`diff --plans`](#benchmark-metrics-diff). `BASE` and `HEAD` are two [`measure`](#benchmark-metrics-measure) runs. Both
revisions plan the base's package; when either cannot, both plan the head's. Nothing is sent.

```sh
tinarrative benchmark metrics plan build/package-metrics-main build/package-metrics \
    --base-python ../tinarrative-main/.venv/bin/python --out build/package-plans
```

<!-- generated: options benchmark metrics plan -->
| Option | Meaning |
| --- | --- |
| `BASE` | The base's output directory of benchmark metrics measure. |
| `HEAD` | The head's output directory of benchmark metrics measure. |
| `--base-python PYTHON` | The interpreter whose tinarrative is the base. |
| `--python PYTHON` | The interpreter whose tinarrative is the head (default: this one). |
| `--out PATH` | Directory for the plans; replaced. |
| `--config PATH` | Settings file for the planned runs (default benchmarks/config.toml). |
| `--max-input-tokens N` | The input tokens a chapter may take (default 500000, which the longest sample fits). |
| `--jobs N` | Campaigns planned at once (default: the CPU count). |
<!-- end generated -->

<!-- generated: exit-codes benchmark metrics plan -->
| Code | When |
| --- | --- |
| 0 | The plans were written; a side whose code cannot plan a package is recorded in them. |
| 2 | Usage error. |
| 4 | A side is not an output directory of benchmark metrics measure. |
| 9 | The packages cannot be read or the plans cannot be written. |
<!-- end generated -->

## `benchmark metrics diff`

<!-- generated: synopsis benchmark metrics diff -->
```
tinarrative benchmark metrics diff [--out PATH] [--run-url URL] [--full-diff-url URL] [--plans DIR]
                                   base head
```
<!-- end generated -->

Shows how the content of the `major` packages differs between two [`measure`](#benchmark-metrics-measure) runs, such
as a base and a head, in Markdown that fits in a GitHub comment. `compare` shows how their sizes differ.

```sh
tinarrative benchmark metrics diff build/package-metrics-main build/package-metrics --out build/package-diff/diff.md
```

With `--out`, every edit with its whole values, and every narrative event only one side has, goes to `full.diff`
beside the report. `--full-diff-url` links that file from the report, where CI publishes it. Pull requests that touch the
pipeline get this report [as a comment](../../benchmarks/README.md#workflow-runs).

- **Re-identified events**: an event's ID holds a date, so an event whose dates move gets another ID. Two events only
  one side has are paired when they have the same type, [center on](#the-role-rule) the same nations, factions and
  federations, and overlap in time. Their edits count like any other.
- **Episodes that split, merged, moved or left**: for each kind whose events do not all keep their dates, how many of
  the base's events had each outcome in head's `major` package, and up to two examples. The outcomes add up to the
  base's events; `new` counts the head's events that continue none of them.

  ```text
  nation.expansion: 10 → 11 episodes
      7  same dates
      2  split into several
      1  gone

    Atlantis  2030-01 to 2036-01, 12 regions
           →  2030-01 to 2032-01, 8 regions
           →  2033-01 to 2036-01, 4 regions
  ```

- **Edit patterns**: the fields edited in exactly the same narrative events, or the same entries of the rest of the
  package, make one row, the rarest first. A row gives the value when it is the same everywhere (`"campaign_defining"`
  → `"major"`; a long value is shortened), the number of edits and events, and the kinds; a kind where only some events follow the pattern is in
  bold, as `2 of 82`. In a field, `[]` stands for any list entry and `*` for any ID or date.
  A kind with more than five patterns that no other kind follows has their rows collapsed.
- **Excerpts**: the smallest event of each pattern, with only its edited fields, in at most 12 lines. The last line
  says what was cut. When the comment gets too long, the examples of the episodes and then excerpts are left out, never rows.
- **Narrative events only at base** or **only at head**: a count per kind and one example. For the events only at
  base, the report says how many are below the `major` level, were absorbed by another event, or no longer exist;
  `full.diff` says it for each event. An event below the level may have been there at base too, listed only as a
  member of another event. This needs the `trivial-all` run at head, and at base too to recognize an event
  absorbed by one of another kind.
- **Kinds not exercised by the samples**: the kinds head adds or declares differently that have no event in any
  sample, or only events left out of the `major` package. A change made only in code, such as in a narrative rule, a
  description or a scaling's shares, is not visible in a kind's declaration and is not listed. Measure with a matrix
  that has the `trivial-all` run to tell the two apart.
- **Changes only the chapters show**: with `--plans`, what the two revisions' code carries differently in the chapters
  of one package, which the report names. It has edit patterns and excerpts of its own, one line when the
  number of chapters or their bounds change, and the events told in another chapter, which are not counted as edited.
  The system prompt is left out. The section appears only when the chapters differ or could not be compared.
- **Not compared**: the campaigns or packages only one side has, and any difference in what was measured.

When the packages are identical, one line says so, followed by the chapter section if there is one.

<!-- generated: options benchmark metrics diff -->
| Option | Meaning |
| --- | --- |
| `BASE` | The base's output directory of benchmark metrics measure. |
| `HEAD` | The head's output directory of benchmark metrics measure. |
| `--out PATH` | Write the report here (default: stdout). |
| `--run-url URL` | Link the report to this CI run. |
| `--full-diff-url URL` | Link the report to where full.diff is published. |
| `--plans DIR` | Add what only the chapters change, read from this output directory of benchmark metrics plan. |
<!-- end generated -->

<!-- generated: exit-codes benchmark metrics diff -->
| Code | When |
| --- | --- |
| 0 | The package diff was written, whether or not the packages differ. |
| 2 | Usage error. |
| 4 | A side or --plans is not an output directory of its command, or cannot be read. |
| 9 | The report or the full diff cannot be written. |
| 11 | A total does not match its groups, or the pattern rows alone exceed a GitHub comment; the report was still written. |
<!-- end generated -->

## `benchmark runtime measure`

<!-- generated: synopsis benchmark runtime measure -->
```
tinarrative benchmark runtime measure --out FILE [--python PYTHON] [--label TEXT]
                                      [--base-python PYTHON] [--base-label TEXT] [--samples PATH]
                                      [--campaign SELECTOR] [--matrix PATH] [--config PATH]
                                      [--run ID] [--repeats N]
```
<!-- end generated -->

Times one `events` run per sample campaign. With `--base-python`, a base and a head are timed in alternation. `make
runtime-metrics` runs it for the working tree.

```sh
# Time the working tree.
tinarrative benchmark runtime measure --out build/runtime.json

# Time a base against a head, three times each.
tinarrative benchmark runtime measure --out build/runtime.json --base-python ../base/.venv/bin/python --repeats 3
```

<!-- generated: options benchmark runtime measure -->
| Option | Meaning |
| --- | --- |
| `--out FILE` | The runtime JSON file to write. |
| `--python PYTHON` | The interpreter whose tinarrative is measured (default: this one). |
| `--label TEXT` | What is measured, such as a commit (default working tree). |
| `--base-python PYTHON` | A second interpreter measured as the base, alternating with --python. |
| `--base-label TEXT` | What the base is, such as a commit (default base). |
| `--samples PATH` | Benchmark samples (a directory with samples.json) or one directory of saves (default benchmarks/samples). |
| `--campaign SELECTOR` | Passed to events --campaign, for a directory of several campaigns. |
| `--matrix PATH` | The run matrix (default benchmarks/matrix.toml). |
| `--config PATH` | Settings file for the measured runs (default benchmarks/config.toml). |
| `--run ID` | The matrix's events run to time (default major). |
| `--repeats N` | Runs per side; the fastest is kept (default 1). |
<!-- end generated -->

<!-- generated: exit-codes benchmark runtime measure -->
| Code | When |
| --- | --- |
| 0 | The runtime JSON was written; failed runs are recorded in it. |
| 2 | Usage error, a sample that does not match samples.json, or a --run the matrix lacks. |
| 4 | --samples is not a directory. |
| 9 | The runtime JSON cannot be written. |
<!-- end generated -->

## `benchmark runtime merge`

<!-- generated: synopsis benchmark runtime merge -->
```
tinarrative benchmark runtime merge --out FILE [--samples PATH] FILE [FILE ...]
```
<!-- end generated -->

Combines the runtime JSON files of single campaigns (see `measure --campaign`) into the one file that `report` reads.
The inputs must come from the same measurement setup, and no campaign may be in two of them.
Otherwise nothing is written. The merged file records the hash of the `samples.json` under `--samples`.

```sh
tinarrative benchmark runtime merge build/protectorate/runtime.json build/resist/runtime.json --out build/runtime.json
```

<!-- generated: options benchmark runtime merge -->
| Option | Meaning |
| --- | --- |
| `FILE...` | A per-campaign runtime JSON file. |
| `--out FILE` | The merged runtime JSON file to write. |
| `--samples PATH` | Benchmark samples directory (default benchmarks/samples). |
<!-- end generated -->

<!-- generated: exit-codes benchmark runtime merge -->
| Code | When |
| --- | --- |
| 0 | The merged runtime JSON was written. |
| 2 | Usage error, runtime files that differ in their metadata, or a campaign in two of them. |
| 4 | A runtime file cannot be read or is not a runtime file, or --samples has no samples.json. |
| 9 | The merged file cannot be written. |
<!-- end generated -->

## `benchmark runtime report`

<!-- generated: synopsis benchmark runtime report -->
```
tinarrative benchmark runtime report [--out PATH] [--run-url URL] FILE
```
<!-- end generated -->

Writes the Markdown report of a runtime JSON file: wall time, time per stage and peak memory per campaign.

```sh
tinarrative benchmark runtime report build/runtime.json --out build/runtime.md
```

<!-- generated: options benchmark runtime report -->
| Option | Meaning |
| --- | --- |
| `FILE` | The runtime JSON file. |
| `--out PATH` | Write the report here (default: stdout). |
| `--run-url URL` | Link the report to this CI run. |
<!-- end generated -->

<!-- generated: exit-codes benchmark runtime report -->
| Code | When |
| --- | --- |
| 0 | The report was written. |
| 2 | Usage error. |
| 4 | The runtime JSON cannot be read or is not a runtime file, or the report cannot be written. |
<!-- end generated -->

## `benchmark calibrate open`

<!-- generated: synopsis benchmark calibrate open -->
```
tinarrative benchmark calibrate open [--samples PATH] [--out PATH] [--rebuild] [--jobs N]
                                     [--port PORT] [--no-open]
```
<!-- end generated -->

Serves the share calibration page on `127.0.0.1` and opens it: a page for choosing the scalings against the sample
campaigns. Focus a scaling and slide its two cut-offs on the chart's share axis, the drop share and the rise share,
to see which events change significance level, how the narrator package and the takeover waves change, and which
events sit nearest each cut-off; open an event to see why it has its level. Left alone, the drop share keeps the
default width and follows the rise share; slid or typed, it is the scaling's own, and its slider snaps back to the
default width. Drag the band between the two thumbs, or press Shift with an arrow key on either thumb, to move both
cut-offs together: the window keeps its width. Scalings, under the cut-offs, lists a row per scaling with its measure, rise and drop shares, the
code's, and how many kinds read it; under it, each kind on the focused scaling's measure has a select that splits it
off into a scaling of its own (a copy of the one it reads), joins it back, or joins it to another scaling on that
measure, as `report --scaling` does. Base levels switches an event type's base level, as `report --base` does, and
tries how many occurrences its novelty lasts, or none, as `report --novelty` does; the server counts the occurrences
and lifts the scores. The event inspector switches the type of the event it shows, and says when a context rule
decided the event's level, so the switch passes it by. Atomic rows, in the bar, lists the atomic and reconstructed
rows beside the narrative events in What moves, the cut-offs and the level counts, as `report --include-atomic`
does; the inspector opens a cited atomic row either way. The page's URL hash holds the explored state, which
`report --state` reads.

The command replays the table in Python for every change on the page; the page only draws the answer
([ADR-0022](../adr/0022-the-calibration-table-is-replayed-once-in-python.md)). It keeps serving until it is
interrupted with Ctrl-C. A stale table is served while it is rebuilt, and the page offers to reload once the new one
is ready. The extraction's progress shows on stderr as for `report`, and on the page as a bar with the time left
and every campaign's step. A failed rebuild keeps the old table served and the command exits with 2 when interrupted; with no old
table it stops at once. Opened from disk, or once the command has stopped, the page says so and names the command to
run.

```sh
# Build the table if needed, serve the page and open it.
tinarrative benchmark calibrate open

# Print the page's URL only, for a browser started by hand or a launch configuration.
tinarrative benchmark calibrate open --no-open

# Serve on another port.
tinarrative benchmark calibrate open --port 8770
```

<!-- generated: options benchmark calibrate open -->
| Option | Meaning |
| --- | --- |
| `--samples PATH` | Benchmark samples directory (default benchmarks/samples). |
| `--out PATH` | The calibration cache directory (default build/calibration). |
| `--rebuild` | Rebuild the cache even when it is fresh. |
| `--jobs N` | Worker processes for a rebuild; 1 runs everything in one process; the table is the same (default: the CPUs, at most what memory holds). |
| `--port PORT` | The port on 127.0.0.1 to serve the page on (default 8769). |
| `--no-open` | Print the page's URL without opening a browser. |
<!-- end generated -->

<!-- generated: exit-codes benchmark calibrate open -->
| Code | When |
| --- | --- |
| 0 | The page was served with a current table until interrupted; a browser that cannot be opened only warns. |
| 2 | Usage error, a sample that does not match samples.json, or a failed extraction (status.js says failed). With no old table the command stops at once; an old table is served until interrupted. |
| 4 | --samples is not a directory or its samples.json cannot be read. |
| 9 | --out cannot be written, or the port cannot be served on. |
<!-- end generated -->

## `benchmark calibrate time`

<!-- generated: synopsis benchmark calibrate time -->
```
tinarrative benchmark calibrate time [--samples PATH] [--out PATH] [--rebuild] [--jobs N]
                                     [--repeats N] [--output PATH] [--base-python PYTHON]
                                     [--base-samples PATH] [--base-label LABEL] [--label LABEL]
                                     [--run-url URL] [--report PATH]
```
<!-- end generated -->

Measures how long the calibration page takes to get its answers, so you can see whether a change to the replay or to
the answers it sends made the page slower. It refreshes the cache the way [`calibrate report`](#benchmark-calibrate-report)
does, then prints (or writes) JSON with the median and 95th-percentile milliseconds and the size of the answers, for the
kinds of request the page makes. It measures the code in this checkout, unless `--base-python` names another
revision's interpreter: that interpreter extracts its own table from `--base-samples` (default `--samples`, so the same campaigns) and times the same requests through
its own server handler, and the JSON gains a `base` report beside the head's figures. A request type the other
revision cannot answer has `null` figures and shows as `n/a`. `--report` writes the base-versus-head Markdown report (the changes of each request first, the base and head figures
in a collapsed table below)
that the `calibration-metrics` workflow posts ([benchmarks](../../benchmarks/README.md#workflow-runs)).

```sh
# Time the server against the samples and print the JSON.
tinarrative benchmark calibrate time

# Ten answers per request, written to a file.
tinarrative benchmark calibrate time --repeats 10 --output timing.json

# Compare against another revision installed in its own environment.
tinarrative benchmark calibrate time --base-python ../main/.venv/bin/python --report calibration.md
```

<!-- generated: options benchmark calibrate time -->
| Option | Meaning |
| --- | --- |
| `--samples PATH` | Benchmark samples directory (default benchmarks/samples). |
| `--out PATH` | The calibration cache directory (default build/calibration). |
| `--rebuild` | Rebuild the cache even when it is fresh. |
| `--jobs N` | Worker processes for a rebuild; 1 runs everything in one process; the table is the same (default: the CPUs, at most what memory holds). |
| `--repeats N` | Times each request is sent (default 5). |
| `--output PATH` | Write the timing JSON here (default: stdout). |
| `--base-python PYTHON` | Another revision's interpreter: it extracts its own table (from --base-samples, with --jobs) and times the same requests through its own server handler; an answer it cannot give is n/a. The JSON gains a `base` report. |
| `--base-samples PATH` | The samples directory the base extracts from (default: --samples), so a changed sample shows its effect. |
| `--base-label LABEL` | The base revision's name in --report (default base). |
| `--label LABEL` | This revision's name in --report (default head). |
| `--run-url URL` | The workflow run the --report links to. |
| `--report PATH` | Write the base-versus-head Markdown table here (needs --base-python). |
<!-- end generated -->

<!-- generated: exit-codes benchmark calibrate time -->
| Code | When |
| --- | --- |
| 0 | The timing JSON was printed or written. |
| 2 | Usage error, a sample that does not match samples.json, a failed extraction (status.js says failed; the old table stays), or a table the server cannot answer from. |
| 4 | --samples is not a directory or its samples.json cannot be read. |
| 9 | --out or --output cannot be written. |
<!-- end generated -->

## `benchmark calibrate compare`

<!-- generated: synopsis benchmark calibrate compare -->
```
tinarrative benchmark calibrate compare [--out PATH] [--run-url URL] [--base-label LABEL]
                                        [--label LABEL]
                                        base head
```
<!-- end generated -->

Writes the Markdown comment the [`calibration-evidence`](../../benchmarks/README.md#workflow-runs) workflow posts on a
calibration pull request: the effect of head against base, each side's report printed with its own code at its own
code's state by `benchmark calibrate report --view narrative,must-tell,smells,distribution,novelty,place --format json`. It reads
the view outputs, never the tables. A base file that is missing, unreadable or lacks one of those views (a base that
predates them) gives a comment saying there is no base to compare.

Events are matched by a **stable key**: the same event type, the same entities it centers on by the
[role rule](#the-role-rule), and a span that meets the other's span widened by the span margin,
as a must-tell candidate meets its entry's period. An event without dates matches none.

The comment opens with a collapsed **Reproduce** block: each side's report command at its own revision, then the
compare. Each section is collapsed too, its summary carrying its counts; only Must-tell verdicts starts open. A
section starts with the report command of the view it reads at head, for example `--view crowding`, and a
subsection with the same narrowed by `--campaign` and `--in-period` where those name it. The sections:

- **Top-level events** (`tiers`): each campaign's count, and each period's whose count changes.
- **Must-tell verdicts** (`must-tell`): computed per side and compared per entry, worsened first; an entry only
  head has prints with `(no base)`, so a new kind that finally states an entry shows as an improved verdict.
- **Crowding** (`crowding`), at the package level or above, per campaign and period: **entered** and **left** (a
  matched event that rose to the package level or fell below it), **new at head** and **gone at head** (an unmatched
  one). Each lists the events it crowds, by the [crowding view](#the-crowding-view)'s rule, on the side it is at the
  package level on. A rule that regroups events shows as some gone and some new in one period. The caps are the
  crowding view's.
- **Smells** (`smells`) raised and cleared, by smell, matched by where each is raised, never by its numbers; as
  context, never a reason.
- **Distribution** (`distribution`): each kind's pooled median share and the level it lands on, where they
  changed. A scaling or a kind only head has (a new measure, a new draft share) prints in full, marked `(no base)`.
- **Novelty** (`novelty`): per event type with a novelty, the occurrences it lasts and the level of each lifted
  occurrence per campaign, where base and head differ.
- **Place** (`place`): per event type with a body adjustment, the levels it moves each tier by and the levels its
  events reach at each tier per campaign, where base and head differ.

A campaign only head has prints as having no base, its events at the package level as new at head. Over 60,000
characters, below GitHub's limit, the comment drops its last subsections whole and says how many; every section
keeps its summary, and the run's artifact holds both reports.

```sh
tinarrative benchmark calibrate report --view narrative,must-tell,smells,distribution,novelty,place --format json > head.json
tinarrative benchmark calibrate compare base.json head.json --out comment.md
```

<!-- generated: options benchmark calibrate compare -->
| Option | Meaning |
| --- | --- |
| `BASE` | The base report JSON; missing, unreadable or without the views, the comment says there is no base. |
| `HEAD` | The head report JSON, of --view narrative,must-tell,smells,distribution,novelty,place --format json. |
| `--out PATH` | Write the report here (default: stdout). |
| `--run-url URL` | Link the report to this CI run. |
| `--base-label LABEL` | The base revision's name (default base). |
| `--label LABEL` | The head revision's name (default head). |
<!-- end generated -->

<!-- generated: exit-codes benchmark calibrate compare -->
| Code | When |
| --- | --- |
| 0 | The comment was written; a base file that is missing or predates the views says so in it. |
| 2 | Usage error. |
| 4 | The head report cannot be read or lacks a view the compare reads. |
| 9 | --out cannot be written. |
<!-- end generated -->

## `benchmark calibrate report`

<!-- generated: synopsis benchmark calibrate report -->
```
tinarrative benchmark calibrate report [--samples PATH] [--out PATH] [--rebuild] [--jobs N]
                                       [--rise SCALING=VALUE] [--drop SCALING=VALUE]
                                       [--scaling TYPE=SCALING] [--campaign NAME]
                                       [--type EVENT_TYPE] [--theme NAME] [--base TYPE=LEVEL]
                                       [--rule-off TYPE] [--novelty TYPE=OCCURRENCES]
                                       [--body-adjustment TYPE=TIER+LEVELS/...] [--state HASH]
                                       [--view VIEW] [--name NAME] [--field FIELD] [--entry TITLE]
                                       [--concern NAME] [--text WORD] [--tier TIER] [--one-line]
                                       [--group] [--period {year,half,quarter}] [--in-period KEY]
                                       [--include-non-standard] [--include-atomic] [--principle ID]
                                       [--format {text,json,markdown}]
```
<!-- end generated -->

Replays the share calibration table of the sample campaigns at other scalings and prints what would change: which
events move level, how the narrator package grows or shrinks, which takeover waves lose members, and the events
nearest each cut-off. It ends with the changed scalings written as scaling registry entries, ready to paste, followed
by one comment line for each event type moved to another scaling and each type whose base level was switched and each type whose context rule was switched off. The
level counts carry each type's reason: the calibration principle its kind's base level applies and what applies it
(`Trivial is a role — organization churn`), marked `(stale r1→r2)` when it was judged under an earlier revision of
its principle, or `unexamined`. In `--json` the reason is `{"principle", "because", "revision", "status"}`, with
`status` one of `examined`, `stale` and `unexamined`.

A scaling is a rise share, at which an event rises a level above the level it starts from, and an optional drop
share, at which it drops one ([ADR-0011](../adr/0011-significance-is-judged-once-and-scaled-by-share.md)).
`--rise` and `--drop` set a scaling's shares;
`--scaling TYPE=SCALING` moves an event type to another scaling on its measure, and `--scaling TYPE=TYPE` splits it
off into a scaling of its own, starting as a copy of its code scaling. The cut-offs are listed per scaling, one at
each level its events can reach.

The table is cached in `--out`, shared with the page, and rebuilt when the package or `samples.json` changed, or
with `--rebuild`. The campaigns are extracted one after another, each by as many worker processes as the CPUs and
memory allow; `--jobs` sets the number, and the table is the same for any. While it is extracted, stderr shows how
far it has come and the time left on one live line in a terminal, a line per finished campaign, and the time the
extraction took. A rebuild interrupted with Ctrl-C keeps the old table, and a page serving it says the rebuild
failed.

`--state` reads a state explored on the calibration page; the other flags override it.

The readout's What moves, events moved and cut-off neighbours list narrative events, and its level counts the
narrative types and each atomic or reconstructed type whose events decide another event's level, as the views read
them; `--include-atomic` lists every type's, and the state hash carries it as `atomic=yes`. No score depends on it.

The readout's Coverage section counts each event type's and each measure's occurrences in every sample campaign and
labels it `thin` or `covered`. The JSON readout carries the same under `coverage`.

`--base TYPE=LEVEL` shows what changing an event type's base level would do. Events whose level a context rule
decides keep it. `--base` applies even to types that `--type` leaves out of the count. The readout's state lists the switched
base levels against the code's.

`--rule-off TYPE` shows what retiring an event type's context rule would do: every event of the type scores as though
its kind had no rule, by the type's base level (the code's, or the one `--base` tries for it) and its own shares on
its scaling. It combines with `--base` on the same type. A type without a context rule is refused, as is an unknown
type (exit code 2). The readout's state lists the types whose rule is off, its summary names them, and its snippet
says to remove the kind's rule; the state hash carries them as `rule=`, and the evidence block's `Touches:` line
names the type under `types=`. A table built before this asks for `--rebuild`.

`--novelty TYPE=OCCURRENCES` shows what lifting the first occurrences of an event type would do, as a
[novelty](../adr/0031-novelty-lifts-a-kinds-early-occurrences-apart-from-its-share.md) lasting that many occurrences.
It works on any event type, including one whose kind declares no novelty, so a novelty can be tried before any code
changes; `TYPE=none` tries none on a type that declares one. A count that is not a positive whole number, or an
unknown type, is refused (exit code 2). The readout's state lists each type's novelty, declared or tried, beside its
base level; its level counts, What moves, summary and snippet follow it, and the state hash carries it as `novelty=`.

The table also scores any [draft shares](#draft-shares) beside the real events, without changing their levels; the
state holds a base level for each draft, and its own section of the readout reports each one. A draft that cannot be
scored fails the rebuild.

```sh
# What would a lower power rise share do?
tinarrative benchmark calibrate report --rise power=0.05

# Two scalings, one campaign, as JSON.
tinarrative benchmark calibrate report --rise power=0.05,hab=0.4 --campaign resist --format json

# Federations on a scaling of their own, ten times as narrow as the default.
tinarrative benchmark calibrate report --scaling federation.lifecycle=federation.lifecycle \
    --rise federation.lifecycle=0.3 --drop federation.lifecycle=0.01

# What if nation changes were minor events?
tinarrative benchmark calibrate report --base region.nation_changed=minor

# What if the first three nuclear strikes stood out?
tinarrative benchmark calibrate report --novelty nation.nuclear_strike=3

# A state copied from the calibration page.
tinarrative benchmark calibrate report --state 'rise=power:0.05'
```

<!-- generated: options benchmark calibrate report -->
| Option | Meaning |
| --- | --- |
| `--samples PATH` | Benchmark samples directory (default benchmarks/samples). |
| `--out PATH` | The calibration cache directory (default build/calibration). |
| `--rebuild` | Rebuild the cache even when it is fresh. |
| `--jobs N` | Worker processes for a rebuild; 1 runs everything in one process; the table is the same (default: the CPUs, at most what memory holds). |
| `--rise SCALING=VALUE` | A scaling's rise share; comma-separated, repeatable (default: the code's). |
| `--drop SCALING=VALUE` | A scaling's drop share, below its rise share; comma-separated, repeatable (default: the code's). |
| `--scaling TYPE=SCALING` | Move an event type to another scaling on its measure, or to its own name to split it off into a scaling of its own, starting as a copy; comma-separated, repeatable (default: the code's). |
| `--campaign NAME` | Replay only these sample campaigns; comma-separated, repeatable (default: every one). |
| `--type EVENT_TYPE` | Count only these event types in the readout and the period, tiers, theme, crowding, smells, events, deciders, distribution, novelty and place views; comma-separated, repeatable (default: every type). The must-tell, blind-spots, names, nation-field and narrative views read every type and refuse it. |
| `--theme NAME` | Count only the event types of these themes of themes.toml, beside --type; comma-separated, repeatable (default: every theme). Refused where --type is. |
| `--base TYPE=LEVEL` | Try a base level on an event type; comma-separated, repeatable (default: the code's). |
| `--rule-off TYPE` | Switch an event type's context rule off, so its events score by the type's base level and shares; comma-separated, repeatable (default: every rule on). |
| `--novelty TYPE=OCCURRENCES` | Try a novelty on an event type: how many of its occurrences are lifted, or none to try none on a type that declares one; comma-separated, repeatable (default: the code's). |
| `--body-adjustment TYPE=TIER+LEVELS/...` | Try a body adjustment on an event type with a place reading: the whole levels each named tier moves its events by (frontier+1/ordinary-1), or none to try none on a type that declares one; comma-separated, repeatable (default: the code's). |
| `--state HASH` | A calibration page's URL hash; the other flags override what it sets. |
| `--view VIEW` | Print these views of the narrator package instead of the readout (period, tiers, must-tell, blind-spots, names, nation-field, theme, crowding, smells, events, deciders, distribution, novelty, place, narrative); comma-separated, repeatable. |
| `--name NAME` | Look these nation or faction names up in the names view, or name the nations of the nation-field view; comma-separated, repeatable (names view default: list the renamed entities). |
| `--field FIELD` | The parsed nation field the nation-field view gives per save, by its save spelling, or controlPointHolders for who holds the nation (one per call). |
| `--entry TITLE` | Print only the must-tell view's entry or draft of this exact title, its lists uncut. |
| `--concern NAME` | Keep only the events view's events that link every one of these nation, faction or federation names under the role rule, in every tier, atomic and reconstructed rows too with --include-atomic (a must-tell draft reads narrative events only); comma-separated, repeatable. |
| `--text WORD` | Keep only the events view's events whose label or any entity's name contains one of these words, in any case, in every tier; comma-separated, repeatable. |
| `--tier TIER` | List the events view's events in these tiers, as the tiers view counts them, atomic and reconstructed rows too with --include-atomic (top-level, member, cited-only, explained, below, or all); comma-separated, repeatable (default: top-level). |
| `--one-line` | Print the events view as one line per event, uncut, for scanning (default: three lines and a cap). |
| `--group` | Print the blind-spots view nested by event type, then by the party each event centers on, with a count at both levels (default: one line per event). |
| `--period year\|half\|quarter` | The periods a view counts by (default: from each campaign's span). |
| `--in-period KEY` | Print only these periods of a view, such as 2031 or 2031-H1; comma-separated, repeatable (default: all). |
| `--include-non-standard` | Keep the samples whose profile is marked non-standard in the distribution view (default: left out). |
| `--include-atomic` | List the atomic and reconstructed rows beside the narrative events in the period, tiers, theme and events views, and in the readout's What moves, cut-off neighbours and level counts (default: narrative events, and an atomic kind's level counts only where it decides a level). |
| `--principle ID` | The calibration principle the evidence block's reason applies, by its identifier; comma-separated, repeatable (only with --format markdown). |
| `--format text\|json\|markdown` | Report format (default text). |
<!-- end generated -->

<!-- generated: exit-codes benchmark calibrate report -->
| Code | When |
| --- | --- |
| 0 | The readout, the views or the evidence block were printed. |
| 2 | Usage error, a sample that does not match samples.json, an unknown scaling, campaign or type, a share that is not a positive number or a drop share at or above its rise share, a scaling on another measure than its type's, a base level that is not a level, an invalid --state (a link with ref= was made before scalings), a scaling or switched type given twice, an unknown or repeated view, an unknown period or tier, --period or --in-period without --view, --name without the names or nation-field view, --field without the nation-field view, the nation-field view without --field or --name, an unknown or map field, a name that is no nation, --entry without the must-tell view or naming no entry or draft, --tier, --concern, --text or --one-line without the events view, --group without the blind-spots view, an empty --text word, --type or --theme with a view that reads every type, --format markdown with --view, --include-atomic with a view that does not list atomic rows, an unknown or repeated principle, --principle without --format markdown, a table at another schema version (run with --rebuild), an invalid must-tell list (the entry named), or a failed extraction (status.js says failed; the old table stays). |
| 4 | --samples is not a directory or its samples.json cannot be read. |
| 9 | --out cannot be written. |
<!-- end generated -->

### Views

`--view` prints views of the narrator package in place of the readout, so a review never counts events by hand. It
is comma-separated and repeatable: `--view period,tiers`.

The views read **narrative events**, and an atomic kind only where it decides a narrative event's level: the narrator
reads only narrative events ([ADR-0035](../adr/0035-the-narrator-reads-only-narrative-events.md)), and a review judges
a level at its deciding kind. So the period, tiers, theme and events views count and list narrative events only;
`--include-atomic` brings back the atomic and reconstructed rows the package uses, for audit. The deciders and
distribution views always show atomic kinds, since they exist to show what decides a level, and the smells view reads
them by its own rule; they refuse `--include-atomic`, as do the views that read narrative events only. A `--type`
naming an atomic kind leaves those four views empty for it, with a line that points to `--include-atomic` and
`--view deciders`. Every view is at the replayed state, each count followed by
its change against the default state (`61 -6`) wherever the two differ; at the default state no count has one. The
`period` and `tiers` views are count grids: they list no events and cut nothing; the `events` view lists them, and
its text caps each period's list and prints a count of what it cut. `--format json` carries the same counts, a cell as
`{"replay": n, "code": m}`, and leaves out the cells that are 0 at both states.

**Periods** are the report's counting grid, calendar years, halves or quarters; `narrate` sections its prose by
what happened, not by them. `--period year|half|quarter` chooses the grid; without it a campaign of up to two years
is counted by quarter, one of up to five by half and a longer one by year, coarser where its saves are too far apart.
An atomic event counts in the period of its interval's closing save, a narrative event in that of the interval it
starts in. Every period from the first save to the
last prints, one without events too. `--in-period 2031,2042` prints only those periods; the campaign line still
counts the whole campaign.

A period inside a gap of more than a year between two saves is marked **low resolution**. Draw no conclusion about
event density from it: the saves did not see when its events happened.

Each counted event sits in one of five **tiers**, the first that holds:

| Tier | Events |
| --- | --- |
| top-level | Narrative events at major or above that are no group's member. |
| member | The members a group keeps, including explicit unification steps inside expansions and ended federations. |
| cited only | Events a top-level event is built from, directly or further down. |
| explained | Events a top-level event or member explains without citing them, such as a band crossing. |
| below | Any other narrative event. |

With `--include-atomic`, an atomic event counts only when the package uses it, as cited only or explained. A group that
falls apart is not counted. `--type` counts only the named types, or the types of the themes named by `--theme`: both filters narrow, so with
both only the types in each count. The must-tell, blind-spots, names and narrative views read every type, so they refuse
`--type` and `--theme` (exit code 2) rather than ignore them.

| View | Prints |
| --- | --- |
| `period` | Per campaign, the top-level count, then per period a headline and a level by tier grid. |
| `tiers` | Per event type, over the enabled campaigns and the printed periods, the top-level count and a level by tier grid. JSON adds each type's grid per campaign and period. |
| `must-tell` | Per campaign with a [must-tell list](../../benchmarks/README.md#must-tell-lists), each entry's verdict, candidates, fragmentation and crowd: see [The must-tell view](#the-must-tell-view). |
| `blind-spots` | Per campaign with a must-tell list, the top-level events no entry matches, over the whole campaign: see [Drafting a must-tell list](#drafting-a-must-tell-list). |
| `names` | Per campaign, the entities each `--name` stands for, with every name each held and when: see [Drafting a must-tell list](#drafting-a-must-tell-list). |
| `nation-field` | Per campaign, one parsed nation field per save for the nations each `--name` stands for: see [The nation-field view](#the-nation-field-view). |
| `theme` | Per theme named by `--theme`, its event types, its events per level per period and the must-tell entries that name or match it: see [The theme view](#the-theme-view). |
| `crowding` | Per campaign and period, the events the tried state moves across major and what each crowds out: see [The crowding view](#the-crowding-view). |
| `smells` | One line per calibration smell raised, with where, its numbers and its threshold; raised and cleared at a tried state: see [The smells view](#the-smells-view). |
| `events` | The events behind a count, top-level or in the tiers `--tier` names, per campaign and period, filtered by `--campaign`, `--type`, `--theme`, `--in-period`, `--concern` and `--text`; `--one-line` prints one line each. |
| `deciders` | Per event type and campaign, how many events the type decides as its own and as cited evidence, members included, and its events by deciding kind, uncut: see [The deciders view](#the-deciders-view). |
| `distribution` | Per scaling, how each kind's shares are spread, per campaign: see [The distribution view](#the-distribution-view). |
| `novelty` | Per event type with a declared or tried novelty, and per campaign, the count of its occurrences and the level each lifted occurrence reached: see [The novelty view](#the-novelty-view). |
| `place` | Per event type with a declared or tried body adjustment, and per campaign, its events at each tier of their theatres and the levels they reached: see [The place view](#the-place-view). |
| `narrative` | Per campaign, every narrative event with its stable key (type, concerns, span and widened span), period, level, score, tier and, at the package level or above, its crowd; what [`benchmark calibrate compare`](#benchmark-calibrate-compare) matches base and head by. The text prints counts only. |

```sh
# The package's shape if diplomatic realignments were minor events.
tinarrative benchmark calibrate report --campaign resist-long --view period --base nation.diplomatic_realignment=minor

# Where two types sit in 2031, per tier.
tinarrative benchmark calibrate report --view tiers --in-period 2031 \
  --type nation.diplomatic_realignment,nation.band_crossed
```

### The events view

`--view events` lists the top-level events at the replayed state or at the default state. `--tier` (comma-separated,
repeatable) lists the events of other tiers instead, as the tiers view counts them: `top-level`, `member`,
`cited-only`, `explained`, `below`, or `all`. With `--include-atomic`, atomic and reconstructed events are listed in
the tiers they hold, so `--tier all --type TYPE --include-atomic` names every instance the tiers view counts for an
atomic type, trivial ones included. An event is
listed when its tier at either state is asked for. Each event shows its label, type, level (with `(code: major)` where
the tried state changed it), tier (with `(code: top-level)` where the tried state moved it; `none` where a state does
not count it), score, how many events it cites, and a summary of its members. Every event says what set its level, in
`decided by`:

| Decided by | Meaning |
| --- | --- |
| `own share` | Its own share, strictly above every cited event's score or with nothing cited, with the scaling it reads and the scaling's rise and drop shares. |
| `context rule` | A context rule (named), which decides outright at trivial, or the only thing the event has to go by. |
| `cited event` | A cited event's score, named. A tie between the event's own share and a cited event's score is reported here, since lowering the own share alone would move nothing. |
| `its base level` | Nothing to scale: the base level stands. |

With `--format json`, each event also carries `own_share`, whatever decided its level: `shares` (each measure with
its share), the `scaling` its type reads at the replayed state, and that scaling's `rise` and `drop` shares. It is
`null` for an event with no share to read.

An event or constituent outside the period it is printed under carries `@date`, its own date: a group's members often
fall in an earlier period than the group. Events are named by their labels, never bare ids; `--format json` carries
both. The reasons of the listed types are printed first: the calibration principle each type's base level applies and
what applies it, marked `(stale r1→r2)` or `unexamined`.

```sh
tinarrative benchmark calibrate report --view events --campaign resist-long --in-period 2031 --type faction.takeover

# Every instance of a type, at its own level and tier.
tinarrative benchmark calibrate report --view events --type nation.cession --tier all --one-line
```

`--concern NAME` (comma-separated, repeatable) keeps only the events that link **every** named entity by the
[role rule](#the-role-rule), or mention a lone one, in every tier, atomic and reconstructed rows too with
`--include-atomic`. Must-tell
candidates and drafts read narrative events only, so a row listed here may be no candidate.
A name resolves through the [names view's](#drafting-a-must-tell-list) resolver, by any name the entity ever held, so
an old and a new name find the same events; a name that stands for no entity stops the report with exit code 2. In
a campaign without that entity no event is kept. `--one-line` prints the events view as one line per event, uncut and without the reasons, for scanning:
label, `@date`, type, level, tier and score.

```sh
tinarrative benchmark calibrate report --view events --campaign resist-long --concern Russia,Germany --one-line
```

`--text WORD` (comma-separated, repeatable) keeps only the events whose label or the name of **any** of their
entities (nations, factions, federations, regions, units, projects, whatever the row carries) contains one of the
words, in any case, as a substring. It reads rows in every tier like `--concern`, so a fact that lives only in an
entity's name, such as a region, is found; `--tier` still chooses which tiers print, and `--text` combines with every
other events-view filter. A word that matches nothing lists no event; an empty word exits with code 2.

```sh
tinarrative benchmark calibrate report --view events --tier all --one-line --text Istanbul
```

The `moved` list of the JSON readout, the cut-off rows and the draft share rows carry the labels of their events
beside the ids, and the `moved` and cut-off rows also the label of the event that decided the level
(`decided_by_label`); the cut-off and draft rows of the text readout show the labels.

The period view of a small test campaign `c` with a base level lowered, so one top-level event drops below:

```
state  #lowered (delta against the default state)

period view - c - by year (span 2.7 years, default)
campaign  top-level 1 -1 - rows 10

2031   top-level 0   low resolution: saves 639 days apart, no density conclusion
  no events

2032   top-level 1 -1   low resolution: saves 639 days apart, no density conclusion
                 top-level        member    cited only     explained         below
  major               1 -1             3             0             0             0
  minor                  0             0             0             0          1 +1
  trivial                0             0             0             0             1
```

### The deciders view

`--view deciders` counts, per event type and campaign, the events whose level the type decides, by each event's
`decided by` (see [The events view](#the-events-view)). Where a chain of cited events sets a level, the event at
the bottom of the chain decides it.

| Column | Counts |
| --- | --- |
| `own` | The type's own events its own share, context rule or base level decides. |
| `as evidence` | The events one of the type's events decides as cited evidence, whatever cites it: a top-level event, a group's member, or an event further down, of another type or the same. |
| its events by deciding kind | The type's events by the type of the event that decides them, `own` first, then most first; uncut. |

It counts the events the tiers view counts, in every tier, and the events a group's members cite, further down
too, which the tiers view leaves out. So a type whose events only members cite, or that decides many levels as such
evidence, counts few events in the tiers view and its full reach here. A type that decides nothing and has no
counted event is left out. `--type`, `--theme` and `--campaign` filter it as the other views. It counts every
period: `--in-period` does not narrow it, even beside a view it narrows. `--format json` carries the same cells under
`own`, `cited` and `by_decider`.

```sh
tinarrative benchmark calibrate report --view deciders --type councilor.disappeared
```

A small test campaign `c` where one member of a takeover wave cites a strong atomic event, at a state that lowers
that event's base level so it no longer decides:

```
state  #lowered (delta against the default state)

deciders view - the events the tiers view counts and the events members cite, every period

atomic.strong
  campaign                       own   as evidence   its events by deciding kind
  c                                1          0 -2   own 1

faction.takeover
  campaign                       own   as evidence   its events by deciding kind
  c                             3 +1             0   own 3 +1, atomic.strong 0 -1

faction.takeover_wave
  campaign                       own   as evidence   its events by deciding kind
  c                             1 +1             0   own 1 +1, atomic.strong 0 -1
```

### The theme view

`--view theme --theme NAME` reads each named [theme](../../benchmarks/README.md#themes) of `benchmarks/themes.toml`
(read afresh on every run; `--theme` is comma-separated and repeatable). `--theme` also narrows the `period`,
`tiers` and `events` views, and the readout, to the event types of the named themes that some sample has, beside
`--campaign` and `--type`; with both `--theme` and `--type`, only the types in each count. A theme none of whose
types occurs in the samples stops the report with exit code 2, as an empty filter would count every type.
`--period` and `--in-period` apply as to the period view; the view reads the must-tell lists as the must-tell view
does.

Per theme it prints:

- the theme's description and a reminder that its **event type list is the tool's handle on the theme, not the
  theme**: an event of a type the list misses may belong to it, and a review may report one;
- per event type of the list, its **base level** (with `(code: major)` where the tried state changed it), its
  scaling, its coverage label with the occurrences per campaign, and its
  reason, as the events view prints it. A type no sample has still prints, thin;
- per campaign, the theme's events per period: the top-level count and the events at each level over every tier, as
  the [period view](#views) counts them. `--format json` carries the full level by tier grids;
- per campaign with a [must-tell list](../../benchmarks/README.md#must-tell-lists), the entries that **name or match**
  the theme, each as the [must-tell view](#the-must-tell-view) prints it, with its verdict, fragmentation and
  crowd, and marked `[names]` (the entry names the theme), `[types]` (it is narrowed to a type of the theme) or
  `[best]` (its best candidate is of a type of the theme).

```sh
tinarrative benchmark calibrate report --view theme --theme "Blocs and unions" --campaign resist-long
```

### The crowding view

`--view crowding` lists what a tried state moves across major and what that crowds out. Per campaign and per period
something moved in, as the [period view](#views) places events, it lists:

- **entered**: the narrative events that rose to major or above, each with what it **crowds**: the events whose score is now at or
  below its own, whatever their level, that center on an entity it centers on by the [role rule](#the-role-rule), and whose spans meet its own once
  each is widened by the span margin ([report settings](#report-settings)). Those are the top-level events and the
  must-tell entries' best matches, a best match marked with its entry and verdict. An event built from the entered
  one, or one it is built from, holds it rather than crowds it and is left out;
- **left**: the narrative events that fell below major, each with any must-tell entry whose verdict changed and that
  it was matched to, as a candidate or through a shared constituent (`must-tell "Germany unites" stated>missing`).

At the default state nothing moves, and the view says so. `--type` and `--theme` narrow the moved events, never the
crowd, and `--in-period` the periods printed; a crowded event outside the printed period carries `@date`, as in the
[events view](#the-events-view). A campaign without a must-tell list says so: it lists crowds without best matches
and no verdicts.

The text prints at most 15 moved events of a list one per line and 5 events of each crowd, saying what it cut. Moved
events of one type and one move with nothing listed under them share a line instead, naming the first 5 by their
actors and counting the rest, as in
`nation.diplomatic_realignment major>minor ×10: Australia, Congo, Angola, Morocco, United Arab Emirates… (5 cut)`.
`--format json` carries every event, with its id, label, actor, levels, scores and tier at the replayed state.

```sh
tinarrative benchmark calibrate report --view crowding --campaign resist-long --base nation.diplomatic_realignment=minor
```

### The smells view

`--view smells` lists the **calibration smells**: the signs of an overfull level in the
[calibration principles](../calibration-principles.md). A smell is a trigger to look, never a proposal's reason or
a target. One line per smell says where it was raised, its numbers and the threshold it used; other views carry no
smell marks.

| Smell | Raised when |
| --- | --- |
| `flood` | One event type is at least `flood_share` of a level in a period, and that level holds at least `flood_minimum` events. |
| `repeats` | `repeats_count` or more events of one type, at major or above, centering on one concern within `repeats_months`. |
| `fragmentation` | Two or more top-level events state one must-tell entry: its fragmentation, as the [must-tell view](#the-must-tell-view) counts it. |
| `outranked entry` | An event of a must-tell entry's crowd (top-level, unlisted, centering on one of its concerns, within its widened period) scores at or above the entry's best candidate. |
| `broad match` | Every top-level event stating a must-tell entry, as its fragmentation counts them, starts before the entry's widened period and ends after it. An event that overlaps one side only, such as a long war that states its own ending, keeps it from being raised. See [Working a broad match](#working-a-broad-match). |
| `flat scores` | A kind has at least `flat_instances` instances in a campaign and its 10th to 90th percentile scores span `flat_span` points or less. |
| `inverted pyramid` | A period holds more events at a level than at the level below, and at least `pyramid_minimum` at the higher level. |
| `undeclared role` | A role of an event type that several nations, factions or federations hold in some narrative event, and that its kind declared neither split nor shared: the [role rule](#the-role-rule) reads it as split until the kind declares it. |

The smells read narrative events, and an atomic kind only where it decides a narrative event's level: the narrator
reads only narrative events ([ADR-0035](../adr/0035-the-narrator-reads-only-narrative-events.md)), and a review
judges a level at its [deciding kind](../../CONTEXT.md). A level's events are the narrative events the
[period view](#views) counts at it, over every tier, so atomic evidence never fills a level. Repeats and flat scores
on an atomic or reconstructed kind count only its **deciding instances**: the rows that decide the level of a
narrative event the [deciders view](#the-deciders-view) reaches, judged at each state, so a tried state under which
the kind decides nothing clears its smell. Flood and inverted pyramid count minor, major and campaign-defining only:
trivial is a role, evidence and churn, not a size. An event centers on a
concern by the [role rule](#the-role-rule); an event's
date is its own, else its start, else its last save. Fragmentation, outranked entry and broad match are pure
comparisons with no threshold; on a campaign without a must-tell list they are skipped, and the view says so.

The view follows `--campaign`, `--type` and `--theme`, so a theme review sees only its seed's smells:

- flood counts the whole level but is raised only for a type the filter keeps;
- inverted pyramid counts only the types the filter keeps;
- repeats, flat scores and undeclared role are raised only for those types;
- a must-tell smell prints when the filter keeps it at either state: the entry is narrowed to a type the filter
  keeps, or an event the smell names there is of one. The filter only chooses which of these smells print: the status
  comes from whether the smell is raised at each state, so one raised at both is `standing`, with its numbers at the
  tried state.

`--period` sets the periods as for the period view; the view reads every period, and `--in-period` does not apply. A
smell in a low-resolution period says so. At a tried state each smell prints with its numbers there, marked
`raised` when the default state does not raise it; a smell the tried state clears prints with the code's numbers,
marked `cleared`. `--format json` carries every smell with its status (`standing`, `raised` or `cleared`) and the
events it names.

The view of a small test campaign `c` at a tried state that lowers two types' base levels:

```
cleared  flood - c - 2030 major - war.arc 5 of 9 (56%) - threshold 50% of a level of at least 6
         repeats - c - nation.expansion on Nation 90 - 3 at major or above, 2031-01-01..2031-03-01 - threshold 3 within 24 months
cleared  fragmentation - c - "France reforms" - stated by 2 top-level events: again, reform - threshold 2 (fixed)
raised   flat scores - c - nation.military_buildup - 14 instances, p10 37 to p90 37, span 0 - threshold span 5 over at least 10
```

The thresholds are the four smells' [report settings](#report-settings), all **unexamined**: they are tuned after the
first review by how noisy each smell turns out. A threshold changes no score. It changes only in a pull request of its
own, with a reason about noise, never in the same pull request as a proposal, so a smell is never silenced to make a
change look clean.

Known gap: flat scores misses a kind whose level is all rule and no share. Such a kind can have only two scores a
level apart, so its 10th to 90th percentile span is 25 points and the smell is not raised.

```sh
tinarrative benchmark calibrate report --view smells --campaign resist-long --theme "Blocs and unions"
```

#### Working a broad match

A long event states any short entry that falls inside it, so the entry reads `stated` although the package may hold
nothing of its size. The line names the entry, its period and the events with their spans. It cannot be acknowledged
or silenced. Work it in this order:

1. **Pin the entry** with `where` or a role, if it names a detail those can express.
2. **If the entry is pinned and the smell stands**, the package has no event of the entry's size: file a structural
   finding against the kind.
3. **If the entry really is the long event**, its period is wrong: correct the period.

### The distribution view

`--view distribution` prints how each kind's shares are spread. It reads no periods (`--period` and `--in-period` do not apply). It is per **scaling**, at the replayed
state's rise and drop shares, filtered by `--campaign` and `--type`:

- the scaling's measure, its rise and drop share, and its **reason**, the game quantity its shares stand for, with
  its status: `(stale r1→r2)` or `unexamined`;
- the **world quantity** of its measure, per campaign: the percentiles of the shares over all entities at the
  campaign's first save and at its last, and of how far an entity in both moved (`moved x`). These are shares of the world total, not raw game numbers;
- each **kind** that reads the scaling, and each [draft share](#draft-shares) that does, with the percentiles
  p10, p25, p50, p75 and p90 of its shares per campaign: of its events in the campaign's first interval (`first`),
  its last (`last`) and all of them (`all`). A percentile at or above the rise share is marked `^`, at or below the
  drop share `v`;
- per kind, a readout line: the pooled median share, how many times the rise share it is, and the level it lands on
  from the kind's base, with how many pooled shares sit at the rise and at the drop share. It is a readout, never a
  validation;
- per scaling, how far the kinds' median shares span, as a factor.

A sample whose profile in `samples.json` is marked non-standard (`non_standard`) is left out of the view, named at its
top; `--include-non-standard` keeps it. The flag belongs to this view alone.

```sh
tinarrative benchmark calibrate report --view distribution --type war.arc,federation.lifecycle
```

### The novelty view

`--view novelty` shows how a [novelty](../adr/0031-novelty-lifts-a-kinds-early-occurrences-apart-from-its-share.md)
plays out on the sample campaigns, so a review can judge how long it should last. It reads no periods, and is
filtered by `--campaign` and `--type`. For each event type with a novelty, declared by its kind or tried with
`--novelty`:

- the occurrences the novelty lasts at the replayed state, and the code's beside it where they differ;
- per campaign, the **count** of the type's occurrences, its non-trivial events, and the level each lifted occurrence
  reached, as `occurrence:level`, with the code's level beside a level the tried state moved;
- a mark when the novelty **outlasts** the count of every enabled campaign: every event of the type is lifted, so the
  samples cannot show where it should end.

With no declared and no tried novelty the view says so.

```sh
tinarrative benchmark calibrate report --view novelty --novelty nation.diplomatic_realignment=3
```

### The place view

`--view place` shows how a body adjustment plays out on the sample campaigns: how an event type's events land by
where they happened, the [body significance](../../CONTEXT.md) of their most significant theatre
([ADR-0036](../adr/0036-an-events-own-score-is-the-sum-of-its-contributions.md)). It reads no periods, and is filtered
by `--campaign` and `--type`. For each event type that reads its events' theatres and has a body adjustment, declared
by its kind or tried:

- the adjustment at the replayed state, as `tier+levels` per tier it moves, and the code's beside it where they
  differ;
- per campaign and tier, least significant first, the **count** of the type's events at that tier, the levels the
  adjustment moves them by, and the levels they reached, with the code's levels beside a tier the tried state moved;
  events no theatre places are counted apart as **unplaced**;
- a mark when the adjustment **moves every placed event** of the type in every enabled campaign: it is then a base
  level under another name.

With no declared and no tried body adjustment the view says so.

```sh
tinarrative benchmark calibrate report --view place --type faction.space_operation
```

### The role rule

The **role rule** decides which nations, factions and federations an event is about, by the **statements** it makes
(ADR-0027). It is calibration tooling only; the narrator package does not read it.

- **Split and shared roles**: each event kind declares its roles with several holders. A **split** role gives each
  holder a statement of its own, so a takeover wave over four nations makes four statements, each holding its
  faction and one nation. A **shared** role puts all its holders in one statement: a war arc makes one statement,
  holding every attacker and defender. The roles a kind does not declare, each held once, are in every statement.
- **Undeclared roles**: a role that several nations, factions or federations hold, and that its kind declared
  neither way, reads as split. The [smells view](#the-smells-view) raises it as `undeclared role`, and the samples'
  tests fail on it; nothing stops a user's save.
- **Roleless rows**: an atomic or reconstructed event has no roles. It is one shared statement of its nations,
  factions and federations, so a space loss holds its destroyer and its victim.
- **Nobody else**: no other entity is in a statement, because a must-tell concern names a nation, a faction or a
  federation (a bloc). A location or a body is never one.

From its statements, an event **mentions** every entity in any of them, **centers on** the entities in every one of
them, and **links** a set when one statement holds them all. A wave centers on its faction and links it to each nation
taken, but links no two of those nations; a war centers on and links every belligerent. A statement keeps the role
each entity holds in it, so a must-tell concern that names a role is linked only where it holds that role: a takeover
links its taker as `actor` and the faction it took from as `loser`, and a war's attackers are each `actor`. An atomic
row holds no role. The readers:

| Reader | Reads |
| --- | --- |
| The must-tell view's candidates and drafts, the events view's `--concern` | links every concern, each in its role where one is named; a lone concern without a role, mentions |
| The must-tell view's crowd and blind spots, the crowding view, the smells view's repeats, the compare comment's stable key | centers on |
| A must-tell entry about the whole world | mentions nobody |

The first row's readers share the rule but not the rows: the must-tell view's candidates and drafts read narrative
events only, while `--concern` also reads atomic and reconstructed rows with `--include-atomic`.

### The must-tell view

`--view must-tell` matches each campaign's [must-tell list](../../benchmarks/README.md#must-tell-lists) against the
narrator package at the replayed state. It reads the lists afresh on every run, and `--campaign` picks the campaigns;
`--type`, `--period` and `--in-period` do not apply, as an entry carries its own period and types. A campaign without a
list says so and prints no verdicts. Nothing fails: every line is a finding to read.

An entry's **candidates** are the narrative events within its period, widened by the span margin on each side, of
its types or theme if it names one, and **linking every one of its concerns** by the [role rule](#the-role-rule),
each in the role it names, if any. A candidate of an entry that names places (`where`) also holds one of them as its
`location`, `body` or `theatre`. A role that is not one of the role names stops the report with exit code 2,
naming the entry.
A name stands for the entities that held it within the widened period, else for the entity that held it at another
time and still exists then (a rename: `Russia` finds the Eurasian Union); a name that stands for none stops the
report with exit code 2, naming the entry. A place's name is read the same way, among the entities that events hold in
those three roles.

An entry with no concerns is about the **whole world**, such as a global technology no nation or faction holds: its
candidates are the narrative events of its types or theme within its widened period that mention **no** nation,
faction or federation, so a faction's project of the same type, or a ranking change among six nations, is not a
candidate. It prints `the world` in place of its concerns, has no crowd, and counts with the
rest on the balance line. A draft is the same. An episode that only events mentioning a nation, faction or
federation state therefore reads `missing`.

Each candidate sits in a [tier](#views). The best one gives the entry's **verdict**. Candidates rank by verdict, then
those that center on every concern ahead of those that do not, then by score:

| Verdict | The best candidate |
| --- | --- |
| `stated` | A top-level event at or above the entry's floor, including a unification it explicitly tells. |
| `low` | A top-level event below the floor (a `campaign_defining` floor met at major). |
| `member` | A member kept as a digest by a group in the package. |
| `buried` | An event the package reaches only as evidence: cited only, or explained. The narrator never reads it. |
| `missing` | Below the package, or no candidate. The best one below still prints. |

An entry marked a [known gap](../../benchmarks/README.md#must-tell-lists) is a placeholder for an episode no event
kind can tell yet: it matches no event, so it reads `missing` at every state, prints `missing, known gap` with its
link and nothing below, and asks for no judgement. The JSON carries the entry's `known_gap`, the link, `null`
otherwise. A draft marked so matches no event either, and prints its link under its period.

A `missing` entry with several concerns says so under its verdict when an event mentions them all but links them in
no statement. It names the best such top-level event of its types within its widened period, ranked as candidates
are, for example `<label> mentions European Union and Japan in separate statements`. The JSON carries it as the
entry's `unlinked` (the event and the concerns' names), `null` otherwise. A `missing` entry that names a role says so
too when an event links its concerns in other roles: the best such event of its types within its widened period, in
any tier of the package, as a reversed takeover is often a member, for example `<label> links them with Resistance
as loser, not actor`. The JSON carries it as the entry's `misroled` (the event, and per concern that names a role, that
role and the roles the event gives it), `null` otherwise.

An entry with a **series** reads each part on its own: the part's candidates link it with every concern, and its
verdict is the best of them, whether one event tells every part (a wave whose split role holds them all) or each part
has its own. The entry's verdict and best candidate are its weakest part's. Under the verdict the view prints how
many parts are stated, then each part's verdict, best candidate and hints, for example `series   3 of 5 parts
stated` and `    Yemen: stated - <label>`. The candidates are every part's, ranked as one entry's, and the
fragmentation counts the top-level events across all parts: a series told by five unconnected wars reads `stated`
with a fragmentation of 5, which the [smells view](#the-smells-view) raises. The crowd reads the concerns only, not
the parts. The JSON carries the parts as the entry's `series`, each with its resolved ids, `verdict`,
`code_verdict`, `best`, `unlinked` and `misroled`; an entry without one has `[]`.

An entry with **places** prints them on its header line, for example `Resistance - where Mars, Ceres`. Every place
needs a candidate that holds it, and the entry's verdict and best candidate are its weakest place's; in a series, those
of its weakest part or place, and no part is needed at every place. With several places the view prints how many are
stated, then each place's verdict and best candidate, for example `where    1 of 2 places stated` and
`    Ceres: missing`. A `missing` entry says so under its verdict when an event fits its concerns at none of its places:
the best such event of its types within its widened period, in any tier of the package, for example `<label> fits the
concerns but happened at Ceres, not Mars`, naming the places still unmet. The JSON carries the places as the entry's `where`, each with its resolved
ids, `verdict`, `code_verdict` and `best`, `[]` for an entry without one, and that event as its `misplaced` (the event
and the places it holds), `null` otherwise.

The view assumes the best candidate states the entry. The agent reads every candidate marked `*` and records its
judgement on the review, never in the list: each top-level candidate, as each decides the verdict and the count
below, or, with none, each candidate of the best verdict short of `missing`.

- **Fragmentation**: how many top-level events state the entry: its top-level candidates, plus every top-level event
  that reaches a candidate several top-level events reach through their citations (a **shared constituent**, such
  as one expansion cited by a dozen war arcs). The count through a shared constituent prints beside it, and those
  events print under it, marked `*`: the agent judges them too.
- **Crowd**: the top-level events that center on at least one of the entry's concerns by the [role rule](#the-role-rule), within
  its widened period and starting by the cut-off, and match no entry (neither a candidate of one, nor counted in its
  fragmentation, nor built from a candidate, like the group keeping a matched member), highest score first. An entry
  with no candidate but a crowd prints `no event links every concern; the crowd may hold it`: concerns that no single
  statement holds can make the entry, not the package, the thing to fix.

Per campaign, the view prints the **cut-off** save; a **balance** line, the entries that concern the player's faction
(the `player_faction` of the sample profile, by the game's name for it) against the rest, with their verdicts and
the known gaps counted apart, as a readout and no quota. It counts a `buried` entry as `missing`: the narrator reads
only narrative events ([ADR-0035](../adr/0035-the-narrator-reads-only-narrative-events.md)), so it is never told,
though the entry keeps its label and hints to show what the package holds; and a **ratio** line, the top-level events starting by the cut-off per entry. The ratio is a
readout only: the list is incomplete by design, and no bound follows from it.

At a tried state each verdict prints with the code's beside it (`missing (code: stated)`), and the fragmentation and
the ratio with their change. The text caps each entry's candidates at 8 and its crowd at 5, saying what it cut;
`--format json` carries everything, with each entry's resolved entity ids and widened period. `--entry TITLE` prints
only the entry or draft of that exact title, uncut, in text and JSON; the campaign's cut-off, balance and ratio lines
still read the whole list. A title no campaign lists stops the report with exit code 2. Draft entries print
after the entries: see [Drafting a must-tell list](#drafting-a-must-tell-list).

```sh
tinarrative benchmark calibrate report --view must-tell --campaign resist-long

# One entry, every candidate and crowding event.
tinarrative benchmark calibrate report --view must-tell --campaign resist-long --entry "Russia absorbs Ukraine"
```

### Drafting a must-tell list

Three tools help turn a prose recollection of a campaign into a must-tell list: draft entries in the must-tell view,
the `names` view and the `blind-spots` view. They read the list
afresh, like the must-tell view, and `--campaign` picks the campaigns.

**The flow**, one campaign at a time:

1. Write each recalled episode, one outcome each, as a **draft entry**: `recalled_dates` in place of a `period`
   ([format](../../benchmarks/README.md#must-tell-lists)), and a proposed `cutoff`, the last save the recollection
   clearly covers.
2. Look up each name the recollection uses with `--view names --name NAME`, and write the entry's concerns by a name
   the entity held.
3. Run `--view must-tell` and read each draft's candidates, one draft at a time with `--entry TITLE` when the text
   cuts them. Write the ones that state the episode as the draft's `judged` list, each by its event id or its exact
   label, and run it again: the draft prints the **period** they span.
4. Run `--view blind-spots --group` and read its groups into candidate episodes, one outcome each, citing their
   events; those past the cut-off refresh the dev's memory.
5. Run [`benchmark calibrate must-tell finalize`](#benchmark-calibrate-must-tell-finalize) to make the drafts
   entries.

**Draft entries.** A draft's candidates are the narrative events within its recalled dates widened by the draft
window ([report settings](#report-settings)) on each side and snapped outward to the saves, concerning every concern
that resolves, in its role, by the [role rule](#the-role-rule); with a series, with each part that resolves in turn;
with places, holding one that resolves. They print best first, each with its id and the first and last save showing it; the text caps them at 15. An atomic or reconstructed event that `--concern` lists is never a draft
candidate, only a narrative one is; the narrative event that cites it states it, and the events view shows that event
beside it. A cited-only narrative event is a candidate: a draft does not filter by package tier. The draft's **period**:

| Status | Period |
| --- | --- |
| `unjudged` | None yet: the draft has candidates and no `judged`. |
| `judged` | From the first to the last save showing the judged candidates. |
| `no candidate` | No candidate, or `judged = []`: the recalled dates snapped outward to the saves, flagged. |

A draft is flagged `no candidate` as above, `unresolved name` when a concern or a place stands for no entity within its window
(it matches on the others, where the must-tell view stops), and `far from recalled` when its period lies over a year
from its recalled dates. A `judged` value is a candidate's id or a candidate's exact label; one that is neither, or a
label two candidates share, stops the report with exit code 2, naming the entry and, for a shared label, the ids to
write instead. A draft takes no verdict, stays out of the balance and ratio lines, and its judged events count as
matched for the crowd and the blind spots.

**The names view** looks up each `--name` (comma-separated, repeatable) through the resolver the must-tell view
matches with: every entity that ever held the name or, only when none did, every entity holding a name that contains
it, marked as one the matcher would not find by it. Each prints with every name it held and the saves it held each from and to.
Without `--name`, the view lists the renamed entities.

### The nation-field view

`--view nation-field --name NAME[,NAME…] --field FIELD` prints, per campaign, one row per save (its game date and file
name) and one column per named nation, so a nation's value across a campaign is read without opening the saves. The
saves and their order are exactly the table's. A table built before the view existed asks for `--rebuild`.

`--field` takes one parsed `TINationState` field by its save spelling (`numNuclearWeapons`, `sustainability`,
`armies`, the statistics, …), never a situation-report value. A cell is:

- a scalar as the save gives it, unrounded; an entity reference (`capital`, `federation`) as its identity;
- a list field (`armies`, `regions`, `allies`, `claims`, …) as its count;
- `absent` where the nation is not in that save (before its release, after its absorption);
- `unknown` where the nation is in the save but lacks the field. Neither is ever 0.

`--name` resolves exactly, by any name the nation ever held, through the names view's resolver; there is no fuzzy
matching. Map fields (`publicOpinion`, the `tracker_*` maps) are refused.

```sh
tinarrative benchmark calibrate report --view nation-field --name Iran,Caliphate --field numNuclearWeapons --campaign resist-long
```

**Who holds a nation.** `--field controlPointHolders` is the one field that is not a save field: per save it gives the
faction holding each of the nation's control points (with the point's type, in the order of the nation's list) and
the faction holding its executive (the point typed `Executive`, else the one at position 0), by the faction's display
name. A point nobody holds reads `unheld`, a holder the save does not establish `unknown`, and a nation not in the
save `absent`. A must-tell entry such as "the Resistance takes the United States" is checked by reading the executive
across the saves. `--format json` carries each cell as `{"controlPoints": [{"type", "holder"}, …], "executive"}`.

```sh
tinarrative benchmark calibrate report --view nation-field --name "United States" --field controlPointHolders --campaign resist-long
```

A table built before this field asks for `--rebuild`.

An unknown field names it and lists the accepted ones; an unknown nation names it and points to `--view names --name …`;
a faction name says the view lists nations. All exit with code 2, as does `--field` without the view or the view
without `--field` or `--name`. `--format json` carries the same values.

**The blind-spots view** lists, over the whole campaign and not only up to the cut-off, the top-level events at the
replayed state that match no entry, in the crowd's sense, nor a draft's judged candidate, campaign-defining first,
each with its event themes from `themes.toml`, the names it centers on by the [role rule](#the-role-rule), and `first` and `at`, the first
and last save showing it. Every event the must-tell view's JSON prints carries the same `first` beside `at`. Those starting past the
cut-off are a block of their own. A campaign without a list says so.

`--group` replaces each block's flat list with a summary: one line per event type with its event count, most events
first and ties by type name, and under each type one line per party its events center on (the names the flat list
prints) with its count, most first and ties by name. An event that centers on several parties counts once under each,
so a type's parties can add up to more than the type; an event that centers on none counts under `nobody`; a type's
count is always its distinct events. `--format json` with `--group` keeps the flat `within` and `past` lists and adds,
per campaign, `grouped.within` and `grouped.past`: a list of types, each with `type`, `count` and `parties`, each party
with `name`, `count` and its `events` (`id` and `label`), to cite. `--group` belongs to the blind-spots view.

```sh
# Who has been called Russia, and when?
tinarrative benchmark calibrate report --view names --name Russia --campaign protectorate

# The drafts' candidates and periods, then what no entry tells.
tinarrative benchmark calibrate report --view must-tell --campaign protectorate
tinarrative benchmark calibrate report --view blind-spots --campaign protectorate

# The same blind spots by event type, then by the party each centers on.
tinarrative benchmark calibrate report --view blind-spots --group --campaign protectorate
```

### The evidence block

`--format markdown` prints the **evidence block** a value proposal's pull request description is written from. Everything
in it is generated except the reason, which the agent writes under the principle it names with `--principle`
(comma-separated, repeatable; the identifiers are the markers on the
[calibration principles](../calibration-principles.md) page). The block takes every flag the readout does and no
`--view`.

- The **`Calibration:` and `Touches:` lines** the [calibration registry](../../scripts/calibration_registry.md) reads:
  the event types the state switches, reassigns or moves by changing their scaling's shares, the scalings it changes
  or a reassigned type leaves or joins, their measures, the themes of `benchmarks/themes.toml` holding a touched type,
  and the principles named. A draft share's graduation is a scoring proposal: change the `Calibration:` line by hand.
- **Reason**: each named principle, then a placeholder for the reason: about the class of events, standing on its
  own, with the triggering event if there was one.
- **Change**: the readout's snippet, changed rise and drop shares, reassigned kinds, switched base levels and context rules switched off.
- **State**: the `--state` hash, to open the same state on the calibration page.
- **Effect**: the top-level count of each campaign and of each period whose count changes; every must-tell verdict
  change, worsened ones first; the [crowding view](#the-crowding-view) with its caps; the smells raised and cleared,
  as context and never the reason.
- **Coverage**: the coverage label of each touched type and measure, `thin, unconfirmed by samples` where thin.
- **Draft shares**, when any are declared: the readout's [draft shares](#draft-shares) section.

```sh
tinarrative benchmark calibrate report --format markdown --principle the-ordinary-instance \
  --base campaign.first_milestone=minor,nation.cession=campaign_defining
```

A filled block, on a small test campaign `c`:

````markdown
## Evidence

Calibration: value proposal
Touches: types=campaign.first_milestone,nation.cession; themes=Milestones; principles=the-ordinary-instance

### Reason

**The ordinary instance** (`the-ordinary-instance` r1)

A first milestone is one step of a programme the reader meets again at its end; the Resistance's first milestone in 2030 reads as noise beside the war it opened.

### Change

```python
# campaign.first_milestone: base CAMPAIGN_DEFINING -> MINOR
# nation.cession: base MAJOR -> CAMPAIGN_DEFINING
```

### State

`base=campaign.first_milestone:minor,nation.cession:campaign_defining`: the calibration page's URL hash; `--state 'base=campaign.first_milestone:minor,nation.cession:campaign_defining'` replays it.

### Effect

#### Period headline

Top-level events, the campaign and each period whose count changes:

| Campaign | Period | Top-level | Default | Change |
| --- | --- | --- | --- | --- |
| c | the campaign | 15 | 16 | -1 |
| c | 2030-H2 | 10 | 12 | -2 |
| c | 2033 (low resolution) | 3 | 2 | +1 |

#### Must-tell verdict changes

| Campaign | Entry | Verdict | Default | Change |
| --- | --- | --- | --- | --- |
| c | The Resistance's first milestone | missing | stated | worsened |

#### Crowding

```text
crowding view - span margin 3 months

c - 2030-H2 - entered 1, left 3
  entered
    reform - nation.cession - minor>defining - score 87 (code: 37) - top-level
      crowds 4
        paris - nation.expansion - major 62 - top-level
        rally @2031-01-01 - nation.expansion - major 62 - top-level
        visit - nation.expansion - major 62 - top-level
        accord - campaign.first_milestone - minor 37 - below - best match of "The French accord" (missing)
  left
    milestone - campaign.first_milestone - major>minor - score 37 (code: 62) - below
      must-tell "The Resistance's first milestone" stated>missing
    campaign.first_milestone major>minor ×2: Peru, Peru

c - 2033 - entered 1, left 0
  entered
    late - nation.cession - trivial>defining - score 87 (code: 12) - top-level
      crowds 1
        past - nation.expansion - major 62 - top-level
```

#### Smells raised and cleared

A smell is context for the dev to look at, never the reason.

No smell raised or cleared.

### Coverage

| Touched | Name | Coverage | Total | c |
| --- | --- | --- | --- | --- |
| type | campaign.first_milestone | thin, unconfirmed by samples | 5 | 5 |
| type | nation.cession | thin, unconfirmed by samples | 3 | 3 |
````

### Report settings

The settings of the views, in
[`report_settings.py`](../../src/tinarrative/benchmarking/calibration/report_settings.py). They decide what the views
compare, never a score, so changing one is no calibration proposal; a change goes in a pull request of its own, with
its reason. The smell thresholds change only with a reason about noise, never beside a proposal.

| Setting | Default | Status | Meaning |
| --- | --- | --- | --- |
| `span_margin_months` | 3 | decided | How far an entry's period is widened on each side before events are compared with it: saves are months apart, and an event is only known to fall between two of them. |
| `draft_window_months` | 24 | decided | How far a [draft entry](#drafting-a-must-tell-list)'s recalled dates are widened on each side before its candidates are searched: memory places an episode within a couple of years. |
| `flood_share` | 0.5 | unexamined | The [smells view](#the-smells-view)'s flood threshold: the share of a level one event type must reach. |
| `flood_minimum` | 6 | unexamined | The flood threshold: the fewest events a level may hold for a flood in it. |
| `repeats_count` | 3 | unexamined | The repeats threshold: the fewest events of one type on one concern at major or above. |
| `repeats_months` | 24 | unexamined | The repeats threshold: the months those events fall within. |
| `flat_instances` | 10 | unexamined | The flat-scores threshold: the fewest instances a kind needs in a campaign. |
| `flat_span` | 5 | unexamined | The flat-scores threshold: the widest 10th to 90th percentile score span that is flat. |
| `pyramid_minimum` | 6 | unexamined | The inverted-pyramid threshold: the fewest events at the higher level. |

### Draft shares

A draft share is a share tried on the events of existing narrative types before a kind declares it. Its rows are
scored beside the real events and never enter their counts, totals, moves or cut-offs, so a draft changes no real
panel or readout section.

On the page, each draft read by the focused scaling has a panel under the cut-offs, marked `draft #N`
with its issue; two drafts on the same measure sit side by side. A panel holds:

- a base selector: the level the draft's rows start from. `own` marks the draft's own base. A row marked `ruled` is
  decided by its kind's context rule, so the base does not apply to it. The chosen base goes into the URL hash
  (`base=<draft>:<level>`).
- the level counts of its rows at that base, each with its change against the draft's own base;
- how many of its rows a cited event sets instead of the draft's own share;
- its own rows nearest the two cut-offs the tide tables show, badged `draft #N` and, where it applies, `ruled`. A
  row opens the event it shadows in the inspector.

The readout's Draft shares section reports the same numbers, with every draft's nearest rows at every cut-off of its
measures, and the summary paragraph names every draft with its issue, so a draft left behind after its issue closed
still shows.

#### Adding a draft

One small PR:

1. If the share needs a measure the code does not have, add it: a `Measure` member, its `MeasureSpec` entry in
   `MEASURES` (`narrative/measures.py`) and the branch that reads its shares in `narrative/significance.py`.
2. Add a `DraftShare` to `DRAFT_SHARES` in `benchmarking/calibration/drafts.py`: a slug `name`, a `label`, the
   `issue` it calibrates for, the existing narrative `event_types` it is tried on, one `ShareReading` per
   candidate (the highest scale wins) and, if its types' kinds do not share one, a `base`.
   A draft reads its measure's starting scaling unless it names one of its own in `scalings`: a `ScalingSpec` on a
   measure one of its readings reads, at most one per measure.
3. Run `tinarrative benchmark calibrate open`, which rebuilds the table, and calibrate the draft's rise share and base
   on the page, or its own scaling with `report --rise`/`--drop`.

#### Graduating a draft

One PR as well: add a `ShareOf` member, move the draft's share reading into `SHARE_IMPLEMENTATIONS`, set `share=`
(and `base=` if the calibrated base differs) on the kinds of the draft's types, set `scaling=` beside `share=`
(the measure's starting scaling, or a new `Scaling` member whose `SCALINGS` entry holds the calibrated rise and drop
shares and the game quantity that explains them), and delete the draft from `DRAFT_SHARES`.

## `benchmark calibrate must-tell finalize`

<!-- generated: synopsis benchmark calibrate must-tell finalize -->
```
tinarrative benchmark calibrate must-tell finalize [--samples PATH] [--out PATH] [--rebuild]
                                                   [--jobs N] --campaign NAME
```
<!-- end generated -->

Run it once every draft of a campaign's [must-tell list](../../benchmarks/README.md#must-tell-lists) is judged
([drafting a must-tell list](#drafting-a-must-tell-list)). It edits `benchmarks/samples/<campaign>/must-tell.toml` in
place, keeping its comments and layout. Each draft that is judged or has no candidate becomes an entry: its printed
period becomes its `period`; a judged draft's `types` become the types of its judged events, in place of any theme,
while a draft with no candidate keeps its `types` as written; `recalled_dates` and `judged` go. The finished list
keeps no event ids.

It refuses, writing nothing, while a draft is unjudged or has a concern that stands for no entity, and when the
finished list would not read (an entry's concern holds no name within its narrower period).

Then it reads the finished list and reports each entry whose verdict is **borrowed**: its best candidate is none of
the events judged for it, even after the narrowing by `types`.

```sh
tinarrative benchmark calibrate must-tell finalize --campaign resist-long
```

<!-- generated: options benchmark calibrate must-tell finalize -->
| Option | Meaning |
| --- | --- |
| `--samples PATH` | Benchmark samples directory (default benchmarks/samples). |
| `--out PATH` | The calibration cache directory (default build/calibration). |
| `--rebuild` | Rebuild the cache even when it is fresh. |
| `--jobs N` | Worker processes for a rebuild; 1 runs everything in one process; the table is the same (default: the CPUs, at most what memory holds). |
| `--campaign NAME` | The sample campaign whose list to finish. |
<!-- end generated -->

<!-- generated: exit-codes benchmark calibrate must-tell finalize -->
| Code | When |
| --- | --- |
| 0 | The drafts were made entries in must-tell.toml; borrowed verdicts are reported, not failures. |
| 2 | Usage error, a sample that does not match samples.json, an unknown campaign, a campaign without must-tell.toml, an invalid list, a draft still unjudged or with a concern no nation or faction held, a finished list that would not read (the entry named), or a failed extraction. Nothing is written. |
| 4 | --samples is not a directory or its samples.json cannot be read. |
| 9 | --out or must-tell.toml cannot be written. |
<!-- end generated -->
