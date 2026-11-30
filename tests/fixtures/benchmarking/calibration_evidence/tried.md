## Evidence

Calibration: value proposal
Touches: types=campaign.first_milestone,nation.cession; themes=Milestones; principles=the-ordinary-instance

### Reason

**The ordinary instance** (`the-ordinary-instance` r1)

_Write the reason here: about the class of events, standing on its own, with the triggering event if there was one._

### Change

```python
# campaign.first_milestone: base CAMPAIGN_DEFINING -> MINOR
# nation.cession: base MAJOR -> CAMPAIGN_DEFINING
```

### State

`base=campaign.first_milestone:minor,nation.cession:campaign_defining`: the calibration page's URL hash; `--state 'base=campaign.first_milestone:minor,nation.cession:campaign_defining'` replays it.

### Effect

#### Period headline

Top-level events, the campaign and each period whose count changes:

| Campaign | Period | Top-level | Code's | Change |
| --- | --- | --- | --- | --- |
| c | the campaign | 15 | 16 | -1 |
| c | 2030-H2 | 10 | 12 | -2 |
| c | 2033 (low resolution) | 3 | 2 | +1 |

#### Must-tell verdict changes

| Campaign | Entry | Verdict | Code's | Change |
| --- | --- | --- | --- | --- |
| c | The Resistance's first milestone | missing | stated | worsened |

#### Crowding

```text
crowding view - span margin 3 months, few-target cap 3

c - 2030-H2 - entered 1, left 3
  entered
    reform - nation.cession - minor>defining - score 87 (code: 37) - top-level
      crowds 4
        paris - nation.expansion - major 62 - top-level
        rally @2031-01-01 - nation.expansion - major 62 - top-level
        visit - nation.expansion - major 62 - top-level
        accord - campaign.first_milestone - minor 37 - below - best match of "The French accord" (missing)
  left
    milestone - campaign.first_milestone - major>minor - score 37 (code: 62) - below
      must-tell "The Resistance's first milestone" stated>missing
    campaign.first_milestone major>minor ×2: Peru, Peru

c - 2033 - entered 1, left 0
  entered
    late - nation.cession - trivial>defining - score 87 (code: 12) - top-level
      crowds 1
        past - nation.expansion - major 62 - top-level
```

#### Smells raised and cleared

A smell is context for the dev to look at, never the reason.

No smell raised or cleared.

### Coverage

| Touched | Name | Coverage | Total | c |
| --- | --- | --- | --- | --- |
| type | campaign.first_milestone | thin, unconfirmed by samples | 5 | 5 |
| type | nation.cession | thin, unconfirmed by samples | 3 | 3 |
