# Skill friction

**Friction** is whatever made your run slower or its result less trustworthy and is not what the run set out to
produce ([CONTEXT.md](../../CONTEXT.md) holds the full definition). You note it with the workaround you took and
carry on; triage reads the notes later, on the collector issue
[**Skill friction**](https://github.com/fmilichovsky/TICampaignAnalyzer/issues/811).

No friction is the normal result. Most runs note nothing.

## Classes and triggers

A closed list; the script refuses anything else.

| Class | Trigger | When |
| --- | --- | --- |
| tooling | `command-failed` | A command errored. |
| tooling | `command-misled` | Its output contradicts its command page or another view. |
| tooling | `command-missing` | You wrote a script or a pipeline over package files, or read raw files, because no view gives the answer or an existing view's output was not enough, and [another run would need it too](#work-of-your-own). |
| instructions | `instruction-unclear` | Two readings; you chose one. |
| instructions | `instruction-conflict` | Two documents disagree. |
| instructions | `instruction-silent` | The case is not covered, and [another run would meet it too](#work-of-your-own). |
| package defect | `event-wrong` | An event states something its evidence contradicts. |
| package defect | `event-incomplete` | An event lacks what is needed to tell it, from one field to everything. |
| package defect | `event-missing` | The evidence is in the package and no event states it. |

A **package defect** is one a hard rule could forbid. Its `expected` line is that rule, written "a package never…"
or "an event always…". When you cannot write the rule, it is not friction: it is a calibration request or a
structural finding. This holds whether or not your run was judging that event. A defect inside your run's own scope
is noted as friction and named in your run's output as a caveat on its verdict.

## Work of your own

A script, a hand count or a judgement that answers a question about your run's own subject (its seed, event kind,
must-tell entry or campaign) is part of the run. Do it, and say in your output how you got the result.

It becomes friction when the skill would send a run on another subject to the same question. To tell, name the skill's
step that asks the question, in words that leave your subject out. Note it when you can; otherwise it is work of your
own.

- **Friction**: "how are this kind's shares spread?" Judging any scaled kind asks it, so a view that leaves some
  shares out slows every such run.
- **Work of your own**: "how much population, GDP and land does a cession move?" Only choosing the measure of
  cessions asks it. Widening the wish to "a view gives what any event moved" does not make a step ask it.

The test is for `command-missing` and `instruction-silent` only. Every other trigger names something that is wrong
whoever meets it, so note it always.

## Noting

Note at the moment the friction happens, as the next command after the one that showed it:

```sh
python scripts/skill_friction.py note --skill kind-calibration --class "package defect" --trigger event-incomplete \
    --where campaign=resist --where event=war.arc:12 --where field=belligerents \
    --command "tinarrative benchmark calibrate report --view events --type war.arc --campaign resist" \
    --saw "the arc names no belligerent" --expected "an event always names its belligerents" \
    --workaround "read the declaration event instead"
```

| Field | Holds | Required for |
| --- | --- | --- |
| `--where` | Repeatable `key=value`: `campaign=`, `event=`, `chapter=`, `field=` for a package defect, `evidence=` in place of `event=` for `event-missing`; `file=` and `heading=` for instructions. | package defect (`campaign` and `event` or `evidence`), instructions (`file` and `heading`) |
| `--command` | The exact command that showed it, rerunnable as written. | tooling, package defect |
| `--saw` | What it showed; at most 300 characters. | all |
| `--expected` | What should have happened; at most 200 characters. | tooling, package defect |
| `--workaround` | What you did instead; at most 200 characters, or `none`. | all |
| `--state` | The `--state` hash you were trying, when not the code's. | never |

The script stamps the commit and the calibration state itself. A refused note exits 1 and says what is wrong; fix
it and note again.

Write what you saw and what you did. Leave out the cause, the severity and a proposed fix: triage judges those.

## Posting

```sh
python scripts/skill_friction.py post
```

Run it at your output step and at every stop, the way a `defer` runs: whenever you still have control, your notes
get posted. It posts every note of the run as one comment on the collector and prints the same text, or
`Friction: none`; put the printed text into your run's PR description or issue.

## The run is unchanged

A note never changes what your run does. State the workaround, carry on, and keep to the skill's stops. Friction is
never filed as an issue from the run: the collector is its only outlet.
