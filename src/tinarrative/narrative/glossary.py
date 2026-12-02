"""The entity glossary of the narrator package: what inline names do not say.

That is the names of entities referenced by ID only, the dated names of renamed ones, and shared names.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ..model.entities import EntityDomain, EntityId

SHARED_NAME_DOMAINS = frozenset({EntityDomain.NATION, EntityDomain.FEDERATION})
"""The domains whose entities are checked for a name another one bears at the same save."""


def _entity_id(text: str) -> EntityId | None:
    domain, separator, key = text.partition(":")
    try:
        return EntityId(EntityDomain(domain), key) if separator else None
    except ValueError:
        return None


def _references(node: Any) -> Iterable[Mapping[str, Any]]:
    """Also yields the faction shares' keys and the ref strings of ``allies``, which are references by ID only."""
    if isinstance(node, Mapping):
        if isinstance(node.get("ref"), str):
            yield node
        for key, value in node.items():
            if key == "shares" and isinstance(value, Mapping):
                for holder in value:
                    yield {"ref": holder}
            elif key == "allies" and isinstance(value, list):
                for ally in value:
                    if isinstance(ally, str):
                        yield {"ref": ally}
                    else:
                        yield from _references(ally)
            else:
                yield from _references(value)
    elif isinstance(node, list):
        for item in node:
            yield from _references(item)


@dataclass(frozen=True)
class _Run:
    """A name borne at every dated reference from ``first`` to ``last``."""

    name: str
    first: str
    last: str

    def to_dict(self) -> dict[str, str]:
        return {"name": self.name, "from": self.first, "until": self.last}


def build_glossary(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Sorted by entity ID. ``name`` is the latest save's; ``former_names`` are all earlier ones, dated.

    Names are dated to the save: a save's situation and an interval's events carry names as of that save (the
    interval's closing one), so a rename is dated to its interval. Narrative events are not dated against the saves;
    their names only name an entity no save or interval names. The package is narrated without its saves, so the
    entries carry the dates a chapter needs. A renamed entity has ``since``, the first save of its ``name``, and
    ``former_names``, oldest first, each with the first and last save it was borne at (``from``, ``until``); a name
    borne again later is listed once per run. ``same_name_as`` lists the nations and federations named as a nation
    or federation was at a save both were named at, each with the first such save (``from``): federations are
    usually named after their leading nation, and a leader often takes the federation's name. Such an entity has an
    entry even when every reference names it. ``glossary_for`` in the chapter planner gives each entry as of a
    chapter's closing save.
    """
    dated: dict[str, list[tuple[str, str]]] = {}
    undated: dict[str, str] = {}
    bare: set[str] = set()
    for key, member in document.items():
        chronological = key in ("saves", "intervals") and isinstance(member, list)
        for item in member if chronological else (member,):
            date = item.get("date") if chronological and isinstance(item, Mapping) else None
            for reference in _references(item):
                text, name = reference["ref"], reference.get("name")
                dated.setdefault(text, [])
                if not isinstance(name, str):
                    bare.add(text)
                elif isinstance(date, str):
                    dated[text].append((date, name))
                else:
                    undated.setdefault(text, name)
    runs = {text: _runs(observed) for text, observed in dated.items()}
    shared = _shared(dated)
    entries: list[dict[str, Any]] = []
    for text in sorted(runs, key=_sort_key):
        named = runs[text]
        name = named[-1].name if named else undated.get(text)
        if name is None or (len(named) < 2 and text not in shared and text not in bare):
            continue
        parsed = _entity_id(text)
        entry: dict[str, Any] = {"ref": text, "domain": parsed.domain.value if parsed else text.partition(":")[0]}
        entry["name"] = name
        if len(named) > 1:
            entry["since"] = named[-1].first
            entry["former_names"] = [run.to_dict() for run in named[:-1]]
        if text in shared:
            others = sorted(shared[text].items(), key=lambda item: _sort_key(item[0]))
            entry["same_name_as"] = [{"ref": other, "from": first} for other, first in others]
        entries.append(entry)
    return entries


def _runs(observed: list[tuple[str, str]]) -> list[_Run]:
    runs: list[_Run] = []
    for date, name in sorted(observed, key=lambda item: item[0]):
        if runs and runs[-1].name == name:
            runs[-1] = _Run(name, runs[-1].first, date)
        else:
            runs.append(_Run(name, date, date))
    return runs


def _shared(dated: Mapping[str, list[tuple[str, str]]]) -> dict[str, dict[str, str]]:
    """For each nation or federation, the others named as it was at a save both were named at, with the first."""
    bearers: dict[tuple[str, str], set[str]] = {}
    for text, observed in dated.items():
        parsed = _entity_id(text)
        if parsed is not None and parsed.domain in SHARED_NAME_DOMAINS:
            for date, name in observed:
                bearers.setdefault((date, name), set()).add(text)
    shared: dict[str, dict[str, str]] = {}
    for (date, _), texts in sorted(bearers.items()):
        for text in texts:
            for other in texts - {text}:
                shared.setdefault(text, {}).setdefault(other, date)
    return shared


def _sort_key(text: str) -> tuple[str, int, int, str]:
    parsed = _entity_id(text)
    return parsed.sort_key if parsed is not None else (text, 1, 0, "")


__all__ = ["SHARED_NAME_DOMAINS", "build_glossary"]
