"""``benchmark calibrate compare``: the effect of a pull request on the narrator package, from the calibration report's
JSON views at base and at head, each built with its own code; evaluation tooling only. What the comment shows is on
the command page (``benchmark calibrate compare``), why it reads views and never tables in ``benchmarks/README.md``."""

from __future__ import annotations

import shlex
from collections import Counter
from collections.abc import Callable, Hashable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Final

from tinarrative.benchmarking.calibration.crowding import CROWD_CAP, MOVED_CAP, level_name
from tinarrative.benchmarking.calibration.distribution import render_distribution
from tinarrative.benchmarking.calibration.must_tell import VERDICTS, meets
from tinarrative.benchmarking.calibration.novelty_view import novelty_changes
from tinarrative.benchmarking.calibration.periods import period_bounds
from tinarrative.benchmarking.calibration.place_view import place_changes
from tinarrative.benchmarking.calibration.smells import SMELLS, smell_text
from tinarrative.benchmarking.calibration.state import LEVELS

MARKER: Final = "<!-- calibration-evidence -->"
"""The first line of the comment, by which the workflow finds it to update in place."""
COMPARED_VIEWS: Final = ("narrative", "must-tell", "smells", "distribution", "novelty", "place")
"""The views each side's report prints for the compare: ``--view`` takes them comma-separated."""
CATEGORIES: Final = (
    ("entered", "entered", "head"),
    ("left", "left", "base"),
    ("new", "new at head", "head"),
    ("gone", "gone at head", "base"),
)
"""The crowding categories, in the order they print, with the side each event is at the package level on: matched
events that rose to the package level or fell below it, and events at the package level or above that only head or
only base has."""
_SIDES: Final = {category: side for category, _, side in CATEGORIES}
COMMENT_LIMIT: Final = 60_000
"""Characters the comment is cut to, below GitHub's limit of 65,536."""


class CompareError(ValueError):
    """A head report that does not carry the views the compare reads."""


def compare(
    base: Mapping[str, Any] | None,
    head: Mapping[str, Any],
    *,
    base_label: str = "base",
    label: str = "head",
    run_url: str | None = None,
) -> str:
    """The Markdown comment of ``head`` against ``base``, two report JSON documents of ``COMPARED_VIEWS`` at each
    side's code state. ``base`` is ``None``, or lacks one of the views, when the base revision predates them: the
    comment then says there is no base to compare. ``CompareError`` for a head that lacks one."""
    missing = [view for view in COMPARED_VIEWS if view not in head.get("views", {})]
    if missing:
        raise CompareError(
            f"the head report lacks the {', '.join(missing)} view(s); run it with --view "
            f"{','.join(COMPARED_VIEWS)} --format json"
        )
    lines = [
        MARKER,
        "## Calibration evidence",
        "",
        *([f"[View workflow run]({run_url})", ""] if run_url else []),
        f"Base `{base_label}` against head `{label}`, each at its own code's state.",
        "",
    ]
    sides = _Sides(base_label, label)
    if base is None or any(view not in base.get("views", {}) for view in COMPARED_VIEWS):
        lines += [
            f"No base to compare: the base revision predates the calibration views this comment reads "
            f"({', '.join(COMPARED_VIEWS)}).",
            "",
            *_reproduce(sides, with_base=False).render(),
        ]
        return "\n".join(lines)
    old, new = base["views"], head["views"]
    blocks = [
        _reproduce(sides, with_base=True),
        _toplevel_name(old["narrative"], new["narrative"], sides),
        _must_tell(old["must-tell"], new["must-tell"], sides),
        _crowding(old["narrative"], new["narrative"], sides),
        _smells(old["smells"], new["smells"], sides),
        _distribution(old["distribution"], new["distribution"], sides),
        _novelty(old["novelty"], new["novelty"], sides),
        _place(old["place"], new["place"], sides),
    ]
    return _fit(lines, blocks)


# --- Blocks -------------------------------------------------------------------------------------------------------


