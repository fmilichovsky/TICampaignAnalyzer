"""Chapters of a narrator package under a token budget. See ADR-0015 and ADR-0025.

A chapter package selects entries of the package, or keys of one, and never rewrites one, so an ID means the same event
in both. Continuity is built from the package, never from earlier prose, so a plan is deterministic.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Iterable, Mapping, Sequence, Set
from dataclasses import dataclass
from typing import Any

from ..config import NarratorSettings
from ..rendering.json_report import GDP_BN
from .request import build_request, chapter_package, digest, prompt_version, render_request

SIGNIFICANCE = ("trivial", "minor", "major", "campaign_defining")
RECALLED_FROM = "major"
NARRATIVE_WEIGHTS = {"trivial": 0, "minor": 1, "major": 2, "campaign_defining": 4}
"""Trivial narrative events add detail, never length; an unknown significance counts as minor."""
WORDS_PER_WEIGHT = 6
"""The length asked for when none is given: words per point of narrative weight."""
TOKENS_PER_WORD = 1.5
"""Output tokens per word of prose, footnotes and headings included."""
PROSE_SHARE = 0.5
"""The part of ``max_output_tokens`` a chapter's length may take; the rest is left for reasoning."""
REDUCTIONS = ("atomic_dropped",)
"""Set only on a chapter of a single interval (ADR-0025)."""
PLANNER_KEYS = (
    "max_input_tokens",
    "max_output_tokens",
    "chars_per_token",
)
"""Recorded in ``plan.json``; the other provider keys never change a plan."""
COST_PARTS = (
    "prompt",
    "recalled_digest",
    "situation_reports",
    "told_here_self_contained",
    "told_here_ends_later",
    "told_here_began_before",
    "told_earlier",
)
"""The parts of a minimum interval cost, in the order ``costs.json`` lists them."""
VIEW_KEYS = (
    "id",
    "event_type",
    "status",
    "confidence",
    "significance",
    "start",
    "start_basis",
    "end",
    "end_basis",
    "open",
    "roles",
)
"""What a view keeps of its package entry (ADR-0025); a view of a development running past its chapter takes
``STANDING_KEYS`` from its standing instead."""
STANDING_KEYS = ("attributes", "roles", "end", "end_basis", "open")
"""What a standing in an entry's ``standings`` holds, and what a view takes from it."""
DIGEST_KEYS = ("id", "event_type", "significance", "start", "end", "roles")
"""What a digest in ``continuity.earlier`` keeps of its package entry; its ``roles`` name each entity by ``ref``
alone, the glossary giving the name."""
ATOMIC_PART = "atomic_stream"
"""The part a planned chapter adds to ``COST_PARTS``: the atomic events and inferences of its intervals."""


@dataclass(frozen=True)
class Chapter:
    """``first`` and ``last`` are inclusive interval positions in the package; ``reduction`` is one of
    ``REDUCTIONS``."""

    first: int
    last: int
    atomic: bool = True
    reduction: str | None = None


