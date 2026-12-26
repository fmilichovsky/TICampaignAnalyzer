"""The package diff: how the ``major`` narrator packages of two measurements differ, as edits grouped into edit
patterns. ``package_diff_report`` writes it as Markdown."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from enum import Enum, StrEnum, auto
from pathlib import Path
from typing import Any, Final, NamedTuple, Protocol

from .declared_kinds import DECLARED_KINDS, changed_kinds
from .package_episodes import Episodes, Kinds, Left, fates, follow, reidentified, with_absorbed

PACKAGE: Final = "major"
"""The ``events`` run compared: the package ``narrate`` builds by default."""
FULL_PACKAGE: Final = "trivial-all"
"""The ``events`` run that lists every event, read only to tell where an event that left the package went and whether
a changed kind has any event."""
UNIT_DEPTH: Final = 2
"""How many lists deep an envelope entry is still a unit of its own: a nation of a save is, a war of that nation is a
field of the nation."""
_IDENTIFIERS: Final = ("id", "key", "ref")
_DATA_KEY: Final = re.compile(r"-?\d+$|\d{4}-\d\d-\d\d|.*:-?\d+")
"""A mapping key that is an ID or a date, not a field name."""


PACKAGE_UNIT: Final = "(package)"
"""The unit of the envelope's fields outside any list of entries, such as the settings."""
CHAPTER_UNIT: Final = "(chapter)"
"""The unit of a chapter's fields outside any list of entries, in ``chapter_diff``."""


WHOLE: Final = "(fields)"
"""Names a unit itself where a field is named: only the order of its fields is edited there."""


class How(StrEnum):
    ADDED = "added"
    REMOVED = "removed"
    CHANGED = "changed"
    REORDERED = "reordered"
    """The same keys or entries in another order; what the order holds has edits of its own."""


class StepKind(Enum):
    NAME = auto()
    """A field name."""
    KEY = auto()
    """A mapping key that is an ID or a date."""
    ENTRY = auto()
    """A list entry, by its identifier or its position."""


class Step(NamedTuple):
    """One step of a path into a package."""

    text: str
    kind: StepKind = StepKind.NAME


Steps = tuple[Step, ...]


@dataclass(frozen=True)
class Unit:
    """Something both sides have, whose fields are edited: a narrative event, or an entry of the envelope."""

    campaign: str
    kind: str
    """The event type, or the path of an envelope entry's list."""
    name: str
    """The event's ID, at head, or the concrete path of an envelope entry."""
    narrative: bool
    size: int = field(compare=False)
    """The characters of both sides as compact JSON, by which a pattern's smallest unit is chosen."""
    was: str | None = None
    """The base ID of a re-identified event: one event under two IDs."""


@dataclass(frozen=True)
class Edit:
    """One field of a unit added, removed or changed."""

    unit: Unit
    field: str
    """The path with every list position, ID and date left open; an envelope field starts at the package."""
    how: How
    path: Steps
    """The steps from the unit to the field; empty for the unit itself, whose fields were reordered."""
    before: Any
    after: Any

    @property
    def sides(self) -> list[tuple[str, Any]]:
        """The values the edit has, each behind the sign of its side in a diff."""
        before = [] if self.how is How.ADDED else [("-", self.before)]
        after = [] if self.how is How.REMOVED else [("+", self.after)]
        return [*before, *after]


@dataclass(frozen=True)
class Pattern:
    """The edits that occur in exactly the same units."""

    fields: tuple[tuple[str, How], ...]
    units: tuple[Unit, ...]
    edits: tuple[Edit, ...]

    @property
    def narrative(self) -> bool:
        return self.units[0].narrative


@dataclass(frozen=True)
class OneSided:
    """A narrative event only one side has."""

    campaign: str
    event: Mapping[str, Any]
    left: Left | None = None
    """Where a base event went; ``None`` for a head event, or when the head's every event is unknown."""


@dataclass
class Compared:
    """What one campaign's comparison found, before any grouping."""

    campaign: str
    base_events: int
    head_events: int
    identical: bool
    """Whether the two packages are the same JSON text, spacing aside."""
    units: list[Unit] = field(default_factory=list)
    edits: list[Edit] = field(default_factory=list)
    only_base: list[OneSided] = field(default_factory=list)
    only_head: list[OneSided] = field(default_factory=list)
    episodes: Episodes = field(default_factory=lambda: Episodes((), ()))

    @property
    def matched_events(self) -> int:
        """The events both sides have, the re-identified ones included."""
        return sum(unit.narrative for unit in self.units)

    @property
    def reidentified_events(self) -> int:
        return sum(unit.was is not None for unit in self.units)