@dataclass
class _Block:
    """One collapsible section or subsection: its summary, the lines it opens with, its subsections, and the
    lines after them."""

    summary: str
    body: list[str] = field(default_factory=list)
    children: list[_Block] = field(default_factory=list)
    after: list[str] = field(default_factory=list)
    open: bool = False

    def render(self) -> list[str]:
        lines = [f"<details{' open' if self.open else ''}><summary>{self.summary}</summary>", ""]
        if self.body:
            lines += [*self.body, ""]
        for child in self.children:
            lines += child.render()
        if self.after:
            lines += [*self.after, ""]
        return [*lines, "</details>", ""]


@dataclass(frozen=True)
class _Sides:
    base: str
    head: str


def _fit(lines: list[str], blocks: list[_Block]) -> str:
    """The comment, its last subsections dropped whole until it fits ``COMMENT_LIMIT``, so every tag stays closed
    and every section keeps its summary."""
    cut = 0
    while True:
        text = "\n".join([*lines, *(line for block in blocks for line in block.render())])
        if cut:
            text += f"\n… {cut} subsection(s) cut at the comment limit; the run's artifact holds both reports.\n"
        if len(text) <= COMMENT_LIMIT:
            return text
        last = _last_subsection(blocks)
        if last is None:
            return text[:COMMENT_LIMIT].rsplit("\n", 1)[0] + "\n\n… cut at the comment limit.\n"
        last.children.pop()
        cut += 1


def _last_subsection(blocks: Sequence[_Block]) -> _Block | None:
    """The block whose last child is the comment's last subsection, the deepest one first."""
    for block in reversed(blocks):
        if block.children:
            return _last_subsection(block.children[-1:]) or block
    return None


def _command(*arguments: str, at: str | None = None) -> list[str]:
    line = "tinarrative benchmark calibrate " + " ".join(arguments)
    return ["```sh", *([f"# at {at}"] if at else []), line, "```"]


def _report(view: str, *, campaign: str | None = None, period: str | None = None, at: str | None = None) -> list[str]:
    arguments = ["report", "--view", view]
    if campaign is not None:
        arguments += ["--campaign", shlex.quote(campaign)]
    if period is not None:
        arguments += ["--in-period", shlex.quote(period)]
    return _command(*arguments, at=at)


def _section(title: str, counts: str, view: str, sides: _Sides) -> _Block:
    """A section headed by the report command of the view it reads, at head."""
    return _Block(
        f"<strong>{title}</strong>: {counts}",
        [*_report(view), "", f"At `{sides.head}`; run it at `{sides.base}` too for the other side."],
    )


def _reproduce(sides: _Sides, *, with_base: bool) -> _Block:
    """The commands that write this comment: each side's report at its own revision, then the compare."""
    views = f"--view {','.join(COMPARED_VIEWS)} --format json"
    head = _command(f"report {views} > head.json", at=sides.head)
    if not with_base:
        return _Block("Reproduce", head)
    base = _command(f"report {views} > base.json", at=sides.base)
    return _Block(
        "Reproduce", [*base[:-1], *head[1:-1], "tinarrative benchmark calibrate compare base.json head.json", "```"]
    )


# --- Matching -----------------------------------------------------------------------------------------------------


def match_events(
    base: Sequence[Mapping[str, Any]], head: Sequence[Mapping[str, Any]]
) -> tuple[list[tuple[Mapping[str, Any], Mapping[str, Any]]], list[Mapping[str, Any]], list[Mapping[str, Any]]]:
    """Pairs base and head narrative events by their stable key (public beside ``compare`` for its tests): the same
    type, the same concerns, and a span that meets the other's widened span, as a must-tell candidate's span meets
    its entry's widened period; an event without dates matches none. Among the pairs a key allows, the same id goes
    first, then the closest spans. Returns the pairs, the base events left over and the head ones."""
    keyed: dict[tuple[str, tuple[str, ...]], tuple[list[int], list[int]]] = {}
    for side, events in enumerate((base, head)):
        for position, event in enumerate(events):
            keyed.setdefault((event["type"], tuple(event["concerns"])), ([], []))[side].append(position)
    options: list[tuple[tuple[int, int], int, int]] = []
    for olds, news in keyed.values():
        for old in olds:
            for new in news:
                then, now = base[old], head[new]
                window = _span(then, "window")
                if window is not None and meets(_span(now), window):
                    same = 0 if then["id"] == now["id"] else 1
                    options.append(((same, _distance(_span(then), _span(now))), old, new))
    options.sort()
    paired: list[tuple[Mapping[str, Any], Mapping[str, Any]]] = []
    used_old: set[int] = set()
    used_new: set[int] = set()
    for _, old, new in options:
        if old in used_old or new in used_new:
            continue
        used_old.add(old)
        used_new.add(new)
        paired.append((base[old], head[new]))
    return (
        paired,
        [event for position, event in enumerate(base) if position not in used_old],
        [event for position, event in enumerate(head) if position not in used_new],
    )


