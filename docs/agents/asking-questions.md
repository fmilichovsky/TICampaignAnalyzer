# Asking questions

## Decide whether to ask

Look up facts, apply the skill's rules and resolve procedural details yourself. Identify the judgments and
approvals the skill reserves for the maintainer, including routing and selection before a checkpoint.
If none remain, summarise and proceed within existing authority.

## Choose the interaction

- **Single selection.** Compare the relevant choices in one question and wait for the pick.
- **Questionnaire.** Group independent questions by subject. For several editorial judgments, see the
  [calibration review example](asking-questions-examples.md#questionnaire).
- **Interactive grilling.** When answers affect later questions, ask only what can be decided now.
  For a branching follow-up, see the [kind calibration example](asking-questions-examples.md#interactive-grilling).
- **Approval table.** Give each row a stable ID separate from rank, a proposed outcome and a reason.
  Use one pair of chat markers for the batch. The skill determines whether approval is required.
  For row overrides, see the [friction triage example](asking-questions-examples.md#approval-table).

## Present a round

Treat 15 questions as a soft upper limit per round. Split earlier for demanding decisions. Summarise settled
outcomes first and say what remains for later rounds. End with a distinct section for open questions,
counted if more than one.

- Start with ❓ **Q1 — Short title** and ask one concrete question. Separate questions with horizontal rules.
  Keep IDs stable across rounds. Give new questions fresh numbers.
- Supply enough evidence to answer from chat alone. For campaign observations give dates, actors, outcomes
  and relevant quantities. Distinguish observations from interpretations and label hypotheticals.
  Link the record for deeper inspection.
- Letter viable alternatives and explain what each changes. Use a comparison table when helpful.
- End with ➡️ **Recommended option** and why. Phrase the question so “yes” accepts it where possible.
  If only the maintainer knows the deciding fact or preference, ask for it directly instead.
  A simple confirmation can fit on two lines.

## Process the answer

With the maintainer present, wait for a reply. Apply “yes to all” to the recommendations shown, “Q1 B, Q2 A”
to the named choices and “yes except Q3” to the other recommendations. Keep exceptions and unanswered items
open. For row overrides, retain unchanged decisions and show revised rows for confirmation under the skill's rules.

A **round** is complete when each question and each row requiring approval has an answer or is explicitly
open. Reassess dependencies, drop branches the answers rule out and carry open items into the next round
with any newly relevant questions.

If the maintainer is absent, preserve open questions, defer dependent work and continue only authorised
independent work. Respect the skill's stricter stops.

The **discussion** is complete when every required decision is resolved, ruled out by an answer or deferred
under the skill's absence rules. Check authorisation before acting.

## Record the outcome

In the existing record, issue comment, PR description or private handoff, summarise the evidence, recommendation,
decision and reason. Put unresolved input in a labelled final section before any required closing line or
generated footer. Chat markers are optional. For a partial reply, see the
[review record example](asking-questions-examples.md#review-record).

**GitHub writes require explicit chat approval** for the action or a clearly scoped batch, including claims,
record updates and draft PRs. Content decisions alone do not authorise publication. Honour approval already
given within its scope. Keep unapproved drafts local and stop before any required write.
