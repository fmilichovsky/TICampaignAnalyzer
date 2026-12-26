"""The package diff: edits, their grouping into edit patterns, the totals, the excerpts and the comment's size."""

from __future__ import annotations

import copy
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.benchmark_support import synthetic_samples
from tinarrative import cli
from tinarrative.benchmarking import package_diff, package_diff_report
from tinarrative.benchmarking.declared_kinds import DECLARED_KINDS
from tinarrative.benchmarking.metrics import COMMENT_LIMIT, measure
from tinarrative.benchmarking.package_diff import (
    FULL_PACKAGE,
    PACKAGE,
    How,
    PackageDiff,
    compare_packages,
    diff_measurements,
    group_edits,
    mismatches,
)
from tinarrative.benchmarking.package_diff_report import (
    EXCERPT_LINES,
    FULL_DIFF,
    VALUE_CHARS,
    excerpt,
    full_diff,
    problems_of,
    report,
)

Package = dict[str, Any]
Change = Callable[[Package], None]
SAVE = "2030-01-01T00:00:00"
LATER = "2031-01-01T00:00:00"


def _event(kind: str, number: int, **fields: Any) -> dict[str, Any]:
    return {"id": f"{kind}/nation:{number}@{SAVE}", "event_type": kind, "significance": "major", **fields}


def _package() -> Package:
    nations = [{"nation": {"ref": f"nation:{number}", "name": f"N{number}"}, "regions": number} for number in (1, 2)]
    return {
        "saves": [{"key": key, "situation": {"nations": copy.deepcopy(nations)}} for key in (SAVE, LATER)],
        "settings": {"events": {"top_nations": 10}},
        "narrative": [_event(kind, number, basis="interval") for kind in ("a.one", "b.two") for number in (1, 2, 3)],
        "intervals": [{"key": LATER, "events": [], "inferred": []}],
        "glossary": [{"ref": "nation:1", "name": "N1"}],
    }


def _measured(root: Path, packages: dict[str, Package], *, kinds: Any = None, full: Package | None = None) -> Path:
    """An output directory of ``benchmark metrics measure`` holding ``packages`` by campaign."""
    campaigns = {}
    for name, package in packages.items():
        directory = root / "packages" / name
        directory.mkdir(parents=True)
        (directory / f"{PACKAGE}.json").write_text(json.dumps(package), encoding="utf-8")
        if full is not None:
            (directory / f"{FULL_PACKAGE}.json").write_text(json.dumps(full), encoding="utf-8")
        campaigns[name] = {"events": {PACKAGE: {}}, "narrate": {}}
    (root / "metrics.json").write_text(json.dumps({"label": root.name, "campaigns": campaigns}), encoding="utf-8")
    (root / DECLARED_KINDS).write_text(json.dumps(kinds or {}), encoding="utf-8")
    return root


def _sides(tmp_path: Path, change: Change, base: Package | None = None) -> tuple[Path, Path]:
    before = _package() if base is None else base
    after = copy.deepcopy(before)
    change(after)
    return _measured(tmp_path / "base", {"camp": before}), _measured(tmp_path / "head", {"camp": after})


def _diff(tmp_path: Path, change: Change, base: Package | None = None) -> PackageDiff:
    return diff_measurements(*_sides(tmp_path, change, base))


def _rows(text: str) -> list[str]:
    return re.findall(r"^\| \d+ \| .*$", text, re.MULTILINE)