def _span(event: Mapping[str, Any], key: str = "span") -> tuple[str, str] | None:
    found = event[key]
    return None if found is None else (str(found[0]), str(found[1]))


def _distance(first: tuple[str, str] | None, second: tuple[str, str] | None) -> int:
    if first is None or second is None:
        return 0
    return sum(abs((date.fromisoformat(a) - date.fromisoformat(b)).days) for a, b in zip(first, second, strict=True))


# --- Sections -----------------------------------------------------------------------------------------------------


def _toplevel_name(old: Mapping[str, Any], new: Mapping[str, Any], sides: _Sides) -> _Block:
    """The top-level count of each campaign, and of each period whose count changes."""
    lines: list[str] = []
    totals: list[str] = []
    for name in _names(old["campaigns"], new["campaigns"]):
        then, now = old["campaigns"].get(name), new["campaigns"].get(name)
        if now is None:
            lines.append(f"- **{name}**: gone at head")
            totals.append(f"{name} gone at head")
            continue
        counted = _top_counts(now)
        if then is None:
            lines.append(f"- **{name}**: {sum(counted.values())} (no base)")
            totals.append(f"{name} {sum(counted.values())} (no base)")
            continue
        before = _top_counts(then)
        total = f"{sum(before.values())} → {sum(counted.values())}" if before != counted else str(sum(counted.values()))
        lines.append(f"- **{name}**: {total}")
        totals.append(f"{name} {total}")
        keys = _periods(set(before) | set(counted))
        changed = [f"{key} {before[key]} → {counted[key]}" for key in keys if before[key] != counted[key]]
        if changed:
            lines.append("  - " + "; ".join(changed))
    block = _section("Top-level events", ", ".join(totals) or "no campaigns", "tiers", sides)
    block.body += ["", *lines]
    return block


def _top_counts(campaign: Mapping[str, Any]) -> Counter[str]:
    return Counter(event["period"] for event in campaign["events"] if event["tier"] == "top-level")


def _must_tell(old: Mapping[str, Any], new: Mapping[str, Any], sides: _Sides) -> _Block:
    """Each entry's verdict per side, compared per entry: the changes, worsened first, then the entries one side
    alone has. The one section open by default."""
    changes: list[tuple[int, str]] = []
    alone: list[str] = []
    counts: Counter[str] = Counter()
    for name in _names(old["campaigns"], new["campaigns"]):
        then = _entries(old["campaigns"].get(name))
        now = _entries(new["campaigns"].get(name))
        for title in [*now, *(title for title in then if title not in now)]:
            if title not in then:
                alone.append(f'- {name} "{title}": {now[title]["verdict"]} (no base)')
                counts["no base"] += 1
            elif title not in now:
                alone.append(f'- {name} "{title}": gone at head (was {then[title]["verdict"]})')
                counts["gone at head"] += 1
            elif then[title]["verdict"] == now[title]["verdict"]:
                counts["unchanged"] += 1
            else:
                step = VERDICTS.index(now[title]["verdict"]) - VERDICTS.index(then[title]["verdict"])
                mark = "worse" if step > 0 else "better"
                counts[mark] += 1
                changes.append(
                    (-step, f'- {name} "{title}": {then[title]["verdict"]} → {now[title]["verdict"]} ({mark})')
                )
    changes.sort(key=lambda change: change[0])
    lines = [line for _, line in changes] + alone
    if not changes and not alone:
        lines.append("No verdict changes." if counts["unchanged"] else "No must-tell lists.")
    elif counts["unchanged"]:
        lines.append(f"- {counts['unchanged']} more unchanged")
    summary = ", ".join(
        f"{counts[key]} {key}" for key in ("worse", "better", "no base", "gone at head", "unchanged") if counts[key]
    )
    block = _section("Must-tell verdicts", summary or "no must-tell lists", "must-tell", sides)
    block.body += ["", *lines]
    block.open = True
    return block


