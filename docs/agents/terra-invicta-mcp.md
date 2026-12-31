# Using TerraInvictaMCP for a mechanics question

## Shared boundaries

If entering here directly, start with the [game-mechanics preflight](../../.agents/skills/game-mechanics/SKILL.md#4-terrainvictamcp-preflight).
This guide covers [TerraInvictaMCP v0.3.0 on Windows](https://github.com/MeatBunny/TerraInvictaMCP/tree/v0.3.0).
The analyzer, narrator, tests and CI work offline.

A server checkout alone cannot simulate the game. With just a save, the reader can extract some metadata.
[save_check](https://github.com/MeatBunny/TerraInvictaMCP/blob/v0.3.0/server/modcheck.py#L2591-L2666)
can flag valid references when game, DLC or mod files are missing. Treat that result as inconclusive.
Static templates can establish spelling. The active scenario and mods determine effective values.

Check the game build, Unity Mod Manager and bridge release against the
[requirements](https://github.com/MeatBunny/TerraInvictaMCP/blob/v0.3.0/README.md#requirements).
Installation requires a separate maintainer decision. Use the same game root for the server and game.
The enabled DLL opens an unauthenticated loopback listener even without a client. Keep it disabled
during personal play. Limit context to the relevant
[tool description](https://github.com/MeatBunny/TerraInvictaMCP/blob/v0.3.0/server/tools.py)
and the smallest result that answers the question.

## Disabled preparation

Set up the [session permissions](terra-invicta-mcp-clients.md#session-permissions) before staging.
Use the same boundaries for a different client or a human-operated trial.

The checkout includes the [upstream release](https://github.com/MeatBunny/TerraInvictaMCP/releases/tag/v0.3.0)
and its [MIT notice](../../third_party/TerraInvictaMCP/LICENSE). The game and Unity Mod Manager must
already be installed. Normal analyzer setup does nothing to the game.

With installation approval and the game closed, run
`python scripts/check_game_mechanics.py --prepare-disabled`, appending the game root for a non-default
Steam library. It checks the archive digest and the game assembly against the release stamp, then stages
the DLL and matching server together in `Mods/Disabled` or verifies the existing files. It does not run
the upstream installer or register a client. A failed extraction can leave an incomplete disabled
directory. Stop on a mismatch and keep it disabled. Review the upstream archive, license,
digest and compatibility together when upgrading.

### Switching the bridge

For an approved trial, confirm Unity Mod Manager scans only `Mods/Enabled` for `ModInfo.json`.
After backup, sync checks and redirection, verify [idle state](terra-invicta-mcp-clients.md#host-listener-check).
With the game closed, run `python scripts/check_game_mechanics.py --activate`, then run the
normal preflight before launch. The switch commands move children between the two fixed
`TerraInvictaMCP` directories. They cannot see host processes from an isolated sandbox.
Do not start the game while a switch is in progress.

Activation verifies the staged release and moves the manifest last. Deactivation moves it first.
An empty destination is reusable. If a move stops partway, keep the game closed, check both
directories and use `--deactivate` to return nonconflicting children to Disabled. On conflicting,
unexpected or redirected entries, stop for operator review. Never overwrite another copy.
Use Python `-B` for the server to avoid adding bytecode files to the release.

## Single lookup

Use this procedure for an approved read in an already running game. A personal session requires explicit
permission. If approval is missing, ask the maintainer under [asking questions](asking-questions.md)
and continue offline while waiting.

1. Verify [listener ownership](terra-invicta-mcp-clients.md#host-listener-check). Set `$gameRoot` to the verified
   installation. Use the [one-call interface](https://github.com/MeatBunny/TerraInvictaMCP/blob/v0.3.0/server/__main__.py)
   in PowerShell. It exits after each call and keeps the catalog out of the conversation.

   ```powershell
   $server = Join-Path $gameRoot 'Mods/Enabled/TerraInvictaMCP/server'
   python -B $server --tool observe
   ```

2. Proceed only when the bridge is up, the version and campaign match and loading has finished.
   The main menu pools scenarios. If the session is uncertain or the tool suggests launching the game,
   leave the session untouched and report the lookup as unverified.
3. Run only the agreed bounded read, such as `query` with `limit`, `template` or `localize`.
   For example, to check a project name in the approved scenario, run

   ```powershell
   python -B $server --tool template type=TIProjectTemplate contains=Antimatter limit=3
   ```

   Exclude reflection getters, `raw`, `batch` and console commands because they can change state.
   Leave the campaign, clock and game process untouched. Return to
   [Compare and report](../../.agents/skills/game-mechanics/SKILL.md#5-compare-and-report).

## Controlled experiment

Use a disposable game session on the shared installation. Shared preferences and possible Steam
achievements are accepted trade-offs. A scratch filename alone leaves
[rotating, combat and exit saves](../game-data-notes/save-directory.md) exposed.

**From the start of preparation, every stop, error, interruption or successful finish leads to
[Restoration](#restoration).** Keep a private record of original values and each change as you make it.
After an interruption, resume with restoration. Undo only this run's changes.

### Approval

Present the question, build and mods, disposable baseline, control, intervention, permitted operations,
time bound, expected fields, temporary changes, isolation checks and cleanup to the maintainer under
[asking questions](asking-questions.md). List every save mode the run can trigger, including automatic
writes and exit. Include the risk of a write to personal slots if redirection fails.

Wait for approval of the plan and environment as a run or batch. Continue independent offline work while
waiting. If any required mode lacks verification, explicitly include an **isolation trial** in the approval.
Its sole exception to the gate is permission to trigger the specified modes in a disposable campaign
to verify their destinations. Research waits for the gate to pass.

### Preparation

1. Confirm the game is closed and port 17470 is free. Resolve the personal save directory, including
   redirected Documents and junctions. Verify a private backup and record the personal file list and hashes.
   Preserve the active configuration byte for byte outside the checkout.
2. Record the original [Steam Cloud setting](https://partner.steamgames.com/doc/features/cloud) and other
   sync providers covering the save directory, such as OneDrive. Pause sync within the approved scope.
   Stop if any path or sync state is uncertain.
3. Use a writable, unsynced scratch directory outside the repository and personal save tree. Start with
   an empty directory for a new trial. Set the existing [`savePath` setting](https://steamcommunity.com/app/1176470/discussions/3/603037628133146243/)
   in the active `TerraInvicta_Data/StreamingAssets/Templates/TIGlobalConfig.json` to its absolute path
   with forward slashes and a trailing slash. Preserve comments and other settings. Record the temporary
   file's hash. Place a uniquely named approved copy of a valid disposable save only in scratch.

### Client setup

Use a fresh dedicated session for the approved plan. For configuration, read only the
[Codex CLI](terra-invicta-mcp-clients.md#codex-cli) or [Claude Code](terra-invicta-mcp-clients.md#claude-code)
example. Keep the profile private and out of default startup. Verify that
[`TIBRIDGE_SAVES`](https://github.com/MeatBunny/TerraInvictaMCP/blob/v0.3.0/server/bridge.py#L77-L100)
matches `savePath`. It directs only the Python reader. Pass the approved scope and stopping conditions
into the session. Retain the same server process throughout the comparison so pause history, progress
counters and recovery state survive between calls.

### Verification gate

**Two supervised trials passed** for uncompressed manual, rotating, combat and exit saves on the
[tested setup](../game-data-notes/save-directory.md#redirected-directory-trial). Both used the same
disposable baseline and fresh directories, with restoration between runs. Quicksaves and compressed
writes remain unverified. Keep a human responsible for sync, menu checks, play and normal quit.
These trials do not establish unattended operation or client sandbox enforcement.

Match the marker to the **scratch profile's compression setting**. On Windows game 1.0.65,
`CreateSaveFileScrollList.PopulateList` selects only `*.gz` with compression on and only `*.json`
with it off. The bridge enumerates both. For an uncompressed trial use a copy of a disposable
`PlayerOptions.TIProfile` with `CompressSaves:False`. If needed, obtain that profile from a separate
menu-only trial and restore before retrying. Never edit a personal profile. Treat a disagreement as
a stop even when the analyzer reads the marker. See the [trial evidence](../game-data-notes/save-directory.md#redirected-directory-trial).

On each launch, start at the menu. Verify the executable and [listener owner](terra-invicta-mcp-clients.md#host-listener-check)
before calling `observe`. Verify the build and response.
Check the game's Load Game screen for the scratch marker without loading it. Stop if the marker is
absent or personal saves appear. The [live listing](https://github.com/MeatBunny/TerraInvictaMCP/blob/v0.3.0/src/Verbs.cs#L2101-L2148)
omits paths, so the marker alone cannot prove write isolation.

- **Trial only.** Witness the approved writes in a disposable campaign. Check the manual save's returned
  path against the actual file. For rotating autosaves, combat and exit, check the actual files as each
  mode fires. Start [observe_saves](../../scripts/observe_saves.md) before play to track file IDs and
  hashes through four autosaves, including replacement of the oldest slot. Use one observer per
  archive. Concurrent observers can collide on the same temporary file. The observer can queue a
  zero-byte file while the game prepares the write. Wait for a nonempty stable version, run
  `./tinarrative save inspect` on it and check that its hash did not change during inspection.
  Stop on any unexpected write.
- **Pass per mode.** Record a pass only after witnessing a completed write in scratch and verifying the
  personal save list and hashes stayed unchanged. Record failed and untested modes separately. Reverify
  after a build, path or setup change.
- **Proceed only when every mode the comparison can trigger has passed for this setup.** A combat
  experiment needs a verified combat save even if manual saves passed. If any required mode remains
  unverified, restore and report the gap.
  A trial-only run ends with restoration even when it passes.

### Comparison

Start each branch from a copy of the same baseline. Use unique names and uncompressed JSON. Wait for
complete writes. Keep branches separate and control elapsed time. Compare raw fields at equal game
times and use increasing game times for interval analysis.

`trigger_event` forces by default. `advance` can answer prompts, resolve battles or restart the game.
Use these effects only when the plan covers them. Stop on unexpected prompts, reloads or time limits.
A failed response can follow a successful action. Record the resulting state before restoration.

### Restoration

1. Close only the experiment normally if it is running. Avoid `game_stop`, which on Windows
   [kills by executable name](https://github.com/MeatBunny/TerraInvictaMCP/blob/v0.3.0/server/compose.py#L1725-L1740).
   End the dedicated client and verify idle state. If this run enabled the bridge, run
   `python scripts/check_game_mechanics.py --deactivate` with the game closed. Verify the enabled
   directory is empty and the original disabled inventory and hashes match, accounting separately
   for the mod manager cache and server log. Follow [switch recovery](#switching-the-bridge) on error.
2. With the game closed, restore a changed configuration only if it still matches the recorded temporary
   hash. Verify the original configuration and personal save list and hashes before restoring any sync
   settings changed during the run. Check again after sync settles. Distinguish changes to save bytes
   from changes to the profile or sync metadata. Preserve both versions of any changed file.
3. On an unexpected write, concurrent edit or sync conflict, preserve both versions, leave sync paused
   and ask the maintainer before overwriting anything. Report any incomplete restoration and what remains
   paused. Otherwise confirm restoration and return to
   [Compare and report](../../.agents/skills/game-mechanics/SKILL.md#5-compare-and-report).
   Keep logs, scratch files and backups private.