def _excerpt(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    sides = [{"narrative": [{**_event("a.one", 1), **fields}]} for fields in (before, after)]
    return excerpt(compare_packages("camp", sides[0], sides[1]).edits)


# Edits and patterns


def test_one_rule_applied_to_several_kinds_is_one_pattern(tmp_path: Path) -> None:
    def drop(package: Package) -> None:
        for event in package["narrative"]:
            del event["basis"]
            event["significance"] = "minor"

    diff = _diff(tmp_path, drop)

    (pattern,) = diff.patterns
    assert pattern.fields == (("basis", How.REMOVED), ("significance", How.CHANGED))
    assert {unit.kind for unit in pattern.units} == {"a.one", "b.two"}
    (row,) = _rows(report(diff))
    assert '`basis` removed: `"interval"`' in row
    assert '`significance` changed: `"major"` → `"minor"`' in row
    assert "**" not in row


def test_a_kind_where_only_some_events_follow_a_pattern_is_marked(tmp_path: Path) -> None:
    def drop(package: Package) -> None:
        for event in package["narrative"][1:]:
            del event["basis"]

    (row,) = _rows(report(_diff(tmp_path, drop)))

    assert "**`a.one` 2 of 3**" in row
    assert "`b.two` 3," in row


def test_every_edit_is_in_exactly_one_pattern_and_rare_patterns_come_first(tmp_path: Path) -> None:
    def change(package: Package) -> None:
        for number, event in enumerate(package["narrative"]):
            event["added"] = number
            if number % 2:
                del event["basis"]
        package["narrative"][0]["significance"] = "minor"
        package["settings"]["events"]["top_nations"] = 5

    diff = _diff(tmp_path, change)

    found = [edit for campaign in diff.campaigns for edit in campaign.edits]
    grouped = [edit for pattern in diff.patterns for edit in pattern.edits]
    assert len(grouped) == len(found)
    assert set(map(id, grouped)) == set(map(id, found))
    assert mismatches(diff) == []
    narrative = [len(pattern.units) for pattern in diff.patterns if pattern.narrative]
    assert len(narrative) == 3
    assert narrative == sorted(narrative)


def test_an_envelope_only_change_is_grouped_by_the_part_it_is_in(tmp_path: Path) -> None:
    def change(package: Package) -> None:
        for save in package["saves"]:
            save["situation"]["nations"][0]["regions"] = 9

    diff = _diff(tmp_path, change)

    (pattern,) = diff.patterns
    assert not pattern.narrative
    assert pattern.fields == (("saves[].situation.nations[].regions", How.CHANGED),)
    text = report(diff)
    assert "**`saves[].situation.nations[]` 2 of 4**" in text
    assert "patterns of the narrative events" not in text


def test_entries_are_matched_by_identifier_and_data_keys_are_one_field(tmp_path: Path) -> None:
    base = _package()
    base["narrative"][0].update(
        {
            "nations": [{"ref": "nation:1", "x": 1}, {"ref": "nation:2", "x": 1}],
            "shares": {"faction:1": 1, "faction:2": 1},
        }
    )

    def change(package: Package) -> None:
        event = package["narrative"][0]
        event["nations"] = [{"ref": "nation:0", "x": 1}, {"ref": "nation:1", "x": 1}, {"ref": "nation:2", "x": 2}]
        event["shares"] = {"faction:1": 2, "faction:2": 2}

    (campaign,) = _diff(tmp_path, change, base).campaigns

    assert [(edit.field, edit.how) for edit in campaign.edits] == [
        ("nations[].x", How.CHANGED),
        ("nations[]", How.ADDED),
        ("shares.*", How.CHANGED),
        ("shares.*", How.CHANGED),
    ]


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ([1, 1, 2], [1, 2]),
        ([1], [1.0]),
        ([True], [1]),
        (["a", "b"], ["b", "a"]),
        (None, []),
        ({"x": 1, "y": 1}, {"y": 1, "x": 1}),
    ],
)
def test_no_difference_goes_unnoticed(before: Any, after: Any) -> None:
    found = compare_packages(
        "camp", {"narrative": [_event("a.one", 1, v=before)]}, {"narrative": [_event("a.one", 1, v=after)]}
    )

    assert not found.identical
    assert found.edits


def test_events_only_one_side_has_are_counted_per_kind_with_an_example(tmp_path: Path) -> None:
    def change(package: Package) -> None:
        del package["narrative"][:2]
        package["narrative"].append(_event("c.three", 7))

    text = report(_diff(tmp_path, change))

    assert f"| `a.one` | 2 | `camp` `a.one/nation:1@{SAVE}` (major) |" in text
    assert f"| `c.three` | 1 | `camp` `c.three/nation:7@{SAVE}` (major) |" in text


# Totals


def test_a_total_that_does_not_match_its_groups_gives_the_error_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def change(package: Package) -> None:
        package["narrative"][0]["significance"] = "minor"
        del package["narrative"][1]["basis"]

    base, head = _sides(tmp_path, change)
    monkeypatch.setattr(package_diff, "group_edits", lambda edits: group_edits(edits)[1:])

    code = cli.main(["benchmark", "metrics", "diff", str(base), str(head)])

    captured = capsys.readouterr()
    assert code == cli.EXIT_TOTALS_MISMATCH
    assert "edits were found" in captured.err
    assert "The totals do not match" in captured.out


def test_a_repeated_event_id_is_a_mismatch(tmp_path: Path) -> None:
    diff = _diff(tmp_path, lambda package: package["narrative"].append(package["narrative"][0]))

    assert any("head has" in problem for problem in mismatches(diff))


