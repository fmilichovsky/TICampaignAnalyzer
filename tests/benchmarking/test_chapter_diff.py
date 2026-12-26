"""What only the chapters change: two revisions plan one package, and the package diff shows what their code changes.

Each side is a real interpreter; a ``sitecustomize`` module changes the head's chapter code as a revision would.
"""

from __future__ import annotations

import copy
import json
import re
import stat
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tinarrative import cli
from tinarrative.benchmarking import chapter_diff
from tinarrative.benchmarking.chapter_diff import ChapterDiff, chapter_mismatches, diff_chapters
from tinarrative.benchmarking.chapter_plans import ALIGNED
from tinarrative.benchmarking.declared_kinds import DECLARED_KINDS
from tinarrative.benchmarking.metrics import CHAPTERS_DIFFER
from tinarrative.benchmarking.package_diff import PACKAGE, How, group_edits

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the interpreters are POSIX shell scripts")

Package = dict[str, Any]
DATES = [f"203{year}-01-01T00:00:00" for year in range(5)]
BUDGET = 3_500
"""Input tokens that hold some of the package's intervals, but not all of them."""
SECTION = "### Changes only the chapters show"

DROP_DIGEST_END = """
original = chapters.recalled_digest
chapters.recalled_digest = lambda event: {key: value for key, value in original(event).items() if key != "end"}
"""
ONE_INTERVAL_EACH = "chapters._Planner._fits = lambda self, first, last: first == last"
FILE_ONE_LATER = """
original = chapters.filing_position
chapters.filing_position = lambda event, intervals, known=None: min(
    original(event, intervals, known) + 1, len(intervals) - 1
)
"""
LONG_PROMPT = 'request.system_prompt = lambda name="prompt.md": "x" * 1_000_000'
NEEDS_NEW_KEY = """
original = chapters._Planner.__init__
def initialize(self, package, *rest):
    package["new_key"]
    original(self, package, *rest)
chapters._Planner.__init__ = initialize
"""


def _package() -> Package:
    """One narrative event per interval, each of about 1,000 tokens."""
    actor = {"role": "actor", "entity": {"ref": "nation:1", "name": "Northland"}}
    return {
        "saves": [{"key": date, "date": date, "situation": None} for date in DATES],
        "settings": {},
        "narrative": [
            {
                "id": f"a.one/nation:1@{start}",
                "event_type": "a.one",
                "significance": "major",
                "start": start,
                "end": end,
                "intervals": [end],
                "roles": [actor],
                "attributes": {"note": "y" * 2_400},
            }
            for start, end in zip(DATES, DATES[1:], strict=False)
        ],
        "intervals": [
            {"key": end, "not_before": start, "date": end, "events": [], "inferred": []}
            for start, end in zip(DATES, DATES[1:], strict=False)
        ],
        "glossary": [{"ref": "nation:1", "domain": "nation", "name": "Northland"}],
    }


def _measured(root: Path, package: Package) -> Path:
    directory = root / "packages" / "camp"
    directory.mkdir(parents=True)
    (directory / f"{PACKAGE}.json").write_text(json.dumps(package), encoding="utf-8")
    metrics = {
        "label": root.name,
        "chars_per_token": 1,
        "matrix_sha256": "m",
        "samples_sha256": "s",
        "matrix": {"events": [], "narrate": []},
        "campaigns": {"camp": {"events": {}, "narrate": {}}},
    }
    (root / "metrics.json").write_text(json.dumps(metrics), encoding="utf-8")
    (root / DECLARED_KINDS).write_text("{}", encoding="utf-8")
    return root


def _python(root: Path, change: str) -> Path:
    """An interpreter whose tinarrative has ``change`` applied to its chapter code."""
    patches = root / "patches"
    patches.mkdir(parents=True)
    source = f"from tinarrative.narrator import chapters, request\n{change}\n"
    (patches / "sitecustomize.py").write_text(source, encoding="utf-8")
    python = root / "python"
    python.write_text(f'#!/bin/sh\nPYTHONPATH="{patches}:$PYTHONPATH" exec "{sys.executable}" "$@"\n', encoding="utf-8")
    python.chmod(python.stat().st_mode | stat.S_IEXEC)
    return python


Plan = Callable[..., Path]


