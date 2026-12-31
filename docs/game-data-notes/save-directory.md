# The save directory and its save modes

This note supports continuous capture ([ADR-0016](../adr/0016-captured-saves-are-evidence-everything-else-is-rebuilt.md)).
Capture needs to know which files the game writes, when it writes them and how long each one survives.

## Evidence

Observed on 2026-10-29 with `scripts/observe_saves.py` ([usage](../../scripts/observe_saves.md)) on Windows. There
were two logger sessions of 34 and 12 minutes, the default 0.2 s poll, and the player's notes as ground truth. Over
the two sessions the game wrote 10 autosaves, 1 manual save, 1 combat save and 2 exit saves. The play covered the
Protectorate campaign continued from its newest manual save, then a reload of an earlier Protectorate manual save
played on for three autosaves, then a switch to the Resist campaign with one space battle. Each distinct save
version was archived, so the witness records could be compared afterwards ([witnesses](#witnesses-across-a-reload)).

Earlier observations, recorded in other notes:

- Manual saves, `Autosave.json` and `Exitsave.json` all occur. All are uncompressed JSON of the
  `terra_invicta_json_v1` envelope ([format](terra_invicta_json_v1.md)).
- An `Exitsave.json` was byte-identical to the manual save of the same date. An `Autosave.json` of the same game time
  was not ([chronology](chronology-and-deduplication.md)).

## Observed facts

1. **Location.** `Saves` inside `My Games\TerraInvicta` inside the user's Documents folder, spelled with that case.
   On the observed machine, Documents was redirected to OneDrive and had a localized name (`OneDrive\Dokumenty`). A
   literal `%USERPROFILE%\Documents` path does not find it. The folder also held `PlayerOptions.TIProfile` and
   `steam_autocloud.vdf`, so Steam Cloud syncs it.
2. **Manual saves.** The default name is `<nickname>save<NNNNN>_<Y-M-D>.json`. The nickname is the faction's
   council name (`Appease` for the Protectorate, `Resist` for the Resistance). The `Protectorate000NN` files were
   renamed by the player. `<NNNNN>` is one counter per install, shared by every campaign and only ever going up
   (confirmed by the player; the 34 numbered files rise in the order they were created). It is a write order, not a
   game-time order. *Hypothesis:* it restarts when the save directory is wiped. Each new manual save is a new file.
   Saving over an existing manual save keeps that file's name and number: one file named `…_2028-9-16` held the
   state of 2028-09-23, created 4 minutes before it was last modified.
3. **Autosaves.** There are **three** slots: `Autosave.json` (newest), `Autosave2.json` and `Autosave3.json`.
   Rotation **renames**: at each autosave the file ID moves from `Autosave` to `Autosave2` and from `Autosave2` to
   `Autosave3`, the old `Autosave3` is replaced, and a new `Autosave.json` is created. The rename and the creation
   fell in the same 0.2 s poll; once, `Autosave.json` was missing for one poll in between. The game-time cycle in
   2028 was twice a month, on the 1st at 00:00 and the 16th at 12:00 (twelve autosaves seen, none skipped). In
   2046 a load on 02-22 was followed by an autosave on 03-16 at 00:00, with no autosave on 03-01. *Hypothesis:* the
   cycle becomes monthly late in the game. In real time, autosaves came 4 min 22 s to 7 min 11 s apart in normal
   play, and **53 s** and 76 s apart while time ran at high speed. A version stays in some slot for three cycles.
4. **Combat saves.** `CombatAutosave.json`, one file, rewritten in place (same file ID). It was written once for the
   one battle, finished about 11 s before the player noted the battle start. Its game time is the battle's moment,
   not a cycle date (21:53:44). It does not rotate, so the next battle replaces it. *Hypothesis (from play):*
   consecutive combat saves are at least 10 s apart, because the player must play out or auto-resolve a battle and
   let time run before the next one.
5. **Exit saves.** `Exitsave.json`, rewritten in place (same file ID) on every exit. Written 47 s after a manual
   save with no time run, it was byte-identical to that save. Written after the autosave of the same game time,
   it differed from it (see the ledger rule in [witnesses](#witnesses-across-a-reload)).
6. **Writes.** The game writes the final file directly; no other file name appeared, even for one poll. It first
   creates or truncates the file to **0 bytes and leaves it empty for 2.1–3.5 s**, then writes it in one pass in
   0.9–1.6 s, at 49–59 MB/s. The whole write took 3.1–3.3 s for 53–54 MB saves and 4.7–5.0 s for 79–80 MB
   saves. While the data is being written, size and modification time changed at every poll. The header with
   `gameTimeString` is present from the first chunk, so a readable header does not mean a complete file. The
   previous content of an exit or combat save is gone as soon as its rewrite starts.
7. **Compression.** All 14 writes were uncompressed JSON. The game's settings were not searched for a compression
   option.
8. **Loading.** Loading a save writes no save file. Loading rewrote `PlayerOptions.TIProfile` (twice, by replace)
   and nothing else. After a reload the rotation simply continues: the first autosave of the new attempt pushed the
   abandoned attempt's two newest autosaves into `Autosave2` and `Autosave3`. The rotation, the combat save and the
   exit save are **shared by all campaigns**. After switching campaigns, `Autosave.json` held a 2046 Resist save
   while `Autosave2.json` held a 2028 Protectorate one. A slot name says nothing about campaign, line or order.
9. **Witnesses across a reload.** See [witnesses](#witnesses-across-a-reload).
10. **Modification times.** Within the sessions, modification times followed the order of the writes, and rotation
    renames kept them. Creation times do not identify a file: when the new `Autosave.json` is created, Windows hands
    it the creation time of the file that just left that name. All autosave, exit and two manual-save files carried
    creation times from one minute a week earlier. Three manual saves had creation times *later* than their
    modification times, and all three had modification times in whole seconds. So something outside the game
    re-creates files with their old modification time; cloud sync is the likely cause. Their modification times
    still followed the original write order.

Also present: a `Quicksave.json`, created years before and last modified during the Protectorate campaign, so it is
rewritten in place. When the quicksave is written was not observed.

## Redirected directory trial

On 2026-12-30 a controlled Windows trial used game 1.0.65 (Steam build 26435642), Unity Mod Manager
0.34.2, Bonus Overview and TerraInvictaMCP 0.3.0. It used a disposable copy of a late-game benchmark
save. These are experimental observations, excluded from campaign evidence.

With the [isolation procedure](../agents/terra-invicta-mcp.md#controlled-experiment), the game created
`PlayerOptions.TIProfile` under the override. A fresh profile selected compressed saves. The bridge
listed an uncompressed marker that Load Game omitted. After restoration, a new scratch directory with
compression off showed the marker in both listings.

During play the manual save, four regular autosaves, two combat saves and the normal exit save all
landed in scratch. The observer saw zero-length files before completed writes. Rotation moved file IDs
through all three slots and displaced the oldest version on the fourth write. Both combat writes used
the same file ID. The exit filename was `ExitSave.json`, with a capital S. Each completed version
passed `save inspect`. The personal directory's file list and hashes matched after shutdown.

After sync resumed, a final comparison found a change confined to the `Timestamp` line of the
personal profile. The writer is unknown. All personal save bytes still matched. Both the aborted
menu check and the gameplay run ended with the original configuration and no bridge listener.

On 2026-12-31 a second supervised run used the same build, mods and benchmark after restoration.
A fresh directory held only a new marker and a disposable profile with compression off. Both listings
showed only that marker. The returned load and manual save paths matched the files in scratch.
Two observers initially competed for the manual save archive. Both stopped before play resumed.
A single observer archived the same manual file by hash and tracked the rest of the run.

Again, four autosaves rotated through three slots, two combat saves shared a file ID and normal quit
wrote `ExitSave.json`. All eight distinct versions matched their archived hashes and passed
`save inspect` with unchanged hashes. The game and listener stopped, the bridge was disabled and
the original configuration matched byte for byte. All 157 personal files, including 154 campaign
saves and the profile, matched the new backup both before and after Steam Cloud resumed.

In both runs the regular autosaves were 23, 23 and 21 game days apart. This does not support a fixed monthly
cycle late in the game. Capture should follow actual writes regardless of cadence or filename case.

## Witnesses across a reload

The records that tell two lines of play apart are listed, with their contradiction rules, in the
[field map](domain-field-map.md#witnesses-across-a-reload). They were checked on the archived saves of both
sessions. The [campaign grouping](campaign-grouping.md) rule kept the saves of both Protectorate attempts in one
campaign, as the lines design expects.
