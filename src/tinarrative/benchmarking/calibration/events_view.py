"""The events view of the calibration report: the events in the chosen tiers per campaign and period, each with its
tier at both states and what set its level, and the reason of every type listed. The command page (``benchmark
calibrate report``, Views) says what a reader takes from it."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Final, NamedTuple

from tinarrative.benchmarking.calibration.concerns import links
from tinarrative.benchmarking.calibration.counting import (
    LEVEL_NAMES,
    TIERS,
    CampaignPeriods,
    Counted,
    ViewError,
    items_of,
)
from tinarrative.benchmarking.calibration.declaration import Declaration, Given, Printing, Shared, Traits
from tinarrative.benchmarking.calibration.must_tell import CampaignNames, event_date
from tinarrative.benchmarking.calibration.readout import reason_text
from tinarrative.benchmarking.calibration.replay import CalibrationTable, Replay, replayed_reason
from tinarrative.benchmarking.calibration.state import CalibrationState, type_scaling
from tinarrative.benchmarking.calibration.table import Index
from tinarrative.narrative.scalings import decided_outright

EVENTS_CAP: Final = 15
"""Events the text lists per campaign period before it prints a count of the cut ones; JSON carries all."""
MEMBERS_SHOWN: Final = 3
"""Member labels the text digest names."""


class _Named(NamedTuple):
    """Resolves a row id to a name and, outside the printed period, a date."""

    labels: Mapping[str, str]
    periods: Mapping[str, str]
    dates: Mapping[str, str | None]

    def ref(self, identifier: str, period: str) -> dict[str, Any]:
        entry: dict[str, Any] = {"id": identifier, "label": self.labels.get(identifier, identifier)}
        if self.periods.get(identifier, period) != period:
            entry["at"] = self.dates.get(identifier)
        return entry


def _decided(
    index: Index, state: CalibrationState, row: Mapping[str, Any], by: str, named: _Named, period: str
) -> dict[str, Any]:
    """What set the row's level: a cited event, a context rule that names trivial, its own share (as ``_share``
    gives it) or, with nothing to scale, its base level."""
    if by != row["id"]:
        return {"kind": "cited", **named.ref(by, period)}
    if row["rule"] is not None and (decided_outright(True, int(row["base"])) or not row["shares"]):
        return {"kind": "rule", "rule": row["rule"]}
    if not row["shares"]:
        return {"kind": "base"}
    return {"kind": "share", **_share(index, state, row["type"], row["shares"])}


def _own_share(index: Index, state: CalibrationState, row: Mapping[str, Any]) -> dict[str, Any] | None:
    """The row's share whatever decided its level, ``None`` where none can be read. A context rule that names trivial
    leaves no share on the row, only the one its kind would read."""
    shares = row["shares"] or row["kind_shares"]
    return _share(index, state, row["type"], shares) if shares else None


def _share(
    index: Index, state: CalibrationState, event_type: str, shares: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    """``shares`` with the scaling the type reads at ``state`` and that scaling's rise and drop shares."""
    scaling = type_scaling(index, state, event_type)
    found: dict[str, Any] = {"scaling": scaling, "shares": shares}
    if scaling is not None and scaling in state.rises:
        found["rise"] = state.rises[scaling]
        found["drop"] = state.drops.get(scaling)
    return found


