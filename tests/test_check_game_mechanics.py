"""The optional game-mechanics preflight never needs an installed game."""

from __future__ import annotations

import hashlib
import os
import zipfile
from pathlib import Path

import pytest

from scripts import check_game_mechanics as preflight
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


def test_release_is_pinned_and_contains_both_halves() -> None:
    assert hashlib.sha256(preflight.ARCHIVE.read_bytes()).hexdigest() == preflight.SHA256
    with zipfile.ZipFile(preflight.ARCHIVE) as archive:
        for member in archive.namelist():
            assert member.startswith("TerraInvictaMCP/") and ".." not in Path(member).parts
        for path in (BRIDGE, SERVER):
            assert archive.read(path.removeprefix("Mods/Enabled/"))
        assert (
            archive.read("TerraInvictaMCP/LICENSE").strip()
            == preflight.ARCHIVE.with_name("LICENSE").read_bytes().strip()
        )


def test_preparation_fails_closed_and_never_activates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (*GAME, "TerraInvicta_Data/Managed/UnityModManager/UnityModManager.dll"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    (tmp_path / "Mods/Enabled").mkdir(parents=True)
    release = tmp_path / "release.zip"
    with zipfile.ZipFile(release, "w") as archive:
        for name in (BRIDGE, SERVER):
            archive.writestr(name.removeprefix("Mods/Enabled/"), b"original")
        archive.writestr("TerraInvictaMCP/TerraInvictaMCP.dll.game-sha256", hashlib.sha256(b"game").hexdigest())
    monkeypatch.setattr(preflight, "ARCHIVE", release)
    args = ["--prepare-disabled", str(tmp_path)]
    assert main(args) != 0
    monkeypatch.setattr(preflight, "SHA256", hashlib.sha256(release.read_bytes()).hexdigest())
    assert main(args) != 0
    assert not (tmp_path / "Mods/Disabled").exists()
    (tmp_path / GAME[1]).write_bytes(b"game")
    disabled_root = tmp_path / "Mods/Disabled"
    assert main(args) != 0
    assert not disabled_root.exists()
    disabled_root.mkdir()
    mkdir = os.mkdir

    def scoped_mkdir(path: str | Path, mode: int = 0o777, *, dir_fd: int | None = None) -> None:
        assert Path(path).is_relative_to(disabled_root / "TerraInvictaMCP")
        mkdir(path, mode, dir_fd=dir_fd)

    with monkeypatch.context() as scoped:
        scoped.setattr(os, "mkdir", scoped_mkdir)
        assert main(args) == 0
    assert main(args) == 0
    assert main([str(tmp_path)]) != 0
    active = tmp_path / BRIDGE
    active.parent.mkdir()
    active.touch()
    assert main(args) != 0
    active.unlink()
    active.parent.rmdir()
    disabled = tmp_path / BRIDGE.replace("Enabled", "Disabled")
    disabled.write_bytes(b"local edit")
    assert main(args) != 0
    assert disabled.read_bytes() == b"local edit"
