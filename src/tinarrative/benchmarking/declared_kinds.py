"""What a revision declares about its event kinds, as JSON. ``read_declared_kinds`` runs this file's source under the
measured revision's interpreter, so everything but the kinds comes from the standard library."""

from __future__ import annotations

import dataclasses
import json
import subprocess
from collections.abc import Mapping
from enum import Enum
from pathlib import Path
from typing import Any

DECLARED_KINDS = "kinds.json"
"""The file ``benchmark metrics measure`` writes the declarations to, beside ``metrics.json``."""


def declared(value: Any) -> Any:
    """``value`` as JSON. A dataclass leaves out its functions and the fields at their default, so a field that only
    one revision knows is no difference until a kind sets it."""
    if isinstance(value, Enum):
        return value.value if isinstance(value.value, str) else value.name
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        members = {field.name: (getattr(value, field.name), field.default) for field in dataclasses.fields(value)}
        return {
            name: declared(member)
            for name, (member, default) in members.items()
            if not callable(member) and (default is dataclasses.MISSING or member != default)
        }
    if isinstance(value, (set, frozenset)):
        return sorted(declared(item) for item in value)
    if isinstance(value, (list, tuple)):
        return [declared(item) for item in value]
    return value


def read_declared_kinds(python: str) -> dict[str, Any] | None:
    """Every kind ``python``'s tinarrative declares, by event type; ``None`` when it has no kind registry to read."""
    source = Path(__file__).read_text(encoding="utf-8")
    completed = subprocess.run([python, "-c", source], capture_output=True, text=True, encoding="utf-8", check=False)
    if completed.returncode != 0:
        return None
    kinds = json.loads(completed.stdout)
    return kinds if isinstance(kinds, dict) else None


def changed_kinds(base: Mapping[str, Any], head: Mapping[str, Any]) -> dict[str, list[str]]:
    """The kinds of ``head`` that ``base`` lacks (no fields) or declares differently (the fields that differ)."""
    changed: dict[str, list[str]] = {}
    for kind, now in sorted(head.items()):
        before = base.get(kind)
        if before is None:
            changed[kind] = []
        elif before != now:
            changed[kind] = sorted(name for name in {*before, *now} if before.get(name) != now.get(name))
    return changed


if __name__ == "__main__":
    from tinarrative.kinds.registry import KINDS

    print(json.dumps({event_type: declared(kind) for event_type, kind in sorted(KINDS.items())}, ensure_ascii=False))
