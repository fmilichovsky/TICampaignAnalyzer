"""Must-tell lists, read from ``benchmarks/samples/<campaign>/must-tell.toml`` at report time and never cached, and
the ``must-tell`` view matching them to the narrator package; evaluation tooling only. The format is in
``benchmarks/README.md``, what the view prints on the command page (``benchmark calibrate report``)."""

from __future__ import annotations

import bisect
import json
import tomllib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Final

from tinarrative.benchmarking.calibration.coverage import Tables
from tinarrative.benchmarking.calibration.replay import LEVELS, CampaignResult, Replay, ReplayError
from tinarrative.benchmarking.calibration.report_settings import REPORT_SETTINGS, ReportSettings
from tinarrative.benchmarking.calibration.themes import THEMES_PATH, ThemesError, load_themes
from tinarrative.benchmarking.manifest import MANIFEST
from tinarrative.kinds.registry import KINDS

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
_ENTRY_KEYS: Final = frozenset({"title", "period", "concerns", "floor", "source", "note", "types", "theme"})


class MustTellError(ReplayError):
    """A must-tell list that does not follow its format or does not resolve against its campaign's table."""


@dataclass(frozen=True)
class Entry:
    """One episode the campaign's history has to contain."""

    title: str
    period: tuple[str, str]
    """The first and last save the episode spans in the data, as ISO dates."""
    concerns: tuple[str, ...]
    """Nations and factions, by name."""
    floor: str
    source: str
    note: str
    types: tuple[str, ...] = ()
    theme: str | None = None


@dataclass(frozen=True)
class MustTellList:
    campaign: str
    cutoff: str
    """The save past which unlisted episodes are unknown, not missing, as an ISO date."""
    entries: tuple[Entry, ...]


@dataclass(frozen=True)
class MustTellInputs:
    """What the view reads besides the table: each campaign's list (``None`` for none), the event types of every
    theme an entry names, and each campaign's player faction by name (``None`` when the profile names none)."""

    lists: Mapping[str, MustTellList | None]
    theme_types: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    players: Mapping[str, str | None] = field(default_factory=dict)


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
    entries = tuple(_entry(item, f"{where}: entry {number}") for number, item in enumerate(items, 1))
    return MustTellList(campaign, cutoff, entries)


def _entry(item: Any, where: str) -> Entry:
    if not isinstance(item, dict):
        raise MustTellError(f"{where} is not a table")
    title = item.get("title")
    if not isinstance(title, str) or not title.strip():
        raise MustTellError(f"{where} needs a title")
    where = f"{where} {title!r}"
    _reject_unknown(item, _ENTRY_KEYS, where)
    period = item.get("period")
    if not isinstance(period, list) or len(period) != 2:
        raise MustTellError(f"{where}: period must be [first save, last save]")
    first, last = (_date(value, f"{where}: period") for value in period)
    if first > last:
        raise MustTellError(f"{where}: period starts after it ends ({first} > {last})")
    concerns = item.get("concerns")
    if not isinstance(concerns, list) or not concerns or not all(isinstance(n, str) and n.strip() for n in concerns):
        raise MustTellError(f"{where}: concerns must name at least one nation or faction")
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
    return Entry(
        title=title.strip(),
        period=(first, last),
        concerns=tuple(name.strip() for name in concerns),
        floor=floor,
        source=source,
        note=note.strip(),
        types=tuple(types),
        theme=theme,
    )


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
        (found.campaign, entry.title, entry.theme)
        for found in lists.values()
        if found is not None
        for entry in found.entries
        if entry.theme is not None
    }
    theme_types: dict[str, tuple[str, ...]] = {}
    if named:
        try:
            themes = {theme.name: theme.event_types for theme in load_themes(samples.parent / THEMES_FILE).themes}
        except (OSError, ThemesError) as error:
            raise MustTellError(f"cannot read the themes the must-tell lists name: {error}") from error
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
    return MustTellInputs(lists=lists, theme_types=theme_types, players=players)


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

    def __init__(self, held: Iterable[Held]) -> None:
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

    def resolve(self, name: str, first: str, last: str) -> tuple[str, ...]:
        """The entities ``name`` stands for from ``first`` to ``last`` (ISO dates): those holding it then, else those
        that held it at another time and hold any name then (a rename). ``MustTellError`` when none does."""
        held = self._by_key.get(name_key(name), [])
        if not held:
            raise MustTellError(f"no nation or faction is ever named {name!r}")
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
    """A resolved entry: its concerns as entity ids per name, its window and its type filter."""

    entry: Entry
    concerns: tuple[tuple[str, tuple[str, ...]], ...]
    window: tuple[str, str]
    types: frozenset[str] | None

    @property
    def ids(self) -> frozenset[str]:
        return frozenset(entity for _, ids in self.concerns for entity in ids)