@pytest.fixture
def plan(tmp_path: Path) -> Plan:
    """Plans a base and a head whose chapter code has ``change``; returns the directory of the plans."""

    def run(change: str, head: Package | None = None, *, base_change: str = "") -> Path:
        base = _package()
        sides = _measured(tmp_path / "base", base), _measured(tmp_path / "head", head or copy.deepcopy(base))
        config = tmp_path / "config.toml"
        config.write_text("", encoding="utf-8")
        out = tmp_path / "plans"
        pythons = _python(tmp_path / "base-code", base_change), _python(tmp_path / "head-code", change)
        command = ["benchmark", "metrics", "plan", *map(str, sides), "--out", str(out), "--config", str(config)]
        command += ["--base-python", str(pythons[0]), "--python", str(pythons[1]), "--max-input-tokens", str(BUDGET)]
        assert cli.main(command) == cli.EXIT_SUCCESS
        return out

    return run


def _report(plans: Path) -> tuple[str, str]:
    """The report and the full diff of the measurements beside ``plans``."""
    root = plans.parent
    out = root / "diff" / "diff.md"
    command = ["benchmark", "metrics", "diff", str(root / "base"), str(root / "head"), "--plans", str(plans)]
    assert cli.main([*command, "--out", str(out)]) == cli.EXIT_SUCCESS
    return out.read_text(encoding="utf-8"), (out.parent / "full.diff").read_text(encoding="utf-8")


def _checked(plans: Path) -> ChapterDiff:
    diff = diff_chapters(plans)
    assert chapter_mismatches(diff) == []
    return diff


def test_an_edit_only_chapter_code_makes_is_shown_beside_identical_packages(plan: Plan) -> None:
    plans = plan(DROP_DIGEST_END)

    diff = _checked(plans)

    fields = {name: pattern for pattern in diff.patterns for name in pattern.fields}
    assert ("continuity.earlier[].end", How.REMOVED) in fields
    assert not any(pattern.narrative for pattern in diff.patterns)
    text, full = _report(plans)
    assert "are identical on all 1 sample campaign" in text
    assert SECTION in text
    assert "planned the same package, base's" in text
    assert "`continuity.earlier[].end` removed" in text
    assert "- end: " in text
    assert "@@ chapter pattern 1: " in full


def test_a_change_of_bounds_is_one_line_and_no_edit(plan: Plan) -> None:
    plans = plan(ONE_INTERVAL_EACH)

    diff = _checked(plans)

    (campaign,) = diff.campaigns
    assert campaign.chapters[0] < campaign.chapters[1] == len(DATES) - 1
    assert campaign.all_paired
    assert diff.differs
    assert diff.patterns == ()
    assert campaign.moved == []
    text, _ = _report(plans)
    assert len(re.findall(r"bounds changed: `camp` \d → \d chapters", text)) == 1
    assert "### Excerpts" not in text


def test_without_a_plan_at_base_bounds_only_equal_chapters_are_compared(plan: Plan) -> None:
    plans = plan(ONE_INTERVAL_EACH)
    for request in (plans / "camp" / ALIGNED / "requests").iterdir():
        request.unlink()

    diff = _checked(plans)

    (campaign,) = diff.campaigns
    assert not campaign.all_paired
    assert campaign.uncompared
    assert diff.patterns == ()
    assert "could not be given base's bounds" in _report(plans)[0]


def test_a_changed_prompt_shows_nothing(plan: Plan) -> None:
    plans = plan(LONG_PROMPT)

    diff = _checked(plans)

    assert not diff.differs
    assert diff.failures == ()
    assert SECTION not in _report(plans)[0]


def test_a_package_edit_that_chapters_carry_is_not_repeated(plan: Plan) -> None:
    head = _package()
    for event in head["narrative"]:
        event["attributes"]["note"] = "z"

    plans = plan("", head)

    assert not _checked(plans).differs
    text, _ = _report(plans)
    assert "`attributes.note` changed" in text
    assert SECTION not in text


def test_an_event_told_in_another_chapter_has_moved_and_is_no_edit(plan: Plan) -> None:
    plans = plan(FILE_ONE_LATER)

    diff = _checked(plans)

    (campaign,) = diff.campaigns
    assert campaign.moved
    assert all(before < after for before, after in (moved.chapters for moved in campaign.moved))
    moved = {event.after["id"] for event in campaign.moved}
    assert moved.isdisjoint(edit.unit.name for edit in campaign.edits)
    text, full = _report(plans)
    assert f"| `a.one` | {len(moved)} | 0 | `camp` " in text
    assert all(f"{identifier}: chapter " in full for identifier in moved)


