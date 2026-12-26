"""The package diff as a Markdown comment, and in full as text."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from html import escape
from typing import Any, Final

from .calibration.state import LEVELS
from .chapter_diff import ChapterDiff, ComparedChapters, Failure, Moved, chapter_mismatches
from .metrics import COMMENT_LIMIT
from .package_diff import (
    PACKAGE,
    WHOLE,
    Compared,
    Edit,
    How,
    OneSided,
    PackageDiff,
    Pattern,
    Step,
    StepKind,
    Steps,
    Unexercised,
    Unit,
    mismatches,
    spelled,
)
from .package_episodes import Episode, Event, Fate, Kinds, Left, Outcome, center, prominence

MARKER: Final = "<!-- package-diff -->"
FULL_DIFF: Final = "full.diff"
"""The file the whole diff goes to, beside the report."""
EXCERPT_LINES: Final = 12
VALUE_CHARS: Final = 160
"""Longer values are shortened in an excerpt."""
UNIFORM_CHARS: Final = 60
"""Longer values are shortened in a pattern row, where they are shown when every edit has the same."""
OPEN_PATTERNS: Final = 5
"""A kind with more patterns of its own has their rows collapsed."""
EXAMPLES: Final = 2
"""The episodes shown per kind."""
EXAMPLE_LINES: Final = 4
"""The most events shown on either side of an episode's arrow."""
_CUT_NOTE_ROOM: Final = 120
"""The characters kept for the line that counts the excerpts left out."""


def json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _code(text: str) -> str:
    """``text`` as a code span that holds in a table cell."""
    return "`" + text.replace("`", "'").replace("|", "\\|") + "`"


def _count(number: int, noun: str, plural: str | None = None) -> str:
    return f"{number:,} {noun if number == 1 else plural or f'{noun}s'}"


# Excerpts


def _shortened(value: Any) -> tuple[str, bool]:
    text = json_text(value)
    if len(text) <= VALUE_CHARS:
        return text, False
    return f"{text[:VALUE_CHARS]}…", True


def _edit_lines(edit: Edit) -> tuple[list[str], int]:
    """An edit as diff lines, and how many of its values were shortened."""
    path = spelled(edit.path) or WHOLE
    if edit.how is How.REORDERED:
        return [f"  {path}: reordered"], 0
    values = [(sign, *_shortened(value)) for sign, value in edit.sides]
    return [f"{sign} {path}: {text}" for sign, text, _ in values], sum(cut for *_, cut in values)


def _without_repeats(edits: Sequence[Edit]) -> tuple[list[Edit], list[str]]:
    """The edits without those of a standing that repeat an edit of the event itself or of an earlier standing: the
    same place edited from the same value to the same value."""
    seen = set()
    kept = []
    repeated = []
    for edit in sorted(edits, key=lambda edit: _standing(edit) is not None):
        standing = _standing(edit)
        within = edit.path if standing is None else edit.path[2:]
        content = within, edit.how, json_text([edit.before, edit.after])
        if standing is not None and content in seen:
            repeated.append(standing)
        else:
            seen.add(content)
            kept.append(edit)
    if not repeated:
        return kept, []
    return kept, [f"{_count(len(repeated), 'edit')} repeated in {_count(len(set(repeated)), 'standing')}"]


def _standing(edit: Edit) -> str | None:
    """The save of the standing an edit is in, ``None`` for the event itself."""
    match edit.path:
        case (Step(text="standings"), Step(text=save, kind=StepKind.KEY), *_):
            return save
    return None


