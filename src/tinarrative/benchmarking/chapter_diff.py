"""What only the chapters change: the requests that two revisions' code plans from one package, compared as edits
grouped into edit patterns. ``package_diff_report`` writes it as a section of the package diff."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from .chapter_plans import ALIGNED, PLANS, SIDES, bounds_of, read_requests
from .metrics import request_package
from .package_diff import CHAPTER_UNIT, UNIT_DEPTH, Edit, OneSided, Pattern, Unit, Walk, group_edits, ungrouped

_REQUEST: Final = "request"
"""The member of a compared chapter that holds the request around its package."""
_PLACE_OPTIONS: Final = ("chapter", "part", "length")
_OPTION: Final = re.compile(r"[a-z_]+: ")
"""How a line of the request block that sets a request key starts."""


@dataclass(frozen=True)
class Moved:
    """A narrative event that the two sides tell in different chapters."""

    campaign: str
    chapters: tuple[int, int]
    """The number of the chapter each side tells it in."""
    before: Mapping[str, Any]
    after: Mapping[str, Any]


@dataclass
class ComparedChapters:
    """What one campaign's two plans of one package differ in, before any grouping."""

    campaign: str
    package: str
    """The side whose package both planned."""
    chapters: tuple[int, int]
    """How many chapters each side cuts."""
    same_bounds: bool
    all_paired: bool = True
    """Whether the compared chapters all have the same bounds on both sides."""
    unpaired: tuple[int, int] = (0, 0)
    """The chapters of each side without one of the same bounds, whose content is not compared."""
    told: tuple[int, int] = (0, 0)
    """The narrative events each side tells."""
    units: list[Unit] = field(default_factory=list)
    edits: list[Edit] = field(default_factory=list)
    moved: list[Moved] = field(default_factory=list)
    only_base: list[OneSided] = field(default_factory=list)
    only_head: list[OneSided] = field(default_factory=list)
    uncompared: int = 0
    """The narrative events told in a chapter whose bounds differ, so that what they carry may differ with them."""

    @property
    def matched_events(self) -> int:
        return sum(unit.narrative for unit in self.units)

    @property
    def differs(self) -> bool:
        return not self.same_bounds or bool(self.edits or self.moved or self.only_base or self.only_head)


@dataclass(frozen=True)
class Failure:
    """A side whose code could not plan a package."""

    campaign: str
    package: str
    side: str
    error: str


@dataclass(frozen=True)
class ChapterDiff:
    budget: int
    campaigns: tuple[ComparedChapters, ...]
    patterns: tuple[Pattern, ...]
    failures: tuple[Failure, ...]

    @property
    def differs(self) -> bool:
        """Whether the chapters differ in anything, their bounds included."""
        return any(campaign.differs for campaign in self.campaigns)

    @property
    def not_compared(self) -> tuple[str, ...]:
        """The campaigns neither of whose packages both sides could plan."""
        compared = {campaign.campaign for campaign in self.campaigns}
        return tuple(sorted({failure.campaign for failure in self.failures} - compared))


@dataclass(frozen=True)
class _Chapter:
    number: int
    intervals: tuple[str, ...]
    carried: dict[str, Any]
    """The chapter package but for its narrative events, and the request around it but for the system prompt."""
    told: list[dict[str, Any]]


def _chapters(requests: Sequence[Mapping[str, Any]]) -> list[_Chapter]:
    chapters = []
    for number, (request, intervals) in enumerate(zip(requests, bounds_of(requests), strict=True), start=1):
        message, *more = request["messages"]
        body, package = request_package(message["content"])
        around = message["content"].replace(body, "", 1).splitlines()
        options = dict(line.split(": ", 1) for line in around if _OPTION.match(line))
        rest = {key: value for key, value in request.items() if key not in ("system", "messages")}
        carried = {
            _REQUEST: {
                **rest,
                "options": options,
                "text": [line for line in around if line and not _OPTION.match(line)],
                "messages": [{**message, "content": None}, *more],
            },
            **package,
            "narrative": None,
        }
        chapters.append(_Chapter(number, tuple(intervals), carried, package["narrative"]))
    return chapters


def _without_place(carried: Mapping[str, Any]) -> dict[str, Any]:
    """A chapter without its number, part and length, which follow from how the other chapters are cut."""
    request = carried[_REQUEST]
    options = {key: value for key, value in request["options"].items() if key not in _PLACE_OPTIONS}
    rest = {key: value for key, value in carried.items() if key != "chapter"}
    return {**rest, _REQUEST: {**request, "options": options}}


