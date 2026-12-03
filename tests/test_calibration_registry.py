"""Coverage for scripts/calibration_registry.py on recorded `gh` output: the two lines, the listing, check and file."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from scripts.calibration_registry import (
    COMMENT_MARKER,
    EXIT_GH_FAILED,
    EXIT_INVALID,
    EXIT_OK,
    FORM_NOT_SURE,
    FORM_THEME,
    FORM_TYPES,
    GROUPS,
    KINDS,
    LABEL,
    MALFORMED_LABEL,
    PARENT_TITLE,
    READY_LABEL,
    REQUEST,
    REVIEW,
    TRIAGE_LABEL,
    known_values,
    main,
    parse_body,
    parse_touches,
)
from tests.fixtures import fixture_path
from tinarrative.kinds.registry import KINDS as EVENT_KINDS

ROOT = Path(__file__).resolve().parents[1]

NOW = datetime(2026, 11, 26, tzinfo=UTC)


def _recorded(name: str) -> str:
    return fixture_path("calibration_registry", name).read_text(encoding="utf-8")


class RecordedGh:
    """Answers the three `gh` calls the script makes from the recorded fixtures, and remembers them."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(self, arguments: Sequence[str]) -> str:
        self.calls.append(list(arguments))
        if arguments[:2] == ["issue", "list"]:
            return _recorded("gh_issue_list.json")
        if arguments[:2] == ["pr", "list"]:
            return _recorded("gh_pr_list.json")
        if arguments[0] == "api" and "sub_issues" in arguments[2]:
            return _recorded("gh_sub_issues.jsonl")
        raise AssertionError(f"unexpected gh call {arguments}")


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> dict[str, Any]:
    assert main(["--json", *argv], run=RecordedGh(), now=NOW) == EXIT_OK
    result: dict[str, Any] = json.loads(capsys.readouterr().out)
    return result


def _numbers(entries: list[dict[str, Any]]) -> set[int]:
    return {entry["number"] for entry in entries}


def test_a_body_with_both_lines_gives_its_kind_and_groups() -> None:
    kind, touches, problems = parse_body(
        "Intro.\n\nCalibration: value proposal\nTouches: types=a.b, c.d; themes=Wars and conflicts\n"
    )
    assert kind == "value proposal"
    assert touches == {"types": ("a.b", "c.d"), "themes": ("Wars and conflicts",)}
    assert problems == ()


@pytest.mark.parametrize("kind", KINDS)
def test_every_kind_is_accepted(kind: str) -> None:
    assert parse_body(f"Calibration: {kind}\nTouches: types=x")[0] == kind


def test_every_group_is_accepted_and_any_may_be_absent() -> None:
    for group in GROUPS:
        assert parse_touches(f"{group}=x") == {group: ("x",)}


@pytest.mark.parametrize(
    "touches",
    ["types=a; stakes=b", "types", "types=a,,b", "types=a; types=b", "", " ; "],
    ids=["unknown group", "no equals", "empty value", "repeated group", "empty", "only separators"],
)
def test_a_malformed_touches_line_is_a_problem_not_a_crash(touches: str) -> None:
    kind, parsed, problems = parse_body(f"Calibration: review\nTouches: {touches}")
    assert kind == "review"
    assert parsed is None
    assert any("malformed Touches line" in problem for problem in problems)


def test_an_unknown_kind_and_missing_lines_are_problems() -> None:
    assert parse_body("Calibration: tier (a)\nTouches: types=x")[0] is None
    assert len(parse_body("Calibration: tier (a)\nTouches: types=x")[2]) == 1
    assert len(parse_body("No machine lines here.")[2]) == 2


def test_lines_inside_a_fenced_example_are_not_the_items_own() -> None:
    _, _, problems = parse_body("```\nCalibration: review\nTouches: types=x\n```\n")
    assert len(problems) == 2