@dataclass(frozen=True)
class PlannedChapter:
    chapter: Chapter
    index: int
    part: str
    covers: tuple[str, str]
    narrative_events: int
    continuing: int
    recalled: int
    estimate: int
    request: dict[str, Any]

    @property
    def request_sha256(self) -> str:
        return hashlib.sha256(render_request(self.request).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ChapterPlan:
    package_sha256: str
    options: dict[str, str]
    length: int | None
    settings: NarratorSettings
    chapters: tuple[PlannedChapter, ...]

    def to_dict(self) -> dict[str, Any]:
        """No time and no path, so the same inputs give the same bytes."""
        return {
            "prompt_version": prompt_version(),
            "package_sha256": self.package_sha256,
            "settings": {key: getattr(self.settings, key) for key in PLANNER_KEYS},
            "request": {**self.options, **({} if self.length is None else {"length": self.length})},
            "chapters": [
                {
                    "index": planned.index,
                    "part": planned.part,
                    "covers": {"from": planned.covers[0], "to": planned.covers[1]},
                    "intervals": planned.chapter.last - planned.chapter.first + 1,
                    "narrative_events": planned.narrative_events,
                    "continuing": planned.continuing,
                    "recalled": planned.recalled,
                    "estimate": planned.estimate,
                    "reduction": planned.chapter.reduction,
                    "atomic": planned.chapter.atomic,
                    "request_sha256": planned.request_sha256,
                }
                for planned in self.chapters
            ],
        }


@dataclass(frozen=True)
class OverBudget:
    """A single interval whose request, without atomic stream, needs more than the budget: ``input`` tokens for the
    request, or ``output`` tokens for the length its narrative weight asks for."""

    interval: str
    needed: int
    budget: int
    kind: str = "input"


def narrative_weight(narrative_events: Iterable[Mapping[str, Any]]) -> int:
    """Members are told through the narrative event they belong to, so they add none."""
    return sum(
        NARRATIVE_WEIGHTS.get(str(event.get("significance")), 1)
        for event in narrative_events
        if "member_of" not in event
    )


def validate(package: object) -> dict[str, Any]:
    if not isinstance(package, dict) or not all(
        isinstance(package.get(key), list) for key in ("saves", "intervals", "narrative", "glossary")
    ):
        raise ValueError("not a narrator package: run tinarrative events with --narrative --format json")
    for interval in package["intervals"]:
        if not isinstance(interval, dict) or not all(
            isinstance(interval.get(key), str) for key in ("key", "not_before", "date")
        ):
            raise ValueError("not a narrator package: an interval has no key or dates")
    return package


def base_options(*, citations: str | None = None, style: str | None = None) -> dict[str, str]:
    chosen = {"citations": citations, "style": style}
    return {key: value for key, value in chosen.items() if value}


def estimate(request: Mapping[str, Any], chars_per_token: float) -> int:
    characters = len(request["system"]) + sum(len(message["content"]) for message in request["messages"])
    return math.ceil(characters / chars_per_token)


def referenced(node: Any) -> set[str]:
    """Includes the faction keys of ``shares`` and the ref strings of ``allies``."""
    if isinstance(node, dict):
        found = {node["ref"]} if isinstance(node.get("ref"), str) else set()
        if isinstance(node.get("shares"), dict):
            found.update(node["shares"])
        if isinstance(node.get("allies"), list):
            found.update(ally for ally in node["allies"] if isinstance(ally, str))
        for value in node.values():
            found |= referenced(value)
        return found
    if isinstance(node, list):
        return set().union(*(referenced(item) for item in node)) if node else set()
    return set()


def glossary_for(glossary: Sequence[Mapping[str, Any]], refs: set[str], closing: str) -> list[Mapping[str, Any]]:
    """The entries of ``refs``, each as of the ``closing`` save (the glossary module documents the dated shape).

    ``name`` is the one borne at that save, ``former_names`` the earlier ones, and ``same_name_as`` the entities of
    ``refs`` that had shared a name with it by then. An entity named only after that save keeps its first name."""
    return [_glossary_entry(entry, refs, closing) for entry in glossary if entry["ref"] in refs]


def _glossary_entry(entry: Mapping[str, Any], refs: set[str], closing: str) -> Mapping[str, Any]:
    view = {key: value for key, value in entry.items() if key not in ("since", "former_names", "same_name_as")}
    if entry.get("former_names"):
        runs = [*entry["former_names"], {"name": entry["name"], "from": entry["since"]}]
        borne = [run for run in runs if run["from"] <= closing] or runs[:1]
        view["name"] = borne[-1]["name"]
        if len(borne) > 1:
            view["since"] = borne[-1]["from"]
            view["former_names"] = borne[:-1]
    shared = [other for other in entry.get("same_name_as", ()) if other["ref"] in refs and other["from"] <= closing]
    if shared:
        view["same_name_as"] = shared
    return view


def plan_chapters(
    package: Mapping[str, Any],
    options: Mapping[str, str],
    settings: NarratorSettings,
    *,
    length: int | None = None,
) -> ChapterPlan | OverBudget:
    """Chapters by size (ADR-0025): the fewest that fit both budgets, then the smallest sum of squared estimates.

    A single interval that does not fit with its atomic stream is a chapter of its own without it; one that does not
    fit even so, or whose length needs more output than the budget, is ``OverBudget``. Without ``length``, the length
    is ``WORDS_PER_WEIGHT`` per point of narrative weight."""
    planner = _Planner(validate(dict(package)), options, settings, length)
    chapters = planner.plan()
    if isinstance(chapters, OverBudget):
        return chapters
    return planner.finish(chapters)


def minimum_interval_costs(
    package: Mapping[str, Any],
    options: Mapping[str, str],
    settings: NarratorSettings,
    *,
    length: int | None = None,
) -> dict[str, Any]:
    """The ``costs.json`` document: for each interval, the estimated tokens of the smallest request any chapter
    holding it can be, split into ``COST_PARTS``. No time and no path, so the same inputs give the same bytes."""
    planner = _Planner(validate(dict(package)), options, settings, length)
    return {"intervals": planner.interval_costs()}


def cost_parts(
    package: Mapping[str, Any],
    request: Mapping[str, Any],
    position_of: Mapping[str, int],
    first: int,
    last: int,
    chars_per_token: float,
    *,
    entries: Mapping[str, Mapping[str, Any]],
    atomic: bool = False,
) -> dict[str, int]:
    """The estimated tokens of ``request``, holding the chapter ``package`` of the intervals ``first`` to ``last``,
    by part: ``COST_PARTS``, then ``ATOMIC_PART`` when ``atomic``.

    Characters are turned into tokens by cumulative rounding, so the parts add up to the request's estimate. The
    prompt is what the other parts leave: the system text, the request framing, the glossary and the package around
    the parts. A narrative event is placed by the intervals ``position_of`` knows of its package entry in
    ``entries``, by ID, since the chapter may carry only a view of it.
    """
    told: dict[str, list[Mapping[str, Any]]] = {
        "told_here_self_contained": [],
        "told_here_ends_later": [],
        "told_here_began_before": [],
    }
    for event in package["narrative"]:
        entry = entries[event["id"]]
        places = [position_of[key] for key in entry.get("intervals") or () if key in position_of]
        if any(place < first for place in places):
            told["told_here_began_before"].append(event)
        elif entry.get("open") is True or any(place > last for place in places):
            told["told_here_ends_later"].append(event)
        else:
            told["told_here_self_contained"].append(event)
    continuity = package["continuity"]
    sizes = {
        "recalled_digest": _listed(continuity["earlier"]),
        "situation_reports": _listed(package["saves"]),
        **{name: _listed(events) for name, events in told.items()},
        "told_earlier": _listed(continuity["continuing"]),
    }
    names = list(COST_PARTS)
    if atomic:
        sizes[ATOMIC_PART] = sum(
            _listed(interval["events"]) + _listed(interval["inferred"] or []) for interval in package["intervals"]
        )
        names.append(ATOMIC_PART)
    total = len(request["system"]) + sum(len(message["content"]) for message in request["messages"])
    sizes["prompt"] = total - sum(sizes.values())
    parts: dict[str, int] = {}
    below = used = 0
    for name in names:
        used += sizes[name]
        reach = math.ceil(used / chars_per_token)
        parts[name] = reach - below
        below = reach
    return parts


def chapter_costs(plan: ChapterPlan, package: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Each planned chapter's request split into ``COST_PARTS`` and ``ATOMIC_PART``, with the span and interval count
    the cost chart shows it under. ``package`` is the package the plan was made from."""
    position_of = {interval["key"]: position for position, interval in enumerate(package["intervals"])}
    entries = {event["id"]: event for event in package["narrative"]}
    return [
        {
            "index": planned.index,
            "covers": {"from": planned.covers[0], "to": planned.covers[1]},
            "intervals": planned.chapter.last - planned.chapter.first + 1,
            "parts": cost_parts(
                chapter_package(planned.request),
                planned.request,
                position_of,
                planned.chapter.first,
                planned.chapter.last,
                plan.settings.chars_per_token,
                entries=entries,
                atomic=True,
            ),
        }
        for planned in plan.chapters
    ]


def filing_position(
    event: Mapping[str, Any],
    intervals: Sequence[Mapping[str, Any]],
    interval_position: Mapping[str, int] | None = None,
) -> int:
    """The position in ``intervals`` a narrative event is filed at: the interval it starts in, whatever its start
    basis (ADR-0025), else its first of ``intervals`` keys, else the interval by which it was known (its ``end``).
    ``interval_position`` maps each key to its position; built from ``intervals`` when ``None``."""
    positions = interval_position or {interval["key"]: position for position, interval in enumerate(intervals)}
    start, end = event.get("start"), event.get("end")
    if isinstance(start, str):
        position = 0
        for candidate, interval in enumerate(intervals):
            if interval["not_before"] <= start:
                position = candidate
        return position
    keys = [key for key in event.get("intervals") or () if key in positions]
    if keys:
        return positions[keys[0]]
    if isinstance(end, str):
        for candidate, interval in enumerate(intervals):
            if interval["date"] >= end:
                return candidate
        return len(intervals) - 1
    return 0


class _Planner:
    def __init__(
        self,
        package: dict[str, Any],
        options: Mapping[str, str],
        settings: NarratorSettings,
        length: int | None,
    ) -> None:
        if not package["intervals"]:
            raise ValueError("nothing to narrate: the package holds no interval")
        self.package = package
        self.options = dict(options)
        self.settings = settings
        self.weight = narrative_weight(package["narrative"])
        self.length = length if length is not None else (self.weight * WORDS_PER_WEIGHT or None)
        self.prose_words = settings.max_output_tokens * PROSE_SHARE / TOKENS_PER_WORD
        self.intervals: list[dict[str, Any]] = package["intervals"]
        self.save_position = {save["key"]: position for position, save in enumerate(package["saves"])}
        self.interval_position = {interval["key"]: position for position, interval in enumerate(self.intervals)}
        interval_position = self.interval_position
        self.starts = [filing_position(event, self.intervals, interval_position) for event in package["narrative"]]
        self.events: dict[str, Mapping[str, Any]] = {event["id"]: event for event in package["narrative"]}
        self.narrative_ids = frozenset(self.events)
        self.placed: dict[str, set[int]] = {
            event["id"]: {interval_position[key] for key in event.get("intervals") or () if key in interval_position}
            for event in package["narrative"]
        }
        for position, interval in enumerate(self.intervals):
            for event in self._atomic(interval):
                self.events.setdefault(event["id"], event)
                self.placed.setdefault(event["id"], set()).add(position)
        self.estimates: dict[tuple[int, int], int] = {}

    @staticmethod
    def _atomic(interval: Mapping[str, Any]) -> list[Mapping[str, Any]]:
        return [*(interval.get("events") or ()), *(interval.get("inferred") or ())]

    # Planning

    def plan(self) -> list[Chapter] | OverBudget:
        """A single interval that does not fit with its atomic stream is a chapter of its own, so it bounds the
        stretches that are balanced around it."""
        chapters: list[Chapter] = []
        first = 0
        for position in range(len(self.intervals)):
            single = self._single(position)
            if isinstance(single, OverBudget):
                return single
            if single.reduction is not None:
                chapters += [*self._balanced(first, position - 1), single]
                first = position + 1
        return [*chapters, *self._balanced(first, len(self.intervals) - 1)]

    def _single(self, position: int) -> Chapter | OverBudget:
        """One interval as the smallest chapter holding it: with its atomic stream when that fits."""
        interval = self.intervals[position]["key"]
        alone = Chapter(position, position)
        if self._over_output(alone):
            needed = math.ceil(math.ceil(self._words(alone)) * TOKENS_PER_WORD / PROSE_SHARE)
            return OverBudget(interval, needed, self.settings.max_output_tokens, kind="output")
        if self._fits(position, position):
            return alone
        bare = Chapter(position, position, atomic=False, reduction="atomic_dropped")
        needed = self._estimate(bare)
        if needed > self.settings.max_input_tokens:
            return OverBudget(interval, needed, self.settings.max_input_tokens)
        return bare

    def _balanced(self, first: int, last: int) -> list[Chapter]:
        """The intervals ``first`` to ``last``, each fitting alone, in the fewest chapters, then the smallest sum of
        squared estimates; a tie keeps the earlier cut.

        A longer chapter is taken to cost no less, so filling greedily from either end gives the fewest chapters,
        and the starts of the two bound where each chapter of any such plan can start.
        """
        if first > last:
            return []
        latest = self._greedy(range(first, last + 1), lambda start, end: self._fits(start, end))
        ends = sorted(self._greedy(range(last, first - 1, -1), lambda end, start: self._fits(start, end)))
        earliest = [first, *(end + 1 for end in ends[:-1])]
        if len(earliest) != len(latest):
            # Only possible where a longer chapter costs less; the fewer chapters win, unbalanced.
            fewer = latest if len(latest) <= len(earliest) else earliest
            return self._chapters(fewer, last)
        windows = [range(low, high + 1) for low, high in zip(earliest, latest, strict=True)]
        # best[start] for the chapters from ``start`` to the end: the sum of squares and the starts after it.
        best: dict[int, tuple[int, tuple[int, ...]]] = {last + 1: (0, ())}
        for window, after in zip(reversed(windows), [[last + 1], *reversed(windows[1:])], strict=False):
            found: dict[int, tuple[int, tuple[int, ...]]] = {}
            for start in window:
                for following in after:
                    if following <= start or following not in best:
                        continue
                    if not self._fits(start, following - 1):
                        break
                    cost = self._cached_estimate(start, following - 1) ** 2 + best[following][0]
                    if start not in found or cost < found[start][0]:
                        found[start] = (cost, (following, *best[following][1]))
            best = found
        return self._chapters([first, *best[first][1][:-1]], last)

    @staticmethod
    def _greedy(positions: range, fits: Callable[[int, int], bool]) -> list[int]:
        """Where each chapter opens when filling from the first of ``positions`` on, as far as ``fits(opening,
        position)`` allows; ``positions`` may run backwards."""
        starts: list[int] = []
        ordered = list(positions)
        index = 0
        while index < len(ordered):
            starts.append(ordered[index])
            reach = index
            while reach + 1 < len(ordered) and fits(ordered[index], ordered[reach + 1]):
                reach += 1
            index = reach + 1
        return starts

    @staticmethod
    def _chapters(starts: Sequence[int], last: int) -> list[Chapter]:
        return [Chapter(start, end - 1) for start, end in zip(starts, [*starts[1:], last + 1], strict=True)]

    def _fits(self, first: int, last: int) -> bool:
        """Whether the intervals ``first`` to ``last`` fit as one chapter with their atomic stream."""
        chapter = Chapter(first, last)
        return not self._over_output(chapter) and self._cached_estimate(first, last) <= self.settings.max_input_tokens

    def _cached_estimate(self, first: int, last: int) -> int:
        """``_estimate`` of the intervals ``first`` to ``last`` with their atomic stream, computed once."""
        key = (first, last)
        if key not in self.estimates:
            self.estimates[key] = self._estimate(Chapter(first, last))
        return self.estimates[key]

    def _over_output(self, chapter: Chapter) -> bool:
        return math.ceil(self._words(chapter)) > self.prose_words

    def _words(self, chapter: Chapter) -> float:
        """The chapter's share of the length before rounding, as ``_shares`` gives it."""
        if self.length is None:
            return 0.0
        if self.weight:
            return self.length * narrative_weight(self._narrative_events(chapter)) / self.weight
        return self.length * (chapter.last - chapter.first + 1) / len(self.intervals)

    def _estimate(self, chapter: Chapter) -> int:
        """Values not known yet are taken at their largest, so a final request never exceeds its estimate."""
        widest = len(self.intervals)
        request = self._request(chapter, index=widest, count=widest, part="middle", length=self.length)
        return estimate(request, self.settings.chars_per_token)

    def interval_costs(self) -> list[dict[str, Any]]:
        """Each interval as a chapter of its own without atomic stream, as ``_estimate`` takes it."""
        widest = len(self.intervals)
        position_of = {interval["key"]: position for position, interval in enumerate(self.intervals)}
        costs = []
        for position, interval in enumerate(self.intervals):
            chapter = Chapter(position, position, atomic=False, reduction="atomic_dropped")
            package = self.chapter_package(chapter, index=widest, count=widest, part="middle")
            options = self._options(chapter, index=widest, count=widest, part="middle", length=self.length)
            request = build_request(package, options)
            parts = cost_parts(
                package,
                request,
                position_of,
                chapter.first,
                chapter.last,
                self.settings.chars_per_token,
                entries=self.events,
            )
            costs.append(
                {
                    "key": interval["key"],
                    "not_before": interval["not_before"],
                    "date": interval["date"],
                    "total": estimate(request, self.settings.chars_per_token),
                    "parts": parts,
                }
            )
        return costs

    # Requests

    def finish(self, chapters: Sequence[Chapter]) -> ChapterPlan:
        count = len(chapters)
        shares = self._shares(chapters)
        planned: list[PlannedChapter] = []
        for position, chapter in enumerate(chapters):
            part = _part(position, count)
            request = self._request(chapter, index=position + 1, count=count, part=part, length=shares[position])
            continuity = self._continuity(chapter)
            planned.append(
                PlannedChapter(
                    chapter=chapter,
                    index=position + 1,
                    part=part,
                    covers=self._covers(chapter),
                    narrative_events=len(self._narrative_events(chapter)),
                    continuing=len(continuity["continuing"]),
                    recalled=len(continuity["earlier"]),
                    estimate=estimate(request, self.settings.chars_per_token),
                    request=request,
                )
            )
        return ChapterPlan(
            package_sha256=digest(self.package),
            options=self.options,
            length=self.length,
            settings=self.settings,
            chapters=tuple(planned),
        )

    def _shares(self, chapters: Sequence[Chapter]) -> list[int | None]:
        """Rounded by largest remainder so the shares add up to ``length``."""
        if self.length is None:
            return [None] * len(chapters)
        weights = [narrative_weight(self._narrative_events(chapter)) for chapter in chapters]
        if not self.weight:
            weights = [chapter.last - chapter.first + 1 for chapter in chapters]
        total = sum(weights)
        exact = [self.length * weight / total for weight in weights]
        shares = [math.floor(value) for value in exact]
        order = sorted(range(len(chapters)), key=lambda position: (shares[position] - exact[position], position))
        for position in order[: self.length - sum(shares)]:
            shares[position] += 1
        return [share or None for share in shares]

    def _request(self, chapter: Chapter, *, index: int, count: int, part: str, length: int | None) -> dict[str, Any]:
        options = self._options(chapter, index=index, count=count, part=part, length=length)
        return build_request(self.chapter_package(chapter, index=index, count=count, part=part), options)

    def _options(self, chapter: Chapter, *, index: int, count: int, part: str, length: int | None) -> dict[str, str]:
        covers = self._covers(chapter)
        options = {
            "chapter": f"{index} of {count}",
            "part": part,
            "covers": f"{covers[0][:10]} to {covers[1][:10]}",
            **self.options,
        }
        if length:
            options["length"] = f"about {length} words"
        return options

    # Chapter packages

    def chapter_package(self, chapter: Chapter, *, index: int, count: int, part: str) -> dict[str, Any]:
        narrative_events = self._narrative_events(chapter)
        continuity = self._continuity(chapter)
        roots = [*narrative_events, *continuity["continuing"]]
        kept = self._closure(roots) if chapter.atomic else set()
        intervals = [
            {
                **interval,
                "events": [event for event in interval.get("events") or () if event["id"] in kept],
                "inferred": None
                if interval.get("inferred") is None
                else [event for event in interval["inferred"] if event["id"] in kept],
            }
            for interval in self.intervals[chapter.first : chapter.last + 1]
        ]
        atomic = [event for interval in intervals for event in self._atomic(interval)]
        listed = {
            event["id"] for event in (*narrative_events, *continuity["continuing"], *continuity["earlier"], *atomic)
        }
        narrative_events = [_unplaced(_resolving(event, listed)) for event in narrative_events]
        continuity["continuing"] = [_unplaced(_resolving(event, listed)) for event in continuity["continuing"]]
        refs = referenced([narrative_events, continuity, atomic])
        told = referenced([narrative_events, continuity["continuing"], atomic])
        saves = [self._pruned(save, refs, told) for save in self._saves(chapter)]
        covers = self._covers(chapter)
        restricted: dict[str, Any] = {}
        for key, value in self.package.items():
            restricted[key] = {"saves": saves, "intervals": intervals, "narrative": narrative_events}.get(key, value)
        restricted["chapter"] = {
            "index": index,
            "count": count,
            "part": part,
            "covers": {"from": covers[0], "to": covers[1]},
        }
        restricted["continuity"] = continuity
        restricted["glossary"] = glossary_for(
            self.package["glossary"],
            referenced({key: value for key, value in restricted.items() if key != "glossary"}),
            covers[1],
        )
        return restricted

    def _narrative_events(self, chapter: Chapter) -> list[Mapping[str, Any]]:
        """The narrative events filed in the chapter: in full when their episode ends inside it, else as ``_view``.

        A member listed as a digest is kept as it is: it carries no constituents or attributes to select. Neither has
        an event the package places nowhere: there is no later part to leave out.
        """
        return [
            self._view(event, chapter) if self._runs_past(event, chapter) else _told(event)
            for event in self._filed(chapter)
        ]

    def _filed(self, chapter: Chapter) -> list[Mapping[str, Any]]:
        """The package's narrative events filed in the chapter."""
        return [
            event
            for event, start in zip(self.package["narrative"], self.starts, strict=True)
            if chapter.first <= start <= chapter.last
        ]

    def _runs_past(self, event: Mapping[str, Any], chapter: Chapter) -> bool:
        end = self._end(event)
        return "member_of" not in event and end is not None and end > chapter.last

    def _continuity(self, chapter: Chapter) -> dict[str, Any]:
        """Earlier narrative events active in the chapter, as ``_view``, and a capped digest of the others from
        ``RECALLED_FROM``.

        A member listed as a digest is neither: the narrative event it belongs to carries it.
        """
        before = [
            (position, event)
            for position, (event, start) in enumerate(zip(self.package["narrative"], self.starts, strict=True))
            if start < chapter.first and "member_of" not in event
        ]
        views = [self._view(event, chapter) for _, event in before if self._inside(event["id"], chapter)]
        active = self._active(views, chapter)
        continuing = [view for view in views if view["id"] in active]
        told = {event["id"] for event in continuing}
        floor = SIGNIFICANCE.index(RECALLED_FROM)
        candidates = [
            (position, event) for position, event in before if event["id"] not in told and _rank(event) >= floor
        ]
        # The most significant first, then the latest; the kept ones are listed in package order.
        ranked = sorted(
            candidates, key=lambda item: (_rank(item[1]), _sort_text(item[1].get("start")), item[0]), reverse=True
        )
        recalled = sorted(position for position, _ in ranked[: self.settings.recalled_narrative_events])
        narrative = self.package["narrative"]
        return {
            "continuing": continuing,
            "earlier": [self._digest(narrative[position], chapter) for position in recalled],
            "earlier_omitted": len(candidates) - len(recalled),
        }

    def _active(self, views: Sequence[Mapping[str, Any]], chapter: Chapter) -> set[str]:
        """The IDs of the ``views`` with something the chapter tells (ADR-0025): a constituent filed in the chapter
        or itself active there, or an atomic one. Without the atomic stream, an atomic constituent counts only for a
        view with attributes; a member of a group told earlier never counts."""
        filed = {event["id"] for event in self._filed(chapter)}
        active: set[str] = set()
        while True:
            # A development active through another one waits for it; the set only grows, so this ends.
            found = {
                view["id"]
                for view in views
                if any(
                    identifier in filed
                    or identifier in active
                    or (identifier not in self.narrative_ids and (chapter.atomic or "attributes" in view))
                    for identifier in view["constituents"]
                )
            }
            if found == active:
                return active
            active = found

    def _view(self, event: Mapping[str, Any], chapter: Chapter) -> dict[str, Any]:
        """A narrative event as ``chapter`` carries its own part of it, selected from its entry (ADR-0025):
        ``VIEW_KEYS`` and the constituents inside the chapter.

        Running past the chapter, it is its standing at the chapter's closing save: ``STANDING_KEYS`` from the latest
        standing by the chapter's last interval and ``as_of``, the date of that standing's save. One with no standing
        by then had nothing judged yet: it keeps only what never changes, and ``as_of`` is the chapter's closing save.
        An entry without ``standings`` keeps its own keys and has its attributes only in the chapter of ``_end``.
        """
        view: dict[str, Any] = {key: event[key] for key in VIEW_KEYS if key in event}
        view["constituents"] = [
            identifier for identifier in event.get("constituents") or () if self._inside(identifier, chapter)
        ]
        if self._stands(event, chapter):
            for key in STANDING_KEYS:
                view.pop(key, None)
            standing = self._standing(event, chapter)
            position, values = standing if standing is not None else (chapter.last, {})
            view.update({key: values[key] for key in STANDING_KEYS if key in values})
            view["as_of"] = self.intervals[position]["date"]
            return view
        end = self._end(event)
        if end is not None and chapter.first <= end <= chapter.last and "attributes" in event:
            view["attributes"] = event["attributes"]
        return view

    def _stands(self, event: Mapping[str, Any], chapter: Chapter) -> bool:
        """Whether ``chapter`` carries the event as a standing: it runs past the chapter and has standings."""
        end = self._end(event)
        return end is not None and end > chapter.last and isinstance(event.get("standings"), dict)

    def _standing(self, event: Mapping[str, Any], chapter: Chapter) -> tuple[int, Mapping[str, Any]] | None:
        """The latest of the event's standings by the chapter's last interval, with that interval's position."""
        found = [
            (self.interval_position[key], standing)
            for key, standing in event["standings"].items()
            if self.interval_position.get(key, chapter.last + 1) <= chapter.last
        ]
        return max(found, key=lambda item: item[0], default=None)

    def _digest(self, event: Mapping[str, Any], chapter: Chapter) -> dict[str, Any]:
        """An earlier development as the recall lists it; running past the chapter, its ``end`` and ``roles`` are
        those of its standing at the chapter's closing save."""
        digest = {key: event.get(key) for key in DIGEST_KEYS}
        if self._stands(event, chapter):
            standing = self._standing(event, chapter)
            digest.update({key: None if standing is None else standing[1].get(key) for key in ("end", "roles")})
        if digest["roles"]:
            digest["roles"] = [{**role, "entity": {"ref": role["entity"]["ref"]}} for role in digest["roles"]]
        return digest

    def _end(self, event: Mapping[str, Any]) -> int | None:
        """The interval position of a narrative event's last interval, open or not: its attributes summarise its
        constituents, so none reaches past the last one. ``None`` when the package places it nowhere."""
        return max(self.placed.get(event["id"]) or (), default=None)

    def _inside(self, identifier: str, chapter: Chapter) -> bool:
        """Whether an event the package places happens in one of the chapter's intervals."""
        return any(chapter.first <= position <= chapter.last for position in self.placed.get(identifier) or ())

    def _closure(self, roots: Iterable[Mapping[str, Any]]) -> set[str]:
        seen: set[str] = set()
        pending = [constituent for root in roots for constituent in root.get("constituents") or ()]
        while pending:
            identifier = pending.pop()
            if identifier in seen:
                continue
            seen.add(identifier)
            pending.extend((self.events.get(identifier) or {}).get("constituents") or ())
        return seen

    def _saves(self, chapter: Chapter) -> list[Mapping[str, Any]]:
        saves = self.package["saves"]
        opening = self.save_position.get(self.intervals[chapter.first]["key"])
        closing = self.save_position.get(self.intervals[chapter.last]["key"])
        positions = [*(() if not opening else (opening - 1,)), *(() if closing is None else (closing,))]
        return [saves[position] for position in positions]

    def _pruned(self, save: Mapping[str, Any], refs: set[str], told: set[str]) -> Mapping[str, Any]:
        """Keeps referenced nations and the largest economies.

        A landless nation is never ranked and is kept only when ``told`` holds it; a mention in an earlier digest does
        not keep it.
        """
        situation = save.get("situation")
        if not isinstance(situation, dict) or not isinstance(situation.get("nations"), list):
            return save
        nations: list[Mapping[str, Any]] = situation["nations"]
        landless = {position for position, nation in enumerate(nations) if _landless(nation)}
        ranked = sorted(
            (
                (gdp, position)
                for position, nation in enumerate(nations)
                if position not in landless and (gdp := _gdp(nation)) is not None
            ),
            key=lambda item: (-item[0], item[1]),
        )
        largest = {position for _, position in ranked[: self.settings.top_economies]}
        kept = [
            nation
            for position, nation in enumerate(nations)
            if (nation.get("nation") or {}).get("ref") in (told if position in landless else refs)
            or position in largest
        ]
        return {**save, "situation": {**situation, "nations": kept}}

    def _covers(self, chapter: Chapter) -> tuple[str, str]:
        return self.intervals[chapter.first]["not_before"], self.intervals[chapter.last]["date"]


def _part(position: int, count: int) -> str:
    if count == 1:
        return "whole"
    if position == 0:
        return "first"
    return "last" if position == count - 1 else "middle"


def _listed(items: Sequence[Any]) -> int:
    """The characters the items take in the request, without the brackets of their list."""
    return max(len(json.dumps(items, ensure_ascii=False, separators=(",", ":"))) - 2, 0)


def _rank(event: Mapping[str, Any]) -> int:
    significance = event.get("significance")
    return SIGNIFICANCE.index(significance) if significance in SIGNIFICANCE else -1


def _sort_text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _resolving(event: Mapping[str, Any], listed: Set[str]) -> Mapping[str, Any]:
    """``event`` with only the constituents ``listed`` holds, and none when nothing remains: the package already
    strips them, but a chapter lists less."""
    if "constituents" not in event:
        return event
    kept = [identifier for identifier in event["constituents"] if identifier in listed]
    rest = {key: value for key, value in event.items() if key != "constituents"}
    return {**rest, "constituents": kept} if kept else rest


def _unplaced(event: Mapping[str, Any]) -> Mapping[str, Any]:
    """``event`` without ``intervals``: the planner has placed it, and the chapter's reader has no use for the keys."""
    if "intervals" not in event:
        return event
    return {key: value for key, value in event.items() if key != "intervals"}


def _told(event: Mapping[str, Any]) -> Mapping[str, Any]:
    """An entry told in full: its standings are for the chapters it runs past."""
    if "standings" not in event:
        return event
    return {key: value for key, value in event.items() if key != "standings"}


def _landless(nation: Mapping[str, Any]) -> bool:
    regions = nation.get("regions")
    return isinstance(regions, int) and not isinstance(regions, bool) and regions == 0


def _gdp(nation: Mapping[str, Any]) -> float | None:
    statistics = nation.get("statistics")
    value = statistics.get(GDP_BN) if isinstance(statistics, dict) else None
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)