# Excerpts


def _standings(count: int, **attributes: Any) -> dict[str, Any]:
    return {f"{2030 + year}-01-01T00:00:00": dict(attributes) for year in range(count)}


def test_a_short_excerpt_shows_every_edit() -> None:
    assert _excerpt({"x": 1, "y": 1}, {"x": 2, "z": 1}) == ["- x: 1", "+ x: 2", "- y: 1", "+ z: 1"]


def test_edits_repeated_in_standings_fold_into_one_line() -> None:
    lines = _excerpt({"x": 1, "standings": _standings(20, x=1)}, {"x": 2, "standings": _standings(20, x=2)})

    assert lines == ["- x: 1", "+ x: 2", "  cut: 20 edits repeated in 20 standings"]


def test_edits_only_in_standings_keep_the_first_standing() -> None:
    lines = _excerpt({"standings": _standings(20, x=1)}, {"standings": _standings(20, x=2)})

    assert lines[0] == "- standings[2030-01-01T00:00:00].x: 1"
    assert lines[-1] == "  cut: 19 edits repeated in 19 standings"
    assert len(lines) == 3


def test_a_list_shows_its_first_changed_entry_and_a_count() -> None:
    before, after = ([{"ref": f"nation:{n}", "x": value} for n in range(20)] for value in (1, 2))

    assert _excerpt({"nations": before}, {"nations": after}) == [
        "- nations[nation:0].x: 1",
        "+ nations[nation:0].x: 2",
        "  cut: 19 more changed entries of nations",
    ]


def test_the_fields_still_left_are_named_without_values() -> None:
    names = [f"field_{letter}" for letter in "abcdefghijklmnop"]

    lines = _excerpt(dict.fromkeys(names, 1), dict.fromkeys(names, 2))

    assert len(lines) <= EXCERPT_LINES
    assert lines[-1].startswith("  cut: the values of ")
    assert all(any(name in line for line in lines) for name in names)


def test_a_standing_with_other_values_is_no_repeat() -> None:
    before = {"x": 1, "standings": {save: {"x": 100 + n} for n, save in enumerate(_standings(8))}}
    after = {"x": 2, "standings": {save: {"x": 500 + n} for n, save in enumerate(_standings(8))}}

    lines = _excerpt(before, after)

    assert "+ standings[2030-01-01T00:00:00].x: 500" in lines
    assert not any("repeated" in line for line in lines)
    assert len(lines) <= EXCERPT_LINES


def test_a_nested_list_shows_its_first_changed_entry_too() -> None:
    before, after = (
        {"outer": [{"ref": "nation:1", "inner": [{"ref": f"region:{n}", "x": value} for n in range(20)]}]}
        for value in (1, 2)
    )

    lines = _excerpt(before, after)

    assert len(lines) == 3
    assert "19 more changed entries of outer[nation:1].inner" in lines[-1]


def test_a_long_value_is_shortened_and_the_last_line_says_so() -> None:
    lines = _excerpt({"x": 1}, {"x": "y" * VALUE_CHARS * 2})

    assert lines[1].endswith("…")
    assert lines[-1] == "  cut: the end of 1 long value"


# The report


def _many_patterns(package: Package) -> None:
    for number, event in enumerate(package["narrative"]):
        event[f"field_{number:03}"] = "x" * VALUE_CHARS


def test_an_over_long_comment_cuts_excerpts_and_keeps_every_pattern_row(tmp_path: Path) -> None:
    base = _package()
    base["narrative"] = [_event("a.one", number) for number in range(300)]
    diff = _diff(tmp_path, _many_patterns, base)

    text = report(diff)

    assert len(text) <= COMMENT_LIMIT
    assert len(_rows(text)) == len(diff.patterns) == 300
    assert "<details>" in text
    assert "did not fit in a comment" in text


def test_rows_that_just_fit_a_comment_are_no_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    diff = _diff(tmp_path, _many_patterns)
    rows = report(diff).index("\n### Excerpts")

    for spare in range(0, 400, 7):
        monkeypatch.setattr(package_diff_report, "COMMENT_LIMIT", rows + spare)
        text = report(diff)
        assert len(text) <= rows + spare
        assert problems_of(diff, text) == []