def test_the_listing_holds_open_and_recently_closed_complete_items(capsys: pytest.CaptureFixture[str]) -> None:
    registry = _run(capsys)
    assert _numbers(registry["items"]) == {701, 702, 703, 710, 715}
    pr = next(item for item in registry["items"] if item["number"] == 710)
    assert pr["pr"] and pr["state"] == "merged"
    scoring = next(item for item in registry["items"] if item["number"] == 702)
    assert scoring["kind"] == "scoring proposal"
    assert scoring["touches"] == {"types": ["war.arc"], "measures": ["power"]}


def test_since_widens_the_window_of_closed_items(capsys: pytest.CaptureFixture[str]) -> None:
    assert 704 in _numbers(_run(capsys, "--since", "365")["items"])


def test_items_without_usable_lines_are_listed_apart(capsys: pytest.CaptureFixture[str]) -> None:
    registry = _run(capsys)
    assert _numbers(registry["needs_lines"]) == {705, 706}
    assert not _numbers(registry["needs_lines"]) & _numbers(registry["items"])


def test_the_parent_is_found_by_exact_title_and_is_no_item(capsys: pytest.CaptureFixture[str]) -> None:
    registry = _run(capsys)
    assert registry["parent"]["title"] == PARENT_TITLE
    parent = registry["parent"]["number"]
    assert parent not in _numbers(registry["items"]) | _numbers(registry["needs_lines"])


def test_open_reviews_are_the_parents_open_sub_issues_that_are_reviews(capsys: pytest.CaptureFixture[str]) -> None:
    assert _numbers(_run(capsys)["reviews"]) == {701, 711}


def test_an_item_matches_when_any_group_overlaps(capsys: pytest.CaptureFixture[str]) -> None:
    registry = _run(capsys, "--measure", "power", "--scaling", "fleet")
    assert _numbers(registry["items"]) == {702, 703}


def test_filters_repeat_split_on_commas_and_ignore_case(capsys: pytest.CaptureFixture[str]) -> None:
    by_repeat = _run(capsys, "--type", "war.declared", "--type", "WAR.ARC")
    by_comma = _run(capsys, "--type", "war.declared,war.arc")
    assert _numbers(by_repeat["items"]) == _numbers(by_comma["items"]) == {701, 702, 710}


def test_a_filter_narrows_the_reviews_but_never_the_items_needing_lines(
    capsys: pytest.CaptureFixture[str],
) -> None:
    registry = _run(capsys, "--theme", "wars and conflicts", "--type", "tech.completed")
    assert _numbers(registry["items"]) == {701}
    registry = _run(capsys, "--theme", "alien spread")
    assert _numbers(registry["items"]) == {715}
    assert _numbers(registry["reviews"]) == {711}
    assert _numbers(registry["needs_lines"]) == {705, 706}