def concerned(row: Mapping[str, Any], settings: ReportSettings) -> frozenset[str]:
    """The entities a narrative row concerns under the role rule: its actor, and its targets when it has no more
    than ``settings.few_targets`` of them."""
    few = row["targets"] is not None and row["targets"] <= settings.few_targets
    return frozenset(
        ref["id"] for ref in row["entities"] if ref["role"] == "actor" or (ref["role"] == "target" and few)
    )


def must_tell_view(
    index: Mapping[str, Any],
    tables: Tables,
    result: Replay,
    baseline: Replay,
    campaigns: Sequence[str],
    inputs: MustTellInputs,
    tiers: Mapping[str, tuple[Sequence[tuple[str, str] | None], Sequence[tuple[str, str] | None]]],
    settings: ReportSettings = REPORT_SETTINGS,
) -> dict[str, Any]:
    """The view's document: per campaign, each entry's verdict, candidates, fragmentation and crowd at the replayed
    state, its verdict and fragmentation at the code's, and the balance and ratio lines; ``{"list": False}`` for a
    campaign without a list. ``tiers`` is each campaign's ``row_tiers`` at the replayed and at the code's state."""
    found: dict[str, Any] = {}
    for name in campaigns:
        chosen = inputs.lists.get(name)
        if chosen is None:
            found[name] = {"list": False}
            continue
        found[name] = _campaign(
            index,
            tables[name],
            (result["campaigns"][name], baseline["campaigns"][name]),
            chosen,
            inputs,
            tiers[name],
            settings,
        )
    return {
        "settings": {"span_margin_months": settings.span_margin_months, "few_targets": settings.few_targets},
        "campaigns": found,
    }


@dataclass(frozen=True)
class _State:
    """One state's reading of a campaign: each row's level and tier, scores, and the top-level events reaching each
    row through citations."""

    placed: Mapping[str, tuple[str, str]]
    scores: Mapping[str, int]
    reachers: Mapping[str, frozenset[str]]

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
        scores={event["id"]: event["score"] for event in campaign["events"]},
        reachers={identifier: frozenset(found) for identifier, found in reachers.items()},
    )