def _first_entries(edits: Sequence[Edit]) -> tuple[list[Edit], list[str]]:
    """The edits of the first changed entry only, for each list that holds several changed entries, outer lists
    first."""
    kept = list(edits)
    notes = []
    level = 0
    while any(len(_entry_positions(edit)) > level for edit in kept):
        changed: dict[Steps, list[Step]] = {}
        remaining = []
        for edit in kept:
            positions = _entry_positions(edit)
            if len(positions) > level:
                entry = edit.path[positions[level]]
                entries = changed.setdefault(edit.path[: positions[level]], [])
                if entry not in entries:
                    entries.append(entry)
                if entry != entries[0]:
                    continue
            remaining.append(edit)
        kept = remaining
        notes += [
            f"{_count(len(entries) - 1, 'more changed entry', 'more changed entries')} of {spelled(path)}"
            for path, entries in changed.items()
            if len(entries) > 1
        ]
        level += 1
    return kept, notes


def _entry_positions(edit: Edit) -> list[int]:
    return [index for index, step in enumerate(edit.path) if step.kind is StepKind.ENTRY]


def excerpt(edits: Sequence[Edit]) -> list[str]:
    """One unit's edits as at most ``EXCERPT_LINES`` diff lines. Past that, the edits its standings repeat fold, then
    each list shows its first changed entry, then the fields left are named without values; the last line says what
    was cut."""
    kept: list[Edit] = list(edits)
    cut: list[str] = []
    steps: tuple[Callable[[Sequence[Edit]], tuple[list[Edit], list[str]]], ...] = (_without_repeats, _first_entries)
    for shorten in steps:
        lines = _excerpt_lines(kept, cut)
        if len(lines) <= EXCERPT_LINES:
            return lines
        kept, notes = shorten(kept)
        cut += notes
    lines = _excerpt_lines(kept, cut)
    if len(lines) <= EXCERPT_LINES:
        return lines
    shown: list[str] = []
    shortened = 0
    for index, edit in enumerate(kept):
        lines, long = _edit_lines(edit)
        if len(shown) + len(lines) > EXCERPT_LINES - 2:
            named = list(dict.fromkeys(left.field for left in kept[index:]))
            shown.append(f"  also edited: {', '.join(named)}")
            cut.append(f"the values of {_count(len(kept) - index, 'edit')}")
            break
        shown += lines
        shortened += long
    return [*shown, *_cut_line(cut, shortened)]


def _excerpt_lines(edits: Sequence[Edit], cut: Sequence[str]) -> list[str]:
    rendered = [_edit_lines(edit) for edit in edits]
    return [line for lines, _ in rendered for line in lines] + _cut_line(cut, sum(long for _, long in rendered))


def _cut_line(cut: Sequence[str], shortened: int) -> list[str]:
    parts = [*cut, *([f"the end of {_count(shortened, 'long value')}"] if shortened else [])]
    return [f"  cut: {'; '.join(parts)}"] if parts else []


# The report


def report(
    diff: PackageDiff,
    chapters: ChapterDiff | None = None,
    *,
    run_url: str | None = None,
    full: bool = False,
    full_url: str | None = None,
) -> str:
    """The Markdown comment. Past ``COMMENT_LIMIT`` excerpts are left out, never a pattern row, so a diff with too
    many patterns stays over it. ``full`` says that ``FULL_DIFF`` is written beside it, and ``full_url`` links
    where it is published. ``chapters`` get a section when they have something to show."""
    problems = _problems(diff, chapters)
    opening = [MARKER, "## Package diff", "", *([f"[View workflow run]({run_url})", ""] if run_url else [])]
    if problems:
        opening += ["**The totals do not match, so this report is incomplete:**", "", *_bullets(problems), ""]
    compared = _count(len(diff.campaigns), "sample campaign")
    full_name = f"[`{FULL_DIFF}`]({full_url})" if full_url else f"`{FULL_DIFF}`"
    sides = f"base {_code(diff.base_label)} and head {_code(diff.head_label)}"
    tail = [*_unexercised(diff.unexercised), *_section("Not compared", _bullets(diff.notes))]
    if not diff.campaigns:
        return _joined([*opening, f"No sample campaign has a `{PACKAGE}` package in both {sides}.", "", *tail])
    numbered = list(enumerate(diff.patterns, start=1))
    by_chapter = [] if chapters is None else list(enumerate(chapters.patterns, start=len(numbered) + 1))
    chapter_rows = [] if chapters is None else _chapters(chapters, by_chapter)
    in_full = [f"Every edit is in {full_name}.", ""] if full or full_url else []
    if diff.identical and not problems:
        same = f"The `{PACKAGE}` packages of {sides} are identical on all {compared} compared."
        differs = chapters is not None and chapters.differs
        rows = _joined([*opening, same, "", *(in_full if differs else []), *chapter_rows, *tail])
        return rows + _excerpts(by_chapter, COMMENT_LIMIT - len(rows))
    totals = _unit_totals(diff.campaigns)
    body = [
        *_summary(diff, sides, compared),
        "",
        *in_full,
        *_campaigns(diff),
    ]
    rest = [
        *_patterns("Edit patterns of the narrative events", "Events", numbered, totals, narrative=True),
        *_patterns("Edit patterns of the envelope", "Entries", numbered, totals, narrative=False),
        *_one_sided(diff.campaigns),
        *chapter_rows,
        *tail,
    ]
    rows = _joined([*opening, *body, *_episodes(diff), *rest])
    if len(rows) > COMMENT_LIMIT:
        rows = _joined([*opening, *body, *_episodes(diff, examples=0), *rest])
    return rows + _excerpts([*numbered, *by_chapter], COMMENT_LIMIT - len(rows))


