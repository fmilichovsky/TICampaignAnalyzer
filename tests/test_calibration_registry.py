"""Coverage for scripts/calibration_registry.py on recorded `gh` output: the two lines, the status, and the commands
that file, record, wait, check and write the dashboard."""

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
    DASHBOARD_END,
    DASHBOARD_START,
    EXIT_GH_FAILED,
    EXIT_INVALID,
    EXIT_OK,
    FORM_NOT_SURE,
    FORM_THEME,
    FORM_TYPES,
    GROUPS,
    IN_REVIEW_LABEL,
    KINDS,
    LABEL,
    MALFORMED_LABEL,
    PARENT_TITLE,
    READY_LABEL,
    RECORD_MARKER,
    REQUEST,
    REVIEW,
    SURVEY,
    TRIAGE_LABEL,
    known_values,
    main,
    parse_body,
    parse_touches,
    record_date,
    with_dashboard,
)
from tests.fixtures import fixture_path
from tinarrative.kinds.registry import KINDS as EVENT_KINDS

ROOT = Path(__file__).resolve().parents[1]

NOW = datetime(2026, 11, 26, tzinfo=UTC)
REPO = "example/repo"


def _recorded(name: str) -> str:
    return fixture_path("calibration_registry", name).read_text(encoding="utf-8")


class RecordedGh:
    """Answers the `gh` calls a status read makes from the recorded fixtures, and remembers every call."""

    def __init__(self, root_body: str = "How the registry is laid out.") -> None:
        self.calls: list[list[str]] = []
        self.root_body = root_body

    def __call__(self, arguments: Sequence[str]) -> str:
        self.calls.append(list(arguments))
        if arguments[:2] == ["repo", "view"]:
            return REPO + "\n"
        if arguments[:2] == ["api", "graphql"]:
            query = next(argument for argument in arguments if argument.startswith("query="))
            return _recorded("issues.jsonl" if "issues(" in query else "prs.jsonl")
        if arguments[0] == "api" and arguments[-2:-1] == ["--jq"] and "comments" in arguments[2]:
            return "2026-11-25T09:00:00Z\n" if "/719/" in arguments[2] else ""
        if arguments[:2] == ["api", f"repos/{REPO}/issues/700"]:
            return json.dumps({"number": 700, "body": self.root_body})
        if arguments[:3] == ["api", "-X", "PATCH"]:
            return ""
        raise AssertionError(f"unexpected gh call {arguments}")


def _status(capsys: pytest.CaptureFixture[str], *argv: str) -> dict[str, Any]:
    assert main(["--json", *argv], run=RecordedGh(), now=NOW) == EXIT_OK
    result: dict[str, Any] = json.loads(capsys.readouterr().out)
    return result


def _numbers(entries: list[dict[str, Any]]) -> set[int]:
    return {entry["number"] for entry in entries}


def _detail(entries: list[dict[str, Any]], number: int) -> str:
    return str(next(entry["detail"] for entry in entries if entry["number"] == number))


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


def test_a_review_in_progress_is_in_review_with_its_records_date(capsys: pytest.CaptureFixture[str]) -> None:
    status = _status(capsys)
    assert _numbers(status["in_review"]) == {701, 717, 719}
    assert _detail(status["in_review"], 701) == "record 2026-11-25"
    assert _detail(status["in_review"], 719) == "record 2026-11-25"


def test_a_record_older_than_three_days_is_stale_in_both_sections(capsys: pytest.CaptureFixture[str]) -> None:
    status = _status(capsys)
    assert _detail(status["in_review"], 717).endswith("stale")
    assert _numbers(status["attention"]["stale"]) == {717}


def test_an_item_waits_on_its_open_blockers_and_what_it_raised(capsys: pytest.CaptureFixture[str]) -> None:
    status = _status(capsys)
    assert _detail(status["waiting"], 709) == "on #720"
    assert 701 not in _numbers(status["waiting"]), "a review in progress is in review, not waiting"


def test_an_item_whose_every_blocker_closed_is_resumable(capsys: pytest.CaptureFixture[str]) -> None:
    status = _status(capsys)
    assert _numbers(status["resumable"]) == {711}
    assert "#721" in _detail(status["resumable"], 711)


