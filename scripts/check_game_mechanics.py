"""Check for a local Terra Invicta installation and MCP files without starting either."""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import sys
import zipfile
from pathlib import Path

NAME = "TerraInvictaMCP"
ARCHIVE = Path(__file__).resolve().parents[1] / "third_party" / NAME / f"{NAME}-0.3.0.zip"
SHA256 = "92cada4bc8ff4d03b1ec776442e4c1b0277d09a9d444e0b8bb75149ef6f72272"


def prepare_disabled(root: Path) -> None:
    """Stage only the pinned release. Never merge with or replace a local installation."""
    mods = root / "Mods"
    disabled = mods / "Disabled"
    target = disabled / NAME
    for path in (mods, disabled, mods / "Enabled", target):
        if path.resolve() != path or not path.is_relative_to(root):
            raise ValueError("Unexpected mod directory redirection")
    if os.path.lexists(mods / "Enabled" / NAME):
        raise ValueError("An enabled installation already exists")
    payload = ARCHIVE.read_bytes()
    if hashlib.sha256(payload).hexdigest() != SHA256:
        raise ValueError("Release digest mismatch")
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        expected = archive.read(f"{NAME}/{NAME}.dll.game-sha256").decode("ascii").strip()
        with (root / "TerraInvicta_Data/Managed/Assembly-CSharp.dll").open("rb") as assembly:
            if hashlib.file_digest(assembly, "sha256").hexdigest() != expected:
                raise ValueError("Release built for a different game assembly")
        if target.exists():
            for entry in archive.infolist():
                if entry.is_dir():
                    continue
                path = disabled / entry.filename
                if path.resolve() != path or path.read_bytes() != archive.read(entry):
                    raise ValueError("Installed release differs from the archive")
            return
        # A scoped client can create this mod but cannot stage a sibling under Mods/Disabled.
        # Interrupted installs fail verification on the next run and never reach Mods/Enabled.
        target.mkdir()
        archive.extractall(disabled)


def default_install() -> Path:
    if sys.platform == "win32":
        steam = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam"
    else:
        steam = Path.home() / ".local/share/Steam"
    return steam / "steamapps/common/Terra Invicta"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-disabled", action="store_true", help="stage or verify the pinned disabled mod")
    parser.add_argument("install", nargs="?", type=Path, help="game root for a non-default Steam library")
    args = parser.parse_args(argv)
    root = args.install or default_install()
    data = root / "TerraInvicta_Data"
    mod = root / "Mods/Enabled/TerraInvictaMCP"
    checks = (
        ("game executable", root / "TerraInvicta.exe"),
        ("game assembly", data / "Managed/Assembly-CSharp.dll"),
        ("game templates", data / "StreamingAssets/Templates/TIGlobalConfig.json"),
    )
    if args.prepare_disabled:
        checks += (("Unity Mod Manager", data / "Managed/UnityModManager/UnityModManager.dll"),)
    else:
        checks += (("bridge DLL", mod / "TerraInvictaMCP.dll"), ("Python server", mod / "server/__main__.py"))
    for component, path in checks:
        try:
            if path.is_file():
                continue
        except OSError:
            pass
        print(f"TerraInvictaMCP unavailable locally. Cannot verify {component}. Continue offline.", file=sys.stderr)
        return 1
    if args.prepare_disabled:
        try:
            prepare_disabled(root.resolve())
        except ValueError as error:
            print(f"{error}. Continue offline.", file=sys.stderr)
            return 1
        except (OSError, zipfile.BadZipFile):
            print("Cannot stage or verify the disabled release. Continue offline.", file=sys.stderr)
            return 1
        print("Pinned MCP files present in Mods/Disabled. Live preflight still required.")
    else:
        print("Game and MCP files present. Bridge status, approval and save isolation remain unchecked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