@dataclass(frozen=True)
class Unexercised:
    """A kind added or declared differently whose effect no compared package can show."""

    kind: str
    changed: tuple[str, ...]
    """The fields of the declaration that differ; empty for an added kind."""
    below_package: bool
    """Whether the samples hold events of it, all left out of the package."""


@dataclass(frozen=True)
class PackageDiff:
    base_label: str
    head_label: str
    campaigns: tuple[Compared, ...]
    patterns: tuple[Pattern, ...]
    """Fewest units first, narrative events before the envelope."""
    unexercised: tuple[Unexercised, ...]
    notes: tuple[str, ...]
    """What could not be compared, and why."""
    kinds: Kinds = field(default_factory=dict)
    """The kind declarations the events were paired by."""

    @property
    def identical(self) -> bool:
        return all(campaign.identical for campaign in self.campaigns)


# Comparing two documents


def _same(before: Any, after: Any) -> bool:
    """Equality of two scalars as JSON: ``1``, ``1.0`` and ``true`` all differ."""
    return type(before) is type(after) and bool(before == after)


def _entry_identifier(entries: Sequence[Mapping[str, Any]]) -> Iterator[Callable[[Mapping[str, Any]], Any]]:
    """The ways to identify the entries of a list, best first: an identifier of their own, else that of the entity a
    member names (a nation's row, a role's holder)."""
    for name in _IDENTIFIERS:
        yield lambda entry, name=name: entry.get(name)  # type: ignore[misc]
    for name, member in entries[0].items():
        if isinstance(member, dict) and "ref" in member:
            yield lambda entry, name=name: (entry.get(name) or {}).get("ref")  # type: ignore[misc]


