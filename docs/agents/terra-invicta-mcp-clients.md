# Dedicated TerraInvictaMCP clients

Use this reference only at [client setup](terra-invicta-mcp.md#client-setup) in an approved experiment.
Choose one client. Keep its file outside the checkout. Replace the example paths with the verified
game installation and the game's exact scratch directory. Keep automatic registration off.
A client tool list limits exposure to the agent. Save isolation still requires the
[verification gate](terra-invicta-mcp.md#verification-gate).

## Codex CLI

When `codex --help` describes named profile files, save this
[profile](https://learn.chatgpt.com/docs/config-file/config-advanced#profiles) as
`$CODEX_HOME/ti-research.config.toml`. Adjust `enabled_tools` to the approved plan. The example permits
observation, queries and saving. Launch with `codex --profile ti-research`.

```toml
[mcp_servers.terra-invicta]
command = "python"
args = ["D:/Games/Terra Invicta/Mods/Enabled/TerraInvictaMCP/server"]
env = { TIBRIDGE_SAVES = "D:/Private/TI-trial/Saves/" }
enabled_tools = ["observe", "query", "save_game"]
```

## Claude Code

Save this private file as `D:/Private/ti-research.json`. Launch with
[`claude --strict-mcp-config --mcp-config D:/Private/ti-research.json`](https://code.claude.com/docs/en/cli-reference).
This selects the server. Restrict calls to the approved plan even if the client exposes all its tools.

```json
{
  "mcpServers": {
    "terra-invicta": {
      "command": "python",
      "args": ["D:/Games/Terra Invicta/Mods/Enabled/TerraInvictaMCP/server"],
      "env": { "TIBRIDGE_SAVES": "D:/Private/TI-trial/Saves/" }
    }
  }
}
```

Return to [client setup](terra-invicta-mcp.md#client-setup) with the dedicated session ready.
