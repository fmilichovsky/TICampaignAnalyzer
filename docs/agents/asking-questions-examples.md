# Asking questions · worked examples

Use these examples with [Asking questions](asking-questions.md). All examples below are simulations.
The [Protectorate list](../../benchmarks/samples/protectorate/must-tell.toml)
supplies the US episode and its dates. Package behaviour, other events, counts and replies are hypothetical.

## Questionnaire

A calibration review raises two independent questions.

**Settled.** The package covers all three US victories. The question is whether it conveys their connection.

**Open questions (2)**

❓ **Q1 — US expansion** Should we report fragmentation?

From 23 September 2028 to 16 October 2030 the US defeated Venezuela, Yemen and Cuba. The recollection groups
these victories into one episode. The package tells three separate wars without connecting them.

- **A** Accept the coverage and leave the wars separate.
- **B** Report a structural finding so the wider campaign can be investigated.

➡️ **B.** The reader can see each victory but has to infer the sustained expansion.

---

❓ **Q2 — Lunar outpost** Should we treat this as noise?

On 4 May 2031 the Protectorate added its eighth lunar outpost. It outranks the first Mars landing and matches
no must-tell entry. The preceding seven outposts already establish the lunar presence.

- **A** Treat it as noise and investigate lowering its prominence.
- **B** Treat it as a possible blind spot and mark it pending for list review.

➡️ **A.** The eighth outpost repeats an established pattern while the landing opens a new destination.

## Interactive grilling

In kind calibration the choice of measure determines which follow-up matters.

**Settled.** On 6 June 2032 a faction with 40% of world output acquired a region producing another 1%.

**Open question**

❓ **Q3 — Measure** Should the event reflect how much output changed hands?

- **A** Measure the share moved. The acquisition counts for 1%.
- **B** Measure the resulting holding. The same acquisition counts for 41%.

➡️ **A.** The event describes the acquisition. Most of the resulting holding predates it.

**Maintainer reply** — “B.”

**Next round.** The measure is the resulting holding. Drop the follow-up about measuring transfers.

**Open question**

❓ **Q4 — Joint control** Should we count only the faction's portion of shared output?

On 8 June 2032 another region accounts for 6% of world output. The faction controls half its points.

- **A** Attribute 3% to the faction in proportion to control.
- **B** Attribute all 6% whenever the faction has a foothold.

➡️ **A.** Crediting both owners in full would count the region twice.

## Approval table

In friction triage the maintainer revises one cluster.

**Settled.** Three reports form two clusters. No outcomes have been filed.

**Proposed outcomes**

| ID | Cluster | Class | Count | Evidence | Proposed outcome and reason |
| --- | --- | --- | --- | --- | --- |
| F1 | Missing flag | instructions | 2 | Both runs failed on the same obsolete flag | Skill PR to fix the one affected example |
| F2 | Missing command | tooling | 1 | Existing status output already answers the query | Drop because no extra work is needed |

❓ **Q5 — Outcomes** Approve both proposals? You can override either row by ID.

➡️ **Approve both.** F1 has a reproducible fix and F2 needs no new command.

**Maintainer reply** — “Approve F1. For F2 the skill omits the lookup. Every run has to rediscover it.”

**Settled.** F1 approved. Filing waits for the checkpoint to finish and for write approval.

**Revised row**

| ID | Cluster | Class | Count | Evidence | Proposed outcome and reason |
| --- | --- | --- | --- | --- | --- |
| F2 | Status lookup | instructions | 1 | Every run must rediscover the command | Skill PR to add the missing pointer |

❓ **Q6 — Revised outcome** Approve the revised F2?

➡️ **Yes.** A pointer addresses the reported difficulty using the existing command.

## Review record

After “yes except Q2” in the [questionnaire](#questionnaire), the review record reads

**Settled decisions**

Q1. The maintainer accepted the recommended structural finding. The three US victories over Venezuela, Yemen
and Cuba in 2028–2030 appear separately, losing the connection the recollection makes. Filing awaits approval.

**Input needed**

Q2. The eighth lunar outpost on 4 May 2031 outranks the first Mars landing. Recommend investigating lower
prominence because the prior seven establish the pattern. Should we do that or mark a possible blind spot
pending for list review?
