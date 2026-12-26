"""The chapters that two revisions' code plans from one package, for the chapter section of the package diff.
``chapter_diff`` compares them. This file's source also runs under each revision's interpreter, so its imports from
the package stay inside the functions that need them."""

from __future__ import annotations

import json
import shutil
import sys
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Final

PLANS: Final = "plans.json"
"""The file that says, per campaign, which package both sides planned and what failed."""
SIDES: Final = ("base", "head")
ALIGNED: Final = "head-at-base-bounds"
"""The directory of head's plan cut at base's bounds, written when the two sides cut the package differently."""
CHAPTER_BUDGET: Final = 500_000
"""The input tokens a chapter may take: enough for every interval of the longest sample."""


def plan_measurements(
    base: Path,
    head: Path,
    *,
    base_python: str,
    head_python: str,
    config: Path,
    out: Path,
    package: str,
    budget: int = CHAPTER_BUDGET,
    jobs: int = 1,
) -> dict[str, Any]:
    """Plan ``package`` of every campaign both measurements have with both interpreters, under ``out``, which is
    replaced; returns what ``PLANS`` holds."""
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    found = [
        {path.parent.name: path for path in (side / "packages").glob(f"*/{package}.json")} for side in (base, head)
    ]
    shared = sorted(found[0].keys() & found[1].keys())
    pythons = dict(zip(SIDES, (base_python, head_python), strict=True))
    with ThreadPoolExecutor(max_workers=jobs) as runs:

        def plan(name: str) -> dict[str, Any]:
            packages = dict(zip(SIDES, (side[name] for side in found), strict=True))
            return _plan_campaign(
                packages, pythons, ["--config", str(config), "--max-input-tokens", str(budget)], out / name
            )

        planned = dict(zip(shared, runs.map(plan, shared), strict=True))
    document = {"budget": budget, "campaigns": planned}
    (out / PLANS).write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8", newline="\n")
    return document


def _plan_campaign(
    packages: Mapping[str, Path], pythons: Mapping[str, str], options: Sequence[str], out: Path
) -> dict[str, Any]:
    """Plan base's package with both sides' code, or head's when either side cannot."""
    failures: list[dict[str, str]] = []
    for planned, package in packages.items():
        errors = {
            side: _narrate(pythons[side], package, options, out / side) or _unreadable(out / side) for side in SIDES
        }
        failed = [
            {"package": planned, "side": side, "error": error} for side, error in errors.items() if error is not None
        ]
        failures += failed
        if failed:
            continue
        bounds = [bounds_of(read_requests(out / side)) for side in SIDES]
        if bounds[0] != bounds[1]:
            _narrate(pythons["head"], package, options, out / ALIGNED, bounds=bounds[0])
        return {"package": planned, "failures": failures}
    return {"package": None, "failures": failures}


def _narrate(
    python: str, package: Path, options: Sequence[str], out: Path, *, bounds: Sequence[Sequence[str]] | None = None
) -> str | None:
    """Plan ``package`` with ``python``'s tinarrative into ``out``; why it could not, or ``None``."""
    from .metrics import run_command, run_failure

    shutil.rmtree(out, ignore_errors=True)
    source = Path(__file__).read_text(encoding="utf-8")
    command = ["narrate", "--package", str(package), "--output", str(out), *options]
    sizes = None if bounds is None else [len(keys) for keys in bounds]
    completed = run_command([python, "-c", source, json.dumps(sizes), *command])
    return None if completed.returncode == 0 else run_failure(completed)


def read_requests(directory: Path) -> list[dict[str, Any]]:
    """The requests of one plan, in chapter order."""
    paths = sorted((directory / "requests").glob("*.json"))
    return [json.loads(path.read_text(encoding="utf-8")) for path in paths]


def _unreadable(directory: Path) -> str | None:
    """Why the requests of a plan that was written cannot be compared, as when a revision changed their shape."""
    from .metrics import request_package

    try:
        requests = read_requests(directory)
        bounds_of(requests)
        for request in requests:
            for event in request_package(request["messages"][0]["content"])[1]["narrative"]:
                event["id"], event["event_type"]
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as error:
        return f"its requests cannot be read: {type(error).__name__}: {error}"
    return None


def bounds_of(requests: Sequence[Mapping[str, Any]]) -> list[list[str]]:
    """The keys of the intervals each request covers."""
    from .metrics import request_package

    packages = [request_package(request["messages"][0]["content"])[1] for request in requests]
    return [[interval["key"] for interval in package["intervals"]] for package in packages]


def _run_planner(sizes: Sequence[int] | None, command: list[str]) -> int:
    """Run ``command`` in this interpreter's tinarrative with an empty system prompt, whose length would otherwise
    move the bounds, and with chapters of ``sizes`` intervals when given.

    ``sizes`` reaches into the planner, which a revision may have rebuilt; the caller checks the bounds it got."""
    from tinarrative import cli
    from tinarrative.narrator import chapters, request

    def no_prompt(*_: object, **__: object) -> str:
        return ""

    def fixed(_: object) -> list[chapters.Chapter]:
        starts = [sum(sizes[:index]) for index in range(len(sizes))] if sizes else []
        return [chapters.Chapter(start, start + size - 1) for start, size in zip(starts, sizes or (), strict=True)]

    replaced: list[tuple[object, str, Callable[..., object]]] = [(request, "system_prompt", no_prompt)]
    if sizes is not None:
        replaced.append((chapters._Planner, "plan", fixed))
    for owner, name, replacement in replaced:
        setattr(owner, name, replacement)
    return cli.main(command)


if __name__ == "__main__":
    sys.exit(_run_planner(json.loads(sys.argv[1]), sys.argv[2:]))
