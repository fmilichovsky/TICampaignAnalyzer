# Diplomatic reversals and national realignments can overlap

A diplomatic reversal belongs to a pair of nations. A diplomatic realignment belongs to one nation changing
ties with several partners in a burst. Either can happen alone. When both happen, the same change can help
establish both stories, but the narrator tells the bilateral change once. Giving the reversal exclusive
ownership would remove a potentially decisive partner from the national story.

## What holds each story together

- **A reversal completes when the opposite relationship begins.** Keep the end of the old relationship as
  dated evidence. Limit the intervening neutrality to 730 days by default, using the gap dates of ADR-0033.
  This allows for diplomatic cooldowns and decisions made well after them, including the twenty months
  between the US and Russia ending their rivalry and becoming allies. Prolonged neutrality breaks the link.
  Restoring the old relationship cancels the attempted reversal. Only the latest uninterrupted spell
  counts toward its duration, and only its end starts the next transition.
- **A realignment requires sustained local concentration.** Each change must belong to a group that reaches
  the distinct-partner minimum within a bounded span. Groups sharing a change form one burst. An isolated
  early change cannot set a cutoff that splits later neighbours, and sparse activity alone cannot keep an
  episode going. Choose the span and minimum by comparing both sample campaigns, since an arbitrary
  cutoff can hide the very bursts it is meant to distinguish. A change of executive can supply context
  without establishing cause.
- **The national account describes the net change.** Once the overlapping groups form a candidate burst,
  compare each partner's relationship before and after the burst. Only partners whose ties ended differently
  count toward the final minimum and significance, once each. Keep the dated steps as evidence. Improvements
  and deteriorations belong in the same account, distinguished so the reader can see a nation switch sides.

## Alliances that follow from federation membership

The federation owns the membership change. An alliance explained by accession adds no independent evidence
of a national realignment, but it can complete a reversal between former rivals. Giving the federation
exclusive ownership of the alliance would prevent the reversal from citing it. Exclude such alliances
from the burst alone. A shared save interval on its own does not establish that accession explains a tie.

Each affected reversal carries the accession as context and remains eligible on its own. When both reach
the narrator, tell the related reversals together with that accession. Making the whole federation lifecycle
cite them would bring otherwise omitted reversals into the account and could raise the federation's score.

## One telling per shared change in a chapter

Choose the primary account only among accounts that tell the change in the chapter. Prefer a standalone
reversal, then the more significant national realignment, breaking ties deterministically. Choosing before
chapter selection could leave the only surviving account silent.

Use the atomic event's identity internally to distinguish repeated changes between the same nations.
Keep the dated change in each account so both national stories remain complete. Mark only secondary
appearances as context for the narrator. This preserves partner counts and spares the narrator a lookup
across accounts or a reference to atomic evidence it never receives (ADR-0035).

## Significance

The prominence of both nations and the observed duration of the old relationship matter to a reversal.
Start with the prominence of the pair at zero observed duration. Longer histories add weight with
diminishing returns toward a ceiling. Changing the ceiling leaves the starting point intact. The first save can be
mid-campaign, so give no credit for presumed history before it. Time spent neutral adds no years to the
old relationship.

For `nation.diplomatic_reversal`, the geometric mean of the partners' world power shares in the completing
interval gives the starting weight. Multiply by `1 + d / (d + 1825)`, where `d` counts days from the first
save showing the tie through the last save still showing it. Five years earns half the available bonus.
The multiplier approaches two. Unknown power on either side leaves the share unknown.

A national realignment depends on the nation's own prominence, the combined power of its distinct partners
and their number. Give partner power slightly more influence than breadth, with diminishing returns for
additional partners. A reversal carries its own significance, so its presence earns no further bonus in
the national account.
