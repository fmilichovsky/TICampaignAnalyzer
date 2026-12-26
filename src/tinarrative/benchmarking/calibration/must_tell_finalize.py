"""Finalizing a must-tell list: each judged or candidate-less draft becomes an entry, edited into the file's own
text so its comments and layout survive, and the verdicts the finished entries borrow are named."""

from __future__ import annotations

import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Any

import tomlkit
from tomlkit.items import AoT, Array, Table

from tinarrative.benchmarking.calibration.must_tell import MUST_TELL_FILE, MustTellError, MustTellInputs, parse_list
from tinarrative.benchmarking.calibration.replay import CalibrationTable
from tinarrative.benchmarking.calibration.state import CalibrationState
from tinarrative.benchmarking.calibration.table import Index, Tables
from tinarrative.benchmarking.calibration.views import Request, Sources, document


@dataclass(frozen=True)
class Finalized:
    text: str
    """The finished list."""
    entries_made: int
    """The drafts made entries."""
    borrowed: list[dict[str, Any]]
    """The entries made whose verdict is borrowed: their best candidate is none of the events judged for them. Each
    with its title, verdict, best candidate and the judged ids."""


def list_reader(
    index: Index,
    tables: Tables,
    drafts: Tables | None,
    state: CalibrationState,
    inputs: MustTellInputs,
    campaign: str,
) -> Callable[[str], Mapping[str, Any]]:
    """What ``finalize`` reads: the must-tell view of ``campaign`` at ``state`` for a list's text, the other lists
    and what the match reads besides the table taken from ``inputs``."""

    def read(text: str) -> Mapping[str, Any]:
        listed = replace(inputs, lists={campaign: parse_list(text, campaign)})
        table = CalibrationTable(index, tables, drafts or {})
        request = Request(table, state, ("must-tell",), sources=Sources(must_tell=lambda: listed))
        found: Mapping[str, Any] = document(request)["views"]["must-tell"]["campaigns"][campaign]
        return found

    return read


def finalize(text: str, read: Callable[[str], Mapping[str, Any]]) -> Finalized:
    """``text``, a must-tell list, finalized; ``read`` is the must-tell view of a list's text for its campaign.
    ``MustTellError``, before anything is written, for a draft that makes no entry or a finished list that does not
    read (the entry named)."""
    before = read(text)
    finished = finalize_list(text, before["drafts"])
    try:
        after = read(finished)
    except MustTellError as error:
        raise MustTellError(f"the finished list would not read: {error}") from error
    # Paired by place in the file, not by title: titles need not be unique.
    places = [at for at, item in enumerate(tomllib.loads(text)["entries"]) if "recalled_dates" in item]
    made = [after["entries"][at] for at in places]
    return Finalized(finished, len(made), _borrowed(before["drafts"], made))


def finalize_list(text: str, drafts: Sequence[Mapping[str, Any]]) -> str:
    """``text``, a must-tell list, with every draft made an entry: its printed period as ``period``, a judged draft's
    ``types`` the judged events' types (in place of a theme), and ``recalled_dates`` and ``judged`` dropped.
    ``drafts`` are the list's drafts as the must-tell view reads them, in file order. ``MustTellError``, naming
    them, while a draft is unjudged or names a concern the campaign never had: neither makes an entry."""
    unjudged = [draft["title"] for draft in drafts if draft["status"] == "unjudged"]
    if unjudged:
        raise MustTellError(f"{MUST_TELL_FILE} has unjudged drafts: {', '.join(repr(title) for title in unjudged)}")
    unresolved = [f"{draft['title']!r} ({', '.join(draft['unresolved'])})" for draft in drafts if draft["unresolved"]]
    if unresolved:
        raise MustTellError(
            f"{MUST_TELL_FILE} has drafts with concerns no nation or faction held: {'; '.join(unresolved)}"
        )
    document = tomlkit.parse(text)
    items = document["entries"]
    assert isinstance(items, AoT), "a list the view read has [[entries]]"
    tables = [table for table in items.body if "recalled_dates" in table]
    assert len(tables) == len(drafts), "the view reads one draft per entry with recalled dates"
    for table, draft in zip(tables, drafts, strict=True):
        _finalize(table, draft)
    return tomlkit.dumps(document)


def _finalize(table: Table, draft: Mapping[str, Any]) -> None:
    # The container's own replace and insert keep a key where it stands; tomlkit is pinned to one version for them.
    body = table.value
    body._replace("recalled_dates", "period", _array(date.fromisoformat(day) for day in draft["period"]))
    if draft["status"] == "judged":
        types = _array(sorted({item["type"] for item in draft["candidates"] if item["judged"]}))
        if "types" in table:
            table["types"] = types
        else:
            at = next(number for number, (key, _) in enumerate(body.body) if key is not None and key.key == "concerns")
            body._insert_at(at + 1, "types", types)
        table.pop("theme", None)
    table.pop("judged", None)


def _array(values: Any) -> Array:
    found = tomlkit.array()
    found.extend(values)
    return found


def _borrowed(drafts: Sequence[Mapping[str, Any]], made: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    found = []
    for draft, entry in zip(drafts, made, strict=True):
        judged = [item["id"] for item in draft["candidates"] if item["judged"]]
        if entry["best"] is not None and entry["best"]["id"] not in judged:
            found.append(
                {"title": entry["title"], "verdict": entry["verdict"], "best": entry["best"], "judged": judged}
            )
    return found


def render_finalized(path: str, count: int, borrowed: Sequence[Mapping[str, Any]]) -> list[str]:
    """What finalizing did, as text lines: the drafts made entries, then each borrowed verdict."""
    lines = [f"drafts made entries: {count}, in {path}", f"borrowed verdicts: {len(borrowed) or 'none'}"]
    for item in borrowed:
        best = item["best"]
        judged = ", ".join(item["judged"]) or "none"
        lines.append(
            f"  {item['title']}: {item['verdict']} from {best['id']} {best['label']} - {best['type']}; judged {judged}"
        )
    return lines
