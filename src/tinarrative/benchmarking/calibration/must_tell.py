"""Must-tell lists, read from ``benchmarks/samples/<campaign>/must-tell.toml`` at report time and never cached, and
the ``must-tell`` view matching them to the narrator package; evaluation tooling only. The format is in
``benchmarks/README.md``, what the view prints on the command page (``benchmark calibrate report``)."""

from __future__ import annotations

import bisect
import json
import re
import tomllib
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Final

from tinarrative.benchmarking.calibration.concerns import (
    Resolved,
    centers_on,
    concerns_match,
    links,
    mentions,
    places_held,
    roles_given,
)
from tinarrative.benchmarking.calibration.counting import gain_owners
from tinarrative.benchmarking.calibration.replay import CalibrationTable, CampaignResult, Replay
from tinarrative.benchmarking.calibration.report_settings import REPORT_SETTINGS, ReportSettings
from tinarrative.benchmarking.calibration.state import LEVELS
from tinarrative.benchmarking.calibration.table import (
    Index,
    ReplayError,
)
from tinarrative.benchmarking.calibration.themes import THEMES_PATH, ThemesError, load_themes
from tinarrative.benchmarking.manifest import MANIFEST
from tinarrative.kinds.registry import KINDS
from tinarrative.model.events import ROLE_ORDER

MUST_TELL_FILE: Final = "must-tell.toml"
THEMES_FILE: Final = THEMES_PATH.name
"""The themes file, beside the samples directory."""
SOURCES: Final = ("recalled", "added", "pending")
FLOORS: Final = ("major", "campaign_defining")
"""The levels a floor may name: a top-level event is at major or above."""
VERDICTS: Final = ("stated", "low", "member", "buried", "missing")
"""The verdicts, best first."""
_TIER_CLASSES: Final = {"member": "member", "cited only": "buried", "explained": "buried", "below": "missing"}
"""The verdict a candidate in each tier but top-level gives."""
BALANCE_VERDICTS: Final = {
    "stated": "stated",
    "low": "low",
    "member": "member",
    "buried": "missing",
    "missing": "missing",
}
"""Where the balance line counts each verdict: a buried entry counts as missing (ADR-0035), keeping its label."""
FACTION_NAMES: Final = {
    "AlienCouncil": "the Aliens",
    "AppeaseCouncil": "the Protectorate",
    "CooperateCouncil": "the Academy",
    "DestroyCouncil": "Humanity First",
    "EscapeCouncil": "Project Exodus",
    "ExploitCouncil": "the Initiative",
    "ResistCouncil": "the Resistance",
    "SubmitCouncil": "the Servants",
}
"""The name the game gives each faction, by the template a sample profile records as the player's."""
_ENTRY_KEYS: Final = frozenset(
    {
        "title",
        "period",
        "recalled_dates",
        "judged",
        "concerns",
        "series",
        "where",
        "floor",
        "source",
        "note",
        "types",
        "theme",
        "known_gap",
    }
)
_ISSUE: Final = re.compile(r"https://github\.com/[^/\s]+/[^/\s]+/issues/[1-9][0-9]*")
"""A known gap's link: an issue on GitHub."""
DRAFT_FLAGS: Final = ("no candidate", "unresolved name", "far from recalled")
"""The flags a draft entry may carry, in the order they print."""
FAR_DAYS: Final = 365
"""How far a draft's period may lie from its recalled dates before it is flagged."""
WORLD: Final = "the world"
"""How the text names what an entry with no concerns is about."""
ROLES: Final = tuple(role.value for role in ROLE_ORDER)
"""The role names a concern or a part may name: the events' own, one vocabulary for every event type."""


class MustTellError(ReplayError):
    """A must-tell list that does not follow its format or does not resolve against its campaign's table."""


@dataclass(frozen=True)
class Concern:
    """A nation, faction or federation an entry names, as a concern or a part of its series, by name, and the role
    it must hold in a stating event (``None`` for any)."""

    name: str
    role: str | None = None


@dataclass(frozen=True)
class Entry:
    """One episode the campaign's history has to contain."""

    title: str
    period: tuple[str, str]
    """The first and last save the episode spans in the data, as ISO dates."""
    concerns: tuple[Concern, ...]
    """Nations, factions and federations every stating event links."""
    floor: str
    source: str
    note: str
    types: tuple[str, ...] = ()
    theme: str | None = None
    known_gap: str | None = None
    """The link to the issue that will make the episode tellable: the package cannot tell it yet."""
    series: tuple[Concern, ...] = ()
    """The parts the episode must be told with one at a time, each with every concern; none for an entry told
    whole."""
    where: tuple[str, ...] = ()
    """The places the episode happened at, by name: every stating event holds one, and each is held by one."""


@dataclass(frozen=True)
class Draft:
    """An entry being drafted: recalled dates in place of a period, and the candidates the agent judged to state it
    (``None`` before it judged any)."""

    title: str
    recalled: tuple[str, str]
    """The first and last recalled date, as ISO dates; any day, not a save."""
    concerns: tuple[Concern, ...]
    floor: str
    source: str
    note: str
    types: tuple[str, ...] = ()
    theme: str | None = None
    known_gap: str | None = None
    series: tuple[Concern, ...] = ()
    where: tuple[str, ...] = ()
    judged: tuple[str, ...] | None = None
    """Each an event id or an event's exact label, resolved among the draft's candidates."""


@dataclass(frozen=True)
class MustTellList:
    campaign: str
    cutoff: str
    """The save past which unlisted episodes are unknown, not missing, as an ISO date."""
    entries: tuple[Entry, ...]
    drafts: tuple[Draft, ...] = ()


@dataclass(frozen=True)
class MustTellInputs:
    """What the view reads besides the table: each campaign's list (``None`` for none), the event types of every
    theme an entry names, each campaign's player faction by name (``None`` when the profile names none), and the
    themes of each event type the themes file lists."""

    lists: Mapping[str, MustTellList | None]
    theme_types: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    players: Mapping[str, str | None] = field(default_factory=dict)
    type_themes: Mapping[str, tuple[str, ...]] = field(default_factory=dict)


# --- The file -----------------------------------------------------------------------------------------------------


def parse_list(text: str, campaign: str) -> MustTellList:
    """The list of ``campaign`` from the text of its file; ``MustTellError`` naming the entry for any departure from
    the format. Dates and names are checked against the table by the view."""
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise MustTellError(f"{campaign}/{MUST_TELL_FILE}: {error}") from error
    where = f"{campaign}/{MUST_TELL_FILE}"
    _reject_unknown(document, {"cutoff", "entries"}, where)
    if "cutoff" not in document:
        raise MustTellError(f"{where} declares no cutoff save")
    cutoff = _date(document["cutoff"], f"{where}: cutoff")
    items = document.get("entries")
    if not isinstance(items, list) or not items:
        raise MustTellError(f"{where} lists no [[entries]]")
    found = [_entry(item, f"{where}: entry {number}") for number, item in enumerate(items, 1)]
    entries = tuple(item for item in found if isinstance(item, Entry))
    drafts = tuple(item for item in found if isinstance(item, Draft))
    return MustTellList(campaign, cutoff, entries, drafts)


