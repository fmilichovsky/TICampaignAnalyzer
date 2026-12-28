---
name: friction-triage
description: Triage the skill friction collector's run comments into issues, comments and skill PRs, approved at one checkpoint.
disable-model-invocation: true
---

# Friction triage

Turn the run comments on the [**Skill friction**](https://github.com/fmilichovsky/TICampaignAnalyzer/issues/811)
collector into ordinary issues, comments on existing issues and small skill PRs, with the dev deciding once. Read
first, every run: [skill friction](../../../docs/agents/skill-friction.md) (the classes, triggers and fields a note
carries) and the **Friction** entry in `CONTEXT.md`.

A **run comment** starts `Friction: <n> notes from`. A **marker** is a triage's own comment; its first line is one of:

- `Friction triage: claim`: a triage in progress;
- `Friction triage: result`: a finished triage, its table of clusters;
- `Friction triage: superseded by <url>`: a claim another triage took over.

A triage's **scope** is every run comment after the latest `result` marker and before its own claim; a comment
posted after the claim belongs to the next triage.

`python scripts/skill_friction.py triage` drives the collector: it finds it, writes and edits the markers, and
refuses to touch a comment that is not a claim. Each command's `--help` has its arguments;
[the script's page](../../../scripts/skill_friction.md#triage) has its exit codes.

## Steps

### 1. Claim

Post the claim before reading anything; it prints the claim's id, which every later command takes:

```sh
python scripts/skill_friction.py triage claim
```

Exit code 3 means another claim holds the range. Stop and use a single selection under
[Asking questions](../../../docs/agents/asking-questions.md). Identify the conflict and wait for the dev to decide.

- **Take it over**: `triage supersede <stale id> --claim <id>`; your scope then starts after the latest `result`.
- **Wait**: `triage withdraw --claim <id>`, and end the run.

Done when `triage claim` or `triage scope` exits 0.

### 2. Read

```sh
python scripts/skill_friction.py triage scope --claim <id> > <scratchpad>/scope.json
```

It prints every entry in scope as fields, each with its `source` comment url, and every earlier `result` marker's
body. Read the blocks under `unparsed` by hand. A scope with no run comment goes straight to step 8 with an empty
table.

Done when every entry and every unparsed block is listed with its source.

### 3. Cluster

Group entries that describe the same problem, across skills and runs: the same command misleading the same way,
the same heading silent on the same case, the same rule broken by the same event type. Each **cluster** keeps its
class, its count of entries and its source comments' urls. An entry that fits no other is a cluster of one.

Done when every entry sits in exactly one cluster.

### 4. Reproduce package defects

Run each package-defect cluster's `command` at its noted `commit`. `reproduce` runs it in a throwaway worktree of
that commit (a `-dirty` commit at its base) and, with `--campaign`, once per campaign in place of the noted one:

```sh
python scripts/skill_friction.py triage reproduce --at <commit> -- <command as noted>
python scripts/skill_friction.py triage reproduce --at origin/main --campaign <name> --campaign <name> -- <command as noted>
```

- **Not reproduced** at its commit: the cluster is proposed dropped, with that as its reason.
- **Reproduced**: run it at `origin/main` on every campaign `benchmarks/samples/samples.json` lists; still there,
  its count per campaign is how widespread it is. Gone on main, it is proposed dropped as fixed since.

A cluster whose `expected` takes the [editorial direction](../../../docs/editorial-direction.md) to call a fault,
rather than a hard rule, is a calibration item: mark it for `calibration_registry.py`.

Done when every package-defect cluster is reproduced with its counts, or carries the reason it is dropped.

### 5. Check against what exists

Search open issues for each cluster:

```sh
gh issue list --state open --search "<words from the cluster>" --json number,title,labels
```

and match it against every earlier `result` marker. A cluster an earlier triage dropped comes back with its
**running count** (the earlier counts plus this one) and the earlier reason; dropping it again is the dev's call.

Done when every cluster names the open issue or earlier result it matches, or none.

### 6. The checkpoint

Use the guide's approval table. Keep cluster IDs stable across edits, explain each outcome and end with one
batch approval request in chat. Hold any unanswered rows and wait for the checkpoint to finish before filing.

| # | Cluster | Class | Count | Evidence | Proposed outcome |
| --- | --- | --- | --- | --- | --- |

- **Count**: entries this triage, and the running count where an earlier triage saw it.
- **Evidence**: the reproduction and per-campaign counts for a package defect; the matched issue or result.
- **Proposed outcome**, exactly one of: a **new issue**; a **comment** on the matching open issue; a **skill PR**,
  for an `instructions` cluster on one skill only; a **calibration item** via `calibration_registry.py`; or
  **dropped** with its reason. A `command-missing` or `instruction-silent` cluster that fails the
  [work-of-your-own test](../../../docs/agents/skill-friction.md#work-of-your-own) is proposed dropped as such, however
  many entries it has.

The dev changes outcomes, merges or splits clusters. Apply the answer and show the rows that changed; the loop ends
when the dev answers without changing anything.

### 7. File

File what the dev approved, each item linking the collector comments it came from:

- **New issue**: `file` labels it by the cluster's class (`tooling`, `documentation`, `bug`), or `enhancement`
  with `--enhancement` where the dev called it a feature, and `needs-triage`, and appends the source links to the
  body file's prose:

  ```sh
  python scripts/skill_friction.py triage file --class "<class>" --title "<title>" --body-file <file> \
      --source <comment url> --source <comment url>
  ```

  A package-defect issue's first acceptance criterion is the broken rule, as a synthetic test or a count over the
  samples, and its body says whether the pattern can be counted deterministically.
- **Comment**: `gh issue comment <number> --body-file <file>`, with the new entries and their counts.
- **Skill PR**: one branch and PR per skill, the edit following writing-for-agents, the cluster's entries in the
  description.
- **Calibration item**: `python scripts/calibration_registry.py file`, as
  [Filing a member](../../../scripts/calibration_registry.md#filing-a-member) says.

Done when every approved outcome has its url.

### 8. Result

Write the table to a file and edit your claim into the result; the script adds the marker line:

```sh
python scripts/skill_friction.py triage result --claim <id> --body-file <file>
```

```text
| # | Cluster | Class | Count | Outcome | Source comments |
```

One row per cluster: its running count, its outcome (the issue, comment or PR url, or `dropped: <reason>`) and the
urls of the run comments it consumed. A dropped row's cluster text is what a later triage matches against, so name
the problem, not the entry.

Then hide the run comments the triage settled. `resolve` hides as resolved each run comment whose entries all
reached a filed outcome; one with a dropped entry stays in view. Hiding leaves the text as it is, and the next
triage still reads it.

```sh
python scripts/skill_friction.py triage resolve --claim <id>
```

Done when the claim reads `Friction triage: result`, every run comment in scope is named in a row, and `resolve`
has run.

## Stops

Whenever the run ends short of step 8, tell the dev your claim is still open and what is filed so far.

Whatever happens, you never:

- file, comment or open a PR before the dev answers at the checkpoint;
- apply the `calibration` label by hand;
- close the collector;
- edit or delete a run comment; `resolve` only hides one.
