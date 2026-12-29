"""Check for a local Terra Invicta installation and MCP files without starting either."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def default_install() -> Path:
    if sys.platform == "win32":
        steam = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam"
    else:
        steam = Path.home() / ".local/share/Steam"
    return steam / "steamapps/common/Terra Invicta"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("install", nargs="?", type=Path, help="game root for a non-default Steam library")
    root = parser.parse_args(argv).install or default_install()
    data = root / "TerraInvicta_Data"
    mod = root / "Mods/Enabled/TerraInvictaMCP"
    checks = (
        ("game executable", root / "TerraInvicta.exe"),
        ("game assembly", data / "Managed/Assembly-CSharp.dll"),
        ("game templates", data / "StreamingAssets/Templates/TIGlobalConfig.json"),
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
    print("Game and MCP files present. Bridge status, approval and save isolation remain unchecked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
