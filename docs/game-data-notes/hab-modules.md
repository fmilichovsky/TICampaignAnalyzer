# Hab module construction and power

Observed 2027-01-01 in ordinary saves at analyzer revision `ebfd4d8ba03fa28822a6adab1ade65ab124174f1`.
The strongest evidence for completion in these sequences is a **named, intact module** changing
`constructionCompleted` from false to true with the same template. Its current `completionDate`
records a build date. While unfinished that date can move. No date here establishes first operation.

## Reproduction

Use the [sample manifest](../../benchmarks/samples/samples.json) at that revision. Decompress each
selected XZ into a temporary directory, retaining the JSON basename. Keep the two campaigns separate.
R33–41 denotes resist-long saves 00033–00041 (1.0.25 for R33, 1.0.26 thereafter).
P110–112 denotes protectorate saves 00110–00112 (1.0.53b through P111, then 1.0.65).
Builds come from `TIGlobalValuesState.latestSaveVersion`. The Sentinel completion interval crosses a build change.

Run these commands with the corresponding decompressed files. Repeat the diff for each adjacent
pair and pass each campaign's files together to events.

```sh
./tinarrative save inspect "$R36" -p /gamestates/PavonisInteractive.TerraInvicta.TIHabModuleState/1501/Value --max-items 55
./tinarrative save diff "$before" "$after" --format json
./tinarrative events --min-significance trivial --changes --format json "$P110" "$P111" "$P112"
```

The pointer is specific to R36. Match module map keys across saves, resolve `sector` through
`TISectorState.hab` and check `sectorNum` and `slot`. Compare notification `gotoGameState` (hab),
`iconResource` and `dateTime`. The notices examined supply no slot ID.

## Observed sequences

Each row keeps the same module ID and location. Location gives hab / sector number / slot.
C and P are `constructionCompleted` and `powered`, with 1 for true. Dates are
`startBuildDate` → `completionDate` for the target template. Prior gives
`priorModuleCompleted` and `priorModuleCompletionDate` for that target.
All rows have `destroyed=false`, null `destroyedTime` and, except where marked, `decommissioning=false`.

| Saves | Location | Module ID and template sequence | CP by save | Build dates | Prior |
| --- | --- | --- | --- | --- | --- |
| R34–35 | 6602 / 0 / 0 | 6604 AlienColonyCore, stable control | 11 → 11 | 2026-06-14 → 2026-10-12 | 1, 2026-06-01 |
| R35–37 | 18890 / 2 / 1 | 18904 empty → OperationsCenter | 10 → 00 → 11 | 2032-01-07 → 2032-05-06 | 0, null |
| R34–36 | 16746 / 0 / 2 | 16750 SolarCollector → SolarArray | 11 → 00 → 11 | 2031-08-14 → 2031-09-23 | 1, 2030-01-30 |
| P110–112 | 24374 / 1 / 0 | 24382 Farm → SentinelComplex | 11 → 00 → 11 | 2035-03-25 → 2035-06-23 | 1, 2034-03-20 |
| R38–40 | 23739 / 0 / 0 | 23741 PlatformCore → OrbitalCore | 11 → 00 → 11 | 2032-12-26 → 2033-02-04 | 1, 2030-05-05 |
| R34–36 | 22804 / 0 / 0 | 22806 AlienOrbitalCore → AlienRingCore | 11 → 00 → 11 | 2031-08-28 → 2031-12-22 projected, 2031-12-21 finished | 1, 2031-03-19 |
| R36–38 | 22707 / 0 / 3 | 22712 EnergyLab | 11 → 10 → 11 | 2031-06-25 → 2031-07-15 | 0, null |
| R33–36 | 16913 / 1 / 1 | 16922 FissionReactorArray → empty | 11 → 10 → 10 → 10 | 2030-06-06 → 2030-09-04 | 0, null |

The initial empty slot in R35 had an empty template and year-one dates. The reactor had
`decommissioning=true` in R34 and R35. R36 cleared the template and flag but retained the build
dates and `decommissionDate` of 2031-11-02. Both empty slots read as completed.
The EnergyLab recovered power with unchanged dates. These saves cannot identify who switched it
or whether recovery was automatic.

For the SolarArray, Sentinel and core replacements above, `priorModuleTemplateName` and the prior
date describe the predecessor. Snapshots can skip a predecessor. Module 14076 on hab 14072 held
InformationScienceResearchCenter in P110, yet the unfinished Sentinel in P111 named
InformationScienceInstitute completed 2035-02-12 as its predecessor.

## Sentinel evidence and notices

P110 had no SentinelComplex. On 2035-06-16 P111 had five complete and powered and six unfinished
and unpowered. On 2035-12-16 P112 had all eleven complete and powered. The earliest stored completion
among the eleven was 2035-02-12. Neither snapshot establishes the first time a Sentinel could act.

The OperationsCenter's `LogHabModuleComplete` in R37 and completion both read 2032-05-06 at
midnight. Of the six Sentinel transitions, P112 retained four matching `LogCriticalHabModuleComplete`
notices. Habs 24374 and 34583 recorded completion June 23 at 17:06 and notices June 24 at midnight.
Habs 21867 and 44774 recorded July 13 and 23 with notices July 14 and 24 respectively.
Habs 14072 and 41154 had no matching notice in P112. A notice can corroborate completion
without giving its exact time or proving power.

## Analyzer comparison

The [core reader](../../src/tinarrative/parsing/cores.py) and
[hab analyzer](../../src/tinarrative/analyzers/space/habs.py) agreed with the raw transitions.
The control's module rows stayed fixed and its hab had no diff or event. Neither the SolarArray
nor the Sentinel on 24374 produced a hab change or event. Hab 18890 changed tier during construction,
22707 changed tier while the lab lost power, and 16913 changed faction as decommissioning appeared.
Those events describe separate hab fields. No general module event was emitted.

Both core upgrades changed all four copied core fields on entry. On completion the construction
flag returned to true, the alien completion timestamp changed too, and tier increased (1 → 2 and
2 → 3 respectively). `anyCoreCompleted` stayed true. Each emitted `hab.tier_changed` at the
later snapshot, with no second `hab.core_completed_changed`.

## Hypothesis and deciding check

The Sentinel notices may reflect daily processing. To distinguish delayed notification from delayed
activation, follow a normal non-midnight build immediately before and after the stored time and
across midnight. Compare the flags, action availability and notice against an unchanged hab.
Repeat with a permitted power-off and no further input to test automatic recovery. The offline
observations cannot establish the exact order time, behavior of the prior capability during an
upgrade, or the effect of power on Sentinel action availability.
