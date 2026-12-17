# The calibration registry

The registry of calibration work is the issue tracker itself: every issue labelled `calibration`, and every pull
request labelled `calibration` that carries a `Calibration:` line. No file in the repository holds it.
`calibration_registry.py` reads its status, files a new member, keeps a review's record, marks a wait and checks an
existing member, so no agent writes or parses the lines below by hand.

Among issues, only registry members carry the `calibration` label: reviews, scoring proposals, structural findings
and requests. The framework's own build issues never do, or they would flood the registry. On a pull request the
label asks for the calibration evidence job; the PR is a member, a value proposal, only when it also carries a
`Calibration:` line.

## Why it is laid out this way

Issues are where calibration work is tracked, so an open issue should always mean something about it is left, and
the status should say what without anyone walking a tree by hand.

- **A review works in its seed.** A review issue of its own for each seed doubled every hand-off: the seed, the
  review, the finding it raised, and the next review seeded by that finding, each linked to the last a different
  way. A label claims the seed and one comment records the review, so only a theme, which has no issue, opens one.
- **A decided finding leaves the registry.** A structural finding is a reported discrepancy; once the dev decides how
  to fix it, it is a plan of action like any build issue. Reviewing it again only deepened the chain.
- **Blocked by is a real wait.** Used for "this review works that seed", it hid the waits that mattered, written only
  in prose, so nothing showed when a review could resume.
- **A survey is its wave's queue.** Its requests are its sub-issues and it stays open until they close, so an idea it
  raised is never lost in a table, and no member is nested under the root, whose sub-issues are capped at 100.
- **An item closes when everything it led to has.** A closed parent over open work was the state that hid what was
  left.

## The two lines

Every member carries two lines in its body, each on a line of its own and outside any code block:

```text
Calibration: value proposal
Touches: types=war.arc,war.declared; measures=power; scalings=power; themes=Wars; principles=both-ways
```

- **`Calibration:`** names the item's kind, exactly one of `review`, `survey`, `value proposal`, `scoring proposal`,
  `structural finding` or `request` ([CONTEXT.md](../CONTEXT.md) defines them).
- **`Touches:`** names what the item is about, as `;`-separated groups of `,`-separated values:
  - `types=`: event types, as the catalog spells them (`war.arc`);
  - `measures=`: measures (`power`, `fleet`);
  - `scalings=`: scalings, including a split-off one named only in the calibration state;
  - `themes=`: theme names, exactly as `benchmarks/themes.toml` spells them (`Wars`);
  - `principles=`: [calibration principle](../docs/calibration-principles.md) identifiers, as the marker beside each
    principle spells them, without a revision (`trivial-is-a-role`). A pull request that changes a principle lists
    the open items standing on it in its `Principle changes` comment; `--principle` lists them at any time.

  Any group may be absent, but a Touches line has at least one. Values may be wrapped in backticks. A review's
  Touches line is its scope. A request whose subject nobody has named yet says `Touches: unknown`; no other kind
  may.

A line inside a fenced code block, like the example above, is never read as the item's own. A line is read in any
letter case, as a list item, and with its key in bold or backticks.

## Where members go

