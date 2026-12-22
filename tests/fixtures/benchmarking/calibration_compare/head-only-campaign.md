<!-- calibration-evidence -->
## Calibration evidence

Base `base` against head `head`, each at its own code's state.

<details><summary>Reproduce</summary>

```sh
# at base
tinarrative benchmark calibrate report --view narrative,must-tell,smells,distribution,novelty,place --format json > base.json
# at head
tinarrative benchmark calibrate report --view narrative,must-tell,smells,distribution,novelty,place --format json > head.json
tinarrative benchmark calibrate compare base.json head.json
```

</details>

<details><summary><strong>Top-level events</strong>: c 16 (no base)</summary>

```sh
tinarrative benchmark calibrate report --view tiers
```

At `head`; run it at `base` too for the other side.

- **c**: 16 (no base)

</details>

<details open><summary><strong>Must-tell verdicts</strong>: 3 no base</summary>

```sh
tinarrative benchmark calibrate report --view must-tell
```

At `head`; run it at `base` too for the other side.

- c "Germany unites": stated (no base)
- c "The French accord": missing (no base)
- c "The Resistance's first milestone": stated (no base)

</details>

<details><summary><strong>Crowding</strong>: entered 0, left 0, new at head 20, gone at head 0</summary>

```sh
tinarrative benchmark calibrate report --view crowding
```

At `head`; run it at `base` too for the other side.

<details><summary>c (no base): entered 0, left 0, new at head 20, gone at head 0</summary>

```sh
tinarrative benchmark calibrate report --view crowding --campaign c
```

<details><summary>2030: entered 0, left 0, new at head 17, gone at head 0</summary>

```sh
tinarrative benchmark calibrate report --view crowding --campaign c --in-period 2030
```

- new at head
  - academy - `faction.takeover` - major, score 62 - top-level
  - aside - `nation.expansion` - major, score 62 - top-level
  - bloc - `nation.expansion` - major, score 62 - top-level
  - cover - `nation.expansion` - major, score 62 - top-level
    - crowds at head: wider major 62
  - drift - `campaign.first_milestone` - major, score 62 - top-level
    - crowds at head: drift-2 major 62
  - drift-2 - `campaign.first_milestone` - major, score 62 - top-level
    - crowds at head: drift major 62
  - milestone - `campaign.first_milestone` - major, score 62 - top-level
    - crowds at head: wave major 62
  - paris - `nation.expansion` - major, score 62 - top-level
    - crowds at head: rally @2031-01-01 major 62, visit major 62, accord minor 37 (best match of "The French accord")
  - summit - `nation.expansion` - major, score 62 - top-level
  - take-10 - `faction.takeover` - major, score 62 - member
    - crowds at head: milestone major 62 (best match of "The Resistance's first milestone")
  - take-11 - `faction.takeover` - major, score 62 - member
    - crowds at head: milestone major 62 (best match of "The Resistance's first milestone")
  - take-12 - `faction.takeover` - major, score 62 - member
    - crowds at head: milestone major 62 (best match of "The Resistance's first milestone")
  - take-3 - `faction.takeover` - major, score 62 - member
    - crowds at head: academy major 62, milestone major 62 (best match of "The Resistance's first milestone")
  - unites - `nation.cession` - major, score 62 - top-level
  - visit - `nation.expansion` - major, score 62 - top-level
    - crowds at head: paris major 62, rally @2031-01-01 major 62, accord minor 37 (best match of "The French accord")
  - … 2 more cut; the run's artifact holds both reports

</details>

<details><summary>2031: entered 0, left 0, new at head 1, gone at head 0</summary>

```sh
tinarrative benchmark calibrate report --view crowding --campaign c --in-period 2031
```

- new at head
  - rally - `nation.expansion` - major, score 62 - top-level
    - crowds at head: paris @2030-07-01 major 62, visit @2030-07-01 major 62, accord @2030-07-01 minor 37 (best match of "The French accord")

</details>

<details><summary>2033: entered 0, left 0, new at head 2, gone at head 0</summary>

```sh
tinarrative benchmark calibrate report --view crowding --campaign c --in-period 2033
```

- new at head
  - far - `nation.expansion` - major, score 62 - top-level
  - past - `nation.expansion` - major, score 62 - top-level

</details>

</details>

</details>

<details><summary><strong>Smells</strong>: 0 raised, 0 cleared, 5 standing</summary>

```sh
tinarrative benchmark calibrate report --view smells
```

At `head`; run it at `base` too for the other side.

A smell is a trigger to look, never a reason or a target.

No smell raised or cleared; 5 standing.

</details>

<details><summary><strong>Distribution</strong>: no change</summary>

```sh
tinarrative benchmark calibrate report --view distribution
```

At `head`; run it at `base` too for the other side.

No share distribution changes.

</details>

<details><summary><strong>Novelty</strong>: no change</summary>

```sh
tinarrative benchmark calibrate report --view novelty
```

At `head`; run it at `base` too for the other side.

No novelty changes.

</details>

<details><summary><strong>Place</strong>: no change</summary>

```sh
tinarrative benchmark calibrate report --view place
```

At `head`; run it at `base` too for the other side.

No place changes.

</details>