def _unit_totals(campaigns: Sequence[Compared | ComparedChapters]) -> Counter[tuple[bool, str]]:
    return Counter((unit.narrative, unit.kind) for campaign in campaigns for unit in campaign.units)


def _joined(lines: Iterable[str]) -> str:
    return "\n".join(lines).rstrip("\n") + "\n"


def _bullets(lines: Iterable[str]) -> list[str]:
    return [f"- {line}" for line in lines]


def _section(title: str, lines: Sequence[str]) -> list[str]:
    return [f"### {title}", "", *lines, ""] if lines else []


def _summary(diff: PackageDiff, sides: str, compared: str) -> list[str]:
    edits = [edit for campaign in diff.campaigns for edit in campaign.edits]
    edited = {edit.unit for edit in edits}
    events = sum(unit.narrative for unit in edited)
    matched = sum(campaign.matched_events for campaign in diff.campaigns)
    only_base = sum(len(campaign.only_base) for campaign in diff.campaigns)
    only_head = sum(len(campaign.only_head) for campaign in diff.campaigns)
    renamed = sum(campaign.reidentified_events for campaign in diff.campaigns)
    reidentified = f" ({renamed:,} of them re-identified: one event under two IDs)" if renamed else ""
    return [
        f"The `{PACKAGE}` packages of {sides} on {compared}: **{_count(len(edits), 'edit')}** in "
        f"**{_count(len(diff.patterns), 'pattern')}**, in {events:,} of the {_count(matched, 'narrative event')} both "
        f"have{reidentified} and {_count(len(edited) - events, 'envelope entry', 'envelope entries')}. {only_base:,} "
        f"narrative events are only at base and {only_head:,} only at head."
    ]


