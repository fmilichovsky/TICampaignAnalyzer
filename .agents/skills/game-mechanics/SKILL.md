---
name: game-mechanics
description: Verify uncertain Terra Invicta field meanings, record lifetimes and reconstruction rules against save evidence and current analyzer behavior.
---

# Game mechanics

## 1. Frame the question

Name the field or rule, the competing explanations and the smallest observation that distinguishes them.
Check the [notes](../../../docs/game-data-notes/README.md), relevant [decisions](../../../docs/adr/),
code, tests and existing issue.

## 2. Investigate offline

Use available, authorized saves. Run `./tinarrative` with [save inspect](../../../docs/commands/inspect.md)
for raw fields. For consecutive saves on the same branch, compare [save diff](../../../docs/commands/diff.md)
with [events](../../../docs/commands/events.md). A field missing from the diff may be unnormalized.
For a spelling or description, check available templates or sourced game text first.

## 3. Decide whether live verification adds value

If the evidence settles the question, or no live observation could distinguish the explanations, go to
[Compare and report](#5-compare-and-report). Otherwise name the value to read or the action to compare
with a control. Only that branch needs TerraInvictaMCP.

## 4. TerraInvictaMCP preflight

For an explicitly approved controlled run that includes installation, start with the game's
[disabled preparation](../../../docs/agents/terra-invicta-mcp.md#disabled-preparation). With the game
closed, run `python scripts/check_game_mechanics.py --prepare-disabled` automatically for that run.
Stop offline on failure. Enable only during the approved window after backup and sync checks.
Skip preparation for a lookup.

Before opening a profile or calling any TerraInvictaMCP tool, run `python scripts/check_game_mechanics.py`
from the checkout. For a known non-default Steam library, pass the game root as the only argument.

- **Unavailable** (nonzero exit or check cannot run). Stop the MCP work. Report the missing prerequisite
  and that live verification remains open. Continue offline without installation, retries or remote access.
  Leave the proposed lookup or the control, action and expected field difference for a capable machine.
  Go to [Compare and report](#5-compare-and-report).
- **Files present** (exit 0). This verifies files only. Read the
  [shared boundaries](../../../docs/agents/terra-invicta-mcp.md#shared-boundaries) and just the applicable section.
  - To read a value in an authorized running game, follow
    [Single lookup](../../../docs/agents/terra-invicta-mcp.md#single-lookup).
  - To launch, change state or test isolation, follow [Controlled experiment](../../../docs/agents/terra-invicta-mcp.md#controlled-experiment)
    from approval through restoration.

## 5. Compare and report

**Every investigation.** At a named analyzer revision, compare each prediction with the available raw
evidence, normalized fields and analyzer output. Check a counterexample where possible. Report agreement,
the first mismatch and responsible rule, or the missing evidence that leaves the question open.
Distinguish gaps in coverage from incorrect readings. Include a short reproduction and limitations.

**Live work only.** Add the build, relevant mods, scenario, lookup or intervention and fields checked.
For experiments include the baseline, control, timing and restoration outcome. Separate forced setup,
live response and saved result.

Apply the [evidence categories](../../../docs/game-data-notes/README.md). Treat experiments as hypotheses
until checked against ordinary private saves. Source published game text separately. Keep live results
out of campaign evidence, confidence, significance judgements and narrator inputs.

**For each discrepancy**, check existing issues. Prepare an update, a reproducible bug report for a
demonstrated error, or a focused investigation for an unresolved difference. Include expected and actual
behavior, relevant code paths and a deciding check or regression case. Follow the
[tracker workflow](../../../docs/agents/issue-tracker.md) after explicit chat approval for those writes.
Keep unapproved drafts private. Route significance questions through the calibration registry.

Keep original saves, raw responses, logs, machine paths and personal identifiers private. Follow
[fixture rules](../../../CONTRIBUTING.md#fixtures-and-real-data) for any later regression test.