def test_ready_items_come_in_the_surveys_rank_then_the_oldest(capsys: pytest.CaptureFixture[str]) -> None:
    assert [entry["number"] for entry in _status(capsys)["ready"]] == [708, 707, 715]


def test_an_item_whose_types_a_merged_proposal_touched_since_filing_is_reread_first(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status = _status(capsys)
    assert _numbers(status["reread"]) == {707}
    assert "PR #710" in _detail(status["reread"], 707)


def test_needs_attention_holds_triage_unsorted_and_malformed_items(capsys: pytest.CaptureFixture[str]) -> None:
    attention = _status(capsys)["attention"]
    assert _numbers(attention["triage"]) == {714, 716}
    assert _numbers(attention["unsorted"]) == {714}
    assert _numbers(attention["malformed"]) == {705, 706}


@pytest.mark.parametrize(
    ("number", "fault"),
    [
        (712, "closed but still labelled"),
        (712, "closed while what it raised is open: #716"),
        (715, "a sub-issue of #700"),
        (718, "nothing it raised is open: close it"),
    ],
    ids=["closed in review", "closed with open children", "under the root", "ended survey left open"],
)
def test_a_state_the_rules_forbid_is_inconsistent(capsys: pytest.CaptureFixture[str], number: int, fault: str) -> None:
    assert fault in _detail(_status(capsys)["attention"]["inconsistent"], number)


def test_a_filter_narrows_every_section_but_needs_attention(capsys: pytest.CaptureFixture[str]) -> None:
    status = _status(capsys, "--theme", "alien spread")
    assert _numbers(status["in_review"]) == {717}
    assert _numbers(status["ready"]) == {715}
    assert _numbers(status["attention"]["malformed"]) == {705, 706}
    assert _numbers(status["attention"]["unsorted"]) == {714}


def test_filters_repeat_split_on_commas_and_ignore_case(capsys: pytest.CaptureFixture[str]) -> None:
    by_repeat = _status(capsys, "--type", "war.declared", "--type", "WAR.ARC")
    by_comma = _status(capsys, "--type", "war.declared,war.arc")
    assert _numbers(by_repeat["in_review"]) == _numbers(by_comma["in_review"]) == {701, 719}


def test_a_principle_filter_lists_the_items_standing_on_it(capsys: pytest.CaptureFixture[str]) -> None:
    assert _numbers(_status(capsys, "--principle", "Trivial-Is-A-Role", "--since", "365")["closed"]) == {703}


def test_since_widens_the_window_of_closed_items(capsys: pytest.CaptureFixture[str]) -> None:
    assert 704 not in _numbers(_status(capsys)["closed"])
    assert 704 in _numbers(_status(capsys, "--since", "365")["closed"])


def test_the_root_and_a_labelled_pr_without_a_calibration_line_are_no_members(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status = _status(capsys)
    listed = {number for key, entries in status.items() if isinstance(entries, list) for number in _numbers(entries)}
    listed |= {number for entries in status["attention"].values() for number in _numbers(entries)}
    assert status["root"] == 700
    assert not listed & {700, 713}


def test_text_output_names_every_open_member(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([], run=RecordedGh(), now=NOW) == EXIT_OK
    text = capsys.readouterr().out
    for number in (701, 702, 705, 706, 707, 708, 709, 711, 714, 715, 716, 717, 718, 719):
        assert f"#{number}" in text


def test_a_given_repo_reaches_every_gh_call(capsys: pytest.CaptureFixture[str]) -> None:
    gh = RecordedGh()
    assert main(["--json", "--repo", REPO], run=gh, now=NOW) == EXIT_OK
    capsys.readouterr()
    assert not any(call[:2] == ["repo", "view"] for call in gh.calls)
    graphql = [call for call in gh.calls if call[:2] == ["api", "graphql"]]
    assert graphql and all("owner=example" in call and "name=repo" in call for call in graphql)


def test_a_gh_failure_is_reported_with_its_exit_code(capsys: pytest.CaptureFixture[str]) -> None:
    def failing(arguments: Sequence[str]) -> str:
        raise RuntimeError("gh api failed: not logged in")

    assert main([], run=failing, now=NOW) == EXIT_GH_FAILED
    assert "not logged in" in capsys.readouterr().err


def test_the_dashboard_replaces_only_the_text_between_its_markers() -> None:
    body = f"Docs.\n\n{DASHBOARD_START}\nold\n{DASHBOARD_END}\n\nMore docs."
    new = f"{DASHBOARD_START}\nnew\n{DASHBOARD_END}"
    assert with_dashboard(body, new) == f"Docs.\n\n{new}\n\nMore docs."
    assert with_dashboard("Docs.", new) == f"Docs.\n\n{new}\n"


def test_the_dashboard_is_written_into_the_root_and_a_rerun_writes_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    gh = RecordedGh()
    assert main(["dashboard"], run=gh, now=NOW) == EXIT_OK
    patch = next(call for call in gh.calls if call[:3] == ["api", "-X", "PATCH"])
    written = patch[patch.index("-f") + 1].removeprefix("body=")
    assert written.startswith("How the registry is laid out.")
    assert "#717" in written and "Stale review" in written
    rerun = RecordedGh(root_body=written)
    assert main(["dashboard"], run=rerun, now=NOW) == EXIT_OK
    assert not any(call[:3] == ["api", "-X", "PATCH"] for call in rerun.calls)
    assert "unchanged" in capsys.readouterr().out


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
            "html_url": FILED_URL,
        }
        if parent is not None:
            self.record["parent_issue_url"] = f"https://api.github.com/repos/example/repo/issues/{parent}"
        self.comment_ids: list[str] = []
        self.blocked_by: list[dict[str, Any]] = []
        self.versions: list[str] = []
        self.calls: list[list[str]] = []

    def __call__(self, arguments: Sequence[str]) -> str:
        self.calls.append(list(arguments))
        if arguments[:2] == ["issue", "list"]:
            return json.dumps([{"number": ROOT_NUMBER, "title": PARENT_TITLE}])
        if arguments[:2] == ["issue", "create"]:
            return FILED_URL + "\n"
        if arguments[:2] == ["repo", "view"]:
            return REPO + "\n"
        if arguments[:2] == ["api", "graphql"]:
            return json.dumps(self.versions)
        if arguments[0] == "api" and "--paginate" in arguments:
            return "\n".join(self.comment_ids)
        if arguments[0] == "api" and "-X" not in arguments and arguments[1].endswith("dependencies/blocked_by"):
            return json.dumps(self.blocked_by)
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


def test_a_bare_labelled_issue_is_repaired_into_an_unsorted_request_and_linked_nowhere(
    capsys: pytest.CaptureFixture[str],
) -> None:
    tracker = FakeTracker("Consolidations score major.")
    assert _check(tracker, "--apply") == EXIT_OK
    assert parse_body(tracker.written_body()) == (REQUEST, {}, ())
    assert tracker.written_body().startswith("Consolidations score major.")
    writes = tracker.writes()
    assert not any("sub_issues" in path for _, path, _ in writes)
    assert ("POST", "900/labels", f"labels[]={TRIAGE_LABEL}") in writes
    assert not any(MALFORMED_LABEL in field for _, _, field in writes)
    assert COMMENT_MARKER not in tracker.comment()


def test_a_body_rewritten_without_its_lines_gets_them_back_from_an_earlier_version(
    capsys: pytest.CaptureFixture[str],
) -> None:
    tracker = FakeTracker("The record, rewritten.")
    guessed = f"Rewritten.\n\nCalibration: {REQUEST}\nTouches: unknown"
    tracker.versions = [guessed, "Older.\n\nCalibration: review\nTouches: types=federation.lifecycle"]
    assert _check(tracker, "--apply") == EXIT_OK
    assert parse_body(tracker.written_body()) == (REVIEW, {"types": ("federation.lifecycle",)}, ())
    assert not any(field == f"labels[]={TRIAGE_LABEL}" for _, _, field in tracker.writes())
    assert "restored `Calibration: review`" in tracker.comment()


def test_a_repaired_issue_keeps_its_note_through_the_events_that_follow(capsys: pytest.CaptureFixture[str]) -> None:
    tracker = FakeTracker(f"Odd.\n\nCalibration: {REQUEST}\nTouches: unknown")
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
    tracker = FakeTracker(f"Calibration: {REQUEST}\nTouches: themes=No such theme")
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
    return main(["file", "--title", "A title", "--body-file", str(body), *argv], run=tracker, now=NOW)


def _created(tracker: FakeTracker) -> list[str]:
    return next(call for call in tracker.calls if call[:2] == ["issue", "create"])


def test_filing_a_request_writes_the_lines_and_files_it_ready_under_nothing(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    tracker = FakeTracker()
    theme = sorted(known_values()["themes"])[0]
    assert _file(tracker, tmp_path, "--kind", REQUEST, "--theme", theme.upper()) == EXIT_OK
    created = _created(tracker)
    assert parse_body(created[created.index("--body") + 1]) == (REQUEST, {"themes": (theme,)}, ())
    assert {LABEL, READY_LABEL} <= set(created) and TRIAGE_LABEL not in created
    assert tracker.writes() == []
    assert capsys.readouterr().out.strip() == FILED_URL


@pytest.mark.parametrize(
    "argv",
    [("--triage", "--type", "a.type"), ("--touches-unknown",)],
    ids=["asked for", "touches unknown"],
)
def test_a_request_whose_worth_is_unclear_waits_on_triage(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, argv: tuple[str, ...]
) -> None:
    tracker = FakeTracker()
    assert _file(tracker, tmp_path, "--kind", REQUEST, *argv) == EXIT_OK
    created = _created(tracker)
    assert TRIAGE_LABEL in created and READY_LABEL not in created


def test_a_finding_is_filed_under_its_parent_with_the_triage_label(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    tracker = FakeTracker()
    arguments = ("--kind", "structural finding", "--measure", "a_measure", "--parent", str(REVIEW_NUMBER))
    assert _file(tracker, tmp_path, *arguments) == EXIT_OK
    assert {LABEL, TRIAGE_LABEL} <= set(_created(tracker))
    assert [path for _, path, _ in tracker.writes()] == [f"{REVIEW_NUMBER}/sub_issues"]


def test_a_scoring_proposal_is_filed_without_a_triage_label(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    tracker = FakeTracker()
    arguments = ("--kind", "scoring proposal", "--type", "a.type", "--parent", str(REVIEW_NUMBER))
    assert _file(tracker, tmp_path, *arguments) == EXIT_OK
    assert not {TRIAGE_LABEL, READY_LABEL} & set(_created(tracker))


@pytest.mark.parametrize("kind", [REVIEW, SURVEY])
def test_a_review_or_survey_is_filed_in_review_with_its_record_dated(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, kind: str
) -> None:
    tracker = FakeTracker()
    theme = sorted(known_values()["themes"])[0]
    assert _file(tracker, tmp_path, "--kind", kind, "--theme", theme) == EXIT_OK
    created = _created(tracker)
    body = created[created.index("--body") + 1]
    assert IN_REVIEW_LABEL in created
    assert record_date(body) == NOW
    assert parse_body(body)[0] == kind
    assert tracker.writes() == []


def test_a_request_under_a_survey_says_how_to_pick_it_up(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    tracker = FakeTracker()
    assert _file(tracker, tmp_path, "--kind", REQUEST, "--type", "a.type", "--parent", "815") == EXIT_OK
    body = tracker.written_body()
    assert "/calibration-review 900" in body
    assert parse_body(body) == (REQUEST, {"types": ("a.type",)}, ())
    assert [path for _, path, _ in tracker.writes()] == ["900", "815/sub_issues"]


@pytest.mark.parametrize(
    "argv",
    [
        ("--kind", REQUEST),
        ("--kind", REVIEW, "--touches-unknown"),
        ("--kind", REQUEST, "--theme", "No such theme"),
        ("--kind", REVIEW, "--type", "a.type", "--parent", "701"),
        ("--kind", SURVEY, "--type", "a.type", "--parent", "701"),
        ("--kind", "structural finding", "--type", "a.type", "--triage"),
    ],
    ids=["no touches", "unknown on a review", "unknown value", "parent on a review", "parent on a survey", "triage"],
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


REQUEST_BODY = f"Odd.\n\nCalibration: {REQUEST}\nTouches: types=a.type"
REVIEW_BODY = "Old record.\n\nCalibration: review\nTouches: themes=Wars"


def _record(tracker: FakeTracker, tmp_path: Path, *argv: str, prose: str = "Rows so far.") -> int:
    body = tmp_path / "record.md"
    body.write_text(prose, encoding="utf-8")
    return main(["record", "900", "--body-file", str(body), *argv], run=tracker, now=NOW)


def test_taking_an_item_starts_its_review_with_a_record_comment(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    tracker = FakeTracker(REQUEST_BODY, labels=(LABEL, READY_LABEL))
    tracker.blocked_by = [{"id": 31, "state": "closed"}, {"id": 32, "state": "open"}]
    assert _record(tracker, tmp_path, "--take") == EXIT_OK
    writes = tracker.writes()
    comment = next(field for method, path, field in writes if method == "POST" and path == "900/comments")
    assert comment.startswith(f"body={RECORD_MARKER}") and "Rows so far." in comment
    assert record_date(comment) == NOW
    assert ("POST", "900/labels", f"labels[]={IN_REVIEW_LABEL}") in writes
    assert ("DELETE", f"900/labels/{READY_LABEL}", "") in writes
    assert ("DELETE", "900/dependencies/blocked_by/31", "") in writes
    assert not any(path.endswith("/32") for _, path, _ in writes)
    assert not any(method == "PATCH" and path == "900" for method, path, _ in writes)


def test_recording_again_edits_the_one_record_comment(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    tracker = FakeTracker(REQUEST_BODY, labels=(LABEL, IN_REVIEW_LABEL))
    tracker.comment_ids = ["77"]
    assert _record(tracker, tmp_path) == EXIT_OK
    assert [(method, path) for method, path, _ in tracker.writes()] == [("PATCH", "comments/77")]


def test_a_reviews_record_is_its_body_and_keeps_its_two_lines(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    tracker = FakeTracker(REVIEW_BODY, labels=(LABEL, IN_REVIEW_LABEL))
    assert _record(tracker, tmp_path, "--end") == EXIT_OK
    body = tracker.written_body()
    assert "Old record." not in body and "Rows so far." in body
    assert parse_body(body) == (REVIEW, {"themes": ("Wars",)}, ())
    assert ("DELETE", f"900/labels/{IN_REVIEW_LABEL}", "") in tracker.writes()


@pytest.mark.parametrize(
    ("body", "labels", "argv", "prose"),
    [
        (REQUEST_BODY, (LABEL, IN_REVIEW_LABEL), ("--take",), "Rows."),
        (REQUEST_BODY, (), (), "Rows."),
        (REQUEST_BODY, (LABEL,), (), "Rows.\n\nTouches: types=b"),
        ("Lost its Touches line.\n\nCalibration: review", (LABEL, IN_REVIEW_LABEL), (), "Rows."),
    ],
    ids=["already in review", "not a member", "record carries a line", "review lost its lines"],
)
def test_a_faulty_record_is_refused_before_anything_is_written(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    body: str,
    labels: tuple[str, ...],
    argv: tuple[str, ...],
    prose: str,
) -> None:
    tracker = FakeTracker(body, labels=labels)
    assert _record(tracker, tmp_path, *argv, prose=prose) == EXIT_INVALID
    assert tracker.writes() == []
    assert capsys.readouterr().err


def test_a_wait_marks_the_item_blocked_by_the_issue_and_remove_undoes_it(capsys: pytest.CaptureFixture[str]) -> None:
    tracker = FakeTracker()
    assert main(["wait", "880", "--on", "900"], run=tracker) == EXIT_OK
    assert tracker.writes() == [("POST", "880/dependencies/blocked_by", "issue_id=9000")]
    tracker.calls.clear()
    assert main(["wait", "880", "--on", "900", "--remove"], run=tracker) == EXIT_OK
    assert tracker.writes() == [("DELETE", "880/dependencies/blocked_by/9000", "")]
