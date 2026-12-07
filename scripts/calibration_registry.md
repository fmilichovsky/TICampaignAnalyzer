# The calibration registry

The registry of calibration work is the issue tracker itself: every issue labelled `calibration`, and every pull
request labelled `calibration` that carries a `Calibration:` line. No file in the repository holds it.
`calibration_registry.py` reads it once at the start of a review, files a new member and checks an existing one, so
no agent writes or parses the lines below by hand.

Among issues, only registry members carry the `calibration` label: reviews, scoring proposals, structural findings
and requests. The framework's own build issues never do, or they would flood the registry. On a pull request the
label asks for the calibration evidence job; the PR is a member, a value proposal, only when it also carries a
`Calibration:` line.

## The two lines

Every member carries two lines in its body, each on a line of its own and outside any code block:

```text
Calibration: value proposal
Touches: types=war.arc,war.declared; measures=power; scalings=power; themes=Wars; principles=both-ways
```

- **`Calibration:`** names the item's kind, exactly one of `review`, `value proposal`, `scoring proposal`,
  `structural finding` or `request` ([CONTEXT.md](../CONTEXT.md) defines them).
- **`Touches:`** names what the item is about, as `;`-separated groups of `,`-separated values:
  - `types=`: event types, as the catalog spells them (`war.arc`);
  - `measures=`: measures (`power`, `fleet`);
  - `scalings=`: scalings, including a split-off one named only in the calibration state;
  - `themes=`: theme names, exactly as `benchmarks/themes.toml` spells them (`Wars`);
  - `principles=`: [calibration principle](../docs/calibration-principles.md) identifiers, as the marker beside each
    principle spells them, without a revision (`trivial-is-a-role`). A change to a principle lists the open items
    standing on it with `--principle`.

  Any group may be absent, but a Touches line has at least one. Values may be wrapped in backticks. A review's
  Touches line is its scope. A request whose subject nobody has named yet says `Touches: unknown`; no other kind
  may.

A line inside a fenced code block, like the example above, is never read as the item's own. A line is read in any
letter case, as a list item, and with its key in bold or backticks.

## Where members go

The long-lived root issue titled exactly
[**Calibration reviews**](https://github.com/fmilichovsky/TICampaignAnalyzer/issues/705) holds every review as a
sub-issue, and every member raised outside a review: a request, or a proposal or finding that no review raised.
Each scoring proposal and structural finding a review raises is a sub-issue of that review. A value proposal is a
PR, which cannot be a sub-issue: it links its review in its body, and the review lists it.

A request stays under the root when a review takes it as its seed; the request is marked blocked by that review.
A request a calibration survey raises goes under the root too, since an issue has one parent: its body opens with a
line naming the survey, which links the two both ways.

## Filing a member

Agents file every member issue with the script, never with `gh issue create`:

```sh
python scripts/calibration_registry.py file --kind request --title "…" --body-file body.md \
    --type control_point.controller_changed,faction.consolidation --principle evidence-never-outranks-its-reading
python scripts/calibration_registry.py file --kind request --title "…" --body-file - --touches-unknown
python scripts/calibration_registry.py file --kind "structural finding" --parent 812 --title "…" --body-file body.md --theme Wars
python scripts/calibration_registry.py file --kind review --seed 783 --title "…" --body-file body.md --theme Wars
python scripts/calibration_registry.py file --kind request --raised-by 815 --ready --title "…" --body-file body.md \
    --type war.arc --theme Wars
```

The body file holds the prose only. The script writes both lines, applies the `calibration` label, adds
`needs-triage` to a request or a structural finding, links the issue under `--parent` or else under the root, and
prints the issue's URL.
`--seed` marks the request a review sets out from as blocked by the review. `--raised-by` names the calibration
survey that raised a request: the body opens with a line naming the survey and closes with how to pick the request
up. `--ready` labels a request the dev approved at a survey's checkpoint `ready-for-agent` in place of
`needs-triage`. `--dry-run` prints the body and files
nothing.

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

- links a parentless issue under the root;
- turns a filled-in request form into the two lines;
- adds `Calibration: request` to an issue with no Calibration line that sits under no review, and
  `Touches: unknown` to a request with no Touches line, each with `needs-triage`;
- marks what it cannot fill in (an unknown kind, an unreadable or repeated line, a missing Touches line on any
  other kind) with the `invalid` label and one comment, and removes both once the body reads. An `invalid` label
  someone else applied, on an item without that comment, is left alone;
- names themes and principles the default branch does not know in that comment, without the label;
- says what it filled in, in a comment of its own that later runs leave alone.

## Reading the registry

It needs Python 3.11 or later and an authenticated `gh`; it uses the standard library only.

```sh
python scripts/calibration_registry.py                         # everything open, and closed in the last 90 days
python scripts/calibration_registry.py --type war.arc          # what touches war arcs
python scripts/calibration_registry.py --theme Wars --measure power --json
python scripts/calibration_registry.py --principle trivial-is-a-role   # what stands on a principle
python scripts/calibration_registry.py --since 365             # a year of closed items
```

It prints four sections:

- **Items**: open and recently closed members with both lines, their kind, Touches and triage label
  (`needs-triage` or `ready-for-agent`).
- **Open reviews**: the parent's open sub-issues that are reviews, or carry no Calibration line, and whose scope
  overlaps the filter. A review with no usable Touches line is always listed.
- **Unsorted requests**: requests whose Touches line says `unknown`, listed whatever the filter until someone
  names what they are about.
- **No Touches line or Calibration line**: members missing a line or carrying a malformed one, with the problem, so
  they get fixed. They are listed whatever the filter.

`--type`, `--measure`, `--scaling`, `--theme` and `--principle` each repeat or take comma-separated values, and ignore case. An
item matches when any of its Touches groups overlaps its filter. `--json` prints the same sections for agents.
`--repo OWNER/NAME` reads another repository than the one `gh` infers.

Exit codes: `0` on success, `1` when `file` refuses its input or `check` without `--apply` finds a malformed
item, `2` when `gh` fails or is missing.
