"""Exercise the host helper with synthetic process and socket tables, never the live network."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

POWERSHELL = shutil.which("pwsh") or shutil.which("powershell.exe")
HELPER = Path(__file__).resolve().parents[1] / "scripts/check_ti_listener.ps1"

# Shadow the two host queries in a fresh shell. The script accepts no fixture or executable path.
SCENARIO = r"""
$game = [pscustomobject]@{
    ProcessName = 'TerraInvicta'
    Id = 42
    Path = [Environment]::GetFolderPath('ProgramFilesX86') + '\Steam\steamapps\common\Terra Invicta\TerraInvicta.exe'
    HasExited = $false
}
$socket = [pscustomobject]@{ LocalPort = 17470; LocalAddress = '127.0.0.1'; OwningProcess = 42 }
$processes = @($game)
$sockets = @($socket)
function Get-Process { $processes }
function Get-NetTCPConnection { param($State) $sockets }
"""


@pytest.mark.parametrize(
    ("mode", "setup", "code"),
    [
        ("idle", "$processes = @(); $sockets = @()", 0),
        ("idle", "$processes = @()", 1),
        ("idle", "$sockets = @()", 1),
        ("listening", "", 0),
        ("listening", "$socket.OwningProcess = 43", 1),
        ("listening", "$socket.LocalAddress = '0.0.0.0'", 1),
        ("listening", "$socket.LocalPort = 17471", 1),
        ("listening", "$sockets += $socket", 1),
        ("listening", "$processes += $game", 1),
        ("listening", "$game.Path = 'unrelated'", 1),
        ("listening", "$game.HasExited = $true", 1),
        ("idle", "function Get-NetTCPConnection { throw 'unavailable' }", 2),
        ("listening extra", "", 2),
        ("unknown", "", 2),
    ],
)
def test_host_check_fails_closed(mode: str, setup: str, code: int) -> None:
    if not POWERSHELL:
        pytest.skip("PowerShell unavailable")
    command = SCENARIO + setup + f"\n& ./check_ti_listener.ps1 {mode}\nexit $LASTEXITCODE"
    result = subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command],
        cwd=HELPER.parent,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == code, (result.stdout, result.stderr)
    assert not result.stderr