def _entry(item: Any, where: str) -> Entry | Draft:
    """An entry with a period, or a draft with recalled dates (one date, or the first and last)."""
    if not isinstance(item, dict):
        raise MustTellError(f"{where} is not a table")
    title = item.get("title")
    if not isinstance(title, str) or not title.strip():
        raise MustTellError(f"{where} needs a title")
    where = f"{where} {title!r}"
    _reject_unknown(item, _ENTRY_KEYS, where)
    if "period" in item and "recalled_dates" in item:
        raise MustTellError(f"{where}: give a period or recalled_dates, not both")
    if "period" not in item and "recalled_dates" not in item:
        raise MustTellError(f"{where} needs a period or recalled_dates")
    if "period" in item and "judged" in item:
        raise MustTellError(f"{where}: judged belongs to a draft, beside recalled_dates")
    if "period" in item:
        span = _span(item["period"], "period", f"{where}: period must be [first save, last save]", where)
    else:
        recalled = item["recalled_dates"]
        span = _span(
            recalled if isinstance(recalled, list) else [recalled, recalled],
            "recalled_dates",
            f"{where}: recalled_dates must be a date or [first date, last date]",
            where,
        )
    concerns = _concerns(item.get("concerns"), "concerns", where)
    series = _concerns(item.get("series", []), "series", where)
    if "series" in item and not concerns:
        raise MustTellError(f"{where}: a series needs a concern to tell each part with")
    if "series" in item and len(series) < 2:
        raise MustTellError(f"{where}: a series needs at least two parts")
    places = item.get("where", [])
    if (
        not isinstance(places, list)
        or not all(isinstance(value, str) and value.strip() for value in places)
        or ("where" in item and not places)
    ):
        raise MustTellError(f"{where}: where must be a list of place names")
    floor = item.get("floor", "major")
    if floor not in FLOORS:
        raise MustTellError(f"{where}: floor {floor!r} is not one of {', '.join(FLOORS)}")
    source = item.get("source")
    if source not in SOURCES:
        raise MustTellError(f"{where}: source {source!r} is not one of {', '.join(SOURCES)}")
    note = item.get("note")
    if not isinstance(note, str) or not note.strip():
        raise MustTellError(f"{where} needs a note")
    types = item.get("types", [])
    if not isinstance(types, list) or not all(isinstance(value, str) for value in types):
        raise MustTellError(f"{where}: types must be a list of event types")
    if unknown := sorted(set(types) - set(KINDS)):
        raise MustTellError(f"{where}: types names undeclared event types: {', '.join(unknown)}")
    theme = item.get("theme")
    if theme is not None and (not isinstance(theme, str) or not theme.strip()):
        raise MustTellError(f"{where}: theme must be a theme's name")
    if theme is not None and types:
        raise MustTellError(f"{where}: narrow by types or by a theme, not both")
    known_gap = item.get("known_gap")
    if known_gap is not None and (not isinstance(known_gap, str) or not _ISSUE.fullmatch(known_gap)):
        raise MustTellError(f"{where}: known_gap must link the issue that will make it tellable ({known_gap!r})")
    if known_gap is not None and (types or theme is not None):
        # The kind that would tell it does not exist yet: any type named, or a theme's, would match something else.
        raise MustTellError(f"{where}: a known gap names no types, nor a theme's")
    if known_gap is not None and item.get("judged"):
        raise MustTellError(f"{where}: a known gap has no judged candidates")
    if not concerns and not types and theme is None and known_gap is None:
        # An entry about the whole world, such as a global technology, names no one: only its types select it. A known
        # gap selects nothing, so it needs neither.
        raise MustTellError(f"{where}: concerns must name a nation or faction, or be empty beside types or a theme")
    shared = {
        "title": title.strip(),
        "concerns": concerns,
        "series": series,
        "where": tuple(value.strip() for value in places),
        "floor": floor,
        "source": source,
        "note": note.strip(),
        "types": tuple(types),
        "theme": theme,
        "known_gap": known_gap,
    }
    if "period" in item:
        return Entry(period=span, **shared)
    judged = item.get("judged")
    if judged is not None and (not isinstance(judged, list) or not all(isinstance(value, str) for value in judged)):
        raise MustTellError(f"{where}: judged must be a list of event ids or labels")
    return Draft(recalled=span, judged=None if judged is None else tuple(judged), **shared)


def _concerns(value: Any, key: str, where: str) -> tuple[Concern, ...]:
    """The concerns or the parts under ``key``: each a name, or a table of a name and the role it must hold."""
    shape = f"{where}: {key} must be a list of nation, faction and federation names, each a name or {{ name, role }}"
    if not isinstance(value, list):
        raise MustTellError(shape)
    found = []
    for item in value:
        if isinstance(item, str) and item.strip():
            found.append(Concern(item.strip()))
            continue
        if not isinstance(item, dict) or set(item) != {"name", "role"}:
            raise MustTellError(shape)
        name, role = item["name"], item["role"]
        if not isinstance(name, str) or not name.strip():
            raise MustTellError(shape)
        if role not in ROLES:
            raise MustTellError(f"{where}: {key} names {name!r} in role {role!r}, not one of {', '.join(ROLES)}")
        found.append(Concern(name.strip(), role))
    return tuple(found)


def _span(value: Any, key: str, shape: str, where: str) -> tuple[str, str]:
    if not isinstance(value, list) or len(value) != 2:
        raise MustTellError(shape)
    first, last = (_date(item, f"{where}: {key}") for item in value)
    if first > last:
        raise MustTellError(f"{where}: {key} starts after it ends ({first} > {last})")
    return first, last


def _date(value: Any, where: str) -> str:
    if isinstance(value, date):
        return value.isoformat()[:10]
    if isinstance(value, str):
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            pass
    raise MustTellError(f"{where}: {value!r} is not a save date (YYYY-MM-DD)")


def _reject_unknown(table: Mapping[str, Any], allowed: Iterable[str], where: str) -> None:
    if unknown := sorted(set(table) - set(allowed)):
        raise MustTellError(f"{where} has unknown keys: {', '.join(unknown)}")


def load_inputs(samples: Path, campaigns: Sequence[str]) -> MustTellInputs:
    """The lists of ``campaigns`` under ``samples``, read afresh, with the themes their entries name (from
    ``themes.toml`` beside ``samples``) and each campaign's player faction from its profile. ``MustTellError`` for an
    invalid list, an unknown theme, or a list on a ``prefix_of`` campaign, which is never reviewed."""
    manifest = json.loads((samples / MANIFEST).read_text(encoding="utf-8"))["campaigns"]
    for name, entry in manifest.items():
        if entry.get("prefix_of") and (samples / name / MUST_TELL_FILE).exists():
            raise MustTellError(f"{name}/{MUST_TELL_FILE}: {name} is a prefix_of {entry['prefix_of']} and has no list")
    lists: dict[str, MustTellList | None] = {}
    for name in campaigns:
        path = samples / name / MUST_TELL_FILE
        lists[name] = parse_list(path.read_text(encoding="utf-8"), name) if path.exists() else None
    named = {
        (found.campaign, title, theme)
        for found in lists.values()
        if found is not None
        for title, theme in [(item.title, item.theme) for item in found.entries]
        + [(item.title, item.theme) for item in found.drafts]
        if theme is not None
    }
    theme_types: dict[str, tuple[str, ...]] = {}
    themes: dict[str, tuple[str, ...]] = {}
    themes_path = samples.parent / THEMES_FILE
    if named or themes_path.exists():
        try:
            themes = {theme.name: theme.event_types for theme in load_themes(themes_path).themes}
        except (OSError, ThemesError) as error:
            raise MustTellError(f"cannot read the themes the must-tell views name: {error}") from error
    if named:
        for campaign, title, theme in sorted(named, key=lambda item: (item[0], item[1], item[2] or "")):
            if theme not in themes:
                raise MustTellError(
                    f"{campaign}/{MUST_TELL_FILE}: entry {title!r} names theme {theme!r}, not in {THEMES_FILE}"
                )
            theme_types[str(theme)] = themes[str(theme)]
    players = {
        name: FACTION_NAMES.get(str((manifest.get(name, {}).get("profile") or {}).get("player_faction")))
        for name in campaigns
    }
    type_themes: dict[str, list[str]] = {}
    for theme_name, event_types in themes.items():
        for event_type in event_types:
            type_themes.setdefault(event_type, []).append(theme_name)
    return MustTellInputs(
        lists=lists,
        theme_types=theme_types,
        players=players,
        type_themes={event_type: tuple(found) for event_type, found in type_themes.items()},
    )


# --- The resolver -------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Held:
    """A name an entity held, from its first to its last save showing it (ISO dates)."""

    entity: str
    name: str
    first: str
    last: str


def name_key(name: str) -> str:
    """How names compare: case-insensitive, a leading "the" ignored (``Resistance`` is ``the Resistance``)."""
    key = " ".join(name.casefold().split())
    return key[4:] if key.startswith("the ") else key