def _entries(campaign: Mapping[str, Any] | None) -> dict[str, Mapping[str, Any]]:
    if campaign is None or not campaign["list"]:
        return {}
    return {entry["title"]: entry for entry in campaign["entries"]}


def _crowding(old: Mapping[str, Any], new: Mapping[str, Any], sides: _Sides) -> _Block:
    """Per campaign and period, the events at the package level or above that entered, left, are new at head or
    are gone at head, each with the events it crowds on its own side."""
    campaigns: list[_Block] = []
    total: Counter[str] = Counter()
    for name in _names(old["campaigns"], new["campaigns"]):
        then, now = old["campaigns"].get(name), new["campaigns"].get(name)
        if now is None:
            campaigns.append(_Block(f"{name}: gone at head", _report("crowding", campaign=name, at=sides.base)))
            continue
        alone = " (no base)" if then is None else ""
        found = crossings(
            [] if then is None else then["events"],
            now["events"],
            base_package=_package(old if then is not None else new),
            head_package=_package(new),
        )
        if not found:
            continue
        campaign = _Block("", _report("crowding", campaign=name))
        counted: Counter[str] = Counter()
        for key in _periods(set(found)):
            lists = found[key]
            period = Counter({category: len(lists[category]) for category, _, _ in CATEGORIES})
            counted += period
            lines: list[str] = []
            for category, title, _ in CATEGORIES:
                if lists[category]:
                    lines += [f"- {title}", *_moved(lists[category], category)]
            campaign.children.append(
                _Block(f"{key}: {_categories(period)}", [*_report("crowding", campaign=name, period=key), "", *lines])
            )
        campaign.summary = f"{name}{alone}: {_categories(counted)}"
        total += counted
        campaigns.append(campaign)
    block = _section("Crowding", _categories(total) if campaigns else "no moves", "crowding", sides)
    if not campaigns:
        block.body += ["", "No event moves across the package level."]
    block.children = campaigns
    return block


def _categories(counts: Counter[str]) -> str:
    return ", ".join(f"{title} {counts[category]}" for category, title, _ in CATEGORIES)


def _package(view: Mapping[str, Any]) -> int:
    return LEVELS.index(view["package_level"])


def crossings(
    base: Sequence[Mapping[str, Any]],
    head: Sequence[Mapping[str, Any]],
    *,
    base_package: int,
    head_package: int,
) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """One campaign's crowding categories per period, each side judged at its own package level: **entered** (a
    matched event that rose to the package level or above), **left** (one that fell below), **new at head** and
    **gone at head** (an unmatched event at the package level or above), each with its base and head figures and
    the events it crowds on the side it is at the package level on, in that side's period. Public beside
    ``compare`` so the tests read the categories, not the comment's wording."""
    paired, gone, new = match_events(base, head)
    found: dict[str, dict[str, list[dict[str, Any]]]] = {}

    def above(event: Mapping[str, Any], package: int) -> bool:
        return LEVELS.index(event["level"]) >= package

    def add(category: str, then: Mapping[str, Any] | None, now: Mapping[str, Any] | None) -> None:
        side = now if _SIDES[category] == "head" else then
        assert side is not None
        found.setdefault(side["period"], {key: [] for key, _, _ in CATEGORIES})[category].append(
            {
                "label": side["label"],
                "type": side["type"],
                "actor": side["actor"],
                "base": None if then is None else _figures(then),
                "head": None if now is None else _figures(now),
                "crowds": side.get("crowds", []),
            }
        )

    for then, now in paired:
        rose, was = above(now, head_package), above(then, base_package)
        if rose and not was:
            add("entered", then, now)
        elif was and not rose:
            add("left", then, now)
    for event in new:
        if above(event, head_package):
            add("new", None, event)
    for event in gone:
        if above(event, base_package):
            add("gone", event, None)
    for lists in found.values():
        for items in lists.values():
            items.sort(key=lambda item: (-(item["head"] or item["base"])["score"], item["label"]))
    return found


