"""Chapters of a narrator package under a token budget. See ADR-0015 and ADR-0025.

Continuity and shared diplomatic context come from the package, never from earlier prose.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..config import NarratorSettings
from ..rendering.trimming import MEMBER_OF, TOLD_BY, recalled_digest, trim_chapter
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
    TOLD_BY,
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


@dataclass(frozen=True)
class Chapter:
    """``first`` and ``last`` are inclusive interval positions in the package."""

    first: int
    last: int


@dataclass(frozen=True)
class _ChapterCost:
    tokens: int
    weight: float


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
                    "request_sha256": planned.request_sha256,
                }
                for planned in self.chapters
            ],
        }


@dataclass(frozen=True)
class OverBudget:
    """A single interval whose request needs more than the budget: ``input`` tokens for the request, or ``output``
    tokens for the length its narrative weight asks for."""

    interval: str
    needed: int
    budget: int
    kind: str = "input"


def narrative_weight(narrative_events: Iterable[Mapping[str, Any]]) -> int:
    """Members are told through the narrative event they belong to, so they add none."""
    return sum(
        NARRATIVE_WEIGHTS.get(str(event.get("significance")), 1)
        for event in narrative_events
        if MEMBER_OF not in event and TOLD_BY not in event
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


def glossary_for(glossary: Sequence[Mapping[str, Any]], refs: set[str], closing: str) -> list[Mapping[str, Any]]:
    """The entries of ``refs``, each as of the ``closing`` save (``rendering/glossary.py`` documents the dated shape).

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

    A single interval that does not fit, or whose length needs more output than the budget, is ``OverBudget``.
    Without ``length``, the length is ``WORDS_PER_WEIGHT`` per point of narrative weight."""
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
) -> dict[str, int]:
    """The estimated tokens of ``request``, holding the chapter ``package`` of the intervals ``first`` to ``last``,
    by part: ``COST_PARTS``.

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
    total = len(request["system"]) + sum(len(message["content"]) for message in request["messages"])
    sizes["prompt"] = total - sum(sizes.values())
    parts: dict[str, int] = {}
    below = used = 0
    for name in COST_PARTS:
        used += sizes[name]
        reach = math.ceil(used / chars_per_token)
        parts[name] = reach - below
        below = reach
    return parts


