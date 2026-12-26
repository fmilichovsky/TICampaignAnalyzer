"""The JSON report of an analyzed save sequence: the narrator package when narrative events are supplied."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from ..config import Settings
from ..grouping import CampaignGroup
from ..model.events import Event, Significance
from ..narrative.glossary import build_glossary
from ..sequence import IntervalResult, SequencePlan, situations
from .listing import Constituents, listing
from .trimming import member_digest, trim_package


def build_document(
    plan: SequencePlan,
    intervals: Sequence[IntervalResult],
    *,
    campaign: CampaignGroup,
    settings: Settings,
    narrative: Sequence[Event] | None,
    min_significance: Significance = Significance.TRIVIAL,
    constituents: Constituents = "none",
) -> dict[str, Any]:
    """The report document; events are chosen by ``listing``.

    Dropped events are counted (``omitted`` per interval, ``narrative_omitted``) so an omission is never hidden;
    state changes are never filtered.
    """
    document: dict[str, Any] = {"campaign": campaign.to_dict(), **plan.to_dict()}
    reports = situations(intervals)
    document["saves"] = [
        {**save, "situation": reports[position].to_dict() if position < len(reports) else None}
        for position, save in enumerate(document["saves"])
    ]
    chosen = listing(intervals, narrative, minimum=min_significance, constituents=constituents)
    document["min_significance"] = min_significance.value
    document["constituents"] = None if narrative is None else constituents
    document["settings"] = None if narrative is None else {"events": settings.to_dict()["events"]}
    listed = chosen.narrative
    document["narrative"] = None if listed is None else [_entry(event, chosen.digested) for event in listed]
    document["narrative_omitted"] = None if listed is None or narrative is None else len(narrative) - len(listed)
    rendered: list[dict[str, Any]] = []
    for interval in intervals:
        objective = chosen.kept(interval.objective)
        inferred = None if interval.inferred is None else chosen.kept(interval.inferred)
        entry = replace(interval, objective=objective, inferred=inferred).to_dict()
        entry["omitted"] = {
            "objective": len(interval.objective) - len(objective),
            "inferred": None
            if inferred is None or interval.inferred is None
            else len(interval.inferred) - len(inferred),
        }
        rendered.append(entry)
    document["intervals"] = rendered
    if narrative is None:
        document["glossary"] = None
        return document
    package = trim_package(document, top_economies=settings.narrator.top_economies)
    package["glossary"] = build_glossary(package)
    return package


def _entry(event: Event, digested: Mapping[str, str]) -> dict[str, Any]:
    entry = event.to_dict()
    member_of = digested.get(event.id)
    if member_of is None:
        return entry
    return member_digest(entry, member_of)