class CampaignNames:
    """Names to entity ids over one campaign's time, through renames: the one resolver of the must-tell tooling."""

    def __init__(self, held: Iterable[Held], what: str = "nation or faction") -> None:
        self._what = what
        """What the names stand for, as an unknown one's error says it."""
        self.held = tuple(sorted(held, key=lambda item: (item.entity, item.first, item.name)))
        self._by_key: dict[str, list[Held]] = {}
        self._by_entity: dict[str, list[Held]] = {}
        for item in self.held:
            self._by_key.setdefault(name_key(item.name), []).append(item)
            self._by_entity.setdefault(item.entity, []).append(item)

    @classmethod
    def of(cls, rows: Iterable[Mapping[str, Any]], history: Mapping[str, Sequence[Mapping[str, str]]]) -> CampaignNames:
        """The names of a campaign's ``rows`` and its ``name_history`` (the index's ``names`` of the campaign). A
        renamed entity's names come from the history; any other's single name spans the rows that show it."""
        held = [
            Held(entity, item["name"], item["first"][:10], item["last"][:10])
            for entity, names in history.items()
            for item in names
        ]
        spans: dict[tuple[str, str], tuple[str, str]] = {}
        for row in rows:
            span = row_span(row)
            if span is None:
                continue
            for ref in row["entities"]:
                if ref["name"] is None or ref["id"] in history:
                    continue
                key = (ref["id"], ref["name"])
                first, last = spans.get(key, span)
                spans[key] = (min(first, span[0]), max(last, span[1]))
        held.extend(Held(entity, name, first, last) for (entity, name), (first, last) in spans.items())
        return cls(held)

    def places(self, rows: Iterable[Mapping[str, Any]]) -> CampaignNames:
        """The names of the entities ``rows`` hold in a place role alone: what an entry's places resolve by."""
        entities = {entity for row in rows for entity in places_held(row)}
        return CampaignNames((item for item in self.held if item.entity in entities), "place of an event")

    def resolve(self, name: str, first: str, last: str) -> tuple[str, ...]:
        """The entities ``name`` stands for from ``first`` to ``last`` (ISO dates): those holding it then, else those
        that held it at another time and hold any name then (a rename). ``MustTellError`` when none does."""
        held = self._by_key.get(name_key(name), [])
        if not held:
            raise MustTellError(f"no {self._what} is ever named {name!r}")
        within = {item.entity for item in held if item.first <= last and item.last >= first}
        if within:
            return tuple(sorted(within))
        renamed = {
            item.entity
            for item in held
            if any(other.first <= last and other.last >= first for other in self._by_entity[item.entity])
        }
        if renamed:
            return tuple(sorted(renamed))
        entities = ", ".join(sorted({item.entity for item in held}))
        raise MustTellError(f"{name!r} names {entities}, which holds no name from {first} to {last}")

    def display_name(self, entity: str) -> str | None:
        """The name ``entity`` held last, or ``None`` when no row or history shows one."""
        held = self._by_entity.get(entity)
        return max(held, key=lambda item: (item.last, item.first)).name if held else None

    def lookup(self, name: str) -> list[tuple[str, bool]]:
        """The entities that ever held ``name`` as ``resolve`` reads it (exact), and those that held a name containing
        it (not exact: ``resolve`` would not find them by it) only when none held it exactly, by id."""
        key = name_key(name)
        exact = {item.entity for item in self._by_key.get(key, [])}
        partial = set() if exact else {item.entity for item in self.held if key in name_key(item.name)}
        return sorted([(entity, True) for entity in exact] + [(entity, False) for entity in partial])

    def names_of(self, entity: str) -> tuple[Held, ...]:
        """Every name ``entity`` held, first held first."""
        return tuple(sorted(self._by_entity.get(entity, []), key=lambda item: (item.first, item.name)))

    def renamed(self) -> tuple[str, ...]:
        """The entities that held more than one name, by id."""
        return tuple(sorted(entity for entity, held in self._by_entity.items() if len({h.name for h in held}) > 1))


def row_span(row: Mapping[str, Any]) -> tuple[str, str] | None:
    """The first and last date of a row's intervals (ISO dates), ``None`` for a row without interval dates."""
    if not row["intervals"]:
        return None
    return (
        min(interval["start"] for interval in row["intervals"])[:10],
        max(interval["end"] for interval in row["intervals"])[:10],
    )


def event_date(row: Mapping[str, Any]) -> str | None:
    """The date an event is at, for an ``@date`` marker: its own, else its start, else its last interval's end."""
    found = row["date"] or row["start"] or (row["intervals"][-1]["end"] if row["intervals"] else None)
    return None if found is None else str(found)[:10]


def widen(span: tuple[str, str], settings: ReportSettings) -> tuple[str, str]:
    """``span`` (ISO dates) widened by the span margin on each side."""
    return shift_months(span[0], -settings.span_margin_months), shift_months(span[1], settings.span_margin_months)


def meets(span: tuple[str, str] | None, window: tuple[str, str]) -> bool:
    """Whether ``span`` overlaps ``window``; never for a row without dates."""
    return span is not None and span[0] <= window[1] and span[1] >= window[0]


def straddles(span: tuple[str, str] | None, window: tuple[str, str]) -> bool:
    """Whether ``span`` starts before ``window`` and ends after it; never for a row without dates."""
    return span is not None and span[0] < window[0] and span[1] > window[1]


def shift_months(day: str, months: int) -> str:
    """``day`` (an ISO date) moved by ``months``, its day of month clamped to the target month."""
    moment = date.fromisoformat(day)
    total = moment.year * 12 + moment.month - 1 + months
    year, month = divmod(total, 12)
    for clamped in range(moment.day, 0, -1):
        try:
            return date(year, month + 1, clamped).isoformat()
        except ValueError:
            continue
    raise AssertionError("unreachable: day 1 exists in every month")


# --- The view -----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Matched:
    """A resolved entry: its concerns, the parts of its series and its places, each as entity ids, its window and its
    type filter."""

    entry: Entry
    concerns: tuple[Resolved, ...]
    window: tuple[str, str]
    types: frozenset[str] | None
    parts: tuple[Resolved, ...] = ()
    places: tuple[Resolved, ...] = ()

    @property
    def ids(self) -> frozenset[str]:
        """The entities of the concerns, not of the parts: the crowd and the balance read these."""
        return frozenset(entity for concern in self.concerns for entity in concern.ids)

    @property
    def groups(self) -> tuple[tuple[Resolved, ...], ...]:
        """What one statement must hold to state the entry: its concerns, with each part in turn for a series."""
        return _groups(self.concerns, self.parts, series=bool(self.entry.series))


def _holds_place(row: Mapping[str, Any], places: Sequence[Resolved]) -> bool:
    """Whether a row holds any of ``places`` in a place role; always, with none to hold."""
    return not places or not {entity for place in places for entity in place.ids}.isdisjoint(places_held(row))


def _groups(
    concerns: Sequence[Resolved], parts: Sequence[Resolved], *, series: bool
) -> tuple[tuple[Resolved, ...], ...]:
    if not series:
        return (tuple(concerns),)
    return tuple((*concerns, part) for part in parts)


@dataclass(frozen=True)
class MustTellReading:
    """The must-tell view's document and the blind-spots view's, read in one pass over the lists."""

    view: dict[str, Any]
    blind_spots: dict[str, Any]


def must_tell_view(
    table: CalibrationTable,
    result: Replay,
    baseline: Replay,
    campaigns: Sequence[str],
    inputs: MustTellInputs,
    tiers: Mapping[str, tuple[Sequence[tuple[str, str] | None], Sequence[tuple[str, str] | None]]],
    settings: ReportSettings = REPORT_SETTINGS,
) -> dict[str, Any]:
    """The view's document: per campaign, each entry's verdict, candidates, fragmentation and crowd at the replayed
    state, its verdict and fragmentation at the code's, each draft's candidates and period, and the balance and ratio
    lines; ``{"list": False}`` for a campaign without a list. ``tiers`` is each campaign's ``row_tiers`` at the
    replayed and at the code's state."""
    return must_tell_reading(table, result, baseline, campaigns, inputs, tiers, settings).view


def must_tell_reading(
    table: CalibrationTable,
    result: Replay,
    baseline: Replay,
    campaigns: Sequence[str],
    inputs: MustTellInputs,
    tiers: Mapping[str, tuple[Sequence[tuple[str, str] | None], Sequence[tuple[str, str] | None]]],
    settings: ReportSettings = REPORT_SETTINGS,
) -> MustTellReading:
    """``must_tell_view``'s document, and the blind spots: per campaign with a list, the top-level events at the
    replayed state that match no entry nor a draft's judged candidate, over the whole campaign, those starting past
    the cut-off apart, campaign-defining first."""
    found: dict[str, Any] = {}
    blind: dict[str, Any] = {}
    for name in campaigns:
        chosen = inputs.lists.get(name)
        if chosen is None:
            found[name] = blind[name] = {"list": False}
            continue
        found[name], blind[name] = _campaign(
            table.index,
            table.rows[name],
            (result["campaigns"][name], baseline["campaigns"][name]),
            chosen,
            inputs,
            tiers[name],
            settings,
        )
    return MustTellReading(
        view={
            "settings": {"span_margin_months": settings.span_margin_months},
            "campaigns": found,
        },
        blind_spots={"campaigns": blind},
    )


@dataclass(frozen=True)
class _State:
    """One state's reading of a campaign: each row's level and tier, scores, and the top-level events reaching each
    row through citations."""

    placed: Mapping[str, tuple[str, str]]
    scores: Mapping[str, int]
    reachers: Mapping[str, frozenset[str]]
    owners: Mapping[str, str]

    @property
    def top(self) -> frozenset[str]:
        return frozenset(identifier for identifier, (_, tier) in self.placed.items() if tier == "top-level")


def _state(
    rows: Sequence[Mapping[str, Any]], campaign: CampaignResult, tiers: Sequence[tuple[str, str] | None]
) -> _State:
    placed = {row["id"]: tier for row, tier in zip(rows, tiers, strict=True) if tier is not None}
    cited = {row["id"]: row["cited"] for row in rows}
    reachers: dict[str, set[str]] = {}
    for top in (identifier for identifier, (_, tier) in placed.items() if tier == "top-level"):
        seen: set[str] = set()
        pending = list(cited[top])
        while pending:
            identifier = pending.pop()
            if identifier in seen:
                continue
            seen.add(identifier)
            reachers.setdefault(identifier, set()).add(top)
            pending.extend(cited.get(identifier, ()))
    return _State(
        placed=placed,
        owners=gain_owners(
            rows, {key for key, (_, tier) in placed.items() if tier in {"member", "top-level", "cited only"}}
        ),
        scores={event["id"]: event["score"] for event in campaign["events"]},
        reachers={identifier: frozenset(found) for identifier, found in reachers.items()},
    )