def events_view(
    table: CalibrationTable,
    state: CalibrationState,
    result: Replay,
    baseline: Replay,
    counted: Mapping[str, tuple[Counted, CampaignPeriods]],
    types: frozenset[str],
    chosen: frozenset[str],
    concerns: Sequence[str] = (),
    tiers: frozenset[str] = frozenset({"top-level"}),
    words: Sequence[str] = (),
) -> dict[str, Any]:
    """The events in one of ``tiers`` at the replayed or the code's state, per campaign and period, each with its
    tier at both and what set its level; the reason of every type listed. With ``concerns``, only the events that
    concern every name under the role rule; ``ViewError`` for a name no campaign has. With ``words``, only those whose
    label or an entity's name holds one."""
    tried = replace(state, types=(), focus=None)
    campaigns: dict[str, Any] = {}
    listed: set[str] = set()
    wanted = _concern_ids(table, list(counted), items_of(concerns))
    for name, (placed, found) in counted.items():
        rows = {row["id"]: row for row in table.rows[name]}
        named = _Named(
            {identifier: row["label"] for identifier, row in rows.items()},
            {item.id: item.period for item in placed},
            {identifier: event_date(row) for identifier, row in rows.items()},
        )
        now = {event["id"]: event for event in result["campaigns"][name]["events"]}
        then = {event["id"]: event for event in baseline["campaigns"][name]["events"]}
        members = {member["id"]: member for member in result["campaigns"][name]["members"]}
        printed: dict[str, list[dict[str, Any]]] = {}
        for item in placed:
            tier = {
                "replay": item.replayed[1] if item.replayed else None,
                "code": item.coded[1] if item.coded else None,
            }
            if not set(tier.values()) & tiers or (types and item.type not in types):
                continue
            if chosen and item.period not in chosen:
                continue
            row, event = rows[item.id], now[item.id]
            if wanted is not None and not links(row, wanted[name]):
                continue
            if words and not text_matches(row, words):
                continue
            group = members.get(item.id)
            kept = [named.ref(each, item.period) for each in (group["kept"] if group else ())]
            lost = [named.ref(each, item.period) for each in (group["lost"] if group else ())]
            listed.add(item.type)
            printed.setdefault(item.period, []).append(
                {
                    **named.ref(item.id, item.period),
                    "date": event_date(row),
                    "type": item.type,
                    "level": event["level"],
                    "code_level": then[item.id]["level"],
                    "tier": tier,
                    "score": event["score"],
                    "decided_by": _decided(table.index, tried, row, event["decided_by"], named, item.period),
                    "own_share": _own_share(table.index, tried, row),
                    "members": {"kept": kept, "lost": lost},
                    "cited": len(row["cited"]),
                }
            )
        for entries in printed.values():
            entries.sort(key=lambda entry: (-entry["score"], entry["id"]))
        campaigns[name] = {
            "period": found.period,
            "periods": [{"key": key, "events": printed[key]} for key in found.keys if key in printed],
        }
    return {
        "tiers": [tier for tier in TIERS if tier in tiers],
        "reasons": {event_type: reason_of(table.index, event_type) for event_type in sorted(listed)},
        "campaigns": campaigns,
    }


def words_of(values: Sequence[str]) -> list[str]:
    """The words of ``--text``: comma-separated and repeatable; ``ViewError`` for an empty one."""
    words: list[str] = []
    for value in values:
        for word in value.split(","):
            if not word.strip():
                raise ViewError("--text needs a word; an empty one matches nothing")
            words.append(word.strip())
    return words


def text_matches(row: Mapping[str, Any], words: Sequence[str]) -> bool:
    """Whether any of ``words`` occurs, in any case, in the row's label or the name of any of its entities."""
    haystacks = [row["label"], *(ref["name"] for ref in row["entities"] if ref["name"])]
    return any(word.casefold() in haystack.casefold() for word in words for haystack in haystacks)


def _concern_ids(
    table: CalibrationTable, campaigns: Sequence[str], concerns: Sequence[str]
) -> dict[str, list[frozenset[str]]] | None:
    """Per campaign, the entities each of ``concerns`` ever stood for, by the names view's resolver; ``None`` without
    concerns. A campaign that has no entity of a name keeps none of the events. ``ViewError`` for a name no campaign
    has."""
    if not concerns:
        return None
    found: dict[str, list[frozenset[str]]] = {}
    for campaign in campaigns:
        resolver = CampaignNames.of(table.rows[campaign], table.index["names"].get(campaign, {}))
        found[campaign] = [
            frozenset(entity for entity, exact in resolver.lookup(concern) if exact) for concern in concerns
        ]
    for at, concern in enumerate(concerns):
        if not any(ids[at] for ids in found.values()):
            raise ViewError(f"no nation or faction is ever named {concern!r}")
    return found


def reason_of(index: Index, event_type: str) -> dict[str, Any]:
    """The type's principle, what applies it and its status, as ``replayed_reason`` reads them from the index."""
    reason = replayed_reason(index, event_type)
    return {
        "principle": reason["principle"],
        "because": reason["because"],
        "status": reason["status"],
        "text": reason_text(index, event_type),
    }


# --- Text ------------------------------------------------------------------------------------------------------


