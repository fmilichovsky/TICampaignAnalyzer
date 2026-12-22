<!-- calibration-evidence -->
## Calibration evidence

[View workflow run](https://example.test/run)

Base `main abc1234` against head `branch def5678`, each at its own code's state.

<details><summary>Reproduce</summary>

```sh
# at main abc1234
tinarrative benchmark calibrate report --view narrative,must-tell,smells,distribution,novelty,place --format json > base.json
# at branch def5678
tinarrative benchmark calibrate report --view narrative,must-tell,smells,distribution,novelty,place --format json > head.json
tinarrative benchmark calibrate compare base.json head.json
```

</details>

<details><summary><strong>Top-level events</strong>: c 17 → 16</summary>

```sh
tinarrative benchmark calibrate report --view tiers
```

At `branch def5678`; run it at `main abc1234` too for the other side.

- **c**: 17 → 16
  - 2030 14 → 12; 2033 2 → 3

</details>

<details open><summary><strong>Must-tell verdicts</strong>: 1 worse, 2 unchanged</summary>

```sh
tinarrative benchmark calibrate report --view must-tell
```

At `branch def5678`; run it at `main abc1234` too for the other side.

- c "The Resistance's first milestone": stated → missing (worse)
- 2 more unchanged

</details>

<details><summary><strong>Crowding</strong>: entered 2, left 3, new at head 1, gone at head 1</summary>

```sh
tinarrative benchmark calibrate report --view crowding
```

At `branch def5678`; run it at `main abc1234` too for the other side.

<details><summary>c: entered 2, left 3, new at head 1, gone at head 1</summary>

```sh
tinarrative benchmark calibrate report --view crowding --campaign c
```

<details><summary>2030: entered 1, left 3, new at head 1, gone at head 1</summary>

```sh
tinarrative benchmark calibrate report --view crowding --campaign c --in-period 2030
```

- entered
  - reform - `nation.cession` - minor → defining, score 37 → 87 - top-level
    - crowds at head: paris major 62, rally @2031-01-01 major 62, visit major 62, accord minor 37 (best match of "The French accord")
- left
  - drift - `campaign.first_milestone` - major → minor, score 62 → 37 - below
    - crowds at base: drift-2 major 62
  - drift-2 - `campaign.first_milestone` - major → minor, score 62 → 37 - below
    - crowds at base: drift major 62
  - milestone - `campaign.first_milestone` - major → minor, score 62 → 37 - below
    - crowds at base: wave major 62
- new at head
  - fresh - `nation.expansion` - major, score 62 - top-level
- gone at head
  - old - `nation.expansion` - major, score 62 - top-level

</details>

<details><summary>2033: entered 1, left 0, new at head 0, gone at head 0</summary>

```sh
tinarrative benchmark calibrate report --view crowding --campaign c --in-period 2033
```

- entered
  - late - `nation.cession` - trivial → defining, score 12 → 87 - top-level
    - crowds at head: past major 62

</details>

</details>

</details>

<details><summary><strong>Smells</strong>: 2 raised, 1 cleared, 4 standing</summary>

```sh
tinarrative benchmark calibrate report --view smells
```

At `branch def5678`; run it at `main abc1234` too for the other side.

A smell is a trigger to look, never a reason or a target.

<details><summary>raised: 2</summary>

<details><summary>flood: 1</summary>

- flood - c - 2030 major - nation.expansion 6 of 12 (50%) - threshold 50% of a level of at least 6

</details>

<details><summary>repeats: 1</summary>

- repeats - c - faction.takeover on the Resistance - 4 at major or above, 2030-10-01..2030-10-01 - threshold 3 within 24 months

</details>

</details>

<details><summary>cleared: 1</summary>

<details><summary>repeats: 1</summary>

- repeats - c - nation.expansion on France - 3 at major or above, 2030-07-01..2031-01-01 - threshold 3 within 24 months

</details>

</details>

</details>

<details><summary><strong>Distribution</strong>: 1 with no base</summary>

```sh
tinarrative benchmark calibrate report --view distribution
```

At `branch def5678`; run it at `main abc1234` too for the other side.

<details><summary>scaling `power` (no base)</summary>

```
distribution view - the shares of each kind, per scaling

scaling power - Nation power - rise 0.178 - drop 0.000562
  reason: unexamined
  the kinds' median shares span x3.16

  nation.cession - base major - median 0.0316 (x0.178 of rise) lands on major - 1 at rise, 0 at drop of 3
  c
                  p10        p25        p50        p75        p90
    first        0.00885     0.0174     0.0316      0.174     0.259^   n=3
    last         0.00885     0.0174     0.0316      0.174     0.259^   n=3
    all          0.00885     0.0174     0.0316      0.174     0.259^   n=3

  nation.expansion - base major - median 0.01 (x0.0562 of rise) lands on major - 0 at rise, 0 at drop of 3
  c
                  p10        p25        p50        p75        p90
    first         0.0028     0.0055       0.01      0.055      0.082   n=3
    last          0.0028     0.0055       0.01      0.055      0.082   n=3
    all           0.0028     0.0055       0.01      0.055      0.082   n=3
```

</details>

</details>

<details><summary><strong>Novelty</strong>: no change</summary>

```sh
tinarrative benchmark calibrate report --view novelty
```

At `branch def5678`; run it at `main abc1234` too for the other side.

No novelty changes.

</details>

<details><summary><strong>Place</strong>: no change</summary>

```sh
tinarrative benchmark calibrate report --view place
```

At `branch def5678`; run it at `main abc1234` too for the other side.

No place changes.

</details>
