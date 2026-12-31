"""Check Terra Invicta or move the pinned bridge for an approved trial. Never launch the game."""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import sys
import zipfile
from pathlib import Path

NAME = "TerraInvictaMCP"
MANIFEST = "ModInfo.json"
ARCHIVE = Path(__file__).resolve().parents[1] / "third_party" / NAME / f"{NAME}-0.3.0.zip"
SHA256 = "92cada4bc8ff4d03b1ec776442e4c1b0277d09a9d444e0b8bb75149ef6f72272"


def mod_paths(root: Path) -> tuple[Path, Path]:
    mods = root / "Mods"
    disabled = mods / "Disabled" / NAME
    enabled = mods / "Enabled" / NAME
    for path in (mods, disabled.parent, enabled.parent, disabled, enabled):
        if path.resolve() != path or (os.path.lexists(path) and not path.is_dir()):
            raise ValueError("Unexpected mod directory redirection")
    return disabled, enabled


def pinned_archive() -> zipfile.ZipFile:
    payload = ARCHIVE.read_bytes()
    if hashlib.sha256(payload).hexdigest() != SHA256:
        raise ValueError("Release digest mismatch")
    return zipfile.ZipFile(io.BytesIO(payload))


def prepare_disabled(root: Path, *, install: bool = True) -> None:
    """Stage only the pinned release. Never merge with or replace a local installation."""
    target, enabled = mod_paths(root)
    if enabled.exists() and any(enabled.iterdir()):
        raise ValueError("An enabled installation already exists")
    with pinned_archive() as archive:
        expected = archive.read(f"{NAME}/{NAME}.dll.game-sha256").decode("ascii").strip()
        with (root / "TerraInvicta_Data/Managed/Assembly-CSharp.dll").open("rb") as assembly:
            if hashlib.file_digest(assembly, "sha256").hexdigest() != expected:
                raise ValueError("Release built for a different game assembly")
        if target.exists() and any(target.iterdir()):
            for entry in archive.infolist():
                if entry.is_dir():
                    continue
                path = target.parent / entry.filename
                if path.resolve() != path or path.read_bytes() != archive.read(entry):
                    raise ValueError("Installed release differs from the archive")
            return
        # A scoped client can create this mod but cannot stage a sibling under Mods/Disabled.
        # Interrupted installs fail verification on the next run and never reach Mods/Enabled.
        if not install:
            raise ValueError("Prepare the disabled release first")
        target.mkdir(exist_ok=True)
        archive.extractall(target.parent)


def check_tree(base: Path, directory: Path, files: set[Path]) -> None:
    for path in directory.iterdir():
        relative = path.relative_to(base)
        if path.resolve() != path or path.is_symlink():
            raise ValueError("Unexpected redirection in mod tree")
        if path.is_dir() and any(relative in file.parents for file in files):
            check_tree(base, path, files)
        elif not path.is_file() or relative not in files:
            raise ValueError("Unexpected entry in mod tree")


def switch_bridge(root: Path, *, activate: bool) -> None:
    """Move children within fixed MXC write roots. Deactivation can finish an interrupted move."""
    disabled, enabled = mod_paths(root)
    if activate:
        prepare_disabled(root, install=False)
    source, destination = (disabled, enabled) if activate else (enabled, disabled)
    with pinned_archive() as archive:
        files = {Path(name).relative_to(NAME) for name in archive.namelist() if not name.endswith("/")}
    if Path(MANIFEST) not in files:
        raise ValueError("Release lacks a mod manifest")
    # UMM and the server add these two files on the tested build.
    files.update((Path(f"{NAME}.dll.504.cache"), Path("server/calls.log")))
    for base in (source, destination):
        if base.exists():
            check_tree(base, base, files)
    children = list(source.iterdir())
    if not children or any(os.path.lexists(destination / child.name) for child in children):
        raise ValueError("Empty source or conflicting mod entries")
    destination.mkdir(exist_ok=True)
    # UMM discovers the release by its manifest. Publish last and withdraw first.
    for child in sorted(children, key=lambda path: path.name == MANIFEST, reverse=not activate):
        dest = destination / child.name
        if os.path.lexists(dest):
            raise ValueError("Destination changed during move")
        child.rename(dest)


def default_install() -> Path:
    if sys.platform == "win32":
        steam = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam"
    else:
        steam = Path.home() / ".local/share/Steam"
    return steam / "steamapps/common/Terra Invicta"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--prepare-disabled", action="store_true", help="stage or verify the pinned disabled mod")
    action.add_argument("--activate", action="store_true", help="enable the verified bridge with the game closed")
    action.add_argument("--deactivate", action="store_true", help="return the bridge to Disabled with the game closed")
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
    if args.deactivate:
        checks = ()
    elif args.prepare_disabled or args.activate:
        checks += (("Unity Mod Manager", data / "Managed/UnityModManager/UnityModManager.dll"),)
    else:
        checks += (
            ("mod manifest", mod / MANIFEST),
            ("bridge DLL", mod / "TerraInvictaMCP.dll"),
            ("Python server", mod / "server/__main__.py"),
        )
    for component, path in checks:
        try:
            if path.is_file():
                continue
        except OSError:
            pass
        print(f"TerraInvictaMCP unavailable locally. Cannot verify {component}. Continue offline.", file=sys.stderr)
        return 1
    if args.prepare_disabled or args.activate or args.deactivate:
        try:
            if args.prepare_disabled:
                prepare_disabled(root.resolve())
            else:
                switch_bridge(root.resolve(), activate=args.activate)
        except ValueError as error:
            print(f"{error}. Continue offline.", file=sys.stderr)
            return 1
        except (OSError, zipfile.BadZipFile):
            print("Cannot complete mod operation. Check both directories before launch.", file=sys.stderr)
            return 1
        if args.prepare_disabled:
            print("Pinned MCP files present in Mods/Disabled. Live preflight still required.")
        else:
            print("Bridge activated. Run preflight before launch." if args.activate else "Bridge returned to Disabled.")
    else:
        print("Game and MCP files present. Bridge status, approval and save isolation remain unchecked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