def test_rows_a_comment_cannot_hold_give_the_error_exit_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base_package = _package()
    base_package["narrative"] = [_event("a.one", number) for number in range(2_000)]
    base, head = _sides(tmp_path, _many_patterns, base_package)

    code = cli.main(["benchmark", "metrics", "diff", str(base), str(head)])

    captured = capsys.readouterr()
    assert code == cli.EXIT_TOTALS_MISMATCH
    assert len(_rows(captured.out)) == 2_000
    assert "the pattern rows alone" in captured.err


def test_identical_packages_are_one_line_and_the_unexercised_kinds(tmp_path: Path) -> None:
    base = _measured(
        tmp_path / "base", {"camp": _package()}, kinds={"a.one": {"base": "minor"}, "z.old": {"base": "minor"}}
    )
    kinds = {"a.one": {"base": "major"}, "z.old": {"base": "major"}, "z.new": {}, "z.hidden": {}}
    head = _measured(tmp_path / "head", {"camp": _package()}, kinds=kinds, full={"narrative": [_event("z.hidden", 1)]})

    text = report(diff_measurements(base, head))

    assert "are identical on all 1 sample campaign" in text
    assert "|" not in text
    assert "`a.one`" not in text
    assert "- `z.old` (changed `base`): no event" in text
    assert "- `z.new` (added): no event" in text
    assert f"- `z.hidden` (added): its events are all left out of the `{PACKAGE}` package" in text


def test_a_campaign_or_package_only_one_side_has_is_named(tmp_path: Path) -> None:
    base = _measured(tmp_path / "base", {"camp": _package(), "gone": _package(), "failed": _package()})
    head = _measured(tmp_path / "head", {"camp": _package(), "failed": _package()})
    (head / "packages" / "failed" / f"{PACKAGE}.json").unlink()

    text = report(diff_measurements(base, head))

    assert "`gone` is not compared: head did not measure it." in text
    assert f"`failed` is not compared: head lacks its `{PACKAGE}` package." in text


def test_the_same_input_gives_the_same_bytes_and_the_full_diff_holds_every_edit(tmp_path: Path) -> None:
    def change(package: Package) -> None:
        _many_patterns(package)
        package["glossary"][0]["name"] = "Renamed"

    base, head = _sides(tmp_path, change)
    outputs = []
    for run in ("first", "second"):
        out = tmp_path / run / "diff.md"
        assert cli.main(["benchmark", "metrics", "diff", str(base), str(head), "--out", str(out)]) == cli.EXIT_SUCCESS
        outputs.append((out.read_bytes(), out.with_name(FULL_DIFF).read_bytes()))

    assert outputs[0] == outputs[1]
    diff = diff_measurements(base, head)
    assert full_diff(diff).encode() == outputs[0][1]
    assert all(json.dumps(edit.after) in full_diff(diff) for campaign in diff.campaigns for edit in campaign.edits)


def test_the_report_links_the_published_full_diff(tmp_path: Path) -> None:
    base, head = _sides(tmp_path, _many_patterns)
    out = tmp_path / "diff.md"
    command = ["benchmark", "metrics", "diff", str(base), str(head), "--out", str(out)]

    assert cli.main([*command, "--full-diff-url", "https://diff.test/full"]) == cli.EXIT_SUCCESS

    assert f"[`{FULL_DIFF}`](https://diff.test/full)" in out.read_text(encoding="utf-8")


def test_a_directory_that_is_no_measurement_is_an_input_error(tmp_path: Path) -> None:
    assert cli.main(["benchmark", "metrics", "diff", str(tmp_path), str(tmp_path)]) == cli.EXIT_INPUT_ERROR


def test_a_measurement_is_identical_to_itself_and_records_the_declared_kinds(tmp_path: Path) -> None:
    matrix, config, out = tmp_path / "matrix.toml", tmp_path / "config.toml", tmp_path / "out"
    matrix.write_text(f'[[events]]\nid = "{PACKAGE}"\nargs = ["--narrative", "--format", "json"]\n', encoding="utf-8")
    config.write_text("", encoding="utf-8")
    metrics = measure(
        python=sys.executable,
        samples=synthetic_samples(tmp_path),
        matrix_path=matrix,
        config=config,
        out=out,
        label="test",
        chars_per_token=3,
        log=None,
    )
    (out / "metrics.json").write_text(json.dumps(metrics), encoding="utf-8")

    diff = diff_measurements(out, out)

    assert diff.identical
    assert diff.notes == ()
    assert "war.arc" in json.loads((out / DECLARED_KINDS).read_text(encoding="utf-8"))
