"""The optional game-mechanics preflight never needs an installed game."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.check_game_mechanics import main

GAME = (
    "TerraInvicta.exe",
    "TerraInvicta_Data/Managed/Assembly-CSharp.dll",
    "TerraInvicta_Data/StreamingAssets/Templates/TIGlobalConfig.json",
)
BRIDGE = "Mods/Enabled/TerraInvictaMCP/TerraInvictaMCP.dll"
SERVER = "Mods/Enabled/TerraInvictaMCP/server/__main__.py"


@pytest.mark.parametrize("files", [(), (SERVER, BRIDGE), GAME, (*GAME, SERVER), (*GAME, BRIDGE)])
def test_incomplete_install_reports_offline_without_disclosing_paths(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], files: tuple[str, ...]
) -> None:
    for name in files:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    assert main([str(tmp_path)]) != 0
    error = capsys.readouterr().err
    assert "offline" in error and str(tmp_path) not in error


def test_preflight_checks_presence_without_executing_server(tmp_path: Path) -> None:
    for name in (*GAME, SERVER, BRIDGE):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("raise AssertionError", encoding="utf-8")
    assert main([str(tmp_path)]) == 0