def _campaign(
    index: Mapping[str, Any],
    rows: Sequence[Mapping[str, Any]],
    results: tuple[CampaignResult, CampaignResult],
    chosen: MustTellList,
    inputs: MustTellInputs,
    tiers: tuple[Sequence[tuple[str, str] | None], Sequence[tuple[str, str] | None]],
    settings: ReportSettings,
) -> dict[str, Any]:
    name = chosen.campaign
    names = CampaignNames.of(rows, index["names"].get(name, {}))
    saves = sorted({interval[edge][:10] for row in rows for interval in row["intervals"] for edge in ("start", "end")})
    _check_save(saves, chosen.cutoff, f"{name}/{MUST_TELL_FILE}: cutoff")
    matched = [_match(chosen, entry, names, saves, inputs, settings) for entry in chosen.entries]
    narrative = [row for row in rows if row["tier"] == "narrative" and row_span(row) is not None]
    by_id = {row["id"]: row for row in rows}
    spans = {row["id"]: row_span(row) for row in narrative}
    roles = {row["id"]: concerned(row, settings) for row in narrative}
    candidates = [
        [
            row["id"]
            for row in narrative
            if meets(spans[row["id"]], item.window)
            and (item.types is None or row["type"] in item.types)
            and all(roles[row["id"]] & set(ids) for _, ids in item.concerns)
        ]
        for item in matched
    ]
    now, then = (_state(rows, result, found) for result, found in zip(results, tiers, strict=True))
    read = [_read(now, chosen.entries[number], ids) for number, ids in enumerate(candidates)]
    coded = [_read(then, chosen.entries[number], ids) for number, ids in enumerate(candidates)]
    listed = {identifier for ids in candidates for identifier in ids}
    listed.update(identifier for reading in read for identifier in reading.fragments)
    # A top-level event built from a candidate (the group keeping a matched member) holds the entry: no crowd.
    listed.update(reacher for ids in candidates for identifier in ids for reacher in now.reachers.get(identifier, ()))
    entries = []
    for item, ids, reading, code in zip(matched, candidates, read, coded, strict=True):
        crowd = sorted(
            (
                identifier
                for identifier in now.top - listed
                if roles.get(identifier, frozenset()) & item.ids
                and meets(spans[identifier], item.window)
                and _starts_by(spans[identifier], chosen.cutoff)
            ),
            key=lambda identifier: (-now.scores[identifier], identifier),
        )
        entry = item.entry
        entries.append(
            {
                "title": entry.title,
                "source": entry.source,
                "floor": entry.floor,
                "period": list(entry.period),
                "window": list(item.window),
                "concerns": [{"name": concern, "ids": list(found)} for concern, found in item.concerns],
                "types": None if item.types is None else sorted(item.types),
                "theme": entry.theme,
                "note": entry.note,
                "verdict": reading.verdict,
                "code_verdict": code.verdict,
                "best": None if not reading.ranked else _event(by_id, now, reading.ranked[0], reading.marked),
                "fragmentation": {
                    "replay": len(reading.fragments),
                    "code": len(code.fragments),
                    "shared": len(reading.fragments - set(ids)),
                },
                "candidates": [_event(by_id, now, identifier, reading.marked) for identifier in reading.ranked],
                "shared": [
                    _event(by_id, now, identifier, reading.fragments)
                    for identifier in sorted(
                        reading.fragments - set(ids), key=lambda identifier: (-now.scores[identifier], identifier)
                    )
                ],
                "crowd": [_event(by_id, now, identifier) for identifier in crowd],
                # No event names every concern, yet some share one: the entry may be what is wrong.
                "no_candidate_hint": not ids and bool(crowd),
            }
        )
    return {
        "list": True,
        "cutoff": chosen.cutoff,
        "entries": entries,
        "balance": _balance(chosen, matched, entries, names, saves, inputs.players.get(name)),
        "ratio": {
            "events": {
                "replay": sum(1 for identifier in now.top if _starts_by(spans.get(identifier), chosen.cutoff)),
                "code": sum(1 for identifier in then.top if _starts_by(spans.get(identifier), chosen.cutoff)),
            },
            "entries": len(entries),
        },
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
    saves: Sequence[str],
    inputs: MustTellInputs,
    settings: ReportSettings,
) -> _Matched:
    where = f"{chosen.campaign}/{MUST_TELL_FILE}: entry {entry.title!r}"
    for day in entry.period:
        _check_save(saves, day, f"{where}: period")
    window = widen(entry.period, settings)
    concerns = []
    for concern in entry.concerns:
        try:
            concerns.append((concern, names.resolve(concern, *window)))
        except MustTellError as error:
            raise MustTellError(f"{where}: {error}") from error
    types: frozenset[str] | None = None
    if entry.types:
        types = frozenset(entry.types)
    elif entry.theme is not None:
        types = frozenset(inputs.theme_types[entry.theme])
    return _Matched(entry, tuple(concerns), window, types)


@dataclass(frozen=True)
class _Reading:
    """An entry read at one state: its verdict, its candidates best first, those the agent must judge, and the
    top-level events counted as stating it."""

    verdict: str
    ranked: tuple[str, ...]
    marked: frozenset[str]
    fragments: frozenset[str]


def _verdict(state: _State, entry: Entry, identifier: str) -> str:
    level, tier = state.placed[identifier]
    if tier == "top-level":
        return "stated" if LEVELS.index(level) >= LEVELS.index(entry.floor) else "low"
    return _TIER_CLASSES[tier]


def _read(state: _State, entry: Entry, candidates: Sequence[str]) -> _Reading:
    """The best candidate gives the verdict, assumed to state the entry. The agent must judge every top-level
    candidate (each decides the verdict and the fragmentation count), or with none, every candidate of the best
    verdict short of missing. Fragmentation counts the top-level candidates and every top-level event reaching a
    candidate that several top-level events reach (a shared constituent)."""
    placed = [identifier for identifier in candidates if identifier in state.placed]
    ranked = sorted(
        placed,
        key=lambda identifier: (
            VERDICTS.index(_verdict(state, entry, identifier)),
            -state.scores[identifier],
            identifier,
        ),
    )
    verdict = _verdict(state, entry, ranked[0]) if ranked else "missing"
    top = {identifier for identifier in ranked if state.placed[identifier][1] == "top-level"}
    if top:
        marked = frozenset(top)
    elif verdict != "missing":
        marked = frozenset(identifier for identifier in ranked if _verdict(state, entry, identifier) == verdict)
    else:
        marked = frozenset()
    shared = {
        reacher
        for identifier in ranked
        if identifier not in top and len(state.reachers.get(identifier, ())) > 1
        for reacher in state.reachers[identifier]
    }
    return _Reading(verdict, tuple(ranked), marked, frozenset(top | shared))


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
        "at": (row_span(row) or ("", ""))[1] or None,
    }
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
    return {
        "entries": len(entries),
        "verdicts": {verdict: sum(1 for entry in entries if entry["verdict"] == verdict) for verdict in VERDICTS},
    }