def _figures(event: Mapping[str, Any]) -> dict[str, Any]:
    return {"level": event["level"], "score": event["score"], "tier": event["tier"]}


def _moved(items: Sequence[Mapping[str, Any]], category: str) -> list[str]:
    lines = []
    for item in items[:MOVED_CAP]:
        then, now = item["base"], item["head"]
        if then is not None and now is not None:
            figures = (
                f"{level_name(then['level'])} → {level_name(now['level'])}, score {then['score']} → {now['score']}"
            )
            tier = now["tier"]
        else:
            side = now or then
            figures = f"{level_name(side['level'])}, score {side['score']}"
            tier = side["tier"]
        lines.append(f"  - {item['label']} - `{item['type']}` - {figures} - {tier or 'not counted'}")
        crowd = item["crowds"]
        if crowd:
            side_name = _SIDES[category]
            named = ", ".join(_crowded(each) for each in crowd[:CROWD_CAP])
            cut = f" (+{len(crowd) - CROWD_CAP} more)" if len(crowd) > CROWD_CAP else ""
            lines.append(f"    - crowds at {side_name}: {named}{cut}")
    if len(items) > MOVED_CAP:
        lines.append(f"  - … {len(items) - MOVED_CAP} more cut; the run's artifact holds both reports")
    return lines


def _crowded(item: Mapping[str, Any]) -> str:
    at = f" @{item['at']}" if item.get("at") else ""
    best = "".join(f' (best match of "{found["title"]}")' for found in item.get("best_of", []))
    return f"{item['label']}{at} {level_name(item['level'])} {item['score']}{best}"


def _smells(old: Mapping[str, Any], new: Mapping[str, Any], sides: _Sides) -> _Block:
    """The smells head raises that base does not, and those it clears, by smell; as context, never a reason."""
    then = Counter(_smell_key(item) for item in old["smells"])
    now = Counter(_smell_key(item) for item in new["smells"])
    raised = _surplus(new["smells"], now - then)
    cleared = _surplus(old["smells"], then - now)
    standing = sum((now & then).values())
    block = _section("Smells", f"{len(raised)} raised, {len(cleared)} cleared, {standing} standing", "smells", sides)
    block.body += ["", "A smell is a trigger to look, never a reason or a target."]
    for title, items in (("raised", raised), ("cleared", cleared)):
        if not items:
            continue
        group = _Block(f"{title}: {len(items)}")
        for smell in sorted({item["smell"] for item in items}, key=_smell_order):
            lines = [f"- {_smell_line(item)}" for item in items if item["smell"] == smell]
            group.children.append(_Block(f"{smell}: {len(lines)}", lines))
        block.children.append(group)
    if not raised and not cleared:
        block.body += ["", f"No smell raised or cleared; {standing} standing."]
    return block


def _smell_order(smell: str) -> tuple[int, str]:
    return (SMELLS.index(smell), smell) if smell in SMELLS else (len(SMELLS), smell)


_SMELL_KEYS: Final[Mapping[str, Callable[[Mapping[str, Any]], tuple[Hashable, ...]]]] = {
    "flood": lambda item: (item["period"], item["level"], item["type"]),
    "repeats": lambda item: (item["type"], item["concern"]["id"]),
    "fragmentation": lambda item: (item["entry"],),
    "outranked entry": lambda item: (item["entry"],),
    "broad match": lambda item: (item["entry"],),
    "flat scores": lambda item: (item["type"],),
    "inverted pyramid": lambda item: (item["period"], item["level"]),
    "undeclared role": lambda item: (item["type"], item["role"]),
}


def _smell_key(item: Mapping[str, Any]) -> tuple[Hashable, ...]:
    """Where a smell was raised, without its numbers, so the same smell at other numbers stays standing."""
    where = _SMELL_KEYS.get(item["smell"])
    return (item["smell"], item.get("campaign"), *(where(item) if where else ()))


