"""The package diff as a Markdown comment, and in full as text."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from html import escape
from typing import Any, Final

from .metrics import COMMENT_LIMIT
from .package_diff import (
    PACKAGE,
    Edit,
    How,
    OneSided,
    PackageDiff,
    Pattern,
    Step,
    StepKind,
    Unexercised,
    Unit,
    mismatches,
    spelled,
)

MARKER: Final = "<!-- package-diff -->"
FULL_DIFF: Final = "full.diff"
"""The file the whole diff goes to, beside the report."""
EXCERPT_LINES: Final = 12
VALUE_CHARS: Final = 160
"""Longer values are shortened in an excerpt."""
UNIFORM_CHARS: Final = 60
"""Longer values are not shown as a pattern's uniform change."""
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
    path = spelled(edit.path) or "(fields)"
    if edit.how is How.REORDERED:
        return [f"  {path}: reordered"], 0
    sides = [("-", edit.before)] if edit.how is not How.ADDED else []
    sides += [("+", edit.after)] if edit.how is not How.REMOVED else []
    values = [(sign, *_shortened(value)) for sign, value in sides]
    return [f"{sign} {path}: {text}" for sign, text, _ in values], sum(cut for *_, cut in values)


def _standing(edit: Edit) -> tuple[str | None, str]:
    """The standing an edit is in, ``None`` for the event itself, and the field within it."""
    match edit.path:
        case (Step(text="standings"), Step(text=save, kind=StepKind.KEY), _, *_):
            return save, edit.field.removeprefix("standings.*.")
    return None, edit.field


def _without_repeats(edits: Sequence[Edit]) -> tuple[list[Edit], list[str]]:
    """The edits without those of a standing that repeat an edit of the event itself or of an earlier standing."""
    seen: dict[tuple[str, How], str | None] = {}
    kept = []
    repeated: list[str | None] = []
    for edit in sorted(edits, key=lambda edit: _standing(edit)[0] is not None):
        save, name = _standing(edit)
        if save is not None and seen.setdefault((name, edit.how), save) != save:
            repeated.append(save)
        else:
            seen.setdefault((name, edit.how), save)
            kept.append(edit)
    if not repeated:
        return kept, []
    return kept, [f"{_count(len(repeated), 'edit')} repeated in {_count(len(set(repeated)), 'standing')}"]


def _first_entries(edits: Sequence[Edit]) -> tuple[list[Edit], list[str]]:
    """The edits of the first changed entry only, for each list that holds several changed entries."""
    changed: dict[str, list[str]] = {}
    kept = []
    for edit in edits:
        position = next((index for index, step in enumerate(edit.path) if step.kind is StepKind.ENTRY), None)
        if position is None:
            kept.append(edit)
            continue
        entry = edit.path[position].text
        entries = changed.setdefault(spelled(edit.path[:position]), [])
        if entry not in entries:
            entries.append(entry)
        if entry == entries[0]:
            kept.append(edit)
    return kept, [
        f"{_count(len(entries) - 1, 'more changed entry', 'more changed entries')} of {name}"
        for name, entries in changed.items()
        if len(entries) > 1
    ]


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
    *,
    problems: Sequence[str] = (),
    run_url: str | None = None,
    full: bool = False,
    limit: int = COMMENT_LIMIT,
) -> str:
    """The Markdown comment. Past ``limit`` characters excerpts are left out, never a pattern row, so a diff with too
    many patterns stays over it. ``problems`` are the totals that do not match, and ``full`` says that ``FULL_DIFF``
    is written beside it."""
    head = [MARKER, "## Package diff", "", *([f"[View workflow run]({run_url})", ""] if run_url else [])]
    if problems:
        head += ["**The totals do not match, so this report is incomplete:**", "", *_bullets(problems), ""]
    compared = _count(len(diff.campaigns), "sample campaign")
    sides = f"base {_code(diff.base_label)} and head {_code(diff.head_label)}"
    tail = [*_unexercised(diff.unexercised), *_section("Not compared", _bullets(diff.notes))]
    if not diff.campaigns:
        return _joined([*head, f"No sample campaign has a `{PACKAGE}` package in both {sides}.", "", *tail])
    if diff.identical and not problems:
        same = f"The `{PACKAGE}` packages of {sides} are identical on all {compared} compared."
        return _joined([*head, same, "", *tail])
    numbered = list(enumerate(diff.patterns, start=1))
    totals = Counter((unit.narrative, unit.kind) for campaign in diff.campaigns for unit in campaign.units)
    body = [
        *_summary(diff, sides, compared),
        *(["", f"Every edit is in `{FULL_DIFF}`."] if full else []),
        "",
        *_campaigns(diff),
        *_patterns("Edit patterns of the narrative events", "Events", numbered, totals, narrative=True),
        *_patterns("Edit patterns of the envelope", "Entries", numbered, totals, narrative=False),
        *_one_sided(diff),
        *tail,
    ]
    rows = _joined([*head, *body])
    return rows + _excerpts(numbered, limit - len(rows))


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
    return [
        f"The `{PACKAGE}` packages of {sides} on {compared}: **{_count(len(edits), 'edit')}** in "
        f"**{_count(len(diff.patterns), 'pattern')}**, in {events:,} of the {_count(matched, 'narrative event')} both "
        f"have and {_count(len(edited) - events, 'envelope entry', 'envelope entries')}. {only_base:,} narrative "
        f"events are only at base and {only_head:,} only at head."
    ]


