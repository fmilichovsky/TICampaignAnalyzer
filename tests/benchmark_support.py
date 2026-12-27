"""Synthetic samples and per-revision interpreters for the benchmark tests."""

from __future__ import annotations

import json
import lzma
import sys
import sysconfig
import venv
from collections.abc import Sequence
from pathlib import Path

from tests.fixtures import fixture_path
from tinarrative.benchmarking.manifest import MANIFEST, update_samples

SAVES = ["politics_reverted.json", "politics_before.json", "politics_after.json"]


def synthetic_samples(root: Path) -> Path:
    """A samples directory of one campaign: the synthetic politics saves, compressed, with its manifest."""
    samples = root / "samples"
    campaign = samples / "politics"
    campaign.mkdir(parents=True)
    for name in SAVES:
        (campaign / f"{name}.xz").write_bytes(
            lzma.compress(fixture_path("io", "terra_invicta_json_v1", name).read_bytes())
        )
    manifest = update_samples(samples)
    manifest["campaigns"]["politics"]["description"] = "Synthetic politics sequence."
    (samples / MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    return samples


def revision_python(root: Path, startup: str) -> Path:
    """A real interpreter with per-revision startup code, sharing the test process's packages."""
    builder = venv.EnvBuilder()
    builder.create(root)
    context = builder.ensure_directories(root)
    packages = Path(sysconfig.get_path("purelib", scheme="venv", vars={"base": str(root), "platbase": str(root)}))
    (packages / "sitecustomize.py").write_text(
        f"import sys\nsys.path.extend({sys.path!r})\n{startup}\n", encoding="utf-8"
    )
    return Path(context.env_exe)


def stub_python(root: Path, source: str) -> Path:
    """Handle interpreter arguments before Python tries to execute the requested -c or -m."""
    return revision_python(
        root,
        f"""
import os
from pathlib import Path
args = sys.orig_argv[1:]
{source}
sys.stdout.flush()
sys.stderr.flush()
os._exit(status)
""",
    )


def timing_python(root: Path, document: dict[str, object], stderr: Sequence[str] = (), status: int = 0) -> str:
    """Stream progress and record the samples path and job count passed to the other revision."""
    lines = "".join(f"{line}\n" for line in stderr)
    return str(
        stub_python(
            root / "revision",
            f"""
sys.stderr.write({lines!r})
Path(args[4]).write_text({json.dumps(document)!r}, encoding="utf-8")
Path({str(root / "seen")!r}).write_text(args[2] + "\\n" + args[7], encoding="utf-8")
status = {status}
""",
        )
    )