def _campaigns(diff: PackageDiff) -> list[str]:
    rows = [
        "| Campaign | Events in both | Re-identified | Edited events | Their edits | Envelope edits | Only at base "
        "| Only at head |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for campaign in diff.campaigns:
        narrative = [edit for edit in campaign.edits if edit.unit.narrative]
        numbers = (
            campaign.matched_events,
            campaign.reidentified_events,
            len({edit.unit for edit in narrative}),
            len(narrative),
            len(campaign.edits) - len(narrative),
            len(campaign.only_base),
            len(campaign.only_head),
        )
        rows.append(f"| {_code(campaign.campaign)} | {' | '.join(f'{number:,}' for number in numbers)} |")
    return [*rows, ""]


# Episodes


def _episodes(diff: PackageDiff, *, examples: int = EXAMPLES) -> list[str]:
    """Per kind whose episodes do not all keep their dates: how many had each outcome, and the most prominent of the
    changed ones as ``examples``."""
    by_kind: dict[str, list[tuple[Episode, Left | None]]] = defaultdict(list)
    new: Counter[str] = Counter()
    for campaign in diff.campaigns:
        went = {found.event["id"]: found.left for found in campaign.only_base}
        for episode in campaign.episodes.of_base:
            by_kind[episode.event["event_type"]].append((episode, went.get(episode.event["id"])))
        new.update(event["event_type"] for event in campaign.episodes.new)
    after = Counter(
        event["event_type"]
        for campaign in diff.campaigns
        for event in {
            **{event["id"]: event for episode in campaign.episodes.of_base for event in episode.after},
            **{event["id"]: event for event in campaign.episodes.new},
        }.values()
    )
    lines = []
    for kind, episodes in sorted(by_kind.items()):
        outcomes = Counter(episode.outcome for episode, _ in episodes)
        if set(outcomes) == {Outcome.SAME}:
            continue
        added = f", {new[kind]:,} new" if new[kind] else ""
        lines += ["```text", f"{kind}: {len(episodes):,} → {after[kind]:,} episodes{added}"]
        lines += [f"{outcomes[outcome]:>5,}  {outcome.value}" for outcome in Outcome if outcomes[outcome]]
        for episode, left in _telling(episodes)[:examples]:
            lines += ["", *_example_episode(episode, left, diff.kinds)]
        lines += ["```", ""]
    if lines and not examples:
        lines += ["The examples did not fit in a comment.", ""]
    return _section("Episodes that split, merged, moved or left", lines[:-1])


def _telling(episodes: Sequence[tuple[Episode, Left | None]]) -> list[tuple[Episode, Left | None]]:
    """The changed episodes, one per outcome before a second of any, each the most prominent left."""
    ranked = []
    for order, outcome in enumerate((Outcome.SPLIT, Outcome.MERGED, Outcome.MOVED, Outcome.GONE)):
        found = [item for item in episodes if item[0].outcome is outcome]
        found.sort(key=lambda item: prominence(item[0].event), reverse=True)
        if outcome is Outcome.MERGED:  # every part of a merge is an episode, and one of them shows it whole
            found = list({id(item[0].after[0]): item for item in reversed(found)}.values())
            found.reverse()
        ranked += [(place, order, item) for place, item in enumerate(found)]
    return [item for *_, item in sorted(ranked, key=lambda entry: entry[:2])]


def _example_episode(episode: Episode, left: Left | None, kinds: Kinds) -> list[str]:
    name = ", ".join(center(episode.event, kinds)) or episode.event["id"]
    parts = sorted((episode.event, *episode.merged_with), key=lambda event: (str(event.get("start")), event["id"]))
    before = [_told(event) for event in parts]
    after = [_told(event) for event in episode.after]
    if not after:
        after = [_went(left, code=False) if left is not None else "gone"]
    indent = " " * len(name)
    rows = [f"{name if not number else indent}  {text}" for number, text in enumerate(_capped(before))]
    return [f"  {row}" for row in (*rows, *(f"{' ' * max(len(name) - 1, 0)}→  {text}" for text in _capped(after)))]


def _capped(texts: list[str]) -> list[str]:
    if len(texts) <= EXAMPLE_LINES:
        return texts
    return [*texts[: EXAMPLE_LINES - 1], f"and {len(texts) - EXAMPLE_LINES + 1:,} more"]


def _told(event: Event) -> str:
    """An event as its months and the counts it states: ``2026-08 to 2029-08, 4 partners``."""
    start, end = (str(event.get(side) or "?")[:7] for side in ("start", "end"))
    counts = [
        _count(value, name.removesuffix("_count").replace("_", " "))
        for name, value in (event.get("attributes") or {}).items()
        if name.endswith("_count") and isinstance(value, int)
    ]
    return ", ".join([f"{start} to {end}" if start != end else start, *counts])


# The rows


def _patterns(
    title: str,
    noun: str,
    numbered: Sequence[tuple[int, Pattern]],
    totals: Counter[tuple[bool, str]],
    *,
    narrative: bool,
) -> list[str]:
    own: dict[str | None, list[tuple[int, Pattern]]] = defaultdict(list)
    """The rows of each kind that alone follows them; of several kinds under ``None``."""
    for number, pattern in numbered:
        if pattern.narrative is narrative:
            touched = {unit.kind for unit in pattern.units}
            own[touched.pop() if len(touched) == 1 else None].append((number, pattern))
    if not own:
        return []
    kinds = "Kinds" if narrative else "Parts"
    collapsed = {kind: rows for kind, rows in own.items() if kind is not None and len(rows) > OPEN_PATTERNS}
    shown = sorted((row for kind, rows in own.items() if kind not in collapsed for row in rows), key=lambda row: row[0])

    def table(rows: Sequence[tuple[int, Pattern]]) -> list[str]:
        return [
            f"| # | Fields | Edits | {noun} | {kinds} |",
            "| ---: | --- | ---: | ---: | --- |",
            *(
                f"| {number} | {'<br>'.join(_fields(pattern))} | {len(pattern.edits):,} | {len(pattern.units):,} "
                f"| {_kinds(pattern, totals)} |"
                for number, pattern in rows
            ),
        ]

    lines = [
        f"Rarest first. {kinds} where only some {noun.lower()} follow the pattern are in bold, with how many of the "
        "ones both sides have.",
        *(["", *table(shown)] if shown else []),
    ]
    for kind, rows in sorted(collapsed.items()):
        summary = f"<code>{escape(kind)}</code>: {len(rows):,} patterns of its own"
        lines += ["", f"<details><summary>{summary}</summary>", "", *table(rows), "", "</details>"]
    return _section(title, lines)


def _fields(pattern: Pattern) -> list[str]:
    """Each field with how it is edited, and the values when every edit has the same."""
    values: dict[tuple[str, How], set[tuple[str, ...]]] = defaultdict(set)
    for edit in pattern.edits:
        values[edit.field, edit.how].add(tuple(json_text(value) for _, value in edit.sides))
    described = []
    for name, how in pattern.fields:
        text = f"{_code(name)} {how.value}"
        found = values[name, how]
        if len(found) == 1 and how is not How.REORDERED:
            shown = [
                value if len(value) <= UNIFORM_CHARS else f"{value[:UNIFORM_CHARS]}…" for value in next(iter(found))
            ]
            text += f": {' → '.join(map(_code, shown))}"
        described.append(text)
    return described


def _kinds(pattern: Pattern, totals: Counter[tuple[bool, str]]) -> str:
    counts = Counter(unit.kind for unit in pattern.units)
    listed = []
    for kind, count in sorted(counts.items(), key=lambda item: (-item[1], item[0])):
        total = totals[pattern.narrative, kind]
        listed.append(f"{_code(kind)} {count:,}" if count == total else f"**{_code(kind)} {count:,} of {total:,}**")
    return f"{len(counts)}: {', '.join(listed)}"


def _one_sided(campaigns: Sequence[Compared | ComparedChapters], where: str = "") -> list[str]:
    lines = []
    for title, only in (
        ("base", [event for campaign in campaigns for event in campaign.only_base]),
        ("head", [event for campaign in campaigns for event in campaign.only_head]),
    ):
        by_kind: dict[str, list[OneSided]] = defaultdict(list)
        for found in only:
            by_kind[found.event["event_type"]].append(found)
        fates_known = title == "base" and any(found.left is not None for found in only)
        rows = [
            f"| {_code(kind)} | {len(events):,} | {_example(events)} |{f' {_fates(events)} |' if fates_known else ''}"
            for kind, events in sorted(by_kind.items(), key=lambda item: (len(item[1]), item[0]))
        ]
        if rows:
            heads = "| Kind | Events | Example |", "| --- | ---: | --- |"
            table = [
                *(f"{head}{more}" for head, more in zip(heads, _FATE_COLUMN if fates_known else ("", ""), strict=True)),
                *rows,
            ]
            lines += _section(f"Narrative events only {where}at {title}", table)
    return lines


# Chapters


def _chapters(diff: ChapterDiff, numbered: Sequence[tuple[int, Pattern]]) -> list[str]:
    """What only the chapters change; nothing when they carry the same and every campaign could be compared."""
    failed = [
        f"{_code(name)}: its chapters could not be compared. {_reasons(diff.failures, name)}"
        for name in diff.not_compared
    ]
    if not diff.differs and not failed:
        return []
    totals = _unit_totals(diff.campaigns)
    return [
        *_section("Changes only the chapters show", [*_chapter_summary(diff), *_bullets(failed)]),
        *_patterns("Edit patterns of the events chapters tell", "Events", numbered, totals, narrative=True),
        *_patterns("Edit patterns of the rest of the chapters", "Entries", numbered, totals, narrative=False),
        *_moved([moved for campaign in diff.campaigns for moved in campaign.moved]),
        *_one_sided(diff.campaigns, "told "),
    ]


def _reasons(failures: Sequence[Failure], campaign: str, package: str | None = None) -> str:
    """Why sides could not plan ``campaign``'s ``package``, or any of its packages."""
    return "; ".join(
        f"{failure.side}'s code cannot plan {failure.package}'s package ({_code(failure.error)})"
        for failure in failures
        if failure.campaign == campaign and package in (None, failure.package)
    )


def _chapter_summary(diff: ChapterDiff) -> list[str]:
    if not diff.campaigns:
        return []
    edits = [edit for campaign in diff.campaigns for edit in campaign.edits]
    edited = {edit.unit for edit in edits}
    events = sum(unit.narrative for unit in edited)
    matched = sum(campaign.matched_events for campaign in diff.campaigns)
    on_base = any(campaign.package == "base" for campaign in diff.campaigns)
    on_head = [campaign.campaign for campaign in diff.campaigns if campaign.package == "head"]
    planned = "head's" if not on_base else "base's except where noted" if on_head else "base's"
    lines = [
        f"Both sides' code planned the same package, {planned}, "
        f"into chapters of at most {diff.budget:,} input tokens, so only chapter code can make a difference here. The "
        f"system prompt is left out. **{_count(len(edits), 'edit')}** in "
        f"**{_count(len(diff.patterns), 'pattern')}**, in {events:,} of the {_count(matched, 'narrative event')} both "
        f"tell in the same chapter and {_count(len(edited) - events, 'other part')} of the chapters. "
        f"{sum(len(campaign.moved) for campaign in diff.campaigns):,} narrative events moved to another chapter.",
        "",
    ]
    notes = []
    if on_base:
        notes.append(
            "Head's code read base's package, so a field can also differ because that package lacks what head's code "
            "expects."
        )
    notes += [
        f"{_code(name)}: both sides planned head's package, because {_reasons(diff.failures, name, 'base')}."
        for name in on_head
    ]
    if bounds := [_bounds(campaign) for campaign in diff.campaigns if not campaign.same_bounds]:
        notes.append(f"The chapter bounds changed: {', '.join(bounds)}. No edit comes from that.")
    notes += [
        f"{_code(campaign.campaign)}: head's code could not be given base's bounds, so {campaign.unpaired[0]:,} of "
        f"base's chapters and {campaign.unpaired[1]:,} of head's, and {campaign.uncompared:,} narrative events told in "
        "them, are not compared; nor are the number, part and length of the others."
        for campaign in diff.campaigns
        if not campaign.all_paired
    ]
    return [*lines, *_bullets(notes)]


def _bounds(campaign: ComparedChapters) -> str:
    base, head = campaign.chapters
    counts = f"{_count(base, 'chapter')} cut elsewhere" if base == head else f"{base:,} → {head:,} chapters"
    return f"{_code(campaign.campaign)} {counts}"


def _moved(moved: Sequence[Moved]) -> list[str]:
    """The events told in another chapter, per kind. What one carries follows its chapter, so it is counted here and
    not as edits."""
    by_kind: dict[str, list[Moved]] = defaultdict(list)
    for event in moved:
        by_kind[event.after["event_type"]].append(event)
    if not by_kind:
        return []
    rows = []
    for kind, events in sorted(by_kind.items(), key=lambda item: (len(item[1]), item[0])):
        shortest = min(events, key=lambda found: (len(json_text(found.after)), found.campaign, found.after["id"]))
        base, head = shortest.chapters
        differ = sum(json_text(found.before) != json_text(found.after) for found in events)
        example = f"{_code(shortest.campaign)} {_code(shortest.after['id'])}: chapter {base} → {head}"
        rows.append(f"| {_code(kind)} | {len(events):,} | {differ:,} | {example} |")
    return _section(
        "Narrative events told in another chapter",
        [
            "What an event carries depends on the chapter that tells it, so a difference there is counted here and is "
            "no edit.",
            "",
            "| Kind | Events | Carry something else | Example |",
            "| --- | ---: | ---: | --- |",
            *rows,
        ],
    )


def _example(events: Sequence[OneSided]) -> str:
    shortest = min(events, key=lambda found: (len(json_text(found.event)), found.campaign, found.event["id"]))
    level = shortest.event.get("significance")
    went = f": {_went(shortest.left)}" if shortest.left is not None else ""
    return f"{_code(shortest.campaign)} {_code(shortest.event['id'])}{f' ({level})' if level else ''}{went}"


_FATE_COLUMN: Final = (" What happened to them |", " --- |")


def _fates(events: Sequence[OneSided]) -> str:
    counts = Counter(found.left.fate if found.left is not None else None for found in events)
    known = [f"{counts[fate]:,} {_fate_of(fate, counts[fate])}" for fate in Fate if counts[fate]]
    return ", ".join([*known, *([f"{counts[None]:,} unknown"] if counts[None] else [])])


def _fate_of(fate: Fate, number: int) -> str:
    return "no longer exist" if fate is Fate.GONE and number > 1 else fate.value


def _went(left: Left, *, code: bool = True) -> str:
    """Where one event went: its fate, with its new level or the event that absorbed it."""
    if left.to is None:
        return left.fate.value
    level = left.to.get("significance")
    named = f" ({level})" if level in LEVELS else ""
    if left.fate is Fate.BELOW:
        return f"{left.fate.value}{named}"
    return f"absorbed by {_code(left.to['id']) if code else left.to['id']}{named}"


def _unexercised(kinds: Sequence[Unexercised]) -> list[str]:
    lines = []
    for found in kinds:
        what = f"changed {', '.join(map(_code, found.changed))}" if found.changed else "added"
        where = f"its events are all left out of the `{PACKAGE}` package" if found.below_package else "no event"
        lines.append(f"{_code(found.kind)} ({what}): {where}")
    return _section("Kinds not exercised by the samples", _bullets(lines))


def _excerpts(numbered: Sequence[tuple[int, Pattern]], room: int) -> str:
    """One collapsed excerpt per pattern, in the rows' order, as long as they fit in ``room``."""
    if not numbered:
        return ""
    opening = "\n### Excerpts\n\nThe smallest event or entry of each pattern, with only the fields it edits.\n"
    blocks = {number: _excerpt_block(number, pattern) for number, pattern in numbered}
    needed = len(opening) + sum(map(len, blocks.values()))
    left_out: list[int] = []
    if needed > room:
        room -= len(opening) + _CUT_NOTE_ROOM
        for number, block in list(blocks.items()):
            if len(block) <= room:
                room -= len(block)
            else:
                left_out.append(number)
                del blocks[number]
    note = (
        f"\n{_count(len(left_out), 'excerpt')} of {len(numbered):,} did not fit in a comment, "
        f"the first for pattern {left_out[0]}.\n"
        if left_out
        else ""
    )
    text = (opening if blocks else "\n### Excerpts\n") + "".join(blocks.values()) + note
    return text if blocks or len(text) <= room + len(opening) + _CUT_NOTE_ROOM else ""


def _excerpt_block(number: int, pattern: Pattern) -> str:
    edits: dict[Unit, list[Edit]] = defaultdict(list)
    for edit in pattern.edits:
        edits[edit.unit].append(edit)
    unit = min(pattern.units, key=lambda unit: (unit.size, unit.campaign, unit.name))
    lines = "\n".join(excerpt(edits[unit]))
    was = f" (re-identified, was <code>{escape(unit.was)}</code>)" if unit.was is not None else ""
    title = f"{number}: {escape(unit.campaign)} · <code>{escape(unit.name)}</code>{was}"
    return f"\n<details><summary>{title}</summary>\n\n```diff\n{lines}\n```\n\n</details>\n"


def full_diff(diff: PackageDiff, chapters: ChapterDiff | None = None) -> str:
    """Every edit with its whole values, by pattern in the report's order, then every event only one side has; then
    the same of the ``chapters``."""
    lines = [*_full_patterns(diff.patterns, 1), *_full_one_sided(diff.campaigns, "narrative events only")]
    if chapters is not None:
        lines += _full_patterns(chapters.patterns, len(diff.patterns) + 1, "chapter ")
        lines += _full_moved([moved for campaign in chapters.campaigns for moved in campaign.moved])
        lines += _full_one_sided(chapters.campaigns, "narrative events told only")
    return "".join(f"{line}\n" for line in lines)


def _full_patterns(patterns: Sequence[Pattern], first: int, what: str = "") -> list[str]:
    lines = []
    for number, pattern in enumerate(patterns, start=first):
        fields = ", ".join(f"{name} {how.value}" for name, how in pattern.fields)
        lines.append(f"@@ {what}pattern {number}: {fields}")
        unit = None
        for edit in sorted(pattern.edits, key=lambda edit: (edit.unit.campaign, edit.unit.name)):
            if edit.unit != unit:
                unit = edit.unit
                was = f" (re-identified, was {unit.was})" if unit.was is not None else ""
                lines.append(f"  {unit.campaign} {unit.name}{was}")
            path = spelled(edit.path) or WHOLE
            lines += [f"{sign} {path}: {json_text(value)}" for sign, value in edit.sides]
    return lines


def _full_moved(moved: Sequence[Moved]) -> list[str]:
    lines = ["@@ narrative events told in another chapter"] if moved else []
    for event in moved:
        base, head = event.chapters
        lines.append(f"  {event.campaign} {event.after['id']}: chapter {base} -> {head}")
        sides = json_text(event.before), json_text(event.after)
        if sides[0] != sides[1]:
            lines += [f"- {sides[0]}", f"+ {sides[1]}"]
    return lines


def _full_one_sided(campaigns: Sequence[Compared | ComparedChapters], title: str) -> list[str]:
    lines = []
    for sign, side in (("-", "base"), ("+", "head")):
        only = [
            found for campaign in campaigns for found in (campaign.only_base if side == "base" else campaign.only_head)
        ]
        if only:
            lines.append(f"@@ {title} at {side}")
            for found in only:
                if found.left is not None:
                    lines.append(f"  {found.campaign} {found.event['id']}: {_went(found.left, code=False)}")
                lines.append(f"{sign} {found.campaign} {json_text(found.event)}")
    return lines


def _problems(diff: PackageDiff, chapters: ChapterDiff | None) -> list[str]:
    return [*mismatches(diff), *([] if chapters is None else chapter_mismatches(chapters))]


def problems_of(diff: PackageDiff, text: str, chapters: ChapterDiff | None = None) -> list[str]:
    """What makes a report untrustworthy or unpostable: totals that do not match, and rows a comment cannot hold."""
    problems = _problems(diff, chapters)
    if len(text) > COMMENT_LIMIT:
        problems.append(f"the pattern rows alone take {len(text):,} characters; a comment holds {COMMENT_LIMIT:,}")
    return problems
