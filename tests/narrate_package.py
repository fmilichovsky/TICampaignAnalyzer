"""Helpers for narrator CLI packages whose event content dominates the system prompt."""

from __future__ import annotations

import copy
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from tinarrative.cli import EXIT_SUCCESS, main

EVENT_COPIES = 64
"""Keep the expanded politics sequence within one chapter’s output budget while measuring input costs."""
MEASUREMENT_BUDGET = 1_000_000


def expand_package(path: Path) -> None:
    package = json.loads(path.read_text(encoding="utf-8"))
    originals = list(package["narrative"])
    for copy_number in range(1, EVENT_COPIES + 1):
        for event in originals:
            repeated = copy.deepcopy(event)
            repeated["id"] = f"{event['id']}:volume:{copy_number}"
            package["narrative"].append(repeated)
    path.write_text(json.dumps(package, ensure_ascii=False) + "\n", encoding="utf-8")


def settings_file(path: Path, budget: int, extra: str = "") -> Path:
    path.write_text(f"[llm]\nmax_input_tokens = {budget}\nchars_per_token = 3\n{extra}", encoding="utf-8")
    return path


def measure_budget_window(
    package: Path,
    directory: Path,
    *,
    options: Sequence[str] = (),
) -> tuple[int, int, int]:
    directory.mkdir(parents=True, exist_ok=True)
    settings = settings_file(directory / "measurement.toml", MEASUREMENT_BUDGET)
    output = directory / "measurement"
    assert (
        main(["narrate", "--package", str(package), *options, "--config", str(settings), "--output", str(output)])
        == EXIT_SUCCESS
    )
    plan: dict[str, Any] = json.loads((output / "plan.json").read_text(encoding="utf-8"))
    costs: dict[str, Any] = json.loads((output / "costs.json").read_text(encoding="utf-8"))
    assert len(plan["chapters"]) == 1
    lower = max(interval["total"] for interval in costs["intervals"])
    upper = plan["chapters"][0]["estimate"]
    assert lower < upper
    return lower, upper, (lower + upper) // 2
