# Dedicated TerraInvictaMCP clients

Prepare a private session for an [approved experiment](terra-invicta-mcp.md#approval). Keep profiles
and trial data outside the checkout. Keep the server out of ordinary sessions. Permission to write a
path does not authorize a launch, a configuration change or a save. Follow the
[verification gate](terra-invicta-mcp.md#verification-gate) on every launch.

## Session permissions

Use this table to configure any agent, sandbox or local operator account. Start with the normal
project permissions. Apply the additions only to the research session. Resolve these locations first.

- **Game** is the installed directory containing `TerraInvicta.exe`. Check the Steam library and
  Unity Mod Manager's active mod directory. The examples assume `Mods/Enabled` and `Mods/Disabled`
  already exist. Have the operator create missing parent directories before using a restricted client.
- **Personal** is the original save directory. Check the original `savePath` and resolve redirected
  Documents, links and junctions. With the default path on Windows, join
  `[Environment]::GetFolderPath('MyDocuments')` with `My Games/TerraInvicta/Saves`.
- **Research** is a private, unsynced directory such as `%LOCALAPPDATA%\TIResearch`. Check that it
  is separate from the checkout, game and personal files. Give each run a fresh subdirectory.
  Keep the backup, hashes, original configuration, observer logs and archive outside its `Saves`
  subdirectory. For example, use `Research/run-01/Saves/` for the game and
  `Research/run-01/backup/` for the verified copy. Save the original configuration before changing it.

| Resource | Research access | Purpose and limit |
|---|---|---|
| Personal, including profile and sync metadata | Read only | Inventory, backup and compare hashes. Any repair needs separate approval. |
| Game and other mods | Read and execute | Verify the build and dependencies. Launch only the approved executable. |
| `Game/TerraInvicta_Data/StreamingAssets/Templates/TIGlobalConfig.json` | Read and write this file | Change only `savePath` and restore the original bytes after checking the temporary hash. |
| `Game/Mods/Disabled/TerraInvictaMCP` and `Game/Mods/Enabled/TerraInvictaMCP` | Create, read, write and move these two trees | Stage, activate and deactivate the verified release. Leave sibling mods alone. |
| Research | Read and write | Store private evidence and disposable game files. Set both `savePath` and the server's `TIBRIDGE_SAVES` to the same absolute per-run `Saves/` path. |
| Local processes and TCP | Inspect process identity and listener owner. Python connects to `127.0.0.1:17470` | The in-game DLL listens on loopback. Keep the listener private and shut it down after the trial. |
| Desktop | Session approval for the game and Steam only if needed | Verify Load Game, handle prompts, quit normally and manage per-game Cloud sync. A human can perform these steps. |

The agent, its MCP server and the Steam-launched game can run under **different permissions**.
Check each separately. A read-only rule on the agent cannot prevent an independently running game
or sync provider from writing personal saves. Keep the [backup and sync checks](terra-invicta-mcp.md#preparation).
If the client cannot limit a rename to the two mod directories, have the operator perform the move.
Likewise, delegate a blocked single-file edit instead of granting write access to the templates tree.

### Verify on a new machine

1. Compare ordinary and research permissions. Verify the four write exceptions and read-only personal
   tree. Test writes only in disposable storage or a synthetic replica. Never probe writes in Personal.
2. Check that the normal project network rules still apply. The MCP client starts Python over stdio.
   The Python server uses raw TCP to the game. A web domain allowlist alone cannot demonstrate that
   this works. For clients with endpoint rules, scope the extra connection to the loopback address and
   port above. If the sandbox only offers broader network access, review that separately.
3. During an approved launch verify the listener owner, then use `observe` from the actual client.
   Stop if the connection fails or the session is unexpected. Never expose the bridge on the LAN.
4. Follow [restoration](terra-invicta-mcp.md#restoration), including after an abort. End the research
   session and check that ordinary sessions have no extra write paths or automatic MCP server.

## Codex CLI

When `codex --help` describes named profile files, put this private
[overlay](https://learn.chatgpt.com/docs/config-file/config-advanced#profiles) in
`$CODEX_HOME/ti-research.config.toml`. Replace the illustrative paths, including the personal
directory, with resolved absolute paths. Replace `github-workspace` with your normal named permission
set or `:workspace` if you use the built-in workspace policy. Launch from the checkout with
`codex --profile ti-research`. Profile selection is explicit and applies to that CLI session.

```toml
default_permissions = "ti-session"

[features]
computer_use = true

[permissions.ti-session]
extends = "github-workspace"

[permissions.ti-session.filesystem]
"D:/Games/Terra Invicta" = "read"
"D:/Personal/My Games/TerraInvicta/Saves" = "read"
"D:/Private/TI-trial" = "write"
"D:/Games/Terra Invicta/TerraInvicta_Data/StreamingAssets/Templates/TIGlobalConfig.json" = "write"
"D:/Games/Terra Invicta/Mods/Disabled/TerraInvictaMCP" = "write"
"D:/Games/Terra Invicta/Mods/Enabled/TerraInvictaMCP" = "write"
```

Omit the feature switch if a human handles the desktop. It does not grant app approval. Use
one-time approvals for `TerraInvicta.exe` and Steam's `steamwebhelper.exe` where supported.
Check the effective permissions with `codex --profile ti-research debug prompt-input` and compare
with `codex debug prompt-input` locally. Keep this output private. It describes the requested policy.
Actual filesystem and network enforcement also depend on the host. This example inherits the base
network rules. It grants no additional network or Windows administrator privileges.

At [client setup](terra-invicta-mcp.md#client-setup), add the following block only for that run.
Replace the example run directory and restrict `enabled_tools` to the approved plan. Remove the
block after closing the client to avoid reusing stale paths.

```toml
[mcp_servers.terra-invicta]
command = "python"
args = ["D:/Games/Terra Invicta/Mods/Enabled/TerraInvictaMCP/server"]
env = { TIBRIDGE_SAVES = "D:/Private/TI-trial/run-01/Saves/" }
enabled_tools = ["observe", "query", "save_game"]
```

## Claude Code

Apply the [session permissions](#session-permissions) through the host or client separately.
This JSON selects a server and its environment. Save it privately as `D:/Private/ti-research.json`. Launch with
[`claude --strict-mcp-config --mcp-config D:/Private/ti-research.json`](https://code.claude.com/docs/en/cli-reference).
This selects the server. Restrict calls to the approved plan even if the client exposes all its tools.

```json
{
  "mcpServers": {
    "terra-invicta": {
      "command": "python",
      "args": ["D:/Games/Terra Invicta/Mods/Enabled/TerraInvictaMCP/server"],
      "env": { "TIBRIDGE_SAVES": "D:/Private/TI-trial/run-01/Saves/" }
    }
  }
}
```

Return to [client setup](terra-invicta-mcp.md#client-setup) with the dedicated session ready.
