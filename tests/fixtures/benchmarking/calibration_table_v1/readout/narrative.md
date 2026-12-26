# Share calibration readout

## Calibration state

| Scaling | Measure | Rise share | Drop share | Default |
| --- | --- | ---: | ---: | ---: |
| power | power | 0.1778279410038923 | default | 0.1778279410038923 / default |
| population | population | 0.1778279410038923 | default | 0.1778279410038923 / default |
| organization | organization | 0.1778279410038923 | default | 0.1778279410038923 / default |
| hab | hab | 0.2667419115058384 | default | 0.2667419115058384 / default |
| fleet | fleet | 0.1778279410038923 | default | 0.1778279410038923 / default |
| battle | battle | 0.058683220531284455 | default | 0.058683220531284455 / default |
| space_loss | space_loss | 0.1778279410038923 | default | 0.1778279410038923 / default |
| faction | faction | 2.540399157198461 | default | 2.540399157198461 / default |
| nuclear | nuclear | 0.1778279410038923 | default | 0.1778279410038923 / default |
| space_program | space_program | 0.1778279410038923 | default | 0.1778279410038923 / default |
| region_weight | region_weight | 0.1778279410038923 | default | 0.1778279410038923 / default |

Every event type is on its code scaling.

Every event type is at the default base level.

Every event type keeps its context rule.

No event type has a novelty.

No event type has a body adjustment.

- Campaigns: alpha, beta
- Types: all
- Cache key: `golden`
- State: the default (no hash)

## Summary