def render_events(view: Mapping[str, Any], one_line: bool = False) -> list[str]:
    lines = [f"events view - the {', '.join(view['tiers'])} events"]
    if not view["reasons"]:
        return [*lines, "", "no events"]
    if one_line:
        for name, campaign in view["campaigns"].items():
            for entry in campaign["periods"]:
                lines += ["", f"{name} - {entry['key']} - {len(entry['events'])} events"]
                lines += [f"  {_event_line(event)}" for event in entry["events"]]
        return lines
    lines += ["", "reasons"]
    lines += [f"  {event_type}   {reason['text']}" for event_type, reason in view["reasons"].items()]
    for name, campaign in view["campaigns"].items():
        for entry in campaign["periods"]:
            events = entry["events"]
            lines += ["", f"{name} - {entry['key']} - {len(events)} events"]
            for event in events[:EVENTS_CAP]:
                lines += _event_text(event)
            if len(events) > EVENTS_CAP:
                lines.append(f"  ... {len(events) - EVENTS_CAP} more cut; --format json lists all")
    return lines


def _event_line(event: Mapping[str, Any]) -> str:
    level = LEVEL_NAMES.get(event["level"], event["level"])
    date = f" @{event['date']}" if event["date"] else ""
    return f"{event['label']}{date} - {event['type']} - {level} - {_tier_text(event)} - score {event['score']}"


def _tier_text(event: Mapping[str, Any]) -> str:
    """The event's tier at the replayed state, and at the code's where that differs; ``none`` where a state does not
    count the row."""
    replay, code = event["tier"]["replay"] or "none", event["tier"]["code"] or "none"
    return replay if replay == code else f"{replay} (code: {code})"


def _event_text(event: Mapping[str, Any]) -> list[str]:
    level = LEVEL_NAMES.get(event["level"], event["level"])
    if event["code_level"] != event["level"]:
        level += f" (code: {LEVEL_NAMES.get(event['code_level'], event['code_level'])})"
    lines = [
        f"  {event['label']}{_at(event)}",
        f"    {event['type']} - {level} - {_tier_text(event)} - score {event['score']} - cited {event['cited']}",
        f"    decided by {_decided_text(event['decided_by'])}",
    ]
    members = event["members"]
    if members["kept"] or members["lost"]:
        names = [f"{item['label']}{_at(item)}" for item in members["kept"][:MEMBERS_SHOWN]]
        rest = len(members["kept"]) - MEMBERS_SHOWN
        digest = f"{len(members['kept'])} members: {', '.join(names)}" + (f", +{rest} more" if rest > 0 else "")
        if members["lost"]:
            digest += f"; lost {len(members['lost'])}"
        lines.append(f"    {digest}")
    return lines


def _at(entry: Mapping[str, Any]) -> str:
    return f" @{entry['at']}" if entry.get("at") else ""


def _decided_text(decided: Mapping[str, Any]) -> str:
    if decided["kind"] == "cited":
        return f"cited event {decided['label']}{_at(decided)}"
    if decided["kind"] == "rule":
        return f"context rule {decided['rule']}"
    if decided["kind"] == "base":
        return "its base level"
    shares = ", ".join(f"{item['measure']} {item['share']:.3g}" for item in decided["shares"])
    scaling = decided["scaling"]
    text = f"own share {shares}" + ("" if scaling is None else f" on scaling {scaling}")
    if "rise" in decided:
        drop = "" if decided["drop"] is None else f", drop {decided['drop']:.3g}"
        text += f" (rise {decided['rise']:.3g}{drop})"
    return text


@dataclass(frozen=True)
class EventsOptions:
    """The events view's options: the names it keeps the events of (``--concern``), the tiers it lists (``--tier``)
    and the words it keeps the events of (``--text``)."""

    concerns: tuple[str, ...]
    tiers: frozenset[str]
    words: tuple[str, ...]


def _options(given: Given) -> EventsOptions:
    return EventsOptions(tuple(given.concerns), frozenset(given.tiers), tuple(words_of(given.text)))


def _build(shared: Shared, options: EventsOptions) -> dict[str, Any]:
    return events_view(
        shared.table,
        shared.state,
        shared.result,
        shared.baseline,
        shared.listing,
        shared.types,
        shared.chosen,
        options.concerns,
        options.tiers,
        options.words,
    )


def _render(view: Mapping[str, Any], printing: Printing) -> list[str]:
    return ["", *render_events(view, printing.one_line)]


EVENTS: Declaration[EventsOptions] = Declaration(
    name="events",
    traits=Traits(per_period=True, atomic=True),
    options=_options,
    build=_build,
    render=_render,
    owns=("--text", "--one-line", "--concern", "--tier"),
)