def _identified(before: Sequence[Any], after: Sequence[Any]) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Both lists by the identifier of their entries, or ``None`` when no identifier is unique on both sides."""
    entries = [*before, *after]
    if entries and all(isinstance(entry, str) for entry in entries):
        ways: Iterator[Callable[[Any], Any]] = iter([lambda entry: entry])
    elif entries and all(isinstance(entry, dict) and entry for entry in entries):
        ways = _entry_identifier(entries)
    else:
        return None
    for identify in ways:
        sides = [[identify(entry) for entry in side] for side in (before, after)]
        if all(isinstance(key, (str, int)) for side in sides for key in side) and all(
            len(set(map(str, side))) == len(side) for side in sides
        ):
            keyed_before, keyed_after = (
                {str(key): entry for key, entry in zip(keys, side, strict=True)}
                for keys, side in zip(sides, (before, after), strict=True)
            )
            return keyed_before, keyed_after
    return None


def _text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def spelled(path: Sequence[Step]) -> str:
    """A concrete path as text: ``attributes.regions[region:12].name``."""
    text = ""
    for step in path:
        named = step.kind is StepKind.NAME
        text += f"{'.' if text else ''}{step.text}" if named else f"[{step.text}]"
    return text


def _field(unit: Unit, path: Sequence[Step]) -> str:
    """The path with its entries and data keys left open; an envelope field starts at the package."""
    opened = {StepKind.KEY: ".*", StepKind.ENTRY: "[]"}
    text = "" if unit.narrative or unit.kind in (PACKAGE_UNIT, CHAPTER_UNIT) else unit.kind
    for step in path:
        text += opened.get(step.kind) or f"{'.' if text else ''}{step.text}"
    return text


class Found(Protocol):
    """What a walk adds to."""

    campaign: str
    units: list[Unit]
    edits: list[Edit]


class Walk:
    """Walks one campaign's two packages, or two chapters, collecting the units they share and the edits of each."""

    def __init__(self, found: Found) -> None:
        self.found = found

    def unit(
        self, kind: str, name: str, before: Any, after: Any, *, narrative: bool = False, was: str | None = None
    ) -> Unit:
        unit = Unit(self.found.campaign, kind, name, narrative, len(_text(before)) + len(_text(after)), was)
        self.found.units.append(unit)
        return unit

    def edit(self, unit: Unit, how: How, path: Steps, before: Any, after: Any) -> None:
        field = _field(unit, path) or WHOLE
        self.found.edits.append(Edit(unit, field, how, path, before, after))

    def value(self, unit: Unit, path: Steps, before: Any, after: Any, depth: int) -> None:
        """Compare two values of ``unit``; ``depth`` is how many more lists down an entry is a unit of its own."""
        if isinstance(before, dict) and isinstance(after, dict):
            for key in _either(before, after):
                step = Step(key, StepKind.KEY if _DATA_KEY.match(key) else StepKind.NAME)
                self.member(unit, (*path, step), key, before, after, depth)
            self.order(unit, path, before, after)
        elif isinstance(before, list) and isinstance(after, list):
            keyed = _identified(before, after)
            if keyed is None:
                self.positions(unit, path, before, after)
            else:
                self.entries(unit, path, *keyed, depth)
        elif not _same(before, after):
            self.edit(unit, How.CHANGED, path, before, after)

    def member(
        self, unit: Unit, path: Steps, key: str, before: Mapping[str, Any], after: Mapping[str, Any], depth: int
    ) -> None:
        if key not in after:
            self.edit(unit, How.REMOVED, path, before[key], None)
        elif key not in before:
            self.edit(unit, How.ADDED, path, None, after[key])
        else:
            self.value(unit, path, before[key], after[key], depth)

    def order(self, unit: Unit, path: Steps, before: Mapping[str, Any], after: Mapping[str, Any]) -> None:
        """An edit when the keys both sides have come in another order."""
        orders = [key for key in before if key in after], [key for key in after if key in before]
        if orders[0] != orders[1]:
            self.edit(unit, How.REORDERED, path, *orders)

    def narrative_order(self, unit: Unit, before: Mapping[str, Any], after: Mapping[str, Any]) -> None:
        """An edit of ``unit`` when the narrative events both sides list come in another order."""
        self.order(unit, (Step("narrative"),), before, after)

    def entries(self, unit: Unit, path: Steps, before: Mapping[str, Any], after: Mapping[str, Any], depth: int) -> None:
        """Compare two lists by the identifier of their entries."""
        for key in _either(before, after):
            step = (*path, Step(key, StepKind.ENTRY))
            if depth and isinstance(before.get(key), dict) and isinstance(after.get(key), dict):
                name = spelled(step) if unit.name == PACKAGE_UNIT else f"{unit.name}.{spelled(step)}"
                entry = self.unit(_field(unit, step), name, before[key], after[key])
                self.value(entry, (), before[key], after[key], depth - 1)
            else:
                self.member(unit, step, key, before, after, 0)
        self.order(unit, path, before, after)

    def positions(self, unit: Unit, path: Steps, before: Sequence[Any], after: Sequence[Any]) -> None:
        """Compare entries without an identifier: equal ones match, and a run replaced by one as long is compared
        entry by entry."""
        texts = [[_text(entry) for entry in side] for side in (before, after)]
        for operation, start, end, head_start, head_end in SequenceMatcher(
            None, texts[0], texts[1], False
        ).get_opcodes():
            if operation == "equal":
                continue
            if end - start == head_end - head_start:
                for index, head_index in zip(range(start, end), range(head_start, head_end), strict=True):
                    step = Step(str(index), StepKind.ENTRY)
                    self.value(unit, (*path, step), before[index], after[head_index], 0)
                continue
            for index in range(start, end):
                self.edit(unit, How.REMOVED, (*path, Step(str(index), StepKind.ENTRY)), before[index], None)
            for index in range(head_start, head_end):
                self.edit(unit, How.ADDED, (*path, Step(str(index), StepKind.ENTRY)), None, after[index])


