---
name: calibration
description: Route calibration work to the skill and seed that fit it, then start that skill. Use when the dev wants calibration work done without naming a seed, asks what needs calibrating most, or is unsure how the calibration process goes.
argument-hint: "[theme | issue or PR number | sample | nothing: what needs doing most]"
---

# Calibration

Pick the one skill and seed that fit what the dev has, say in one line which and why, and invoke it. This skill
holds no procedure: every step lives in the skill it routes to, so read that skill's `SKILL.md` before saying what
it does or that a step can be skipped. `CONTEXT.md` defines the terms below.

## The flow

The main path, and what each stage leaves on the tracker:

1. **`calibration-survey`** reads the whole package and files one **calibration request** per set of deciding
   event kinds, ranked by the must-tell entries at stake; structural findings for content the package lacks.
2. **`calibration-review`**, seeded by one request (or a theme, or another calibration item), classifies each smell
   and files proposals and findings.
3. **`kind-calibration`** works out a value or scoring question the review hands it: a value proposal PR, or a
   scoring proposal issue.

On-ramps onto that path:

- **A new sample or must-tell list**: `recollection-dissection` turns a recollection into the must-tell list, then
  `calibration-survey` reads what the new campaign changes.
- **Something reads oddly in a narration**: a calibration request, filed with
  `python scripts/calibration_registry.py file --kind request`
  ([Filing a member](../../../scripts/calibration_registry.md#filing-a-member)); no review starts.
- **A new event kind in a feature PR**, or a stale reason: `kind-calibration`.

## Routes

| The dev has… | Route |
| --- | --- |
| nothing specific, or "what needs doing most?" | [the registry](#the-open-ended-ask) |
| a theme | `calibration-review`, seeded by the theme |
| an issue or PR number | labelled `in-review` → resume that review from its record (the item's record comment, or the body of a review or survey), with the skill its `Calibration:` line names (`survey` → `calibration-survey`, anything else → `calibration-review`); otherwise its `Calibration:` line decides: a scoring proposal a review raised (a sub-issue of the item or review issue it worked in) → `kind-calibration` on that item, whose deciding kind and class the review already settled; a request, a structural finding, or a scoring proposal filed outside any review → `calibration-review` seeded by it; a value proposal PR → `kind-calibration` |
| one kind's values, a new kind in a feature PR, a stale reason | `kind-calibration` |
| a newly admitted sample or must-tell list | `calibration-survey` |
| a recollection without a must-tell list | `recollection-dissection`, then `calibration-survey` |
| an oddity in a narration | file a calibration request |
| narrator prompt or package-contract work | not calibration: `narrator-contract-iteration` |

When nothing fits, use [Asking questions](../../../docs/agents/asking-questions.md) for one focused selection.
Explain which routes fit what the dev has and wait for the missing distinction. Route clear seeds directly.

## The open-ended ask

Read the registry's status once:

```sh
python scripts/calibration_registry.py --json
```

Show the registry state first. End with one selection using the same guide, recommend a next step with its
reason and wait for the dev's pick. The registry sections name the step, in
this order:

- **Needs attention → stale review** or **Resumable**: recommend resuming it, with its link; a second review of the
  same item never starts beside it.
- **Ready**: recommend the first, which is in a survey's rank order. One also listed under **Re-read first** starts
  by rereading its evidence at the current commit.
- **Needs attention → needs triage**: list every one with a one-line summary, and recommend the one to triage first:
  the most must-tell entries at stake (from its body, or its Touches types against the must-tell view), then the
  fewest kinds in its Touches line, then the oldest. They are picked only after the dev triages them.
- **Needs attention → unsorted** (`Touches: unknown`): list them; a review seeded by one names their types itself.
- **Needs attention → inconsistent** or **malformed**: name them; they are the dev's to tidy, not a review's.
- **None of these**: recommend a `calibration-survey` of the whole package.

## Session boundaries

- A survey ends its session once its requests are filed.
- Each request starts a fresh session: its body is the whole brief, and its "Pick this up" line is the command.
- A review's hand-over to `kind-calibration` stays in the review's session, whose reading is the hand-over's
  context.