def _campaign(
    index: Index,
    rows: Sequence[Mapping[str, Any]],
    results: tuple[CampaignResult, CampaignResult],
    chosen: MustTellList,
    inputs: MustTellInputs,
    tiers: tuple[Sequence[tuple[str, str] | None], Sequence[tuple[str, str] | None]],
    settings: ReportSettings,
) -> tuple[dict[str, Any], dict[str, Any]]:
    name = chosen.campaign
    names = CampaignNames.of(rows, index["names"].get(name, {}))
    saves = sorted({interval[edge][:10] for row in rows for interval in row["intervals"] for edge in ("start", "end")})
    _check_save(saves, chosen.cutoff, f"{name}/{MUST_TELL_FILE}: cutoff")
    narrative = [row for row in rows if row["tier"] == "narrative" and row_span(row) is not None]
    place_names = names.places(narrative)
    matched = [_match(chosen, entry, names, place_names, saves, inputs, settings) for entry in chosen.entries]
    by_id = {row["id"]: row for row in rows}
    spans = {row["id"]: row_span(row) for row in narrative}
    concerning = {row["id"]: centers_on(row) for row in narrative}
    # Per entry, per group (its concerns, with each part in turn for a series), the candidates and the central ones;
    # each holds one of the entry's places, if it names any.
    grouped = [
        [
            [
                row["id"]
                for row in narrative
                if meets(spans[row["id"]], item.window)
                and (item.types is None or row["type"] in item.types)
                and concerns_match(row, group)
                and _holds_place(row, item.places)
            ]
            # A known gap is a placeholder no event can tell yet: it matches none.
            if item.entry.known_gap is None
            else []
            for group in item.groups
        ]
        for item in matched
    ]
    centrals = [
        [_central(concerning, group, ids) for group, ids in zip(item.groups, found, strict=True)]
        for item, found in zip(matched, grouped, strict=True)
    ]
    candidates = [list(dict.fromkeys(identifier for ids in found for identifier in ids)) for found in grouped]
    # Per entry, per place, the candidates holding it: a place is needed once, not once per part of a series.
    located = [
        [[identifier for identifier in ids if _holds_place(by_id[identifier], (place,))] for place in item.places]
        for item, ids in zip(matched, candidates, strict=True)
    ]
    now, then = (_state(rows, result, found) for result, found in zip(results, tiers, strict=True))
    parts_now = [
        [_read(now, item.entry.floor, ids, central) for ids, central in zip(found, own, strict=True)]
        for item, found, own in zip(matched, grouped, centrals, strict=True)
    ]
    parts_then = [
        [_read(then, item.entry.floor, ids, central) for ids, central in zip(found, own, strict=True)]
        for item, found, own in zip(matched, grouped, centrals, strict=True)
    ]
    places_now, places_then = (
        [
            [_read(state, item.entry.floor, ids, frozenset().union(*own)) for ids in found]
            for item, found, own in zip(matched, located, centrals, strict=True)
        ]
        for state in (now, then)
    )
    read = [
        _weakest(now, item.entry.floor, ids, frozenset().union(*own), [*found, *at])
        for item, ids, own, found, at in zip(matched, candidates, centrals, parts_now, places_now, strict=True)
    ]
    coded = [
        _weakest(then, item.entry.floor, ids, frozenset().union(*own), [*found, *at])
        for item, ids, own, found, at in zip(matched, candidates, centrals, parts_then, places_then, strict=True)
    ]
    context = _Context(narrative, spans, by_id, saves, now, concerning)
    drafts = [_draft(chosen, draft, names, place_names, context, inputs, settings) for draft in chosen.drafts]
    judged = [item["id"] for draft in drafts for item in draft["candidates"] if item["judged"]]
    listed = {identifier for ids in candidates for identifier in ids}
    listed.update(judged)
    listed.update(identifier for reading in read for identifier in reading.fragments)
    # A top-level event built from a candidate (the group keeping a matched member) holds the entry: no crowd.
    listed.update(
        reacher
        for identifier in (*(identifier for ids in candidates for identifier in ids), *judged)
        for reacher in now.reachers.get(identifier, ())
    )
    # The events in the package, whatever their tier: where a hint looks for an event linking in other roles.
    placed = frozenset(row["id"] for row in narrative if row["id"] in now.placed)
    entries = []
    for item, ids, reading, code, by_part, by_part_code, by_place, by_place_code in zip(
        matched, candidates, read, coded, parts_now, parts_then, places_now, places_then, strict=True
    ):
        entry = item.entry
        gap = entry.known_gap is not None
        hints = [
            _hints(group, item, part.verdict, by_id, now, concerning, placed) if not gap else (None, None)
            for group, part in zip(item.groups, by_part, strict=True)
        ]
        misplaced = (
            _misplaced(item, by_part, by_id, now, concerning, placed)
            if not gap and reading.verdict == "missing"
            else None
        )
        crowd = sorted(
            (
                identifier
                for identifier in now.top - listed
                if not gap
                and concerning.get(identifier, frozenset()) & item.ids
                and meets(spans[identifier], item.window)
                and _starts_by(spans[identifier], chosen.cutoff)
            ),
            key=lambda identifier: (-now.scores[identifier], identifier),
        )
        shared = reading.fragments - {now.owners.get(key, key) for key in ids}
        entries.append(
            {
                "title": entry.title,
                "source": entry.source,
                "floor": entry.floor,
                "period": list(entry.period),
                "window": list(item.window),
                "concerns": [_resolved(concern) for concern in item.concerns],
                "series": [
                    {
                        **_resolved(resolved),
                        "verdict": part.verdict,
                        "code_verdict": part_code.verdict,
                        "best": None if part.best is None else _event(by_id, now, part.best, reading.marked),
                        "unlinked": unlinked,
                        "misroled": misroled,
                    }
                    for resolved, part, part_code, (unlinked, misroled) in zip(
                        item.parts, by_part, by_part_code, hints, strict=True
                    )
                ]
                if entry.series
                else [],
                "where": [
                    {
                        "name": place.name,
                        "ids": list(place.ids),
                        "verdict": at.verdict,
                        "code_verdict": at_code.verdict,
                        "best": None if at.best is None else _event(by_id, now, at.best, reading.marked),
                    }
                    for place, at, at_code in zip(item.places, by_place, by_place_code, strict=True)
                ],
                "types": None if item.types is None else sorted(item.types),
                "theme": entry.theme,
                "note": entry.note,
                "known_gap": entry.known_gap,
                "verdict": reading.verdict,
                "code_verdict": code.verdict,
                "best": None if reading.best is None else _event(by_id, now, reading.best, reading.marked),
                "fragmentation": {
                    "replay": len(reading.fragments),
                    "code": len(code.fragments),
                    "shared": len(shared),
                },
                "candidates": [_event(by_id, now, identifier, reading.marked) for identifier in reading.ranked],
                "shared": [
                    _event(by_id, now, identifier, reading.fragments)
                    for identifier in sorted(
                        shared,
                        key=lambda identifier: (-now.scores[identifier], identifier),
                    )
                ],
                "crowd": [_event(by_id, now, identifier) for identifier in crowd],
                # A series carries its hints by part.
                "unlinked": None if entry.series else hints[0][0],
                "misroled": None if entry.series else hints[0][1],
                "misplaced": misplaced,
                # No event links every concern, yet some share one: the entry may be what is wrong.
                "no_candidate_hint": not ids and bool(crowd) and misplaced is None,
            }
        )
    unmatched = sorted(
        (identifier for identifier in now.top - listed),
        key=lambda identifier: (
            -LEVELS.index(now.placed[identifier][0]),
            (spans.get(identifier) or ("", ""))[0],
            identifier,
        ),
    )
    blind: dict[str, Any] = {"list": True, "cutoff": chosen.cutoff, "within": [], "past": []}
    for identifier in unmatched:
        block = "within" if _starts_by(spans.get(identifier), chosen.cutoff) else "past"
        blind[block].append(_spot(by_id[identifier], now, concerning, inputs))
    return {
        "list": True,
        "cutoff": chosen.cutoff,
        "entries": entries,
        "drafts": drafts,
        "balance": _balance(chosen, matched, entries, names, saves, inputs.players.get(name)),
        "ratio": {
            "events": {
                "replay": sum(1 for identifier in now.top if _starts_by(spans.get(identifier), chosen.cutoff)),
                "code": sum(1 for identifier in then.top if _starts_by(spans.get(identifier), chosen.cutoff)),
            },
            "entries": len(entries),
        },
    }, blind