def _either(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[str]:
    """The keys either side has, the base's first."""
    return [*before, *(key for key in after if key not in before)]


def compare_packages(
    campaign: str, base: Mapping[str, Any], head: Mapping[str, Any], kinds: Kinds | None = None
) -> Compared:
    """The units both packages of ``campaign`` have, their edits, the narrative events only one has, and what each
    episode of the base became. ``kinds`` are the kind declarations the events are paired by."""
    kinds = kinds or {}
    old_events, new_events = base.get("narrative") or [], head.get("narrative") or []
    found = Compared(campaign, len(old_events), len(new_events), identical=_text(base) == _text(head))
    walk = Walk(found)
    old, new = ({event["id"]: event for event in events} for events in (old_events, new_events))
    left, added = (
        [event for name, event in side.items() if name not in other] for side, other in ((old, new), (new, old))
    )
    renamed = {before["id"]: after for before, after in reidentified(left, added, kinds)}
    for identifier, event in old.items():
        after = new.get(identifier) or renamed.get(identifier)
        if after is None:
            found.only_base.append(OneSided(campaign, event))
            continue
        was = identifier if identifier in renamed else None
        unit = walk.unit(after["event_type"], after["id"], event, after, narrative=True, was=was)
        walk.value(unit, (), event, after, 0)
    paired = {event["id"] for event in renamed.values()}
    found.only_head.extend(OneSided(campaign, event) for event in added if event["id"] not in paired)
    found.episodes = follow(list(old.values()), list(new.values()), kinds)
    package = walk.unit(PACKAGE_UNIT, PACKAGE_UNIT, None, None)
    # A re-identified event stands where its new dates put it, so only the shared IDs are compared for order.
    walk.narrative_order(package, old, new)
    envelopes = [{**side, "narrative": None} if "narrative" in side else side for side in (base, head)]
    walk.value(package, (), envelopes[0], envelopes[1], UNIT_DEPTH)
    return found


# Grouping


def group_edits(edits: Sequence[Edit]) -> tuple[Pattern, ...]:
    """The edits by edit pattern: fields edited in exactly the same units go together."""
    by_field: dict[tuple[str, How, bool], list[Edit]] = defaultdict(list)
    for edit in edits:
        by_field[edit.field, edit.how, edit.unit.narrative].append(edit)
    by_units: dict[frozenset[Unit], list[tuple[str, How, bool]]] = defaultdict(list)
    for name, members in by_field.items():
        by_units[frozenset(edit.unit for edit in members)].append(name)
    patterns = [
        Pattern(
            fields=tuple(sorted((name, how) for name, how, _ in names)),
            units=tuple(dict.fromkeys(edit.unit for edit in by_field[names[0]])),
            edits=tuple(edit for name in sorted(names) for edit in by_field[name]),
        )
        for names in by_units.values()
    ]
    return tuple(sorted(patterns, key=lambda pattern: (not pattern.narrative, len(pattern.units), pattern.fields)))


def ungrouped(name: str, campaign: str, edits: Sequence[Edit], patterns: Sequence[Pattern]) -> list[str]:
    """What the ``patterns`` lost of the ``edits`` found in ``campaign``, which ``name`` names."""
    problems = []
    grouped = sum(edit.unit.campaign == campaign for pattern in patterns for edit in pattern.edits)
    if len(edits) != grouped:
        problems.append(f"{name}: {len(edits):,} edits were found and the patterns hold {grouped:,}")
    edited = {edit.unit for edit in edits}
    in_patterns = {unit for pattern in patterns for unit in pattern.units if unit.campaign == campaign}
    if edited != in_patterns:
        problems.append(
            f"{name}: {len(edited):,} events and other parts are edited and the patterns name {len(in_patterns):,}"
        )
    return problems


def mismatches(diff: PackageDiff) -> list[str]:
    """Every total that does not match its groups; empty when nothing was lost between comparing and grouping."""
    problems = []
    for campaign in diff.campaigns:
        name = campaign.campaign
        problems += ungrouped(name, name, campaign.edits, diff.patterns)
        for side, total, only in (
            ("base", campaign.base_events, campaign.only_base),
            ("head", campaign.head_events, campaign.only_head),
        ):
            if total != campaign.matched_events + len(only):
                problems.append(
                    f"{name}: {side} has {total:,} narrative events, but {campaign.matched_events:,} were matched "
                    f"and {len(only):,} are only there"
                )
        outcomes = len(campaign.episodes.of_base)
        if outcomes != campaign.base_events:
            problems.append(
                f"{name}: base has {campaign.base_events:,} narrative events, but the episode summaries count "
                f"{outcomes:,}"
            )
        if not campaign.identical and not (campaign.edits or campaign.only_base or campaign.only_head):
            problems.append(f"{name}: the packages differ, but no edit was found")
    return problems


# Reading two measurements


def _read(path: Path) -> dict[str, Any]:
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError(f"{path.name} is not a JSON object")
    return document


def _event_types(package: Mapping[str, Any]) -> set[str]:
    events = list(package.get("narrative") or [])
    for interval in package.get("intervals") or []:
        events += [*(interval.get("events") or []), *(interval.get("inferred") or [])]
    return {event["event_type"] for event in events}


def _has_event(kind: str, types: set[str]) -> bool:
    """Whether an event of ``kind`` is among ``types``; a kind ending in ``*`` covers every type it starts."""
    if kind.endswith("*"):
        return any(event_type.startswith(kind[:-1]) for event_type in types)
    return kind in types


def _without_package(measured: Mapping[str, Any], campaign: str) -> str:
    """Why a side has no package of ``campaign``."""
    if campaign not in measured["campaigns"]:
        return "did not measure it"
    run = measured["campaigns"][campaign]["events"].get(PACKAGE)
    if run is None:
        return f"has no `{PACKAGE}` run"
    return f"has no `{PACKAGE}` package (exit {run['exit']})" if "exit" in run else f"lacks its `{PACKAGE}` package"


def diff_measurements(base: Path, head: Path) -> PackageDiff:
    """The package diff of two output directories of ``benchmark metrics measure``.

    Raises ``OSError``, ``ValueError`` or ``KeyError`` when either is not such a directory.
    """
    sides = (base, head)
    measured = tuple(_read(side / "metrics.json") for side in sides)
    notes = [
        f"The sides were measured with different {what}, so the difference is not only the code's."
        for what, key in (("samples", "samples_sha256"), ("matrices", "matrix_sha256"))
        if measured[0].get(key) != measured[1].get(key)
    ]
    declared = _declared(sides)
    kinds = {kind: declaration for found in declared if found is not None for kind, declaration in found.items()}
    campaigns = []
    types: set[str] = set()
    for name in sorted({*measured[0]["campaigns"], *measured[1]["campaigns"]}):
        paths = [side / "packages" / name / f"{PACKAGE}.json" for side in sides]
        lacking = [
            f"{label} {_without_package(metrics, name)}"
            for label, metrics, path in zip(("base", "head"), measured, paths, strict=True)
            if not path.is_file()
        ]
        packages = [_read(path) for path in paths if path.is_file()]
        types.update(*map(_event_types, packages))
        if lacking:
            notes.append(f"`{name}` is not compared: {' and '.join(lacking)}.")
        else:
            compared = compare_packages(name, packages[0], packages[1], kinds)
            full = [path.with_name(f"{FULL_PACKAGE}.json") for path in paths]
            if compared.only_base and full[1].is_file():
                compared = _with_fates(compared, packages, full, kinds)
            elif compared.only_base:
                notes.append(
                    f"Where the events that left `{name}` went is unknown: head lacks its `{FULL_PACKAGE}` package."
                )
            campaigns.append(compared)
    unexercised, unknown = _unexercised(sides, declared, types)
    return PackageDiff(
        base_label=str(measured[0].get("label", "base")),
        head_label=str(measured[1].get("label", "head")),
        campaigns=tuple(campaigns),
        patterns=group_edits([edit for campaign in campaigns for edit in campaign.edits]),
        unexercised=unexercised,
        notes=(*notes, *unknown),
        kinds=kinds,
    )


def _declared(sides: Sequence[Path]) -> list[dict[str, Any] | None]:
    """Each side's kind declarations, ``None`` where they could not be read when it was measured."""
    paths = [side / DECLARED_KINDS for side in sides]
    return [_read(path) if path.is_file() else None for path in paths]


def _with_fates(
    compared: Compared, packages: Sequence[Mapping[str, Any]], full: Sequence[Path], kinds: Kinds
) -> Compared:
    """``compared`` with where each event that left the package went, read from head's ``full`` package. The base's,
    if any, only adds what the events that left were built from."""
    base = _read(full[0]) if full[0].is_file() else packages[0]
    listed = [event["id"] for event in packages[1]["narrative"]]
    left = [found.event for found in compared.only_base]
    known = {event["id"]: event for package in (packages[0], base) for event in package["narrative"]}
    went = fates(left, list(known.values()), _read(full[1])["narrative"], listed, kinds)
    return replace(
        compared,
        only_base=[replace(found, left=went[found.event["id"]]) for found in compared.only_base],
        episodes=with_absorbed(compared.episodes, went, listed),
    )


def _unexercised(
    sides: Sequence[Path], declared: Sequence[Mapping[str, Any] | None], types: set[str]
) -> tuple[tuple[Unexercised, ...], list[str]]:
    """The kinds added or declared differently with no event among ``types``, and a note when that is unknown."""
    base, head = declared
    if base is None or head is None:
        without = [label for label, found in (("base", base), ("head", head)) if found is None]
        notes = [f"Kinds not exercised by the samples are unknown: {' and '.join(without)} has no `{DECLARED_KINDS}`."]
        if base is None and head is None:
            notes.append(
                f"Without a `{DECLARED_KINDS}`, an event that centers on several holders of one role, such as the "
                "sides of a space campaign, is not re-identified."
            )
        return (), notes
    changed = {kind: fields for kind, fields in changed_kinds(base, head).items() if not _has_event(kind, types)}
    if not changed:
        return (), []
    full = [path for side in sides for path in sorted((side / "packages").glob(f"*/{FULL_PACKAGE}.json"))]
    below: set[str] = set()
    for path in full:
        below |= _event_types(_read(path))
    notes = [] if full else [f"Without a `{FULL_PACKAGE}` package, only events in the `{PACKAGE}` package are known."]
    return tuple(Unexercised(kind, tuple(fields), _has_event(kind, below)) for kind, fields in changed.items()), notes
