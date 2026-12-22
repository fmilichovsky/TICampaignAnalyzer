<!-- calibration-evidence -->
## Calibration evidence

Base `base` against head `head`, each at its own code's state.

No base to compare: the base revision predates the calibration views this comment reads (narrative, must-tell, smells, distribution, novelty, place).

<details><summary>Reproduce</summary>

```sh
# at head
tinarrative benchmark calibrate report --view narrative,must-tell,smells,distribution,novelty,place --format json > head.json
```

</details>
