"""Save-carried records: dated logs and cumulative counters the game appends to an entity.

Entries keep serialized order and index, so each is addressable as state type + map ID + field + index.
See ADR-0006.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from dataclasses import fields as dataclass_fields
from enum import StrEnum
from typing import Any

from .entities import EntityRef
from .evidence import SourceLocation, pointer_path
from .values import Observed, Unknown, to_jsonable


class RecordKind(StrEnum):
    """The serialized shape of a record field; decides the entry type and how the diff compares entries."""

    LEDGER = "ledger"
    """``Transactions``: an object label -> list of ``{Resource, Amount, Date}``; ``LedgerEntry``."""
    DESTRUCTION_LOG = "destruction_log"
    """``HabDestructionLog``: a list of ``{HabType, SpaceBody, Date, Destroyer}``; ``DestructionEntry``."""
    NAME_LOG = "name_log"
    """``milestones``: a list of names; ``ItemEntry`` per element."""
    DATED_REFERENCES = "dated_references"
    """A pair map reference -> componentized date of the last update (``knownAlienSites``, ``lostControlPoints``)."""
    REFERENCE_VALUES = "reference_values"
    """A pair map reference -> value (``Kills``, ``factionAssassinations``, ``factionHate``); ``KeyedEntry``."""
    LABEL_VALUES = "label_values"
    """An object label -> value (``numAtrocitiesByCause``, ``armiesLost``, ``objectiveNames``); ``KeyedEntry``."""
    DATED_LABELS = "dated_labels"
    """An object label -> componentized date or null (``boostAccounts``); ``KeyedEntry``."""
    EXECUTIVE_CHANGE = "executive_change"
    """``lastExecutiveChange``: ``{cause, date, newExecutive}``; one ``KeyedEntry`` per member."""
    COUNTER = "counter"
    """A cumulative number; one ``ItemEntry``."""
    DATE = "date"
    """A componentized date or null; one ``ItemEntry``."""
    REFERENCE_LIST = "reference_list"
    """A list of references (``intelSharingFactions``); one ``ItemEntry`` holding the resolved list."""
    LABELLED_REFERENCES = "labelled_references"
    """An object label -> reference or list of references (``globalMilestones``, ``triggeredOncePerTargetEvents``);
    ``KeyedEntry`` whose value is the resolved reference or list."""
    NOTIFICATION_LOG = "notification_log"
    """``notificationSummaryQueue``: a list of dated typed entries (the game's own event log);
    ``NotificationEntry``."""
    NOTIFICATION_PANEL = "notification_panel"
    """``panelSummaryQueue``: an object of category lists holding inline entries or ``$ref`` pointers into the log;
    the decoded categories' inline entries, as ``NotificationEntry`` carrying their category."""
    COMBAT_LOG = "combat_log"
    """``CombatLogs``: a list of ``{Date, Ships, HabFaction, Attacks, winner, WasSurprising}``, one per combat;
    ``CombatEntry``."""


LOG_KINDS = frozenset(
    (
        RecordKind.LEDGER,
        RecordKind.DESTRUCTION_LOG,
        RecordKind.NAME_LOG,
        RecordKind.NOTIFICATION_LOG,
        RecordKind.NOTIFICATION_PANEL,
        RecordKind.COMBAT_LOG,
    )
)
"""Logs: entries are compared as multisets of their ``diff_key``, index aside (most grow by appending; see the
field map)."""
KEYED_KINDS = frozenset(
    (
        RecordKind.DATED_REFERENCES,
        RecordKind.REFERENCE_VALUES,
        RecordKind.LABEL_VALUES,
        RecordKind.DATED_LABELS,
        RecordKind.EXECUTIVE_CHANGE,
        RecordKind.LABELLED_REFERENCES,
    )
)
"""Maps: entries are matched by key, so a changed value is reported against its key."""
SCALAR_KINDS = frozenset((RecordKind.COUNTER, RecordKind.DATE, RecordKind.REFERENCE_LIST))
"""One ``ItemEntry`` whose value is compared like an ordinary field."""
PAIR_MAP_KINDS = frozenset((RecordKind.DATED_REFERENCES, RecordKind.REFERENCE_VALUES))
"""Keyed kinds serialized as a ``Key``/``Value`` array; entries are addressed by index."""


@dataclass(frozen=True)
class LedgerEntry:
    """``Transactions[label][index]``; ``label`` is an opaque cause, mission or hashed label."""

    index: int
    label: str
    resource: Observed
    amount: Observed
    date: Observed


@dataclass(frozen=True)
class DestructionEntry:
    """``HabDestructionLog[index]``; the references are ``EntityRef``, ``None`` or unresolved ``Unknown``."""

    index: int
    hab_type: Observed
    space_body: Observed
    date: Observed
    destroyer: Observed


@dataclass(frozen=True)
class KeyedEntry:
    """One member of a pair map or label map; ``key`` is a label, an ``EntityRef`` or an unresolved ``Unknown``."""

    index: int
    key: Observed
    value: Observed


@dataclass(frozen=True)
class ItemEntry:
    """One element of a plain list, or the single value of a scalar record kind."""

    index: int
    value: Observed


@dataclass(frozen=True)
class NotificationEntry:
    """``notificationSummaryQueue[index]``, or ``panelSummaryQueue[category][index]``: one entry of the game's log.

    ``summary`` is localized free text (campaign content: never logged). ``subject`` is the resolved
    ``gotoGameState`` (``EntityRef``, ``None`` or unresolved ``Unknown``). ``category`` is the panel category, ``None``
    in the summary log.
    """

    index: int
    template: Observed
    date: Observed
    summary: Observed
    outcome: Observed
    subject: Observed
    alien_related: Observed
    news_feed_factions: Observed
    summary_log_factions: Observed
    category: str | None = None


@dataclass(frozen=True)
class CombatEntry:
    """``CombatLogs[index]``: one combat recorded by a faction.

    ``sides`` is the resolved ``Ships`` pair map in serialized order, as
    ``((faction EntityRef, FrozenMap(hull class -> ship count)), ...)``; one unresolvable faction makes it
    ``Unknown``.

    ``designs`` has the same factions in the same order, each with its ships as ``(design dataName, hull class,
    count)`` triples in order of first appearance. It is kept for computation only and never copied into an event
    attribute: design names are player-chosen campaign content. The combat analyzer prices each side from it and
    carries the side masses on the event (``side_dry_mass``), so scoring never reads the entry.
    """

    index: int
    date: Observed
    sides: Observed
    hab_faction: Observed
    winner: Observed
    attacks: Observed
    surprising: Observed
    designs: Observed = None


RecordEntry = LedgerEntry | DestructionEntry | KeyedEntry | ItemEntry | NotificationEntry | CombatEntry
ContentKey = tuple[type[RecordEntry], *tuple[Observed, ...]]
RecordDiffKey = ContentKey | tuple[Observed, Observed, Observed]

_CONTENT_FIELDS: dict[type[RecordEntry], tuple[str, ...]] = {
    entry_type: tuple(item.name for item in dataclass_fields(entry_type) if item.name != "index")
    for entry_type in (LedgerEntry, DestructionEntry, KeyedEntry, ItemEntry, NotificationEntry, CombatEntry)
}


def diff_key(entry: RecordEntry) -> RecordDiffKey:
    """What identifies a log entry across two saves, index aside.

    A notification is identified by template, date and summary only, because the game rewrites
    ``gotoGameState`` of kept entries between saves. Any other entry is identified by its whole content.
    """
    if isinstance(entry, NotificationEntry):
        return (entry.template, entry.date, entry.summary)
    return content_key(entry)


def content_key(entry: RecordEntry) -> ContentKey:
    """The entry's type and every field but ``index``: two entries with the same content are the same record.

    A plain tuple, because log diffs build one per entry and a copied frozen dataclass costs several times more.
    """
    return (type(entry), *(getattr(entry, name) for name in _CONTENT_FIELDS[type(entry)]))


_COMPUTATION_ONLY = frozenset({"designs"})
"""Entry members kept for computation, never serialized: the JSON output (and so the events JSON and the narrator
package) is the same with or without them."""


def entry_to_dict(entry: RecordEntry) -> dict[str, Any]:
    return {
        item.name: to_jsonable(getattr(entry, item.name))
        for item in dataclass_fields(entry)
        if item.name not in _COMPUTATION_ONLY
    }


@dataclass(frozen=True)
class RecordSet:
    """Every record of one kind carried by one entity's serialized field.

    ``entries`` is ``Unknown`` when the field is absent (``missing``) or has an undocumented shape
    (``unparseable``, raw attached), never an empty tuple.
    """

    owner: EntityRef
    field: str
    kind: RecordKind
    location: SourceLocation
    entries: tuple[RecordEntry, ...] | Unknown = Unknown()
    skipped_entries: int = 0

    @property
    def sort_key(self) -> tuple[tuple[str, int, int, str], str]:
        return (self.owner.entity_id.sort_key, self.field)

    def entry_location(self, entry: RecordEntry) -> SourceLocation:
        """Provenance of one entry: state type, map ID and the pointer into the serialized field."""
        base = self.location.path or ""
        if isinstance(entry, LedgerEntry):
            path = pointer_path(base, entry.label, entry.index)
        elif isinstance(entry, NotificationEntry) and entry.category is not None:
            path = pointer_path(base, entry.category, entry.index)
        elif self.kind in SCALAR_KINDS:
            path = base
        elif isinstance(entry, KeyedEntry) and self.kind not in PAIR_MAP_KINDS and isinstance(entry.key, str):
            path = pointer_path(base, entry.key)
        else:
            path = pointer_path(base, entry.index)
        return SourceLocation(self.location.save_id, self.location.state_type, self.location.map_id, path)

    def to_dict(self) -> dict[str, Any]:
        entries: Any
        if isinstance(self.entries, Unknown):
            entries = to_jsonable(self.entries)
        else:
            entries = [entry_to_dict(entry) for entry in self.entries]
        return {
            "owner": str(self.owner.entity_id),
            "state_type": self.owner.state_type,
            "field": self.field,
            "kind": self.kind.value,
            "location": self.location.to_dict(),
            "entries": entries,
            "skipped_entries": self.skipped_entries,
        }


def record_counts(records: Iterable[RecordSet]) -> tuple[int, int]:
    """``(known sets, entries)``: sets whose entries are known, and all entries represented by those sets."""
    sets = 0
    entries = 0
    for record in records:
        if not isinstance(record.entries, Unknown):
            sets += 1
            entries += len(record.entries) + record.skipped_entries
    return sets, entries