def compare_chapters(
    campaign: str,
    package: str,
    base: Sequence[Mapping[str, Any]],
    head: Sequence[Mapping[str, Any]],
    aligned: Sequence[Mapping[str, Any]] = (),
) -> ComparedChapters:
    """Compare the requests both sides planned from ``package``'s side's package. Where their bounds differ, the
    content is compared with ``aligned``, head's plan at base's bounds, so that no edit comes from the bounds; without
    one, only in the chapters whose bounds are the same."""
    bounds = bounds_of(base), bounds_of(head)
    same = bounds[0] == bounds[1]
    if not same and bounds_of(aligned) == bounds[0]:
        head = aligned
    old, new = _chapters(base), _chapters(head)
    by_bounds = {chapter.intervals: chapter for chapter in new}
    pairs = [(chapter, by_bounds[chapter.intervals]) for chapter in old if chapter.intervals in by_bounds]
    found = ComparedChapters(
        campaign,
        package,
        chapters=(len(bounds[0]), len(bounds[1])),
        same_bounds=same,
        all_paired=len(pairs) == len(old) == len(new),
        unpaired=(len(old) - len(pairs), len(new) - len(pairs)),
        told=(sum(len(chapter.told) for chapter in old), sum(len(chapter.told) for chapter in new)),
    )
    walk = Walk(found)
    _compare_told(found, walk, old, new)
    for before, after in pairs:
        old_carried, new_carried = (
            side.carried if found.all_paired else _without_place(side.carried) for side in (before, after)
        )
        unit = walk.unit(CHAPTER_UNIT, f"chapters[{before.number}]", old_carried, new_carried)
        walk.value(unit, (), old_carried, new_carried, UNIT_DEPTH)
        walk.narrative_order(unit, *({event["id"]: event for event in side.told} for side in (before, after)))
    return found


def _compare_told(found: ComparedChapters, walk: Walk, old: Sequence[_Chapter], new: Sequence[_Chapter]) -> None:
    """Compare what each narrative event carries in the chapter that tells it. One told in a chapter that shares no
    interval with base's was filed elsewhere, and what it carries follows its chapter, so it counts as moved."""
    told = [{event["id"]: (chapter, event) for chapter in side for event in chapter.told} for side in (old, new)]
    for identifier, (chapter, event) in told[0].items():
        if identifier not in told[1]:
            found.only_base.append(OneSided(found.campaign, event))
            continue
        other, after = told[1][identifier]
        if chapter.intervals == other.intervals:
            unit = walk.unit(after["event_type"], identifier, event, after, narrative=True)
            walk.value(unit, (), event, after, 0)
        elif set(chapter.intervals).isdisjoint(other.intervals):
            found.moved.append(Moved(found.campaign, (chapter.number, other.number), event, after))
        else:
            found.uncompared += 1
    found.only_head.extend(
        OneSided(found.campaign, event) for identifier, (_, event) in told[1].items() if identifier not in told[0]
    )


def chapter_mismatches(diff: ChapterDiff) -> list[str]:
    """Every total of the chapters that does not match its groups."""
    problems = []
    for campaign in diff.campaigns:
        name = f"{campaign.campaign}, chapters"
        problems += ungrouped(name, campaign.campaign, campaign.edits, diff.patterns)
        shared = campaign.matched_events + len(campaign.moved) + campaign.uncompared
        for side, total, only in zip(SIDES, campaign.told, (campaign.only_base, campaign.only_head), strict=True):
            if total != shared + len(only):
                problems.append(
                    f"{name}: {side} tells {total:,} narrative events, but {shared:,} were matched and {len(only):,} "
                    "are only there"
                )
    return problems


def diff_chapters(plans: Path) -> ChapterDiff:
    """The chapter differences in an output directory of ``benchmark metrics plan``.

    Raises ``OSError``, ``ValueError``, ``KeyError`` or ``TypeError`` when it is not such a directory.
    """
    document = json.loads((plans / PLANS).read_text(encoding="utf-8"))
    campaigns = []
    failures = []
    for name, planned in document["campaigns"].items():
        failures += [Failure(name, **failure) for failure in planned["failures"]]
        if planned["package"] is not None:
            requests = [read_requests(plans / name / directory) for directory in (*SIDES, ALIGNED)]
            campaigns.append(compare_chapters(name, planned["package"], *requests))
    return ChapterDiff(
        budget=document["budget"],
        campaigns=tuple(campaigns),
        patterns=group_edits([edit for campaign in campaigns for edit in campaign.edits]),
        failures=tuple(failures),
    )