# --- Text ---------------------------------------------------------------------------------------------------------

CANDIDATES_CAP: Final = 8
"""Candidates the text lists per entry before it prints a count of the cut ones; JSON carries all."""
CROWD_CAP: Final = 5
"""Crowding events the text lists per entry."""
_LEVEL_NAMES: Final = {"campaign_defining": "defining"}


def render_must_tell(view: Mapping[str, Any], code_state: bool) -> list[str]:
    """The view as text lines: per campaign, the cut-off, balance and ratio lines, then each entry."""
    settings = view["settings"]
    lines = [
        f"must-tell view - span margin {settings['span_margin_months']} months, "
        f"few-target cap {settings['few_targets']}"
    ]
    for name, campaign in view["campaigns"].items():
        lines.append("")
        if not campaign["list"]:
            lines.append(f"{name} - no must-tell list; no verdicts")
            continue
        lines += _campaign_text(name, campaign, code_state)
    return lines


def _campaign_text(name: str, campaign: Mapping[str, Any], code_state: bool) -> list[str]:
    ratio = campaign["ratio"]
    entries = ratio["entries"]
    now, then = ratio["events"]["replay"], ratio["events"]["code"]
    delta = "" if now == then else f" {now / entries - then / entries:+.2f}"
    player, rest = campaign["balance"]["player"], campaign["balance"]["rest"]
    faction = player["faction"] or "the player's faction (not found)"
    lines = [
        f"{name} - cut-off {campaign['cutoff']} - {entries} entries",
        f"balance  {faction}: {_tally_text(player)}; the rest: {_tally_text(rest)}",
        f"ratio    {now / entries:.2f}{delta} top-level events per entry ({_count(now, then)} up to the cut-off)",
    ]
    for entry in campaign["entries"]:
        lines += ["", *entry_text(entry, code_state)]
    return lines


def _tally_text(tally: Mapping[str, Any]) -> str:
    counts = ", ".join(f"{verdict} {count}" for verdict, count in tally["verdicts"].items() if count)
    return f"{tally['entries']} entries" + (f" ({counts})" if counts else "")


def _count(now: int, then: int) -> str:
    return str(now) if now == then else f"{now} {now - then:+d}"


def entry_text(entry: Mapping[str, Any], code_state: bool) -> list[str]:
    """One entry as text lines: its verdict, fragmentation, candidates and crowd."""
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
    fragments = entry["fragmentation"]
    fragmentation = _count(fragments["replay"], fragments["code"])
    if fragments["shared"]:
        fragmentation += f" ({fragments['shared']} through a shared constituent)"
    concerns = ", ".join(item["name"] for item in entry["concerns"])
    lines = [
        f"{entry['title']}",
        f"  {entry['source']} - floor {_level(entry['floor'])} - {period} - {concerns}{narrowed}",
        f"  verdict  {verdict}",
        f"  fragmentation {fragmentation}",
        *(_event_text(item) for item in entry["shared"][:CANDIDATES_CAP]),
    ]
    candidates = entry["candidates"]
    legend = ", best first" if candidates else ""
    if any(item["judge"] for item in candidates):
        legend += "; * needs judgement"
    lines.append(f"  candidates {len(candidates)}{legend}")
    lines += [_event_text(item) for item in candidates[:CANDIDATES_CAP]]
    if len(candidates) > CANDIDATES_CAP:
        cut = candidates[CANDIDATES_CAP:]
        marked = sum(1 for item in cut if item["judge"])
        lines.append(f"    ... {len(cut)} more cut ({marked} needing judgement); --format json lists all")
    crowd = entry["crowd"]
    lines.append(f"  crowd {len(crowd)}")
    if entry["no_candidate_hint"]:
        lines.append("    no event names every concern; the crowd may hold it")
    lines += [_event_text(item) for item in crowd[:CROWD_CAP]]
    if len(crowd) > CROWD_CAP:
        lines.append(f"    ... {len(crowd) - CROWD_CAP} more cut; --format json lists all")
    return lines


def _event_text(event: Mapping[str, Any]) -> str:
    mark = "*" if event.get("judge") else " "
    at = f" @{event['at']}" if event["at"] else ""
    return (
        f"  {mark} {event['label']}{at} - {event['type']} - {_level(event['level'])} {event['score']} - {event['tier']}"
    )


def _level(level: str) -> str:
    return _LEVEL_NAMES.get(level, level)