The label alone makes an issue a member; no member is a sub-issue of the root issue titled exactly
[**Calibration reviews**](https://github.com/fmilichovsky/TICampaignAnalyzer/issues/705), which holds these docs and
the status dashboard. Sub-issues say only what raised what:

- A **review** or a **survey** has no parent. A survey's requests and findings are its sub-issues, so it stays open
  as the queue of its wave until every one is closed.
- A review seeded by an item works **in that item**: the item is labelled `in-review` and carries the review's
  record as a comment of its own. What the review raises (a scoring proposal, a structural finding) is a sub-issue
  of the item. A review seeded by a theme opens a review issue, whose body is its record.
- A request, proposal or finding raised outside any review or survey has no parent.
- A **value proposal** is a PR backed by generated evidence, not an issue, so it cannot be a sub-issue: it links the
  item it came from in its body, and that item's record lists it.

**Blocked by** means only that an item cannot go on until another issue lands. Nothing else uses it.

## Filing a member

Agents file every member issue with the script, never with `gh issue create`:

```sh
python scripts/calibration_registry.py file --kind request --title "…" --body-file body.md \
    --type control_point.controller_changed,faction.consolidation --principle evidence-never-outranks-its-reading
python scripts/calibration_registry.py file --kind request --title "…" --body-file - --touches-unknown
python scripts/calibration_registry.py file --kind "structural finding" --parent 812 --title "…" --body-file body.md --theme Wars
python scripts/calibration_registry.py file --kind review --title "…" --body-file body.md --theme Wars
python scripts/calibration_registry.py file --kind request --parent 815 --title "…" --body-file body.md \
    --type war.arc --theme Wars
```

The body file holds the prose only. The script writes both lines, applies the `calibration` label and one more,
links the issue under `--parent` when one is given, and prints the issue's URL:

| Kind | Labelled |
| --- | --- |
| review, survey | `in-review`, and its body opens with the record's date |
| request | `ready-for-agent`; `needs-triage` with `--triage` or `--touches-unknown` |
| structural finding | `needs-triage`: the dev judges it |
| scoring proposal | nothing more |

`--triage` is for a request where whether to act on it at all is unclear; the questions a review asks the dev are
part of the review. A request under a survey's `--parent` closes with how to pick it up. A review or a survey takes
no `--parent`. `--dry-run` prints the body and files nothing.

A theme or principle the checkout does not know is refused with the closest known spelling; `--allow-unknown`
files it anyway. Event types, measures and scalings are taken as given. A value proposal is a PR and is not filed
this way.

People file a request with the **Calibration request** issue form, which asks for what looks odd, a theme and,
optionally, event types picked from a list.

A pre-tool hook, `scripts/guard_calibration_filing.py`, refuses a raw `gh issue create --label calibration` and
names this command. It only spares a round trip; the workflow below is what keeps the registry readable.
It is registered for four harnesses, each of which asks the user to trust a project's hooks before running them:

| Harness | Registered in | Checked |
| --- | --- | --- |
| Claude Code | `.claude/settings.json` | run against its payload |
| Codex CLI | `.codex/hooks.json` | from its documentation only |
| Gemini CLI | `.gemini/settings.json` | from its documentation only |
| Antigravity | `.agents/hooks.json` | from its documentation only |

Creating the issue is all it refuses: labelling an existing issue passes, and the workflow repairs or marks it.

## Checking a member

```sh
python scripts/calibration_registry.py check 783          # what is wrong and what a repair would change
python scripts/calibration_registry.py check --all --json
```

The `Calibration registry` workflow runs `check --apply` whenever a labelled issue or PR is opened, edited or
relabelled, and on a manual run for every open member. A PR from a fork is skipped, since its token cannot write;
a manual run covers it. `--apply`:

- turns a filled-in request form into the two lines;
- restores a Calibration or Touches line that an earlier version of the body carried, so a body rewritten without
  its lines keeps its kind (a line the check itself filled in is never what it restores);
- adds `Calibration: request` to an issue with no Calibration line that sits under no review, and
  `Touches: unknown` to a request with no Touches line, each with `needs-triage`;
- marks what it cannot fill in (an unknown kind, an unreadable or repeated line, a missing Touches line on any
  other kind) with the `invalid` label and one comment, and removes both once the body reads. An `invalid` label
  someone else applied, on an item without that comment, is left alone;
- names themes and principles the default branch does not know in that comment, without the label;
- says what it filled in, in a comment of its own that later runs leave alone.

## Keeping a review's record

A review keeps one record, rewritten whole at each step, never by editing the issue body by hand:

```sh
python scripts/calibration_registry.py record 837 --body-file record.md --take   # start a review seeded by #837
python scripts/calibration_registry.py record 837 --body-file record.md          # each step after
python scripts/calibration_registry.py record 837 --body-file record.md --end    # the review has ended
```

On a review or a survey the record is the issue's body, and its two lines are kept as they are. On any other item it
is one comment of the item's own, created once and edited after. Each write dates the record; a record unchanged for
three days turns the review stale.

- `--take` starts the review: it labels the item `in-review`, drops its `needs-triage` and `ready-for-agent`
  labels, and drops the blocked-by marks of waits that have ended. It is refused when the item is already in review;
  to go on with that review, record without `--take`.
- `--end` ends it: the item is no longer `in-review`. It stays open while anything it led to is open.
- A record that carries a Calibration or Touches line is refused, as is a review or survey that has lost one (repair
  it with `check --apply` first).

## Marking a wait

```sh
python scripts/calibration_registry.py wait 827 --on 880            # #827 cannot go on until #880 lands
python scripts/calibration_registry.py wait 827 --on 880 --remove
```

The issue waited on need not be a member: a build issue is the usual one. Once every issue an item waits on is
closed, the item is **resumable**.

## Reading the registry

It needs Python 3.11 or later and an authenticated `gh`; it uses the standard library only.

```sh
python scripts/calibration_registry.py                         # everything open, and closed in the last 90 days
python scripts/calibration_registry.py --type war.arc          # what touches war arcs
python scripts/calibration_registry.py --theme Wars --measure power --json
python scripts/calibration_registry.py --principle trivial-is-a-role   # what stands on a principle
python scripts/calibration_registry.py --since 365             # a year of closed items
```

It prints the status in sections; an item is listed in every section that applies:

- **In review**: labelled `in-review`, with its record's date, marked stale after three days.
- **Resumable**: every issue it waited on is closed.
- **Waiting**: on an open issue it is blocked by, or for what it raised that is still open.
- **Ready**: labelled `ready-for-agent`, in the order of a survey's rank line, then oldest first.
- **Re-read first**: a ready, triaged or resumable item whose event types a calibration PR merged since it was filed
  touched; its evidence may be out of date.
- **Other open**: any other open member, such as a scoring proposal waiting on the dev's answer.
- **Recently closed**.
- **Needs attention**, listed whatever the filter: a stale review; an item labelled `needs-triage`; a request whose
  Touches line says `unknown`; a member missing a line or carrying a malformed one; and an inconsistent state: an
  `in-review` label on a closed issue, a closed issue with open sub-issues, an open member under the root, a review or
  survey left open with nothing in review or open under it, or both triage labels at once.

`--type`, `--measure`, `--scaling`, `--theme` and `--principle` each repeat or take comma-separated values, and ignore
case. An item matches when any of its Touches groups overlaps its filter. `--json` prints the same sections for
agents. `--repo OWNER/NAME` reads another repository than the one `gh` infers.

## The dashboard

```sh
python scripts/calibration_registry.py dashboard            # rewrite the root issue's status section
python scripts/calibration_registry.py dashboard --dry-run
```

It writes the unfiltered status into the root issue's body between its `calibration-status` markers, and writes
nothing when that text has not changed. The `Calibration dashboard` workflow runs it when a member is opened, edited,
closed, reopened or relabelled, when any issue closes or reopens, when a review's record comment changes, when a
`calibration` PR merges, once a day, and on a manual run.

Exit codes: `0` on success, `1` when a command refuses its input or `check` without `--apply` finds a malformed
item, `2` when `gh` fails or is missing.