def chapter_costs(plan: ChapterPlan, package: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Each planned chapter's request split into ``COST_PARTS``, with the span and interval count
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
        self.length = length
        self.prose_words = settings.max_output_tokens * PROSE_SHARE / TOKENS_PER_WORD
        self.intervals: list[dict[str, Any]] = package["intervals"]
        self.save_position = {save["key"]: position for position, save in enumerate(package["saves"])}
        self.interval_position = {interval["key"]: position for position, interval in enumerate(self.intervals)}
        interval_position = self.interval_position
        self.starts = [filing_position(event, self.intervals, interval_position) for event in package["narrative"]]
        self.events: dict[str, Mapping[str, Any]] = {event["id"]: event for event in package["narrative"]}
        self.placed: dict[str, set[int]] = {
            event["id"]: {interval_position[key] for key in event.get("intervals") or () if key in interval_position}
            for event in package["narrative"]
        }
        self.costs: dict[Chapter, _ChapterCost] = {}

    # Planning

    def plan(self) -> list[Chapter] | OverBudget:
        """With a fixed length the denominator depends on the cuts. Check the rounded shares of each plan
        and, on overflow, compare cuts by the total and peak weights they produce."""
        singles = [Chapter(i, i) for i in range(len(self.intervals))]
        for chapter in singles:
            needed = self._cost(chapter).tokens
            if needed > self.settings.max_input_tokens:
                return OverBudget(self.intervals[chapter.first]["key"], needed, self.settings.max_input_tokens)
        self.singleton_prefix = [0.0]
        for chapter in singles:
            self.singleton_prefix.append(self.singleton_prefix[-1] + self._cost(chapter).weight)
        for chapter, words in zip(singles, self._shares(singles), strict=True):
            if words and words > self.prose_words:
                return self._overflow(chapter, words)
        chapters = self._balanced(0, len(self.intervals) - 1)
        if self._shares_fit(chapters):
            return chapters
        return self._rebalance(singles)

    def _shares_fit(self, chapters: Sequence[Chapter]) -> bool:
        return all((words or 0) <= self.prose_words for words in self._shares(chapters))

    def _rebalance(self, singles: list[Chapter]) -> list[Chapter]:
        """A fixed total can require extra cuts elsewhere to make room for a heavy chapter.
        Try increasing chapter counts, keeping the cheapest prefix for each end, total and peak weight."""
        prefixes: dict[tuple[int, float, float], tuple[int, list[Chapter]]] = {(0, 0, 0): (0, [])}
        while prefixes:
            following: dict[tuple[int, float, float], tuple[int, list[Chapter]]] = {}
            best: tuple[int, list[Chapter]] | None = None
            for (start, total, peak), (cost, prefix) in prefixes.items():
                for end in range(start, len(singles)):
                    if not self._fits(start, end):
                        break
                    chapter = Chapter(start, end)
                    measured = self._cost(chapter)
                    price = cost + measured.tokens**2
                    if end == len(singles) - 1:
                        if (best is None or price < best[0]) and self._shares_fit([*prefix, chapter]):
                            best = price, [*prefix, chapter]
                        continue
                    key = (end + 1, total + measured.weight, max(peak, measured.weight))
                    if key not in following or price < following[key][0]:
                        following[key] = price, [*prefix, chapter]
            if best is not None:
                return best[1]
            prefixes = following
        return singles

    def _overflow(self, chapter: Chapter, words: int) -> OverBudget:
        needed = math.ceil(words * TOKENS_PER_WORD / PROSE_SHARE)
        return OverBudget(self.intervals[chapter.first]["key"], needed, self.settings.max_output_tokens, kind="output")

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
                    cost = self._cost(Chapter(start, following - 1)).tokens ** 2 + best[following][0]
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
        """Whether the intervals ``first`` to ``last`` fit as one chapter."""
        chapter = Chapter(first, last)
        cost = self._cost(chapter)
        if cost.tokens > self.settings.max_input_tokens:
            return False
        weight = cost.weight
        if self.length is None:
            return weight * WORDS_PER_WEIGHT <= self.prose_words
        # The smallest share has every other interval split off. Rounding depends on
        # the other chapters, so only reject a candidate whose floor already exceeds the budget.
        outside = self.singleton_prefix[first] + self.singleton_prefix[-1] - self.singleton_prefix[last + 1]
        return not weight or math.floor(self.length * weight / (outside + weight)) <= self.prose_words

    def _cost(self, chapter: Chapter) -> _ChapterCost:
        """Measure both budgets from the same view, allowing for the widest chapter number and length."""
        if chapter not in self.costs:
            widest = len(self.intervals)
            package = self.chapter_package(chapter, index=widest, count=widest, part="middle")
            options = self._options(chapter, index=widest, count=widest, part="middle", length=self._estimate_length())
            tokens = estimate(build_request(package, options), self.settings.chars_per_token)
            self.costs[chapter] = _ChapterCost(tokens, self._weight(package, chapter))
        return self.costs[chapter]

    def _estimate_length(self) -> int | None:
        # Even with continuations, each top-level event counts at most once in any one chapter.
        return self.length or self.weight * WORDS_PER_WEIGHT or None

    def _weight(self, package: Mapping[str, Any], chapter: Chapter) -> float:
        if self.length is not None and not self.weight:
            return chapter.last - chapter.first + 1
        filed = package["narrative"]
        continuing = package["continuity"]["continuing"]
        told = {event["id"] for event in filed if MEMBER_OF not in event}
        told.update(view["id"] for view in continuing if view.get("progress"))
        while True:
            before = len(told)
            told.update(view["id"] for view in continuing if told.intersection(view.get("constituents", ())))
            if len(told) == before:
                break
        return narrative_weight(filed) + narrative_weight(view for view in continuing if view["id"] in told) / 2

    def interval_costs(self) -> list[dict[str, Any]]:
        """Each interval as a chapter of its own, as ``_cost`` takes it."""
        widest = len(self.intervals)
        position_of = {interval["key"]: position for position, interval in enumerate(self.intervals)}
        costs = []
        for position, interval in enumerate(self.intervals):
            chapter = Chapter(position, position)
            package = self.chapter_package(chapter, index=widest, count=widest, part="middle")
            options = self._options(chapter, index=widest, count=widest, part="middle", length=self._estimate_length())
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
            length=sum(share or 0 for share in shares) or None,
            settings=self.settings,
            chapters=tuple(planned),
        )

    def _shares(self, chapters: Sequence[Chapter]) -> list[int | None]:
        """Rounded by largest remainder so the shares add up to ``length``."""
        weights = [self._cost(chapter).weight for chapter in chapters]
        if self.length is None:
            return [int(weight * WORDS_PER_WEIGHT) or None for weight in weights]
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
        covers = self._covers(chapter)
        header = {"index": index, "count": count, "part": part, "covers": {"from": covers[0], "to": covers[1]}}
        carried = trim_chapter(
            {**self.package, "chapter": header},
            saves=self._saves(chapter),
            intervals=self.intervals[chapter.first : chapter.last + 1],
            narrative=self._narrative_events(chapter),
            continuity=self._continuity(chapter),
            top_economies=self.settings.top_economies,
        )
        self._diplomatic_context([*carried["narrative"], *carried["continuity"]["continuing"]])
        for view in carried["continuity"]["continuing"]:
            self._progress(view, chapter)
        glossary = carried["glossary"]
        # Entities that share a name both have an entry, so the entries' own refs are enough to date them by.
        carried["glossary"] = glossary_for(glossary, {entry["ref"] for entry in glossary}, covers[1])
        return carried

    def _progress(self, view: dict[str, Any], chapter: Chapter) -> None:
        """Compare cumulative figures with the latest standing before this chapter (ADR-0042)."""
        event = self.events[view["id"]]
        if not view.get("attributes"):
            return
        opening = self._standing(event, Chapter(0, chapter.first - 1)) if event.get("standings") else None
        earlier = opening[1].get("attributes") if opening else None
        progress: dict[str, Any] = {}
        for key, value in view["attributes"].items():
            if earlier is None:
                # A development with no opening figures can still date its own evidence.
                if isinstance(value, list):
                    start, end = self._covers(chapter)
                    here = [
                        i
                        for i, item in enumerate(value, 1)
                        if isinstance(item, dict)
                        and isinstance(item.get("date"), str)
                        and start < item["date"] <= end
                        and not item.get("context_only")
                    ]
                    if here:
                        progress[key] = {"positions": here, "added": len(here)}
                continue
            old = earlier.get(key)
            if key == "relation_changes":
                old = [{k: v for k, v in step.items() if k != "event_id"} for step in old or ()]
                value = [{k: v for k, v in step.items() if k != "context_only"} for step in value]
            if value == old:
                continue
            if type(value) is int and type(old) is int:
                progress[key] = {"delta": value - old}
            elif isinstance(value, list) and isinstance(old, list) and all(isinstance(item, dict) for item in value):
                remaining = list(old)
                positions = []
                for i, item in enumerate(value, 1):
                    if item in remaining:
                        remaining.remove(item)
                    elif key != "relation_changes" or not view["attributes"][key][i - 1].get("context_only"):
                        positions.append(i)
                if positions or remaining:
                    progress[key] = {"positions": positions, "added": len(positions), "removed": len(remaining)}
            else:
                progress[key] = {"changed": True}
        if progress:
            view["progress"] = progress

    def _diplomatic_context(self, accounts: Sequence[dict[str, Any]]) -> None:
        """Give each atomic change one telling among the selected chapter views (ADR-0041)."""

        def priority(account: Mapping[str, Any]) -> tuple[bool, int, str]:
            # A continuing view omits the score. Use the original even for a partial standing.
            event = self.events[account["id"]]
            return (event["event_type"] != "nation.diplomatic_reversal", -event["score"], event["id"])

        dated = [account for account in accounts if (account.get("attributes") or {}).get("relation_changes")]
        told: set[str] = set()
        for account in sorted(dated, key=priority):
            # The planner tries several chapter boundaries against the same nested package data.
            attributes = account["attributes"]
            steps = [dict(step) for step in attributes["relation_changes"]]
            account["attributes"] = {**attributes, "relation_changes": steps}
            for step in steps:
                identifier = step.pop("event_id", None)
                if identifier is None:  # Older packages lack the identity needed to match safely.
                    continue
                if identifier in told:
                    step["context_only"] = True
                told.add(identifier)

    def _narrative_events(self, chapter: Chapter) -> list[Mapping[str, Any]]:
        """The narrative events filed in the chapter: in full when their episode ends inside it, else as ``_view``.

        A member listed as a digest is kept as it is: it carries no constituents or attributes to select. Neither has
        an event the package places nowhere: there is no later part to leave out.
        """
        return [
            self._view(event, chapter) if self._runs_past(event, chapter) else event for event in self._filed(chapter)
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
        return MEMBER_OF not in event and end is not None and end > chapter.last

    def _continuity(self, chapter: Chapter) -> dict[str, Any]:
        """Earlier narrative events active in the chapter, as ``_view``, and a capped digest of the others from
        ``RECALLED_FROM``.

        A member listed as a digest is neither: the narrative event it belongs to carries it.
        """
        before = [
            (position, event)
            for position, (event, start) in enumerate(zip(self.package["narrative"], self.starts, strict=True))
            if start < chapter.first and MEMBER_OF not in event
        ]
        views = [self._view(event, chapter) for _, event in before if self._inside(event["id"], chapter)]
        active = self._active(views, chapter)
        continuing = [view for view in views if view["id"] in active]
        told = {event["id"] for event in continuing}
        floor = SIGNIFICANCE.index(RECALLED_FROM)
        candidates = [
            (position, event)
            for position, event in before
            if TOLD_BY not in event and event["id"] not in told and _rank(event) >= floor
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
        """The IDs of the ``views`` with something the chapter tells (ADR-0025, ADR-0035): a constituent filed in the
        chapter or itself active there, or figures to tell and a part of its own there. A member of a group told
        earlier never counts."""
        filed = {event["id"] for event in self._filed(chapter)}
        own = {view["id"] for view in views if "attributes" in view and self._own_part(view["id"], chapter)}
        active: set[str] = set()
        while True:
            # A development active through another one waits for it; the set only grows, so this ends.
            found = own | {
                view["id"]
                for view in views
                if any(identifier in filed or identifier in active for identifier in view["constituents"])
            }
            if found == active:
                return active
            active = found

    def _own_part(self, identifier: str, chapter: Chapter) -> bool:
        """Whether a narrative event has an interval in the chapter that none of its narrative constituents has: its
        atomic events happen there, though no chapter lists them."""
        inside = {position for position in self.placed[identifier] if chapter.first <= position <= chapter.last}
        for constituent in self.events[identifier].get("constituents") or ():
            inside -= self.placed.get(constituent) or set()
        return bool(inside)

    def _view(self, event: Mapping[str, Any], chapter: Chapter) -> dict[str, Any]:
        """A narrative event as ``chapter`` carries its own part of it, selected from its entry (ADR-0025):
        ``VIEW_KEYS`` and the narrative constituents inside the chapter.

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
        if self._stands(event, chapter):
            standing = self._standing(event, chapter)
            values: Mapping[str, Any] = {} if standing is None else standing[1]
            event = {key: value for key, value in event.items() if key != "end_basis"}
            event |= {"end": values.get("end"), "roles": values.get("roles")}
            if "end_basis" in values:
                event["end_basis"] = values["end_basis"]
        return recalled_digest(event)

    def _end(self, event: Mapping[str, Any]) -> int | None:
        """The interval position of a narrative event's last interval, open or not: its attributes summarise its
        constituents, so none reaches past the last one. ``None`` when the package places it nowhere."""
        return max(self.placed.get(event["id"]) or (), default=None)

    def _inside(self, identifier: str, chapter: Chapter) -> bool:
        """Whether an event the package places happens in one of the chapter's intervals."""
        return any(chapter.first <= position <= chapter.last for position in self.placed.get(identifier) or ())

    def _saves(self, chapter: Chapter) -> list[Mapping[str, Any]]:
        saves = self.package["saves"]
        opening = self.save_position.get(self.intervals[chapter.first]["key"])
        closing = self.save_position.get(self.intervals[chapter.last]["key"])
        positions = [*(() if not opening else (opening - 1,)), *(() if closing is None else (closing,))]
        return [saves[position] for position in positions]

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