def _hints(
    group: Sequence[Resolved],
    item: _Matched,
    verdict: str,
    rows: Mapping[str, Mapping[str, Any]],
    state: _State,
    concerning: Mapping[str, frozenset[str]],
    placed: frozenset[str],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Why a missing entry, or a missing part of a series, has no candidate: the top-level event that mentions every
    concern in separate statements, and the event in the package, of any tier, that links them in other roles;
    neither when it is not missing."""
    if verdict != "missing":
        return None, None
    return (
        _unlinked(group, item, rows, state, concerning),
        _misroled(group, item, rows, state, concerning, placed),
    )


def _hinted(
    item: _Matched,
    group: Sequence[Resolved],
    rows: Mapping[str, Mapping[str, Any]],
    state: _State,
    concerning: Mapping[str, frozenset[str]],
    test: Callable[[Mapping[str, Any]], bool],
    pool: frozenset[str],
) -> str | None:
    """The best event of ``pool`` of an entry's types within its window that passes ``test``, ranked as candidates
    are; ``None`` when none does."""
    found = sorted(
        identifier
        for identifier in pool
        if meets(row_span(rows[identifier]), item.window)
        and (item.types is None or rows[identifier]["type"] in item.types)
        and test(rows[identifier])
    )
    if not found:
        return None
    return _read(state, item.entry.floor, found, _central(concerning, group, found)).best


def _unlinked(
    group: Sequence[Resolved],
    item: _Matched,
    rows: Mapping[str, Mapping[str, Any]],
    state: _State,
    concerning: Mapping[str, frozenset[str]],
) -> dict[str, Any] | None:
    """Why a missing entry with several concerns has no candidate when its parties sit in separate statements: the
    best event that mentions every concern but links them in no statement, with the concerns' names; ``None`` when
    no event does."""
    if len(group) < 2:
        return None
    best = _hinted(
        item,
        group,
        rows,
        state,
        concerning,
        lambda row: (
            all(mentions(row) & set(concern.ids) for concern in group)
            and not links(row, [concern.ids for concern in group])
        ),
        state.top,
    )
    if best is None:
        return None
    return {"event": _event(rows, state, best), "concerns": [concern.name for concern in group]}


def _misroled(
    group: Sequence[Resolved],
    item: _Matched,
    rows: Mapping[str, Mapping[str, Any]],
    state: _State,
    concerning: Mapping[str, frozenset[str]],
    placed: frozenset[str],
) -> dict[str, Any] | None:
    """Why a missing entry that names a role has no candidate when an event links its concerns in other roles: the
    best such event, with each concern that names a role, that role and the roles the event gives it; ``None`` when
    no event does."""
    if all(concern.role is None for concern in group):
        return None
    ids = [concern.ids for concern in group]
    best = _hinted(
        item,
        group,
        rows,
        state,
        concerning,
        lambda row: links(row, ids) and not concerns_match(row, group),
        placed,
    )
    if best is None:
        return None
    given = roles_given(rows[best], group)
    return {
        "event": _event(rows, state, best),
        "roles": [
            {"name": concern.name, "role": concern.role, "given": list(roles)}
            for concern, roles in zip(group, given, strict=True)
            if concern.role is not None
        ],
    }


def _misplaced(
    item: _Matched,
    parts: Sequence[_Reading],
    rows: Mapping[str, Mapping[str, Any]],
    state: _State,
    concerning: Mapping[str, frozenset[str]],
    placed: frozenset[str],
) -> dict[str, Any] | None:
    """Why a missing entry that names places falls short when an event fits its concerns elsewhere: the best such event,
    with the names of the places it does hold; ``None`` when no event does. A series with missing parts looks among
    the events of those."""
    if not item.places:
        return None

    def elsewhere(group: Sequence[Resolved]) -> str | None:
        return _hinted(
            item,
            group,
            rows,
            state,
            concerning,
            lambda row: concerns_match(row, group) and not _holds_place(row, item.places),
            placed,
        )

    lacking = [group for group, part in zip(item.groups, parts, strict=True) if part.verdict == "missing"]
    found = [best for group in lacking or item.groups if (best := elsewhere(group)) is not None]
    if not found:
        return None
    best = _read(state, item.entry.floor, found, frozenset(found)).ranked[0]
    named = {ref["id"]: ref["name"] or ref["id"] for ref in rows[best]["entities"]}
    return {
        "event": _event(rows, state, best),
        "places": [named.get(entity, entity) for entity in places_held(rows[best])],
    }


def _resolved(concern: Resolved) -> dict[str, Any]:
    return {"name": concern.name, "role": concern.role, "ids": list(concern.ids)}


def _central(
    concerning: Mapping[str, frozenset[str]], concerns: Sequence[Resolved], candidates: Sequence[str]
) -> frozenset[str]:
    """The candidates that center on every concern, which rank first within a verdict; every candidate of an entry
    about the whole world."""
    return frozenset(
        identifier
        for identifier in candidates
        if all(concerning.get(identifier, frozenset()) & set(concern.ids) for concern in concerns)
    )


def _spot(
    row: Mapping[str, Any], state: _State, concerning: Mapping[str, frozenset[str]], inputs: MustTellInputs
) -> dict[str, Any]:
    """A blind spot: the event, its themes and the names of what it centers on by the role rule."""
    concerns: list[str] = []
    for ref in row["entities"]:
        named = ref["name"] or ref["id"]
        if ref["id"] in concerning.get(row["id"], frozenset()) and named not in concerns:
            concerns.append(named)
    return {
        **_event({row["id"]: row}, state, row["id"]),
        "themes": list(inputs.type_themes.get(row["type"], ())),
        "concerns": concerns,
    }


def _starts_by(span: tuple[str, str] | None, cutoff: str) -> bool:
    return span is not None and span[0] <= cutoff


def _check_save(saves: Sequence[str], day: str, where: str) -> None:
    if day in saves:
        return
    position = bisect.bisect(saves, day)
    nearest = [saves[at] for at in (position - 1, position) if 0 <= at < len(saves)]
    raise MustTellError(f"{where} {day} is no save of the campaign; the nearest: {', '.join(nearest)}")


def _match(
    chosen: MustTellList,
    entry: Entry,
    names: CampaignNames,
    place_names: CampaignNames,
    saves: Sequence[str],
    inputs: MustTellInputs,
    settings: ReportSettings,
) -> _Matched:
    where = f"{chosen.campaign}/{MUST_TELL_FILE}: entry {entry.title!r}"
    for day in entry.period:
        _check_save(saves, day, f"{where}: period")
    window = widen(entry.period, settings)
    try:
        concerns, parts = (
            tuple(Resolved(concern.name, names.resolve(concern.name, *window), concern.role) for concern in named)
            for named in (entry.concerns, entry.series)
        )
        places = tuple(Resolved(name, place_names.resolve(name, *window)) for name in entry.where)
    except MustTellError as error:
        raise MustTellError(f"{where}: {error}") from error
    return _Matched(entry, concerns, window, _types(entry.types, entry.theme, inputs), parts, places)


def _types(types: tuple[str, ...], theme: str | None, inputs: MustTellInputs) -> frozenset[str] | None:
    """The event types an entry narrows its candidates to; ``None`` for every type."""
    if types:
        return frozenset(types)
    if theme is not None:
        return frozenset(inputs.theme_types[theme])
    return None


@dataclass(frozen=True)
class _Context:
    """What matching a draft reads of its campaign: the dated narrative rows, their spans, every row by id, the
    saves, the replayed state, and what each narrative row centers on by the role rule."""

    narrative: Sequence[Mapping[str, Any]]
    spans: Mapping[str, tuple[str, str] | None]
    rows: Mapping[str, Mapping[str, Any]]
    saves: Sequence[str]
    state: _State
    concerning: Mapping[str, frozenset[str]]


def _snap(saves: Sequence[str], first: str, last: str) -> tuple[str, str]:
    """``first`` to ``last`` (ISO dates) snapped outward to the saves: the last save by ``first`` and the first save
    from ``last``, else the campaign's first or last save."""
    before = bisect.bisect_right(saves, first) - 1
    after = bisect.bisect_left(saves, last)
    return saves[max(before, 0)], saves[min(after, len(saves) - 1)]


def _shown(row: Mapping[str, Any]) -> tuple[str, str]:
    """The first and last save showing an event: the ends of its first and last interval (ISO dates)."""
    ends = [interval["end"][:10] for interval in row["intervals"]]
    return min(ends), max(ends)


def _draft(
    chosen: MustTellList,
    draft: Draft,
    names: CampaignNames,
    place_names: CampaignNames,
    context: _Context,
    inputs: MustTellInputs,
    settings: ReportSettings,
) -> dict[str, Any]:
    """A draft read against the package: its candidates within the recalled dates widened by the draft window and
    snapped outward to the saves, matched on the concerns and places that resolve, and the period the judged ones
    span; with none judged (or no candidate), the recalled dates snapped outward, flagged."""
    where = f"{chosen.campaign}/{MUST_TELL_FILE}: entry {draft.title!r}"
    first, last = draft.recalled
    window = _snap(
        context.saves,
        shift_months(first, -settings.draft_window_months),
        shift_months(last, settings.draft_window_months),
    )
    unresolved: list[str] = []
    unresolved_places: list[str] = []

    def resolve(named: Sequence[Concern], by: CampaignNames, strays: list[str]) -> list[Resolved]:
        found = []
        for concern in named:
            try:
                found.append(Resolved(concern.name, by.resolve(concern.name, *window), concern.role))
            except MustTellError:
                strays.append(concern.name)
        return found

    concerns, parts = (resolve(named, names, unresolved) for named in (draft.concerns, draft.series))
    places = resolve([Concern(name) for name in draft.where], place_names, unresolved_places)
    types = _types(draft.types, draft.theme, inputs)
    groups = _groups(concerns, parts, series=bool(draft.series))
    candidates = list(
        dict.fromkeys(
            row["id"]
            for group in groups
            for row in context.narrative
            if draft.known_gap is None
            and (concerns or not draft.concerns)
            and (places or not draft.where)
            and meets(context.spans[row["id"]], window)
            and (types is None or row["type"] in types)
            and concerns_match(row, group)
            and _holds_place(row, places)
        )
    )
    central = frozenset().union(*(_central(context.concerning, group, candidates) for group in groups))
    ranked = _read(context.state, draft.floor, candidates, central).ranked
    chosen_ids = None if draft.judged is None else _judged_ids(where, draft.judged, ranked, context.rows)
    flags: set[str] = set()
    period: tuple[str, str] | None
    if chosen_ids:
        status = "judged"
        shown = [_shown(context.rows[identifier]) for identifier in chosen_ids]
        period = min(span[0] for span in shown), max(span[1] for span in shown)
    elif chosen_ids is None and ranked:
        status, period = "unjudged", None
    else:
        status, period = "no candidate", _snap(context.saves, first, last)
        flags.add("no candidate")
    if unresolved or unresolved_places:
        flags.add("unresolved name")
    if period is not None and _gap_days(period, draft.recalled) > FAR_DAYS:
        flags.add("far from recalled")
    judged = frozenset(chosen_ids or ())
    return {
        "title": draft.title,
        "source": draft.source,
        "floor": draft.floor,
        "recalled": list(draft.recalled),
        "window": list(window),
        "concerns": [_resolved(concern) for concern in concerns],
        "series": [_resolved(part) for part in parts],
        "unresolved": unresolved,
        "where": [{"name": place.name, "ids": list(place.ids)} for place in places],
        "unresolved_places": unresolved_places,
        "types": None if types is None else sorted(types),
        "theme": draft.theme,
        "note": draft.note,
        "known_gap": draft.known_gap,
        "candidates": [
            {
                **_event(context.rows, context.state, identifier),
                **dict(zip(("first", "last"), _shown(context.rows[identifier]), strict=True)),
                "judged": identifier in judged,
            }
            for identifier in ranked
        ],
        "status": status,
        "period": None if period is None else list(period),
        "flags": [flag for flag in DRAFT_FLAGS if flag in flags],
    }


def _judged_ids(
    where: str, judged: Sequence[str], ranked: Sequence[str], rows: Mapping[str, Mapping[str, Any]]
) -> tuple[str, ...]:
    """Each judged value as the id of a candidate: one whose id it is, else the one whose exact label it is.
    ``MustTellError`` for a value that is neither, or a label several candidates share, listing their ids."""
    found: list[str] = []
    strays: list[str] = []
    for value in judged:
        matches = [value] if value in ranked else sorted(item for item in ranked if rows[item]["label"] == value)
        if len(matches) > 1:
            raise MustTellError(
                f"{where}: judged {value!r} is the label of {len(matches)} candidates; judge one by its id: "
                f"{', '.join(matches)}"
            )
        if matches:
            found.append(matches[0])
        else:
            strays.append(value)
    if strays:
        known = ", ".join(ranked) or "none"
        raise MustTellError(
            f"{where}: judged {', '.join(strays)}, the id or label of no candidate of the entry (candidates: {known})"
        )
    return tuple(dict.fromkeys(found))


def only_entry(view: Mapping[str, Any], title: str) -> dict[str, Any]:
    """The must-tell view with only the entries and drafts titled exactly ``title``, its text uncapped; each
    campaign's other lines still read its whole list. ``MustTellError`` when no campaign has one."""
    campaigns: dict[str, Any] = {}
    for name, campaign in view["campaigns"].items():
        if not campaign["list"]:
            campaigns[name] = campaign
            continue
        campaigns[name] = {
            **campaign,
            "entries": [entry for entry in campaign["entries"] if entry["title"] == title],
            "drafts": [draft for draft in campaign["drafts"] if draft["title"] == title],
            "drafted": len(campaign["drafts"]),
        }
    if not any(campaign.get("entries") or campaign.get("drafts") for campaign in campaigns.values()):
        raise MustTellError(f"no must-tell entry or draft is titled {title!r}")
    return {**view, "settings": {**view["settings"], "entry": title}, "campaigns": campaigns}


def _gap_days(period: tuple[str, str], recalled: tuple[str, str]) -> int:
    """The days between two date ranges; 0 when they overlap."""
    if period[1] < recalled[0]:
        return (date.fromisoformat(recalled[0]) - date.fromisoformat(period[1])).days
    if period[0] > recalled[1]:
        return (date.fromisoformat(period[0]) - date.fromisoformat(recalled[1])).days
    return 0


@dataclass(frozen=True)
class _Reading:
    """An entry read at one state: its verdict, its candidates best first, those the agent must judge, and the
    top-level events counted as stating it."""

    verdict: str
    ranked: tuple[str, ...]
    marked: frozenset[str]
    fragments: frozenset[str]
    best: str | None = None
    """The candidate that gives the verdict: the first ranked, or the best of the weakest part or place."""


def _verdict(state: _State, floor: str, identifier: str) -> str:
    # Match the step itself (including roles and chronology), but judge its explicit
    # outcome at the level of the development that tells it.
    level, tier = state.placed[state.owners.get(identifier, identifier)]
    if tier == "top-level":
        return "stated" if LEVELS.index(level) >= LEVELS.index(floor) else "low"
    return _TIER_CLASSES[tier]


def _read(state: _State, floor: str, candidates: Sequence[str], central: frozenset[str]) -> _Reading:
    """The best candidate gives the verdict, assumed to state the entry. Candidates rank by verdict, then those
    that center on every concern (``central``) first, then by score. The agent must judge every top-level
    candidate (each decides the verdict and the fragmentation count), or with none, every candidate of the best
    verdict short of missing. Fragmentation counts the top-level candidates and every top-level event reaching a
    candidate that several top-level events reach (a shared constituent)."""
    placed = [identifier for identifier in candidates if identifier in state.placed]
    ranked = sorted(
        placed,
        key=lambda identifier: (
            VERDICTS.index(_verdict(state, floor, identifier)),
            identifier not in central,
            -state.scores[identifier],
            identifier,
        ),
    )
    verdict = _verdict(state, floor, ranked[0]) if ranked else "missing"
    top = {
        identifier for identifier in ranked if state.placed[state.owners.get(identifier, identifier)][1] == "top-level"
    }
    if top:
        marked = frozenset(top)
    elif verdict != "missing":
        marked = frozenset(identifier for identifier in ranked if _verdict(state, floor, identifier) == verdict)
    else:
        marked = frozenset()
    shared = {
        reacher
        for identifier in ranked
        if identifier not in top and len(state.reachers.get(identifier, ())) > 1
        for reacher in state.reachers[identifier]
    }
    tellings = {state.owners.get(identifier, identifier) for identifier in top}
    return _Reading(verdict, tuple(ranked), marked, frozenset(tellings | shared), ranked[0] if ranked else None)


def _weakest(
    state: _State, floor: str, candidates: Sequence[str], central: frozenset[str], parts: Sequence[_Reading]
) -> _Reading:
    """An entry read from the readings of its groups (the one group of an entry told whole, else a series' parts) and of
    its places: the weakest gives the verdict and the best candidate. Its candidates rank as one entry's; the
    ones to judge and the top-level events stating it are those of every reading."""
    if len(parts) == 1:
        return parts[0]
    weakest = max(parts, key=lambda part: VERDICTS.index(part.verdict))
    ranked = _read(state, floor, candidates, central).ranked
    marked = frozenset().union(*(part.marked for part in parts))
    fragments = frozenset().union(*(part.fragments for part in parts))
    return _Reading(weakest.verdict, ranked, marked, fragments, weakest.best)


def _event(
    rows: Mapping[str, Mapping[str, Any]], state: _State, identifier: str, marked: frozenset[str] | None = None
) -> dict[str, Any]:
    row = rows[identifier]
    level, tier = state.placed[identifier]
    found: dict[str, Any] = {
        "id": identifier,
        "label": row["label"],
        "type": row["type"],
        "level": level,
        "score": state.scores[identifier],
        "tier": tier,
        "first": _shown(row)[0] if row["intervals"] else None,
        "at": (row_span(row) or ("", ""))[1] or None,
    }
    if identifier in state.owners:
        found["told_by"] = state.owners[identifier]
    if marked is not None:
        found["judge"] = identifier in marked
    return found


def _balance(
    chosen: MustTellList,
    matched: Sequence[_Matched],
    entries: Sequence[Mapping[str, Any]],
    names: CampaignNames,
    saves: Sequence[str],
    player: str | None,
) -> dict[str, Any]:
    """The entries that concern the player's faction against the rest, with their verdicts; no quota."""
    ids: frozenset[str] = frozenset()
    if player is not None and saves:
        try:
            ids = frozenset(names.resolve(player, saves[0], saves[-1]))
        except MustTellError:
            ids = frozenset()
    player_side = [entry for item, entry in zip(matched, entries, strict=True) if item.ids & ids]
    rest = [entry for item, entry in zip(matched, entries, strict=True) if not item.ids & ids]
    return {
        "player": {"faction": player if ids else None, **_tally(player_side)},
        "rest": _tally(rest),
    }


def _tally(entries: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The entries, and the verdicts of those not a known gap; the known gaps apart."""
    told = [entry for entry in entries if entry["known_gap"] is None]
    return {
        "entries": len(entries),
        "verdicts": {
            counted: sum(1 for entry in told if BALANCE_VERDICTS[entry["verdict"]] == counted)
            for counted in dict.fromkeys(BALANCE_VERDICTS.values())
        },
        "known_gaps": len(entries) - len(told),
    }


def names_view(table: CalibrationTable, campaigns: Sequence[str], names: Sequence[str]) -> dict[str, Any]:
    """The names view's document: per campaign, each of ``names`` looked up through the resolver the must-tell
    matcher uses, each matching entity with every name it held and when, and the entities that held more than one."""
    found: dict[str, Any] = {}
    for campaign in campaigns:
        resolver = CampaignNames.of(table.rows[campaign], table.index["names"].get(campaign, {}))
        found[campaign] = {
            "lookups": [
                {
                    "name": name,
                    "entities": [_held(resolver, entity, exact) for entity, exact in resolver.lookup(name)],
                }
                for name in names
            ],
            "renamed": [_held(resolver, entity, True) for entity in resolver.renamed()],
        }
    return {"campaigns": found}


def _held(resolver: CampaignNames, entity: str, exact: bool) -> dict[str, Any]:
    return {
        "id": entity,
        "exact": exact,
        "names": [{"name": item.name, "first": item.first, "last": item.last} for item in resolver.names_of(entity)],
    }


# --- Text ---------------------------------------------------------------------------------------------------------

CANDIDATES_CAP: Final = 8
"""Candidates the text lists per entry before it prints a count of the cut ones; JSON carries all."""
CROWD_CAP: Final = 5
"""Crowding events the text lists per entry."""
DRAFT_CANDIDATES_CAP: Final = 15
"""Candidates the text lists per draft: its window is years wide."""
_LEVEL_NAMES: Final = {"campaign_defining": "defining"}


def render_must_tell(view: Mapping[str, Any], code_state: bool) -> list[str]:
    """The view as text lines: per campaign, the cut-off, balance and ratio lines, then each entry."""
    settings = view["settings"]
    lines = [f"must-tell view - span margin {settings['span_margin_months']} months"]
    for name, campaign in view["campaigns"].items():
        lines.append("")
        if not campaign["list"]:
            lines.append(f"{name} - no must-tell list; no verdicts")
            continue
        lines += _campaign_text(name, campaign, code_state, uncapped="entry" in settings)
    return lines


def _campaign_text(name: str, campaign: Mapping[str, Any], code_state: bool, *, uncapped: bool) -> list[str]:
    ratio = campaign["ratio"]
    entries = ratio["entries"]
    now, then = ratio["events"]["replay"], ratio["events"]["code"]
    player, rest = campaign["balance"]["player"], campaign["balance"]["rest"]
    faction = player["faction"] or "the player's faction (not found)"
    drafted = campaign.get("drafted", len(campaign["drafts"]))
    drafts = f" - {drafted} drafts" if drafted else ""
    if entries:
        delta = "" if now == then else f" {now / entries - then / entries:+.2f}"
        ratio_line = f"{now / entries:.2f}{delta} top-level events per entry ({_count(now, then)} up to the cut-off)"
    else:
        ratio_line = f"no entries yet ({_count(now, then)} top-level events up to the cut-off)"
    lines = [
        f"{name} - cut-off {campaign['cutoff']} - {entries} entries{drafts}",
        f"balance  {faction}: {_tally_text(player)}; the rest: {_tally_text(rest)}",
        f"ratio    {ratio_line}",
    ]
    for entry in campaign["entries"]:
        lines += ["", *entry_text(entry, code_state, uncapped=uncapped)]
    for draft in campaign["drafts"]:
        lines += ["", *_draft_text(draft, uncapped=uncapped)]
    return lines


def _draft_text(draft: Mapping[str, Any], *, uncapped: bool = False) -> list[str]:
    first, last = draft["recalled"]
    recalled = first if first == last else f"{first}..{last}"
    window = "..".join(draft["window"])
    concerns = (
        ", ".join([_named(item) for item in draft["concerns"]] + [f"{n} (unresolved)" for n in draft["unresolved"]])
        or WORLD
    )
    if draft["series"]:
        concerns += f" - series {', '.join(_named(item) for item in draft['series'])}"
    if draft["where"] or draft["unresolved_places"]:
        places = [item["name"] for item in draft["where"]] + [f"{n} (unresolved)" for n in draft["unresolved_places"]]
        concerns += f" - where {', '.join(places)}"
    narrowed = ""
    if draft["theme"] is not None:
        narrowed = f" - theme {draft['theme']}"
    elif draft["types"] is not None:
        narrowed = f" - types {', '.join(draft['types'])}"
    if draft["status"] == "unjudged":
        period = "none yet: judge the candidates, then list the ones that state it as judged"
    else:
        period = _span_text(draft["period"])
        period += (
            f" ({len([c for c in draft['candidates'] if c['judged']])} judged)" if draft["status"] == "judged" else ""
        )
    lines = [
        f"draft: {draft['title']}",
        f"  {draft['source']} - floor {_level(draft['floor'])} - recalled {recalled} - {concerns}{narrowed}",
        f"  window   {window}",
        f"  period   {period}",
    ]
    if draft["known_gap"] is not None:
        lines.append(f"  known gap {draft['known_gap']}")
    if draft["flags"]:
        lines.append(f"  flags    {'; '.join(draft['flags'])}")
    candidates = draft["candidates"]
    legend = ", best first" if candidates else ""
    if any(item["judged"] for item in candidates):
        legend += "; + judged"
    lines.append(f"  candidates {len(candidates)}{legend}")
    cap = len(candidates) if uncapped else DRAFT_CANDIDATES_CAP
    for item in candidates[:cap]:
        mark = "+" if item["judged"] else " "
        lines.append(
            f"  {mark} {item['id']} {item['label']} @{_span_text([item['first'], item['last']])} - {item['type']} - "
            f"{_level(item['level'])} {item['score']} - {item['tier']}"
        )
    if len(candidates) > cap:
        lines.append(f"    ... {len(candidates) - cap} more cut; --format json or --entry lists all")
    return lines


def _span_text(span: Sequence[str]) -> str:
    return span[0] if span[0] == span[1] else f"{span[0]}..{span[1]}"


def render_blind_spots(view: Mapping[str, Any]) -> list[str]:
    """The blind-spots view as text lines: per campaign, the unmatched top-level events up to the cut-off, then
    those past it, each with its themes and concerns."""
    lines = ["blind-spots view - top-level events no entry or judged draft matches"]
    for name, campaign in view["campaigns"].items():
        lines.append("")
        if not campaign["list"]:
            lines.append(f"{name} - no must-tell list; no blind spots")
            continue
        lines.append(f"{name} - cut-off {campaign['cutoff']}")
        for block, title in (("within", "up to the cut-off"), ("past", "past the cut-off")):
            spots = campaign[block]
            levels = Counter(spot["level"] for spot in spots)
            counts = ", ".join(f"{_level(level)} {levels[level]}" for level in reversed(FLOORS))
            lines.append(f"  {title}: {len(spots)} ({counts})")
            if "grouped" in campaign:
                lines += _grouped_text(campaign["grouped"][block])
            else:
                lines += [_spot_text(spot) for spot in spots]
    return lines


NOBODY: Final = "nobody"


def group_blind_spots(spots: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The blind spots of one block nested by event type, then by the party each centers on (its ``concerns``, the
    names the flat list prints), most events first, ties by name. An event on several parties counts under each, so a
    type's parties can add up to more than its count; an event on none goes under ``nobody``."""
    by_type: dict[str, list[Mapping[str, Any]]] = {}
    for spot in spots:
        by_type.setdefault(spot["type"], []).append(spot)
    grouped: list[dict[str, Any]] = []
    for event_type, events in by_type.items():
        by_party: dict[str, list[dict[str, str]]] = {}
        for spot in events:
            for party in spot["concerns"] or [NOBODY]:
                by_party.setdefault(party, []).append({"id": spot["id"], "label": spot["label"]})
        counted = sorted(by_party.items(), key=lambda item: (-len(item[1]), item[0]))
        parties = [{"name": name, "count": len(found), "events": found} for name, found in counted]
        grouped.append({"type": event_type, "count": len(events), "parties": parties})
    grouped.sort(key=lambda found: (-found["count"], found["type"]))
    return grouped


def _grouped_text(grouped: Sequence[Mapping[str, Any]]) -> list[str]:
    lines: list[str] = []
    for found in grouped:
        lines.append(f"    {found['type']} {found['count']}")
        lines += [f"      {party['name']} {party['count']}" for party in found["parties"]]
    return lines


def _spot_text(spot: Mapping[str, Any]) -> str:
    themes = ", ".join(spot["themes"]) or "no theme"
    at = f" @{spot['at']}" if spot["at"] else ""
    return (
        f"    {spot['id']} {spot['label']}{at} - {spot['type']} - {_level(spot['level'])} {spot['score']} - "
        f"{', '.join(spot['concerns']) or 'no concern'} - {themes}"
    )


def render_names(view: Mapping[str, Any]) -> list[str]:
    """The names view as text lines: per campaign, each name looked up, else the renamed entities."""
    lines = ["names view - names to ids over time, as the must-tell matcher resolves them"]
    for name, campaign in view["campaigns"].items():
        lines += ["", name]
        if not campaign["lookups"]:
            lines.append(f"  renamed: {len(campaign['renamed'])}")
            lines += [_held_text(entity) for entity in campaign["renamed"]]
        for lookup in campaign["lookups"]:
            lines.append(f"  {lookup['name']}: {len(lookup['entities']) or 'no entity'}")
            lines += [_held_text(entity) for entity in lookup["entities"]]
    return lines


def _held_text(entity: Mapping[str, Any]) -> str:
    held = "; ".join(f"{item['name']} {_span_text([item['first'], item['last']])}" for item in entity["names"])
    partial = "" if entity["exact"] else " (contains it; the matcher needs a name it held)"
    return f"    {entity['id']}  {held}{partial}"


def _tally_text(tally: Mapping[str, Any]) -> str:
    counts = [f"{verdict} {count}" for verdict, count in tally["verdicts"].items() if count]
    if tally["known_gaps"]:
        counts.append(f"known gap {tally['known_gaps']}")
    return f"{tally['entries']} entries" + (f" ({', '.join(counts)})" if counts else "")


def _count(now: int, then: int) -> str:
    return str(now) if now == then else f"{now} {now - then:+d}"


def entry_text(entry: Mapping[str, Any], code_state: bool, *, uncapped: bool = False) -> list[str]:
    """One entry as text lines: its verdict, fragmentation, candidates and crowd, each list capped unless
    ``uncapped``."""
    cap, crowd_cap = (None, None) if uncapped else (CANDIDATES_CAP, CROWD_CAP)
    first, last = entry["period"]
    period = first if first == last else f"{first}..{last}"
    narrowed = ""
    if entry["theme"] is not None:
        narrowed = f" - theme {entry['theme']}"
    elif entry["types"] is not None:
        narrowed = f" - types {', '.join(entry['types'])}"
    verdict = entry["verdict"]
    if not code_state and entry["code_verdict"] != verdict:
        verdict += f" (code: {entry['code_verdict']})"
    concerns = ", ".join(_named(item) for item in entry["concerns"]) or WORLD
    if entry["series"]:
        concerns += f" - series {', '.join(_named(item) for item in entry['series'])}"
    if entry["where"]:
        concerns += f" - where {', '.join(item['name'] for item in entry['where'])}"
    head = [
        f"{entry['title']}",
        f"  {entry['source']} - floor {_level(entry['floor'])} - {period} - {concerns}{narrowed}",
    ]
    if entry["known_gap"] is not None:
        return [*head, f"  verdict  {verdict}, known gap {entry['known_gap']}"]
    fragments = entry["fragmentation"]
    fragmentation = _count(fragments["replay"], fragments["code"])
    if fragments["shared"]:
        fragmentation += f" ({fragments['shared']} through a shared constituent)"
    lines = [
        *head,
        f"  verdict  {verdict}",
        *_unlinked_text(entry.get("unlinked")),
        *_misroled_text(entry.get("misroled")),
        *_misplaced_text(entry["misplaced"], entry["where"]),
        *_series_text(entry["series"], code_state),
        *_where_text(entry["where"], code_state),
        f"  fragmentation {fragmentation}",
        *(_event_text(item) for item in entry["shared"][:cap]),
    ]
    candidates = entry["candidates"]
    legend = ", best first" if candidates else ""
    if any(item["judge"] for item in candidates):
        legend += "; * needs judgement"
    lines.append(f"  candidates {len(candidates)}{legend}")
    lines += [_event_text(item) for item in candidates[:cap]]
    if cap is not None and len(candidates) > cap:
        cut = candidates[cap:]
        marked = sum(1 for item in cut if item["judge"])
        lines.append(f"    ... {len(cut)} more cut ({marked} needing judgement); --format json or --entry lists all")
    crowd = entry["crowd"]
    lines.append(f"  crowd {len(crowd)}")
    if entry["no_candidate_hint"]:
        lines.append("    no event links every concern; the crowd may hold it")
    lines += [_event_text(item) for item in crowd[:crowd_cap]]
    if crowd_cap is not None and len(crowd) > crowd_cap:
        lines.append(f"    ... {len(crowd) - crowd_cap} more cut; --format json or --entry lists all")
    return lines


def _named(concern: Mapping[str, Any]) -> str:
    """A concern or a part as the text names it: its name, and the role it must hold."""
    return concern["name"] if concern.get("role") is None else f"{concern['name']} as {concern['role']}"


def _series_text(parts: Sequence[Mapping[str, Any]], code_state: bool) -> list[str]:
    """A series' count of parts stated, then each part's verdict, its best candidate and its hints."""
    if not parts:
        return []
    stated = sum(1 for part in parts if part["verdict"] == "stated")
    lines = [f"  series   {stated} of {len(parts)} parts stated"]
    for part in parts:
        lines.append(_part_text(part, code_state))
        lines += [f"  {line}" for line in (*_unlinked_text(part["unlinked"]), *_misroled_text(part["misroled"]))]
    return lines


def _where_text(places: Sequence[Mapping[str, Any]], code_state: bool) -> list[str]:
    """An entry's count of places stated, then each place's verdict and best candidate; none for a lone place, whose
    verdict is the entry's or its series'."""
    if len(places) < 2:
        return []
    stated = sum(1 for place in places if place["verdict"] == "stated")
    return [
        f"  where    {stated} of {len(places)} places stated",
        *(_part_text(place, code_state) for place in places),
    ]


def _part_text(part: Mapping[str, Any], code_state: bool) -> str:
    """The line of a series' part or a place: its verdict and its best candidate."""
    verdict = part["verdict"]
    if not code_state and part["code_verdict"] != verdict:
        verdict += f" (code: {part['code_verdict']})"
    best = "" if part["best"] is None else f" - {part['best']['label']}"
    return f"    {_named(part)}: {verdict}{best}"


def _misplaced_text(misplaced: Mapping[str, Any] | None, places: Sequence[Mapping[str, Any]]) -> list[str]:
    """The line naming the event that fits the concerns at none of the entry's places, if any, and
    the places no event tells."""
    if misplaced is None:
        return []
    held = f"happened at {_and(misplaced['places'])}" if misplaced["places"] else "names no place"
    unmet = [place["name"] for place in places if place["verdict"] == "missing"]
    wanted = " or ".join(unmet or [place["name"] for place in places])
    return [f"    {misplaced['event']['label']} fits the concerns but {held}, not {wanted}"]


def _misroled_text(misroled: Mapping[str, Any] | None) -> list[str]:
    """The line naming the event that links every concern in other roles than the entry names, if any."""
    if misroled is None:
        return []
    roles = "; ".join(
        f"{item['name']} as {', '.join(item['given']) or 'no role'}, not {item['role']}"
        for item in misroled["roles"]
        if item["role"] not in item["given"]
    ) or "; ".join(f"{item['name']} as {item['role']} in another statement" for item in misroled["roles"])
    return [f"    {misroled['event']['label']} links them with {roles}"]


def _unlinked_text(unlinked: Mapping[str, Any] | None) -> list[str]:
    """The line naming the event that mentions every concern in separate statements, if any."""
    if unlinked is None:
        return []
    return [f"    {unlinked['event']['label']} mentions {_and(unlinked['concerns'])} in separate statements"]


def _and(names: Sequence[str]) -> str:
    """Names joined as prose: ``A``, ``A and B``, ``A, B and C``."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _event_text(event: Mapping[str, Any]) -> str:
    mark = "*" if event.get("judge") else " "
    at = f" @{event['at']}" if event["at"] else ""
    owner = f" inside {event['told_by']}" if "told_by" in event else ""
    detail = f"{_level(event['level'])} {event['score']} - {event['tier']}{owner}"
    return f"  {mark} {event['label']}{at} - {event['type']} - {detail}"


def _level(level: str) -> str:
    return _LEVEL_NAMES.get(level, level)
