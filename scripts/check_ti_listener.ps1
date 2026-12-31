# Run a reviewed, host-owned copy with Windows PowerShell -NoProfile -NonInteractive.
# No checkout imports, user-supplied paths, network connections or process changes.
param([string]$Mode)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Test-BridgeState($Games, $Listeners, $ExpectedPath) {
    if ($Mode -eq 'idle') {
        return ($Games.Count -eq 0 -and $Listeners.Count -eq 0)
    }
    return ($Games.Count -eq 1 -and $Listeners.Count -eq 1 -and
        $Listeners[0].LocalAddress -eq '127.0.0.1' -and
        $Listeners[0].OwningProcess -eq $Games[0].Id -and
        $Games[0].Path -eq $ExpectedPath -and !$Games[0].HasExited)
}

if ($args.Count -ne 0 -or $Mode -notin @('idle', 'listening')) {
    Write-Output 'Expected idle or listening.'
    exit 2
}

try {
    $steam = [Environment]::GetFolderPath('ProgramFilesX86')
    $expected = "$steam\Steam\steamapps\common\Terra Invicta\TerraInvicta.exe"
    # Query the complete table so a failed query cannot look like an unused port.
    $games = @(Get-Process | Where-Object { $_.ProcessName -eq 'TerraInvicta' })
    $listeners = @(Get-NetTCPConnection -State Listen | Where-Object { $_.LocalPort -eq 17470 })
    if (Test-BridgeState $games $listeners $expected) {
        Write-Output "Verified $Mode."
        exit 0
    }
    Write-Output 'Unexpected game or listener state.'
    exit 1
} catch {
    Write-Output 'Cannot verify game or listener state.'
    exit 2
}