def test_a_head_that_cannot_read_base_package_makes_both_sides_plan_heads(plan: Plan) -> None:
    plans = plan(NEEDS_NEW_KEY + DROP_DIGEST_END.replace("original", "digest"), {**_package(), "new_key": 1})

    diff = _checked(plans)

    assert [campaign.package for campaign in diff.campaigns] == ["head"]
    text, _ = _report(plans)
    assert "planned the same package, head's" in text
    assert "because head's code cannot plan base's package (`KeyError: 'new_key'`)" in text
    assert "`continuity.earlier[].end` removed" in text


def test_a_package_neither_order_can_plan_is_said_with_the_reason(plan: Plan) -> None:
    plans = plan(NEEDS_NEW_KEY)

    assert _checked(plans).campaigns == ()
    text, _ = _report(plans)
    assert SECTION in text
    assert "`camp`: its chapters could not be compared." in text
    assert "head's code cannot plan head's package (`KeyError: 'new_key'`)" in text


def test_chapters_in_a_shape_that_cannot_be_read_are_said_not_compared(plan: Plan) -> None:
    plans = plan(
        "original = chapters.trim_chapter\n"
        "chapters.trim_chapter = lambda *a, **k: {**original(*a, **k), 'intervals': [{'date': 'x'}]}"
    )

    assert _checked(plans).campaigns == ()
    assert "its requests cannot be read: KeyError: 'key'" in _report(plans)[0]


def test_equal_chapters_of_plans_cut_differently_elsewhere_have_no_edit(plan: Plan) -> None:
    pair_first = "chapters._Planner._fits = lambda self, first, last: first == last or (first, last) in {}"
    plans = plan(pair_first.format("((0, 1),)"), base_change=pair_first.format("((0, 1), (2, 3))"))
    for request in (plans / "camp" / ALIGNED / "requests").iterdir():
        request.unlink()

    diff = _checked(plans)

    (campaign,) = diff.campaigns
    assert campaign.chapters == (2, 3)
    assert campaign.unpaired == (1, 2)
    assert campaign.matched_events
    assert diff.patterns == ()


def test_the_excerpt_is_of_the_smallest_chapter(plan: Plan) -> None:
    change = """
original = chapters.trim_chapter
def trim(package, **selected):
    return {**original(package, **selected), "added": 1}
chapters.trim_chapter = trim
"""
    diff = _checked(plan(change + ONE_INTERVAL_EACH, base_change=ONE_INTERVAL_EACH))

    (pattern,) = diff.patterns
    assert len({unit.size for unit in pattern.units}) > 1


def test_the_size_report_says_that_only_the_chapters_differ(plan: Plan, capsys: pytest.CaptureFixture[str]) -> None:
    plans = plan(DROP_DIGEST_END)
    sides = [str(plans.parent / side / "metrics.json") for side in ("base", "head")]

    assert cli.main(["benchmark", "metrics", "compare", *sides, "--plans", str(plans)]) == cli.EXIT_SUCCESS

    assert CHAPTERS_DIFFER in capsys.readouterr().out


def test_a_chapter_total_that_does_not_match_gives_the_error_exit_code(
    plan: Plan, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    plans = plan(DROP_DIGEST_END)
    # No input makes the grouping lose an edit, so the loss is put in.
    monkeypatch.setattr(chapter_diff, "group_edits", lambda edits: group_edits(edits)[1:])
    sides = [str(plans.parent / side) for side in ("base", "head")]

    code = cli.main(["benchmark", "metrics", "diff", *sides, "--plans", str(plans)])

    assert code == cli.EXIT_TOTALS_MISMATCH
    assert "camp, chapters: " in capsys.readouterr().err


def test_planning_a_directory_that_is_no_measurement_is_an_input_error(tmp_path: Path) -> None:
    command = ["benchmark", "metrics", "plan", str(tmp_path), str(tmp_path), "--base-python", sys.executable]

    assert cli.main([*command, "--out", str(tmp_path / "plans")]) == cli.EXIT_INPUT_ERROR