Scalings: every scaling at the default. Kinds: every type on its code scaling. Base levels: every type at the default. Context rules: every rule on. Novelties: every type at the default. Body adjustments: every type at the default. Campaigns: alpha, beta. Types: all. 0 events move level; the narrator package goes from 14 to 14 events at major or above (0); 0 events with members change. What moves: nothing. Drafts: held (#1) at base minor: 3 events (minor 2, major 1), 2 set by a cited event; moved (#2) at base trivial: 1 event (minor 1), 1 set by a cited event.

## Level counts

| Type | Reason | Level | Replay | Baseline | Change |
| --- | --- | --- | --- | --- | --- |
| atomic.land | unexamined | minor | 2 | 2 | 0 |
| campaign.first_milestone | unexamined | minor | 1 | 1 | 0 |
| faction.takeover | unexamined | major | 10 | 10 | 0 |
| faction.takeover | unexamined | campaign_defining | 1 | 1 | 0 |
| faction.takeover_wave | unexamined | major | 3 | 3 | 0 |
| nation.cession | unexamined | minor | 1 | 1 | 0 |
| nation.expansion | unexamined | minor | 1 | 1 | 0 |

## Coverage

| Type | Coverage | Total | alpha | beta |
| --- | --- | --- | --- | --- |
| atomic.far | thin | 2 | 2 | 0 |
| atomic.land | thin | 2 | 1 | 1 |
| atomic.near | thin | 8 | 8 | 0 |
| atomic.other | thin | 1 | 1 | 0 |
| atomic.plain | thin | 2 | 1 | 1 |
| atomic.scatter | thin | 25 | 0 | 25 |
| atomic.spread | thin | 23 | 0 | 23 |
| atomic.thing | covered | 6 | 3 | 3 |
| campaign.first_milestone | thin | 1 | 1 | 0 |
| faction.takeover | thin | 11 | 11 | 0 |
| faction.takeover_wave | thin | 3 | 3 | 0 |
| nation.cession | thin | 1 | 1 | 0 |
| nation.expansion | thin | 1 | 1 | 0 |

| Measure | Coverage | Total | alpha | beta |
| --- | --- | --- | --- | --- |
| power | covered | 51 | 25 | 26 |
| population | covered | 27 | 1 | 26 |
| organization | thin | 1 | 1 | 0 |
| hab | thin | 0 | 0 | 0 |
| fleet | thin | 0 | 0 | 0 |
| battle | thin | 0 | 0 | 0 |
| space_loss | thin | 0 | 0 | 0 |
| faction | thin | 0 | 0 | 0 |
| nuclear | thin | 0 | 0 | 0 |
| space_program | thin | 0 | 0 | 0 |
| region_weight | thin | 0 | 0 | 0 |

## What moves

No event moves.

## Member verdicts

Groups and candidates: keeps_members 3.

Every group keeps its members.

## Cut-offs

### power

Drop 2 levels at share 1.78e-06:

| Side | Campaign | Event | Type | Share | Score | Level | Code level | Decided by |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| above | alpha | deal | nation.cession | 0.001 | 47 | minor | minor | land |
| above | alpha | gone-1 | faction.takeover | 0.01 | 62 | major | major | own |
| above | alpha | gone-2 | faction.takeover | 0.01 | 62 | major | major | own |
| above | alpha | kept-0 | faction.takeover | 0.01 | 62 | major | major | own |
| above | alpha | kept-1 | faction.takeover | 0.01 | 62 | major | major | own |

Drop share at share 0.000562:

| Side | Campaign | Event | Type | Share | Score | Level | Code level | Decided by |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| above | alpha | deal | nation.cession | 0.001 | 47 | minor | minor | land |
| above | alpha | gone-1 | faction.takeover | 0.01 | 62 | major | major | own |
| above | alpha | gone-2 | faction.takeover | 0.01 | 62 | major | major | own |
| above | alpha | kept-0 | faction.takeover | 0.01 | 62 | major | major | own |
| above | alpha | kept-1 | faction.takeover | 0.01 | 62 | major | major | own |

Rise share at share 0.178:

| Side | Campaign | Event | Type | Share | Score | Level | Code level | Decided by |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| below | alpha | gone-0 | faction.takeover | 0.158 | 74 | major | major | own |
| below | alpha | shrunk-0 | faction.takeover | 0.158 | 74 | major | major | own |
| below | alpha | gone-1 | faction.takeover | 0.01 | 62 | major | major | own |
| below | alpha | gone-2 | faction.takeover | 0.01 | 62 | major | major | own |
| below | alpha | kept-0 | faction.takeover | 0.01 | 62 | major | major | own |
| above | alpha | outside | faction.takeover | 0.316 | 77 | campaign_defining | campaign_defining | own |

Rise 2 levels at share 56.2:

| Side | Campaign | Event | Type | Share | Score | Level | Code level | Decided by |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| below | alpha | outside | faction.takeover | 0.316 | 77 | campaign_defining | campaign_defining | own |
| below | alpha | gone-0 | faction.takeover | 0.158 | 74 | major | major | own |
| below | alpha | shrunk-0 | faction.takeover | 0.158 | 74 | major | major | own |
| below | alpha | gone-1 | faction.takeover | 0.01 | 62 | major | major | own |
| below | alpha | gone-2 | faction.takeover | 0.01 | 62 | major | major | own |

Rise 3 levels at share 1.78e+04:

| Side | Campaign | Event | Type | Share | Score | Level | Code level | Decided by |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| below | alpha | outside | faction.takeover | 0.316 | 77 | campaign_defining | campaign_defining | own |
| below | alpha | gone-0 | faction.takeover | 0.158 | 74 | major | major | own |
| below | alpha | shrunk-0 | faction.takeover | 0.158 | 74 | major | major | own |
| below | alpha | gone-1 | faction.takeover | 0.01 | 62 | major | major | own |
| below | alpha | gone-2 | faction.takeover | 0.01 | 62 | major | major | own |

### population

Drop 2 levels at share 1.78e-06:

No event has this share.

Drop share at share 0.000562:

No event has this share.

Rise share at share 0.178:

No event has this share.

Rise 2 levels at share 56.2:

No event has this share.

Rise 3 levels at share 1.78e+04:

No event has this share.

### organization

Drop share at share 0.000562:

No event has this share.

Rise share at share 0.178:

No event has this share.

### hab

No cut-off.

### fleet

No cut-off.

### battle

No cut-off.

### space_loss

No cut-off.

### faction

No cut-off.

### nuclear

No cut-off.

### space_program

No cut-off.

### region_weight

No cut-off.

## Draft shares

| Draft | Label | Issue | Measures | Base | Own base | Events | Ruled | Set by a cited event |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| held | Held share | #1 | power, population | minor | minor | 3 | 1 | 2 |
| moved | Moved share | #2 | population | trivial | trivial | 1 | 0 | 1 |

Level counts at each draft's base, against its own:

| Draft | Level | Replay | Own base | Change |
| --- | --- | --- | --- | --- |
| held | minor | 2 | 2 | 0 |
| held | major | 1 | 1 | 0 |
| moved | minor | 1 | 1 | 0 |

### held on power

Drop 2 levels at share 1.78e-06:

| Side | Campaign | Event | Share | Score | Level | Own base level | Decided by | Ruled |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| above | alpha | draft:held:deal | 0.001 | 47 | minor | minor | `land` | no |
| above | alpha | draft:held:arc | 0.00398 | 47 | minor | minor | `land` | no |
| above | alpha | draft:held:grow | 0.0158 | 64 | major | major | own | yes |

Drop share at share 0.000562:

| Side | Campaign | Event | Share | Score | Level | Own base level | Decided by | Ruled |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| above | alpha | draft:held:deal | 0.001 | 47 | minor | minor | `land` | no |
| above | alpha | draft:held:arc | 0.00398 | 47 | minor | minor | `land` | no |
| above | alpha | draft:held:grow | 0.0158 | 64 | major | major | own | yes |

Rise share at share 0.178:

| Side | Campaign | Event | Share | Score | Level | Own base level | Decided by | Ruled |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| below | alpha | draft:held:grow | 0.0158 | 64 | major | major | own | yes |
| below | alpha | draft:held:arc | 0.00398 | 47 | minor | minor | `land` | no |
| below | alpha | draft:held:deal | 0.001 | 47 | minor | minor | `land` | no |

Rise 2 levels at share 56.2:

| Side | Campaign | Event | Share | Score | Level | Own base level | Decided by | Ruled |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| below | alpha | draft:held:grow | 0.0158 | 64 | major | major | own | yes |
| below | alpha | draft:held:arc | 0.00398 | 47 | minor | minor | `land` | no |
| below | alpha | draft:held:deal | 0.001 | 47 | minor | minor | `land` | no |

Rise 3 levels at share 1.78e+04:

| Side | Campaign | Event | Share | Score | Level | Own base level | Decided by | Ruled |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| below | alpha | draft:held:grow | 0.0158 | 64 | major | major | own | yes |
| below | alpha | draft:held:arc | 0.00398 | 47 | minor | minor | `land` | no |
| below | alpha | draft:held:deal | 0.001 | 47 | minor | minor | `land` | no |

### held on population

Drop 2 levels at share 1.78e-06:

| Side | Campaign | Event | Share | Score | Level | Own base level | Decided by | Ruled |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| above | alpha | draft:held:arc | 0.02 | 47 | minor | minor | `land` | no |

Drop share at share 0.000562:

| Side | Campaign | Event | Share | Score | Level | Own base level | Decided by | Ruled |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| above | alpha | draft:held:arc | 0.02 | 47 | minor | minor | `land` | no |

Rise share at share 0.178:

| Side | Campaign | Event | Share | Score | Level | Own base level | Decided by | Ruled |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| below | alpha | draft:held:arc | 0.02 | 47 | minor | minor | `land` | no |

Rise 2 levels at share 56.2:

| Side | Campaign | Event | Share | Score | Level | Own base level | Decided by | Ruled |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| below | alpha | draft:held:arc | 0.02 | 47 | minor | minor | `land` | no |

Rise 3 levels at share 1.78e+04:

| Side | Campaign | Event | Share | Score | Level | Own base level | Decided by | Ruled |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| below | alpha | draft:held:arc | 0.02 | 47 | minor | minor | `land` | no |

### moved on population

Drop 2 levels at share 1.78e-06:

| Side | Campaign | Event | Share | Score | Level | Own base level | Decided by | Ruled |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| above | alpha | draft:moved:deal | 0.158 | 47 | minor | minor | `land` | no |

Drop share at share 0.000562:

| Side | Campaign | Event | Share | Score | Level | Own base level | Decided by | Ruled |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| above | alpha | draft:moved:deal | 0.158 | 47 | minor | minor | `land` | no |

Rise share at share 0.178:

| Side | Campaign | Event | Share | Score | Level | Own base level | Decided by | Ruled |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| below | alpha | draft:moved:deal | 0.158 | 47 | minor | minor | `land` | no |

Rise 2 levels at share 56.2:

| Side | Campaign | Event | Share | Score | Level | Own base level | Decided by | Ruled |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| below | alpha | draft:moved:deal | 0.158 | 47 | minor | minor | `land` | no |

Rise 3 levels at share 1.78e+04:

| Side | Campaign | Event | Share | Score | Level | Own base level | Decided by | Ruled |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| below | alpha | draft:moved:deal | 0.158 | 47 | minor | minor | `land` | no |

## Snippet

```python
# Every scaling, kind's scaling and base level is the default.
```