def test_text_output_names_every_listed_item(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([], run=RecordedGh(), now=NOW) == EXIT_OK
    text = capsys.readouterr().out
    for number in (701, 702, 703, 705, 706, 710, 711, 714, 715):
        assert f"#{number}" in text


def test_without_a_parent_there_are_no_reviews_and_no_sub_issue_call(capsys: pytest.CaptureFixture[str]) -> None:
    gh = RecordedGh()

    def no_parent(arguments: Sequence[str]) -> str:
        output = gh(arguments)
        if arguments[:2] == ["issue", "list"]:
            return json.dumps([record for record in json.loads(output) if record["title"] != PARENT_TITLE])
        return output

    assert main(["--json"], run=no_parent, now=NOW) == EXIT_OK
    registry = json.loads(capsys.readouterr().out)
    assert registry["parent"] is None and registry["reviews"] == []
    assert not any(call[0] == "api" for call in gh.calls)


def test_a_given_repo_reaches_every_gh_call(capsys: pytest.CaptureFixture[str]) -> None:
    gh = RecordedGh()
    assert main(["--json", "--repo", "owner/name"], run=gh, now=NOW) == EXIT_OK
    capsys.readouterr()
    assert all("owner/name" in " ".join(call) for call in gh.calls)


def test_a_gh_failure_is_reported_with_its_exit_code(capsys: pytest.CaptureFixture[str]) -> None:
    def failing(arguments: Sequence[str]) -> str:
        raise RuntimeError("gh issue list failed: not logged in")

    assert main([], run=failing, now=NOW) == EXIT_GH_FAILED
    assert "not logged in" in capsys.readouterr().err


def test_a_principle_filter_lists_the_items_standing_on_it(capsys: pytest.CaptureFixture[str]) -> None:
    assert parse_touches("principles=trivial-is-a-role") == {"principles": ("trivial-is-a-role",)}
    assert _numbers(_run(capsys, "--principle", "Trivial-Is-A-Role")["items"]) == {703}
    assert _numbers(_run(capsys, "--principle", "the-ordinary-instance")["items"]) == set()


@pytest.mark.parametrize(
    "body",
    [
        "- **Calibration:** Request\n- **Touches:** types=`a.b`",
        "calibration: request\ntouches: types=a.b",
        "* `Calibration`: request\n* `Touches`: types=a.b",
    ],
    ids=["bold list items", "lower case", "backticked keys"],
)
def test_the_two_lines_are_read_through_list_markers_emphasis_and_letter_case(body: str) -> None:
    assert parse_body(body) == (REQUEST, {"types": ("a.b",)}, ())


def test_only_a_request_may_leave_its_touches_unknown() -> None:
    assert parse_body(f"Calibration: {REQUEST}\nTouches: unknown") == (REQUEST, {}, ())
    for kind in KINDS:
        if kind != REQUEST:
            assert parse_body(f"Calibration: {kind}\nTouches: unknown")[2]


def test_an_unsorted_request_is_listed_apart_whatever_the_filter(capsys: pytest.CaptureFixture[str]) -> None:
    for filters in ((), ("--theme", "alien spread")):
        registry = _run(capsys, *filters)
        assert _numbers(registry["unsorted"]) == {714}
        assert 714 not in _numbers(registry["items"]) | _numbers(registry["needs_lines"])


def test_a_labelled_pr_without_a_calibration_line_is_no_member(capsys: pytest.CaptureFixture[str]) -> None:
    registry = _run(capsys)
    listed = _numbers(registry["items"]) | _numbers(registry["needs_lines"]) | _numbers(registry["unsorted"])
    assert 713 not in listed


def _form_options(field: str) -> set[str]:
    form = (ROOT / ".github" / "ISSUE_TEMPLATE" / "calibration-request.yml").read_text(encoding="utf-8")
    block = next(block for block in form.split("  - type: ") if f"label: {field}\n" in block)
    return {option.strip('"') for option in re.findall(r"(?m)^        - (.+)$", block)}


def test_the_request_form_offers_every_theme_and_event_type_under_the_headings_the_check_converts() -> None:
    assert _form_options(FORM_THEME) == known_values()["themes"] | {FORM_NOT_SURE}
    assert _form_options(FORM_TYPES) == set(EVENT_KINDS)
    form = (ROOT / ".github" / "ISSUE_TEMPLATE" / "calibration-request.yml").read_text(encoding="utf-8")
    assert f'labels: ["{LABEL}", "{TRIAGE_LABEL}"]' in form


ROOT_NUMBER = 700
REVIEW_NUMBER = 701
FILED_URL = "https://github.com/example/repo/issues/900"


class FakeTracker:
    """One issue or PR as the REST API returns it, the root issue, and every `gh` call made against them."""

    def __init__(self, body: str = "", *, labels: Sequence[str] = (LABEL,), parent: int | None = None) -> None:
        self.record: dict[str, Any] = {
            "number": 900,
            "id": 9000,
            "title": "An issue",
            "body": body,
            "labels": [{"name": label} for label in labels],
        }
        if parent is not None:
            self.record["parent_issue_url"] = f"https://api.github.com/repos/example/repo/issues/{parent}"
        self.comment_ids: list[str] = []
        self.calls: list[list[str]] = []

    def __call__(self, arguments: Sequence[str]) -> str:
        self.calls.append(list(arguments))
        if arguments[:2] == ["issue", "list"]:
            return json.dumps([{"number": ROOT_NUMBER, "title": PARENT_TITLE}])
        if arguments[:2] == ["issue", "create"]:
            return FILED_URL + "\n"
        if arguments[0] == "api" and "--paginate" in arguments:
            return "\n".join(self.comment_ids)
        if arguments[0] == "api" and "-X" not in arguments:
            return json.dumps(self.record)
        if arguments[0] == "api":
            return ""
        raise AssertionError(f"unexpected gh call {arguments}")

    def writes(self) -> list[tuple[str, str, str]]:
        """Each write as its method, its path after ``issues/`` and its field."""
        found = []
        for call in self.calls:
            if "-X" in call:
                path = call[3].split("/issues/", 1)[1]
                found.append((call[2], path, call[5] if len(call) > 5 else ""))
        return found

    def written_body(self) -> str:
        return next(field for method, path, field in self.writes() if method == "PATCH" and path == "900")[5:]

    def comment(self) -> str:
        return next(field for _, path, field in self.writes() if "comments" in path and field)[5:]


def _check(tracker: FakeTracker, *argv: str) -> int:
    return main(["check", "900", *argv], run=tracker)


def test_a_bare_labelled_issue_is_repaired_into_a_linked_unsorted_request(capsys: pytest.CaptureFixture[str]) -> None:
    tracker = FakeTracker("Consolidations score major.")
    assert _check(tracker, "--apply") == EXIT_OK
    assert parse_body(tracker.written_body()) == (REQUEST, {}, ())
    assert tracker.written_body().startswith("Consolidations score major.")
    writes = tracker.writes()
    assert ("POST", f"{ROOT_NUMBER}/sub_issues", "sub_issue_id=9000") in writes
    assert ("POST", "900/labels", f"labels[]={TRIAGE_LABEL}") in writes
    assert not any(MALFORMED_LABEL in field for _, _, field in writes)
    assert f"#{ROOT_NUMBER}" in tracker.comment() and COMMENT_MARKER not in tracker.comment()


def test_a_repaired_issue_keeps_its_note_through_the_events_that_follow(capsys: pytest.CaptureFixture[str]) -> None:
    tracker = FakeTracker(f"Odd.\n\nCalibration: {REQUEST}\nTouches: unknown", parent=ROOT_NUMBER)
    assert _check(tracker, "--apply") == EXIT_OK
    assert tracker.writes() == []


def test_checking_without_apply_writes_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    tracker = FakeTracker("Consolidations score major.")
    assert _check(tracker) == EXIT_OK
    assert tracker.writes() == []
    assert "would repair" in capsys.readouterr().out


def test_an_issue_under_a_review_without_its_kind_is_marked_not_guessed(capsys: pytest.CaptureFixture[str]) -> None:
    tracker = FakeTracker("Touches: types=a.b", parent=REVIEW_NUMBER)
    assert _check(tracker) == EXIT_INVALID
    assert tracker.writes() == []
    assert _check(tracker, "--apply") == EXIT_OK
    writes = tracker.writes()
    assert ("POST", "900/labels", f"labels[]={MALFORMED_LABEL}") in writes
    assert not any(method == "PATCH" and path == "900" for method, path, _ in writes)
    assert not any("sub_issues" in path for _, path, _ in writes)
    assert MALFORMED_LABEL in tracker.comment()


def test_a_fixed_item_loses_its_mark_and_its_comment(capsys: pytest.CaptureFixture[str]) -> None:
    body = "Calibration: scoring proposal\nTouches: types=a.b"
    tracker = FakeTracker(body, labels=(LABEL, MALFORMED_LABEL), parent=REVIEW_NUMBER)
    tracker.comment_ids = ["55"]
    assert _check(tracker, "--apply") == EXIT_OK
    assert tracker.writes() == [("DELETE", f"900/labels/{MALFORMED_LABEL}", ""), ("DELETE", "comments/55", "")]


def test_a_mark_this_check_did_not_set_is_left_alone(capsys: pytest.CaptureFixture[str]) -> None:
    body = "Calibration: scoring proposal\nTouches: types=a.b"
    tracker = FakeTracker(body, labels=(LABEL, MALFORMED_LABEL), parent=REVIEW_NUMBER)
    assert _check(tracker, "--apply") == EXIT_OK
    assert tracker.writes() == []


def test_an_unknown_value_is_raised_in_the_comment_without_the_mark(capsys: pytest.CaptureFixture[str]) -> None:
    tracker = FakeTracker(f"Calibration: {REQUEST}\nTouches: themes=No such theme", parent=ROOT_NUMBER)
    tracker.comment_ids = ["55"]
    assert _check(tracker, "--apply") == EXIT_OK
    assert [(method, path) for method, path, _ in tracker.writes()] == [("PATCH", "comments/55")]
    assert "No such theme" in tracker.comment()


def test_a_labelled_pr_without_a_calibration_line_is_left_alone(capsys: pytest.CaptureFixture[str]) -> None:
    tracker = FakeTracker("Adds a kind.")
    tracker.record["pull_request"] = {}
    assert _check(tracker, "--apply") == EXIT_OK
    assert tracker.writes() == []


@pytest.mark.parametrize(
    ("theme", "types", "expected"),
    [
        ("Wars", "`war.arc`, war.declared", {"types": ("war.arc", "war.declared"), "themes": ("Wars",)}),
        ("Wars", "_No response_", {"themes": ("Wars",)}),
        (FORM_NOT_SURE, "_No response_", {}),
    ],
    ids=["theme and types", "theme only", "not sure"],
)
def test_a_filled_in_form_becomes_the_two_lines(
    capsys: pytest.CaptureFixture[str], theme: str, types: str, expected: dict[str, tuple[str, ...]]
) -> None:
    form = (
        f"### What looks odd\n\nThe war reads as minor.\n\n### {FORM_THEME}\n\n{theme}\n\n### {FORM_TYPES}\n\n{types}\n"
    )
    tracker = FakeTracker(form, labels=(LABEL, TRIAGE_LABEL))
    assert _check(tracker, "--apply") == EXIT_OK
    body = tracker.written_body()
    assert parse_body(body) == (REQUEST, expected, ())
    assert "The war reads as minor." in body and f"### {FORM_THEME}" not in body


def _file(tracker: FakeTracker, tmp_path: Path, *argv: str, prose: str = "It reads oddly.") -> int:
    body = tmp_path / "body.md"
    body.write_text(prose, encoding="utf-8")
    return main(["file", "--title", "A title", "--body-file", str(body), *argv], run=tracker)


def _created(tracker: FakeTracker) -> list[str]:
    return next(call for call in tracker.calls if call[:2] == ["issue", "create"])


def test_filing_a_request_writes_the_lines_labels_it_and_links_it_under_the_root(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    tracker = FakeTracker()
    theme = sorted(known_values()["themes"])[0]
    assert _file(tracker, tmp_path, "--kind", REQUEST, "--theme", theme.upper()) == EXIT_OK
    created = _created(tracker)
    assert parse_body(created[created.index("--body") + 1]) == (REQUEST, {"themes": (theme,)}, ())
    assert {LABEL, TRIAGE_LABEL} <= set(created)
    assert ("POST", f"{ROOT_NUMBER}/sub_issues", "sub_issue_id=9000") in tracker.writes()
    assert capsys.readouterr().out.strip() == FILED_URL


def test_a_finding_is_filed_under_its_review_with_the_triage_label(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    tracker = FakeTracker()
    arguments = ("--kind", "structural finding", "--measure", "a_measure", "--parent", str(REVIEW_NUMBER))
    assert _file(tracker, tmp_path, *arguments) == EXIT_OK
    assert {LABEL, TRIAGE_LABEL} <= set(_created(tracker))
    assert [path for _, path, _ in tracker.writes()] == [f"{REVIEW_NUMBER}/sub_issues"]


def test_a_scoring_proposal_is_filed_without_the_triage_label(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    tracker = FakeTracker()
    arguments = ("--kind", "scoring proposal", "--type", "a.type", "--parent", str(REVIEW_NUMBER))
    assert _file(tracker, tmp_path, *arguments) == EXIT_OK
    assert TRIAGE_LABEL not in _created(tracker)


def test_a_review_filed_from_a_seed_blocks_that_request(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    tracker = FakeTracker()
    theme = sorted(known_values()["themes"])[0]
    assert _file(tracker, tmp_path, "--kind", REVIEW, "--theme", theme, "--seed", "783") == EXIT_OK
    assert ("POST", "783/dependencies/blocked_by", "issue_id=9000") in tracker.writes()


def test_a_request_a_survey_raised_names_the_survey_and_goes_under_the_root(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    tracker = FakeTracker()
    assert _file(tracker, tmp_path, "--kind", REQUEST, "--type", "a.type", "--raised-by", "815") == EXIT_OK
    body = tracker.written_body()
    assert body.startswith("Raised by calibration survey #815.")
    assert "/calibration-review 900" in body
    assert parse_body(body) == (REQUEST, {"types": ("a.type",)}, ())
    assert [path for _, path, _ in tracker.writes()] == ["900", f"{ROOT_NUMBER}/sub_issues"]


def test_a_request_the_dev_approved_is_ready_for_an_agent_instead_of_triage(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    tracker = FakeTracker()
    assert _file(tracker, tmp_path, "--kind", REQUEST, "--type", "a.type", "--ready") == EXIT_OK
    created = _created(tracker)
    assert READY_LABEL in created and TRIAGE_LABEL not in created


def test_the_listing_carries_each_items_labels(capsys: pytest.CaptureFixture[str]) -> None:
    listing = _run(capsys)
    labels = {item["number"]: set(item["labels"]) for item in [*listing["items"], *listing["unsorted"]]}
    assert TRIAGE_LABEL in labels[714] and READY_LABEL in labels[715]


@pytest.mark.parametrize(
    "argv",
    [
        ("--kind", REQUEST),
        ("--kind", REVIEW, "--touches-unknown"),
        ("--kind", REQUEST, "--theme", "No such theme"),
        ("--kind", REQUEST, "--touches-unknown", "--parent", "701"),
        ("--kind", REQUEST, "--touches-unknown", "--seed", "701"),
        ("--kind", "structural finding", "--type", "a.type", "--raised-by", "701"),
        ("--kind", "structural finding", "--type", "a.type", "--ready"),
    ],
    ids=[
        "no touches",
        "unknown on a review",
        "unknown value",
        "parent on a request",
        "seed on a request",
        "raised-by on a finding",
        "ready on a finding",
    ],
)
def test_a_faulty_filing_is_refused_before_anything_is_created(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, argv: tuple[str, ...]
) -> None:
    tracker = FakeTracker()
    assert _file(tracker, tmp_path, *argv) == EXIT_INVALID
    assert tracker.calls == []
    assert capsys.readouterr().err


def test_a_body_that_already_carries_a_line_is_refused(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    tracker = FakeTracker()
    arguments = ("--kind", REQUEST, "--touches-unknown")
    assert _file(tracker, tmp_path, *arguments, prose="Odd.\n\nCalibration: request") == EXIT_INVALID
    assert tracker.calls == []


def test_an_unknown_value_is_filed_when_allowed(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    tracker = FakeTracker()
    assert _file(tracker, tmp_path, "--kind", REQUEST, "--theme", "No such theme", "--allow-unknown") == EXIT_OK
    created = _created(tracker)
    assert parse_body(created[created.index("--body") + 1])[1] == {"themes": ("No such theme",)}
