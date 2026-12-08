"""Decode save-carried records (``RECORD_FIELDS``) into one ``RecordSet`` per entity and field.

A problem inside one element stays inside that entry, so the rest of the log remains evidence. Nothing read
from a record is logged: record contents are campaign content.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from ..identity import STATE_PREFIX
from ..log import fields as log_fields
from ..log import get_logger
from ..model.entities import EntityRef
from ..model.evidence import SourceLocation, pointer_path
from ..model.ledger import ALLOWED_LEDGER_LABELS
from ..model.records import (
    CombatEntry,
    DestructionEntry,
    ItemEntry,
    KeyedEntry,
    LedgerEntry,
    NotificationEntry,
    RecordEntry,
    RecordKind,
    RecordSet,
    record_counts,
)
from ..model.snapshot import EntityState
from ..model.values import FrozenMap, Observed, Unknown, UnknownReason, freeze
from .containers import StateEntry, decode_pair_map, entry_path
from .dates import iso_date
from .fields import (
    NOTIFICATION_PANEL_DECODED,
    NOTIFICATION_PANEL_SKIPPED,
    RECORD_ENTRY_MEMBERS,
    RECORD_FIELDS,
    RECORD_MEMBER_TARGETS,
    RecordField,
    entry_member_name,
)
from .references import ExpectedDomains, ReferenceIndex
from .unknowns import PAIR_MAP, UnknownCollector, check_reference

logger = get_logger(__name__)

OBJECT = "object"
ARRAY = "array"
ARRAY_OF_OBJECTS = "array_of_objects"
"""``field_shape`` details for a record field, or a list element inside one, of the wrong JSON type."""

REF_MEMBER = "$ref"
"""The only member of a JSON.NET pointer to an object serialized elsewhere."""

Entries = tuple[RecordEntry, ...] | Unknown


@dataclass
class _Context:
    """One record field of one entity being decoded; counts problems for the debug aggregate."""

    state_type: str
    field: str
    index: ReferenceIndex
    collector: UnknownCollector
    unparseable_dates: int = 0
    unresolved_references: int = 0
    shape_findings: int = 0

    def unparseable(self, expected: str, raw: Any) -> Unknown:
        self.collector.field_shape(self.state_type, self.field, expected, raw)
        self.shape_findings += 1
        return Unknown(UnknownReason.UNPARSEABLE, freeze(raw))

    def date(self, raw: Any) -> Observed:
        value = iso_date(raw, self.state_type, self.field, self.collector)
        if isinstance(value, Unknown):
            self.unparseable_dates += 1
        return value

    def reference(self, raw: Any, expected: ExpectedDomains, name: str) -> Observed:
        check_reference(self.state_type, name, raw, expected, False, self.index, self.collector)
        value = self.index.resolve(raw, expected)
        if isinstance(value, Unknown):
            self.unresolved_references += 1
        return value

    def member(self, item: dict[str, Any], name: str) -> Observed:
        return freeze(item[name]) if name in item else Unknown()

    def member_date(self, item: dict[str, Any], name: str) -> Observed:
        return self.date(item[name]) if name in item else Unknown()

    def member_reference(self, item: dict[str, Any], name: str) -> Observed:
        if name not in item:
            return Unknown()
        qualified = f"{self.field}.{name}"
        return self.reference(item[name], RECORD_MEMBER_TARGETS[qualified], qualified)

    def member_references(self, item: dict[str, Any], name: str) -> Observed:
        if name not in item:
            return Unknown()
        qualified = f"{self.field}.{name}"
        targets = RECORD_MEMBER_TARGETS[qualified]
        check_reference(self.state_type, qualified, item[name], targets, True, self.index, self.collector)
        value = self.index.resolve_list(item[name], targets)
        if isinstance(value, Unknown):
            self.unresolved_references += 1
        return value


def _ledger(raw: Any, ctx: _Context) -> tuple[Entries, int]:
    if not isinstance(raw, dict):
        return ctx.unparseable(OBJECT, raw), 0
    entries: list[RecordEntry] = []
    skipped = 0
    for label in sorted(raw):
        items = raw[label]
        if not isinstance(items, list):
            ctx.collector.field_shape(ctx.state_type, ctx.field, ARRAY, items)
            ctx.shape_findings += 1
            continue
        if label not in ALLOWED_LEDGER_LABELS:
            skipped += len(items)
            continue
        for position, item in enumerate(items):
            if not isinstance(item, dict):
                bad = ctx.unparseable(ARRAY_OF_OBJECTS, item)
                entries.append(LedgerEntry(position, str(label), bad, bad, bad))
                continue
            entries.append(
                LedgerEntry(
                    position,
                    str(label),
                    ctx.member(item, "Resource"),
                    ctx.member(item, "Amount"),
                    ctx.member_date(item, "Date"),
                )
            )
    return tuple(entries), skipped


def _destruction_log(raw: Any, ctx: _Context) -> Entries:
    if not isinstance(raw, list):
        return ctx.unparseable(ARRAY, raw)
    entries: list[RecordEntry] = []
    for position, item in enumerate(raw):
        if not isinstance(item, dict):
            bad = ctx.unparseable(ARRAY_OF_OBJECTS, item)
            entries.append(DestructionEntry(position, bad, bad, bad, bad))
            continue
        entries.append(
            DestructionEntry(
                position,
                ctx.member(item, "HabType"),
                ctx.member_reference(item, "SpaceBody"),
                ctx.member_date(item, "Date"),
                ctx.member_reference(item, "Destroyer"),
            )
        )
    return tuple(entries)


def _name_log(raw: Any, ctx: _Context) -> Entries:
    if not isinstance(raw, list):
        return ctx.unparseable(ARRAY, raw)
    return tuple(ItemEntry(position, freeze(item)) for position, item in enumerate(raw))


def _pair_map(raw: Any, spec: RecordField, ctx: _Context) -> Entries:
    pairs = decode_pair_map(raw)
    if pairs is None:
        return ctx.unparseable(PAIR_MAP, raw)
    targets = spec.targets if spec.targets is not None else frozenset()
    dated = spec.kind is RecordKind.DATED_REFERENCES
    return tuple(
        KeyedEntry(position, ctx.reference(key, targets, ctx.field), ctx.date(value) if dated else freeze(value))
        for position, (key, value) in enumerate(pairs)
    )


def _label_map(raw: Any, spec: RecordField, ctx: _Context) -> Entries:
    if not isinstance(raw, dict):
        return ctx.unparseable(OBJECT, raw)
    dated = spec.kind is RecordKind.DATED_LABELS
    return tuple(
        KeyedEntry(position, str(label), ctx.date(value) if dated else freeze(value))
        for position, (label, value) in enumerate(raw.items())
    )


def _executive_change(raw: Any, ctx: _Context) -> Entries:
    if not isinstance(raw, dict):
        return ctx.unparseable(OBJECT, raw)
    return (
        KeyedEntry(0, "cause", ctx.member(raw, "cause")),
        KeyedEntry(1, "date", ctx.member_date(raw, "date")),
        KeyedEntry(2, "newExecutive", ctx.member_reference(raw, "newExecutive")),
    )


def _reference_list(raw: Any, spec: RecordField, ctx: _Context) -> Entries:
    targets = spec.targets if spec.targets is not None else frozenset()
    check_reference(ctx.state_type, ctx.field, raw, targets, True, ctx.index, ctx.collector)
    value = ctx.index.resolve_list(raw, targets)
    if isinstance(value, Unknown):
        ctx.unresolved_references += 1
    return (ItemEntry(0, value),)


def _labelled_references(raw: Any, spec: RecordField, ctx: _Context) -> Entries:
    """An object label -> one reference or a list of references."""
    if not isinstance(raw, dict):
        return ctx.unparseable(OBJECT, raw)
    targets = spec.targets if spec.targets is not None else frozenset()
    entries: list[RecordEntry] = []
    for position, (label, value) in enumerate(raw.items()):
        if isinstance(value, list):
            check_reference(ctx.state_type, ctx.field, value, targets, True, ctx.index, ctx.collector)
            resolved = ctx.index.resolve_list(value, targets)
            if isinstance(resolved, Unknown):
                ctx.unresolved_references += 1
        else:
            resolved = ctx.reference(value, targets, ctx.field)
        entries.append(KeyedEntry(position, str(label), resolved))
    return tuple(entries)


def _notification_log(raw: Any, ctx: _Context) -> Entries:
    """A member outside ``RECORD_ENTRY_MEMBERS`` is reported as ``Field[].member``; ``itemSummary`` is never logged."""
    if not isinstance(raw, list):
        return ctx.unparseable(ARRAY, raw)
    return tuple(_notification_entry(position, item, None, ctx) for position, item in enumerate(raw))


def _notification_panel(raw: Any, ctx: _Context) -> Entries:
    """The inline entries of the decoded categories; a ``$ref`` pointer names an entry decoded elsewhere."""
    if not isinstance(raw, dict):
        return ctx.unparseable(OBJECT, raw)
    entries: list[RecordEntry] = []
    for category, items in raw.items():
        if category in NOTIFICATION_PANEL_SKIPPED:
            continue
        if category not in NOTIFICATION_PANEL_DECODED:
            ctx.collector.field(ctx.state_type, f"{ctx.field}.{category}", items)
            continue
        if not isinstance(items, list):
            ctx.collector.field_shape(ctx.state_type, f"{ctx.field}.{category}", ARRAY, items)
            ctx.shape_findings += 1
            continue
        for position, item in enumerate(items):
            if isinstance(item, dict) and set(item) == {REF_MEMBER}:
                continue
            entries.append(_notification_entry(position, item, str(category), ctx))
    return tuple(entries)


def _notification_entry(position: int, item: Any, category: str | None, ctx: _Context) -> NotificationEntry:
    if not isinstance(item, dict):
        bad = ctx.unparseable(ARRAY_OF_OBJECTS, item)
        return NotificationEntry(position, bad, bad, bad, bad, bad, bad, bad, bad, category)
    known = RECORD_ENTRY_MEMBERS.get(ctx.state_type, {}).get(ctx.field, frozenset())
    for name, value in item.items():
        if name not in known:
            ctx.collector.field(ctx.state_type, entry_member_name(ctx.field, str(name)), value)
    return NotificationEntry(
        position,
        template=ctx.member(item, "templateName"),
        date=ctx.member_date(item, "dateTime"),
        summary=ctx.member(item, "itemSummary"),
        outcome=ctx.member(item, "outcome"),
        subject=ctx.member_reference(item, "gotoGameState"),
        alien_related=ctx.member(item, "alienRelated"),
        news_feed_factions=ctx.member_references(item, "newsFeedFactions"),
        summary_log_factions=ctx.member_references(item, "summaryLogFactions"),
        category=category,
    )


def _combat_log(raw: Any, ctx: _Context) -> Entries:
    """A member outside ``RECORD_ENTRY_MEMBERS`` is reported as ``Field[].member``."""
    if not isinstance(raw, list):
        return ctx.unparseable(ARRAY, raw)
    known = RECORD_ENTRY_MEMBERS.get(ctx.state_type, {}).get(ctx.field, frozenset())
    entries: list[RecordEntry] = []
    for position, item in enumerate(raw):
        if not isinstance(item, dict):
            bad = ctx.unparseable(ARRAY_OF_OBJECTS, item)
            entries.append(CombatEntry(position, bad, bad, bad, bad, bad, bad, bad))
            continue
        for name, value in item.items():
            if name not in known:
                ctx.collector.field(ctx.state_type, entry_member_name(ctx.field, str(name)), value)
        sides, designs = _combat_sides(item, ctx)
        entries.append(
            CombatEntry(
                position,
                date=ctx.member_date(item, "Date"),
                sides=sides,
                hab_faction=ctx.member_reference(item, "HabFaction"),
                winner=ctx.member_reference(item, "winner"),
                attacks=ctx.member(item, "Attacks"),
                surprising=ctx.member(item, "WasSurprising"),
                designs=designs,
            )
        )
    return tuple(entries)


def _combat_sides(item: dict[str, Any], ctx: _Context) -> tuple[Observed, Observed]:
    """``Ships`` (pair map faction -> list of ``{Item1, Item2}``) as ``(sides, designs)``.

    ``sides`` is faction -> hull class counts. ``designs`` is faction -> ``(design, hull class, count)`` triples,
    kept for computation only (``CombatEntry``); a missing ``Item1`` is an empty design. One unresolvable faction makes
    both unknown, with only the faction keys as the raw value of the first.
    """
    if "Ships" not in item:
        return Unknown(), Unknown()
    raw = item["Ships"]
    pairs = decode_pair_map(raw)
    if pairs is None:
        bad = ctx.unparseable(PAIR_MAP, raw)
        return bad, bad
    name = f"{ctx.field}.Ships"
    sides: list[tuple[EntityRef, FrozenMap]] = []
    designs: list[tuple[EntityRef, tuple[tuple[str, str, int], ...]]] = []
    unresolved = False
    for key, ships in pairs:
        if not isinstance(ships, list) or not all(isinstance(ship, dict) and "Item2" in ship for ship in ships):
            bad = ctx.unparseable(ARRAY_OF_OBJECTS, ships)
            return bad, bad
        faction = ctx.reference(key, RECORD_MEMBER_TARGETS[name], name)
        if not isinstance(faction, EntityRef):
            unresolved = True
            continue
        hulls = Counter(str(ship["Item2"]) for ship in ships)
        sides.append((faction, FrozenMap(tuple(hulls.items()))))
        counts = Counter((str(ship.get("Item1", "")), str(ship["Item2"])) for ship in ships)
        designs.append((faction, tuple((design, hull, count) for (design, hull), count in counts.items())))
    if unresolved:
        unknown = Unknown(UnknownReason.UNRESOLVED_REFERENCE, freeze([key for key, _ in pairs]))
        return unknown, unknown
    return tuple(sides), tuple(designs)


def _entries(spec: RecordField, raw: Any, ctx: _Context) -> Entries:
    kind = spec.kind
    if kind is RecordKind.LEDGER:
        return _ledger(raw, ctx)[0]
    if kind is RecordKind.DESTRUCTION_LOG:
        return _destruction_log(raw, ctx)
    if kind is RecordKind.NAME_LOG:
        return _name_log(raw, ctx)
    if kind in (RecordKind.DATED_REFERENCES, RecordKind.REFERENCE_VALUES):
        return _pair_map(raw, spec, ctx)
    if kind in (RecordKind.LABEL_VALUES, RecordKind.DATED_LABELS):
        return _label_map(raw, spec, ctx)
    if kind is RecordKind.EXECUTIVE_CHANGE:
        return _executive_change(raw, ctx)
    if kind is RecordKind.LABELLED_REFERENCES:
        return _labelled_references(raw, spec, ctx)
    if kind is RecordKind.NOTIFICATION_LOG:
        return _notification_log(raw, ctx)
    if kind is RecordKind.NOTIFICATION_PANEL:
        return _notification_panel(raw, ctx)
    if kind is RecordKind.COMBAT_LOG:
        return _combat_log(raw, ctx)
    if kind is RecordKind.COUNTER:
        return (ItemEntry(0, freeze(raw)),)
    if kind is RecordKind.DATE:
        return (ItemEntry(0, ctx.date(raw)),)
    return _reference_list(raw, spec, ctx)


@dataclass
class _Totals:
    sets: int = 0
    missing: int = 0
    unparseable_dates: int = 0
    unresolved_references: int = 0
    shape_findings: int = 0
    skipped_entries: int = 0
    kinds: dict[str, int] = field(default_factory=dict)


def decode_records(
    short_type: str,
    entries: tuple[StateEntry, ...],
    states: tuple[EntityState, ...],
    index: ReferenceIndex,
    source: str,
    collector: UnknownCollector,
) -> tuple[RecordSet, ...]:
    """One ``RecordSet`` per entity and record field of ``short_type``; ``states`` pair with ``entries``."""
    specs = RECORD_FIELDS.get(short_type)
    if not specs:
        return ()
    records: list[RecordSet] = []
    totals = _Totals()
    for entry, state in zip(entries, states, strict=True):
        base = entry_path(STATE_PREFIX + short_type, entry.index)
        for name, spec in specs.items():
            location = SourceLocation(source, short_type, entry.map_id, pointer_path(base, name))
            records.append(_record_set(spec, name, entry.value, state.ref, location, index, collector, totals))
    known_sets, known_entries = record_counts(records)
    logger.debug(
        "records normalized %s",
        log_fields(
            state_type=short_type,
            fields=len(specs),
            entities=len(entries),
            sets=totals.sets,
            known_sets=known_sets,
            missing=totals.missing,
            entries=known_entries,
            skipped_entries=totals.skipped_entries,
            unparseable_dates=totals.unparseable_dates,
            unresolved_references=totals.unresolved_references,
            shape_findings=totals.shape_findings,
        ),
    )
    return tuple(records)


def _record_set(
    spec: RecordField,
    name: str,
    value: dict[str, Any],
    owner: EntityRef,
    location: SourceLocation,
    index: ReferenceIndex,
    collector: UnknownCollector,
    totals: _Totals,
) -> RecordSet:
    totals.sets += 1
    if name not in value:
        totals.missing += 1
        return RecordSet(owner, name, spec.kind, location)
    ctx = _Context(owner.state_type or "", name, index, collector)
    skipped_entries = 0
    if spec.kind is RecordKind.LEDGER:
        entries, skipped_entries = _ledger(value[name], ctx)
        totals.skipped_entries += skipped_entries
    else:
        entries = _entries(spec, value[name], ctx)
    totals.unparseable_dates += ctx.unparseable_dates
    totals.unresolved_references += ctx.unresolved_references
    totals.shape_findings += ctx.shape_findings
    return RecordSet(owner, name, spec.kind, location, entries, skipped_entries)