def _campaigns(diff: PackageDiff) -> list[str]:
    rows = [
        "| Campaign | Events in both | Edited events | Their edits | Envelope edits | Only at base | Only at head |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for campaign in diff.campaigns:
        narrative = [edit for edit in campaign.edits if edit.unit.narrative]
        numbers = (
            campaign.matched_events,
            len({edit.unit for edit in narrative}),
            len(narrative),
            len(campaign.edits) - len(narrative),
            len(campaign.only_base),
            len(campaign.only_head),
        )
        rows.append(f"| {_code(campaign.campaign)} | {' | '.join(f'{number:,}' for number in numbers)} |")
    return [*rows, ""]


def _patterns(
    title: str,
    noun: str,
    numbered: Sequence[tuple[int, Pattern]],
    totals: Counter[tuple[bool, str]],
    *,
    narrative: bool,
) -> list[str]:
    rows = [
        f"| {number} | {'<br>'.join(_fields(pattern))} | {len(pattern.edits):,} | {len(pattern.units):,} "
        f"| {_kinds(pattern, totals)} |"
        for number, pattern in numbered
        if pattern.narrative is narrative
    ]
    if not rows:
        return []
    kinds = "Kinds" if narrative else "Parts"
    return _section(
        title,
        [
            f"Rarest first. {kinds} where only some {noun.lower()} follow the pattern are in bold, with how many of "
            "the ones both sides have.",
            "",
            f"| # | Fields | Edits | {noun} | {kinds} |",
            "| ---: | --- | ---: | ---: | --- |",
            *rows,
        ],
    )


def _fields(pattern: Pattern) -> list[str]:
    """Each field with how it is edited, and the values when every edit has the same."""
    values: dict[tuple[str, How], set[tuple[str, str]]] = defaultdict(set)
    for edit in pattern.edits:
        values[edit.field, edit.how].add((json_text(edit.before), json_text(edit.after)))
    described = []
    for name, how in pattern.fields:
        text = f"{_code(name)} {how.value}"
        found = values[name, how]
        if len(found) == 1 and how is not How.REORDERED:
            before, after = next(iter(found))
            shown = {How.ADDED: [after], How.REMOVED: [before], How.CHANGED: [before, after]}[how]
            if all(len(value) <= UNIFORM_CHARS for value in shown):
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


def _one_sided(diff: PackageDiff) -> list[str]:
    lines = []
    for title, only in (
        ("base", [event for campaign in diff.campaigns for event in campaign.only_base]),
        ("head", [event for campaign in diff.campaigns for event in campaign.only_head]),
    ):
        by_kind: dict[str, list[OneSided]] = defaultdict(list)
        for found in only:
            by_kind[found.event["event_type"]].append(found)
        rows = [
            f"| {_code(kind)} | {len(events):,} | {_example(events)} |"
            for kind, events in sorted(by_kind.items(), key=lambda item: (len(item[1]), item[0]))
        ]
        if rows:
            table = ["| Kind | Events | Example |", "| --- | ---: | --- |", *rows]
            lines += _section(f"Narrative events only at {title}", table)
    return lines


def _example(events: Sequence[OneSided]) -> str:
    shortest = min(events, key=lambda found: (len(json_text(found.event)), found.campaign, found.event["id"]))
    level = shortest.event.get("significance")
    return f"{_code(shortest.campaign)} {_code(shortest.event['id'])}{f' ({level})' if level else ''}"


def _unexercised(kinds: Sequence[Unexercised]) -> list[str]:
    lines = []
    for found in kinds:
        what = f"changed {', '.join(map(_code, found.changed))}" if found.changed else "added"
        where = f"its events are all left out of the `{PACKAGE}` package" if found.below_package else "no event"
        lines.append(f"{_code(found.kind)} ({what}): {where}")
    return _section("Kinds not exercised by the samples", _bullets(lines))


def _excerpts(numbered: Sequence[tuple[int, Pattern]], room: int) -> str:
    """One collapsed excerpt per pattern, in the rows' order, as long as they fit in ``room``."""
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
    if not blocks:
        opening = "\n### Excerpts\n"
    note = (
        f"\n{_count(len(left_out), 'excerpt')} of {len(numbered):,} did not fit in a comment, "
        f"the first for pattern {left_out[0]}.\n"
        if left_out
        else ""
    )
    return opening + "".join(blocks.values()) + note


def _excerpt_block(number: int, pattern: Pattern) -> str:
    edits: dict[Unit, list[Edit]] = defaultdict(list)
    for edit in pattern.edits:
        edits[edit.unit].append(edit)
    unit = min(pattern.units, key=lambda unit: (unit.size, unit.campaign, unit.name))
    lines = "\n".join(excerpt(edits[unit]))
    title = f"{number}: {escape(unit.campaign)} · <code>{escape(unit.name)}</code>"
    return f"\n<details><summary>{title}</summary>\n\n```diff\n{lines}\n```\n\n</details>\n"


def full_diff(diff: PackageDiff) -> str:
    """Every edit with its whole values, by pattern in the report's order, then every event only one side has."""
    lines = []
    for number, pattern in enumerate(diff.patterns, start=1):
        fields = ", ".join(f"{name} {how.value}" for name, how in pattern.fields)
        lines.append(f"@@ pattern {number}: {fields}")
        unit = None
        for edit in sorted(pattern.edits, key=lambda edit: (edit.unit.campaign, edit.unit.name)):
            if edit.unit != unit:
                unit = edit.unit
                lines.append(f"  {unit.campaign} {unit.name}")
            path = spelled(edit.path) or "(fields)"
            if edit.how is not How.ADDED:
                lines.append(f"- {path}: {json_text(edit.before)}")
            if edit.how is not How.REMOVED:
                lines.append(f"+ {path}: {json_text(edit.after)}")
    for sign, side in (("-", "base"), ("+", "head")):
        only = [
            found
            for campaign in diff.campaigns
            for found in (campaign.only_base if side == "base" else campaign.only_head)
        ]
        if only:
            lines.append(f"@@ narrative events only at {side}")
            lines += [f"{sign} {found.campaign} {json_text(found.event)}" for found in only]
    return "".join(f"{line}\n" for line in lines)


def problems_of(diff: PackageDiff, text: str) -> list[str]:
    """What makes a report untrustworthy or unpostable: totals that do not match, and rows a comment cannot hold."""
    problems = mismatches(diff)
    if len(text) > COMMENT_LIMIT:
        problems.append(f"the pattern rows alone take {len(text):,} characters; a comment holds {COMMENT_LIMIT:,}")
    return problems