def _surplus(items: Sequence[Mapping[str, Any]], surplus: Counter[tuple[Hashable, ...]]) -> list[Mapping[str, Any]]:
    left = Counter(surplus)
    found = []
    for item in items:
        key = _smell_key(item)
        if left[key] > 0:
            left[key] -= 1
            found.append(item)
    return found


def _smell_line(item: Mapping[str, Any]) -> str:
    try:
        return smell_text(item)
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return f"{item['smell']} - {item.get('campaign')}"


def _distribution(old: Mapping[str, Any], new: Mapping[str, Any], sides: _Sides) -> _Block:
    """Per scaling both sides have, each kind's pooled median share and the level it lands on where they changed;
    a scaling or kind only head has (a new measure, a new draft share) prints in full, marked as having no base."""
    lines: list[str] = []
    fulls: list[_Block] = []
    gone = 0
    for name, scaling in new["scalings"].items():
        before = old["scalings"].get(name)
        if before is None:
            fulls.append(_full(new, name, scaling, f"scaling `{name}` (no base)"))
            continue
        fresh = {kind: found for kind, found in scaling["kinds"].items() if kind not in before["kinds"]}
        if fresh:
            fulls.append(_full(new, name, {**scaling, "kinds": fresh}, f"scaling `{name}`: new kinds (no base)"))
        for kind, found in scaling["kinds"].items():
            then = before["kinds"].get(kind)
            if then is None:
                continue
            was, now = _median(then), _median(found)
            if was != now or then.get("lands_on") != found.get("lands_on"):
                lines.append(
                    f"- `{name}` `{kind}`: median share {_share(was)} → {_share(now)},"
                    f" lands on {then.get('lands_on') or '-'} → {found.get('lands_on') or '-'}"
                )
    for name in old["scalings"]:
        if name not in new["scalings"]:
            lines.append(f"- scaling `{name}`: gone at head")
            gone += 1
    changed = len(lines) - gone
    summary = ", ".join(
        text
        for count, text in (
            (changed, f"{changed} kind(s) changed"),
            (len(fulls), f"{len(fulls)} with no base"),
            (gone, f"{gone} scaling(s) gone at head"),
        )
        if count
    )
    block = _section("Distribution", summary or "no change", "distribution", sides)
    block.body += ["", *(lines or ([] if fulls else ["No share distribution changes."]))]
    if not block.body[-1]:
        block.body.pop()
    block.children = fulls
    return block


def _novelty(old: Mapping[str, Any], new: Mapping[str, Any], sides: _Sides) -> _Block:
    """Per event type with a novelty, the occurrences it lasts and the level of each lifted occurrence where base and
    head differ."""
    lines = list(novelty_changes(old, new))
    block = _section("Novelty", f"{len(lines)} type(s) changed" if lines else "no change", "novelty", sides)
    block.body += ["", *(lines or ["No novelty changes."])]
    return block


def _place(old: Mapping[str, Any], new: Mapping[str, Any], sides: _Sides) -> _Block:
    """Per event type with a body adjustment, the levels it moves each tier by and the levels its events reach at
    each tier where base and head differ."""
    lines = list(place_changes(old, new))
    block = _section("Place", f"{len(lines)} type(s) changed" if lines else "no change", "place", sides)
    block.body += ["", *(lines or ["No place changes."])]
    return block


def _full(view: Mapping[str, Any], name: str, scaling: Mapping[str, Any], title: str) -> _Block:
    text = render_distribution({**view, "left_out": {}, "scalings": {name: scaling}})
    return _Block(title, ["```", *text, "```"])


def _median(kind: Mapping[str, Any]) -> float | None:
    pooled = kind.get("pooled")
    return None if pooled is None else float(pooled["p50"])


def _share(value: float | None) -> str:
    return "-" if value is None else f"{value:.3g}"


# --- Helpers ------------------------------------------------------------------------------------------------------


def _names(old: Mapping[str, Any], new: Mapping[str, Any]) -> list[str]:
    return [*new, *(name for name in old if name not in new)]


def _periods(keys: set[str]) -> list[str]:
    def order(key: str) -> tuple[Any, ...]:
        try:
            return (0, period_bounds(key), key)
        except ValueError:
            return (1, key)

    return sorted(keys, key=order)
