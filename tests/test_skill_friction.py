"""Coverage for scripts/skill_friction.py: what ``note`` refuses and what ``post`` sends, on a recorded `gh`."""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from pathlib import Path

import pytest

from scripts.skill_friction import (
    COLLECTOR_TITLE,
    EXIT_GH_FAILED,
    EXIT_INVALID,
    EXIT_OK,
    EXIT_OPEN_CLAIM,
    LIMITS,
    NONE,
    PACKAGE_DEFECT,
    TRIGGERS,
    main,
    read_notes,
    render_comment,
)

SKILL = "kind-calibration"
COLLECTOR = 900


class RecordedGh:
    """Answers the collector lookup and records every call."""

    def __init__(self, fail: bool = False) -> None:
        self.calls: list[list[str]] = []
        self.fail = fail

    def __call__(self, arguments: Sequence[str]) -> str:
        self.calls.append(list(arguments))
        if self.fail:
            raise RuntimeError("gh issue list failed: offline")
        if arguments[:2] == ["issue", "list"]:
            return json.dumps(
                [{"number": 1, "title": f"{COLLECTOR_TITLE}: older"}, {"number": COLLECTOR, "title": COLLECTOR_TITLE}]
            )
        return ""


def _note(scratch: Path, *arguments: str) -> int:
    return main(["note", "--skill", SKILL, *arguments], scratch=scratch, commit=lambda: "abc1234")


def _tooling(*overrides: str) -> list[str]:
    return [
        "--class",
        "tooling",
        "--trigger",
        "command-failed",
        "--command",
        "tinarrative benchmark calibrate report --view tiers --type war.arc",
        "--saw",
        "exit 2: unknown view",
        "--expected",
        "the tiers view, as its command page documents",
        "--workaround",
        "none",
        *overrides,
    ]


def _package_defect(*overrides: str) -> list[str]:
    return [
        "--class",
        PACKAGE_DEFECT,
        "--trigger",
        "event-incomplete",
        "--where",
        "campaign=resist",
        "--where",
        "event=war.arc:12",
        "--command",
        "tinarrative benchmark calibrate report --view events --type war.arc",
        "--saw",
        "the arc names no belligerent",
        "--expected",
        "an event always names its actor",
        "--workaround",
        "read the declaration",
        *overrides,
    ]


def _without(arguments: list[str], flag: str, value: str | None = None) -> list[str]:
    """``arguments`` less the flag ``flag`` (with ``value``, only that occurrence) and its value."""
    pairs = list(zip(arguments[::2], arguments[1::2], strict=True))
    kept = [pair for pair in pairs if not (pair[0] == flag and value in (None, pair[1]))]
    return [item for pair in kept for item in pair]


@pytest.fixture
def scratch(tmp_path: Path) -> Path:
    return tmp_path / "friction.jsonl"


def test_note_appends_a_valid_entry_with_its_stamps(scratch: Path) -> None:
    assert _note(scratch, *_tooling()) == EXIT_OK
    assert _note(scratch, *_package_defect()) == EXIT_OK

    records = [json.loads(line) for line in scratch.read_text(encoding="utf-8").splitlines()]
    assert [record["class"] for record in records] == ["tooling", PACKAGE_DEFECT]
    assert all(record["skill"] == SKILL and record["commit"] == "abc1234" for record in records)
    assert records[0]["state"] == "code"


def test_note_refuses_an_unknown_class(scratch: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _note(scratch, *_tooling("--class", "process")) == EXIT_INVALID
    assert "unknown class" in capsys.readouterr().err
    assert not scratch.exists()


def test_note_refuses_a_trigger_of_another_class(scratch: Path, capsys: pytest.CaptureFixture[str]) -> None:
    foreign = TRIGGERS[PACKAGE_DEFECT][0]
    assert _note(scratch, *_tooling("--trigger", foreign)) == EXIT_INVALID
    assert foreign in capsys.readouterr().err
    assert not scratch.exists()


@pytest.mark.parametrize(
    ("arguments", "missing"),
    [
        (_without(_tooling(), "--command"), "--command"),
        (_without(_package_defect(), "--where", "event=war.arc:12"), "event="),
        (
            ["--class", "instructions", "--trigger", "instruction-unclear", "--where", "file=SKILL.md"]
            + ["--saw", "two readings", "--workaround", "took the first"],
            "heading=",
        ),
        (
            [
                "--class",
                PACKAGE_DEFECT,
                "--trigger",
                "event-missing",
                "--where",
                "campaign=resist",
                "--where",
                "event=x",
            ]
            + ["--command", "c", "--saw", "s", "--expected", "a package never drops a war", "--workaround", "none"],
            "evidence=",
        ),
    ],
    ids=["tooling-command", "defect-event", "instructions-heading", "event-missing-evidence"],
)
def test_note_refuses_an_entry_without_its_required_fields(
    scratch: Path, capsys: pytest.CaptureFixture[str], arguments: list[str], missing: str
) -> None:
    assert _note(scratch, *arguments) == EXIT_INVALID
    assert missing in capsys.readouterr().err
    assert not scratch.exists()


@pytest.mark.parametrize("field", sorted(LIMITS))
def test_note_refuses_an_over_long_field(scratch: Path, capsys: pytest.CaptureFixture[str], field: str) -> None:
    assert _note(scratch, *_tooling(f"--{field}", "x" * (LIMITS[field] + 1))) == EXIT_INVALID
    assert f"at most {LIMITS[field]}" in capsys.readouterr().err
    assert not scratch.exists()


def test_note_refuses_a_package_defect_whose_expected_is_no_rule(
    scratch: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _note(scratch, *_package_defect("--expected", "it should feel bigger")) == EXIT_INVALID
    assert "rule" in capsys.readouterr().err


def test_post_without_notes_posts_nothing(scratch: Path, capsys: pytest.CaptureFixture[str]) -> None:
    gh = RecordedGh()
    assert main(["post"], run=gh, scratch=scratch) == EXIT_OK
    assert gh.calls == []
    assert capsys.readouterr().out.strip() == NONE


def test_post_sends_one_comment_on_the_collector_prints_it_and_clears_the_notes(
    scratch: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _note(scratch, *_tooling())
    _note(scratch, *_package_defect())
    capsys.readouterr()
    gh = RecordedGh()

    assert main(["post"], run=gh, scratch=scratch) == EXIT_OK

    comments = [call for call in gh.calls if call[:2] == ["issue", "comment"]]
    assert len(comments) == 1 and comments[0][2] == str(COLLECTOR)
    body = comments[0][comments[0].index("--body") + 1]
    assert capsys.readouterr().out.strip() == body.strip()
    assert "event=war.arc:12" in body and "abc1234" in body and SKILL in body
    assert not scratch.exists()


def test_post_keeps_the_notes_and_still_prints_them_when_gh_fails(
    scratch: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _note(scratch, *_tooling())
    capsys.readouterr()

    assert main(["post"], run=RecordedGh(fail=True), scratch=scratch) == EXIT_GH_FAILED

    assert "command-failed" in capsys.readouterr().out
    assert scratch.exists()


def test_note_refuses_a_field_that_spans_several_lines(scratch: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _note(scratch, *_tooling("--saw", "first line\nsecond line")) == EXIT_INVALID
    assert "--saw" in capsys.readouterr().err
    assert not scratch.exists()


# Triage: a collector whose comments live in memory, served through the same `gh` calls the script makes.

URL = "https://github.com/o/r/issues/900#issuecomment-{}"


class Collector:
    """A fake `gh` holding the collector's comments; answers list, get, post, edit, delete and issue create."""

    def __init__(self, bodies: Sequence[str]) -> None:
        self.comments = [
            {"id": index + 1, "html_url": URL.format(index + 1), "body": body, "node_id": f"IC_{index + 1}"}
            for index, body in enumerate(bodies)
        ]
        self.calls: list[list[str]] = []
        self.hidden: dict[str, str] = {}

    def __call__(self, arguments: Sequence[str]) -> str:
        self.calls.append(list(arguments))
        if arguments[:2] == ["issue", "list"]:
            return json.dumps([{"number": COLLECTOR, "title": COLLECTOR_TITLE}])
        if arguments[:2] == ["issue", "create"]:
            return "https://github.com/o/r/issues/901\n"
        if arguments[:2] == ["api", "graphql"]:
            values = dict(item.split("=", 1) for item in arguments if item.startswith(("id=", "classifier=")))
            self.hidden[values["id"]] = values["classifier"]
            return "{}"
        method = arguments[arguments.index("--method") + 1] if "--method" in arguments else "GET"
        path = next(argument for argument in arguments if argument.startswith("repos/"))
        body = next((argument.removeprefix("body=") for argument in arguments if argument.startswith("body=")), None)
        if path.endswith("/comments") and method == "POST":
            identifier = len(self.comments) + 1
            self.comments.append(
                {"id": identifier, "html_url": URL.format(identifier), "body": body, "node_id": f"IC_{identifier}"}
            )
            return json.dumps(self.comments[-1])
        if path.endswith("/comments"):
            return "\n".join(json.dumps(comment) for comment in self.comments)
        identifier = int(path.rsplit("/", 1)[1])
        comment = next(comment for comment in self.comments if comment["id"] == identifier)
        if method == "PATCH":
            comment["body"] = body
        elif method == "DELETE":
            self.comments.remove(comment)
        return json.dumps(comment)

    def body(self, identifier: int) -> str:
        return str(next(comment for comment in self.comments if comment["id"] == identifier)["body"])


def _run_comment(scratch: Path) -> str:
    _note(scratch, *_tooling())
    _note(scratch, *_package_defect("--where", "field=belligerents of the arc"))
    text = render_comment(read_notes(scratch))
    scratch.unlink()
    return text


def _triage(gh: Collector, *arguments: str) -> int:
    return main(["triage", *arguments], run=gh)


def test_claim_posts_a_marker_and_reports_a_clear_range(capsys: pytest.CaptureFixture[str]) -> None:
    gh = Collector(["Friction: 1 note from kind-calibration\n\n```text\nclass: tooling\nsaw: x\n```"])
    assert _triage(gh, "claim") == EXIT_OK
    assert gh.body(2) == "Friction triage: claim"
    out = capsys.readouterr().out
    assert "claim 2 " in out and "1 run comment" in out


def test_claim_stops_on_another_open_claim_in_its_range(capsys: pytest.CaptureFixture[str]) -> None:
    gh = Collector(["Friction triage: result\n\n| table |", "Friction triage: claim", "Friction: 1 note from x"])
    assert _triage(gh, "claim") == EXIT_OPEN_CLAIM
    assert URL.format(2) in capsys.readouterr().err


def test_scope_reads_the_entries_after_the_latest_result_back_into_fields(
    scratch: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = _run_comment(scratch)
    gh = Collector([run, "Friction triage: result\n\n| old |", run, "Friction triage: claim", run])
    capsys.readouterr()

    assert _triage(gh, "scope", "--claim", "4") == EXIT_OK

    report = json.loads(capsys.readouterr().out)
    assert report["runs"] == [URL.format(3)]
    assert [result["url"] for result in report["results"]] == [URL.format(2)]
    tooling, defect = report["entries"]
    assert tooling["skill"] == SKILL and tooling["class"] == "tooling" and tooling["commit"] == "abc1234"
    assert tooling["command"] == "tinarrative benchmark calibrate report --view tiers --type war.arc"
    assert defect["where"] == [["campaign", "resist"], ["event", "war.arc:12"], ["field", "belligerents of the arc"]]
    assert defect["source"] == URL.format(3) and report["unparsed"] == []


def test_scope_attributes_an_entry_without_a_skill_line_to_its_header(capsys: pytest.CaptureFixture[str]) -> None:
    older = "Friction: 1 note from recollection-dissection\n\n```text\nclass:      tooling\nsaw:        x\n```\n"
    gh = Collector([older, "Friction triage: claim"])
    assert _triage(gh, "scope", "--claim", "2") == EXIT_OK
    assert json.loads(capsys.readouterr().out)["entries"][0]["skill"] == "recollection-dissection"


def test_supersede_and_result_edit_claims_only(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    gh = Collector(["Friction: 1 note from x", "Friction triage: claim", "Friction triage: claim"])
    table = tmp_path / "table.md"
    table.write_text("| # | Cluster |\n", encoding="utf-8")

    assert _triage(gh, "supersede", "2", "--claim", "3") == EXIT_OK
    assert gh.body(2) == f"Friction triage: superseded by {URL.format(3)}"
    assert gh.hidden == {"IC_2": "OUTDATED"}
    assert _triage(gh, "result", "--claim", "3", "--body-file", str(table)) == EXIT_OK
    assert gh.body(3) == "Friction triage: result\n\n| # | Cluster |\n"

    assert _triage(gh, "result", "--claim", "1", "--body-file", str(table)) == EXIT_INVALID
    assert gh.body(1) == "Friction: 1 note from x"
    assert "left alone" in capsys.readouterr().err


def test_withdraw_deletes_the_claim_and_never_a_run_comment() -> None:
    gh = Collector(["Friction: 1 note from x", "Friction triage: claim"])
    assert _triage(gh, "withdraw", "--claim", "1") == EXIT_INVALID
    assert _triage(gh, "withdraw", "--claim", "2") == EXIT_OK
    assert [comment["id"] for comment in gh.comments] == [1]


@pytest.mark.parametrize(
    ("friction_class", "label"), [("tooling", "tooling"), ("instructions", "documentation"), (PACKAGE_DEFECT, "bug")]
)
def test_file_labels_the_issue_by_its_class_and_links_its_sources(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], friction_class: str, label: str
) -> None:
    body = tmp_path / "body.md"
    body.write_text("What goes wrong.\n", encoding="utf-8")
    gh = Collector([])

    arguments = ["file", "--class", friction_class, "--title", "T", "--body-file", str(body)]
    assert _triage(gh, *arguments, "--source", URL.format(1), "--source", URL.format(2)) == EXIT_OK

    create = next(call for call in gh.calls if call[:2] == ["issue", "create"])
    labels = [create[index + 1] for index, item in enumerate(create) if item == "--label"]
    assert labels == [label, "needs-triage"]
    text = create[create.index("--body") + 1]
    assert text.startswith("What goes wrong.") and URL.format(1) in text and URL.format(2) in text
    assert "issues/901" in capsys.readouterr().out


def test_file_labels_a_feature_enhancement_in_place_of_its_class(tmp_path: Path) -> None:
    body = tmp_path / "body.md"
    body.write_text("What is missing.\n", encoding="utf-8")
    gh = Collector([])
    arguments = ["file", "--class", PACKAGE_DEFECT, "--enhancement", "--title", "T", "--body-file", str(body)]
    assert _triage(gh, *arguments, "--source", URL.format(1)) == EXIT_OK
    create = next(call for call in gh.calls if call[:2] == ["issue", "create"])
    assert [create[index + 1] for index, item in enumerate(create) if item == "--label"] == [
        "enhancement",
        "needs-triage",
    ]


def test_reproduce_runs_once_per_campaign_in_a_worktree_it_removes(capsys: pytest.CaptureFixture[str]) -> None:
    calls: list[list[str]] = []

    def execute(command: Sequence[str], cwd: Path) -> tuple[int, str]:
        calls.append(list(command))
        return 0, "out\n"

    noted = "tinarrative benchmark calibrate report --view events --campaign resist-long --type x".split()
    arguments = ["triage", "reproduce", "--at", "abc1234-dirty", "--campaign", "a", "--campaign", "b", "--", *noted]
    assert main(arguments, execute=execute) == EXIT_OK

    assert calls[0] == ["make", "-s", "env"]
    assert calls[1][:4] == ["git", "worktree", "add", "--detach"] and calls[1][-1] == "abc1234"
    executable = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    assert Path(calls[2][0]) == Path(__file__).resolve().parents[1] / ".venv" / executable
    runs = [call[call.index("tinarrative.cli") + 1 :] for call in calls if "tinarrative.cli" in call]
    assert [run[-2:] for run in runs] == [["--campaign", "a"], ["--campaign", "b"]]
    assert all("resist-long" not in run for run in runs)
    assert calls[-1][:3] == ["git", "worktree", "remove"]
    assert "dirty" in capsys.readouterr().out


def _result(*rows: tuple[str, str]) -> str:
    lines = [
        "Friction triage: result",
        "",
        "| # | Cluster | Class | Count | Outcome | Source comments |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    lines += [
        f"| {index} | c | tooling | 1 | {outcome} | {sources} |" for index, (outcome, sources) in enumerate(rows, 1)
    ]
    return "\n".join(lines)


def test_resolve_hides_the_run_comments_whose_entries_all_have_a_filed_outcome(
    capsys: pytest.CaptureFixture[str],
) -> None:
    run = "Friction: 1 note from x"
    result = _result(
        ("#901", f"{URL.format(2)}, {URL.format(3)}"),
        ("dropped: not reproduced", URL.format(3)),
        ("#902", f"{URL.format(1)}"),
    )
    gh = Collector([run, "Friction triage: result\n\n| old |", run, run, run, result])

    assert _triage(gh, "resolve", "--claim", "6") == EXIT_OK

    assert gh.hidden == {}  # comment 2 is a marker and comment 1 is outside the scope, so neither is touched
    output = capsys.readouterr()
    assert f"kept {URL.format(3)}: an entry of it has no filed outcome" in output.out
    assert f"kept {URL.format(4)}: no row" in output.out and f"kept {URL.format(5)}: no row" in output.out
    assert URL.format(1) in output.err and URL.format(2) in output.err


def test_resolve_hides_a_fully_filed_run_comment_as_resolved() -> None:
    run = "Friction: 1 note from x"
    gh = Collector([run, run, _result(("#901", URL.format(1)), ("dropped: duplicate", URL.format(2)))])
    assert _triage(gh, "resolve", "--claim", "3") == EXIT_OK
    assert gh.hidden == {"IC_1": "RESOLVED"}


def test_resolve_refuses_a_marker_that_is_no_result() -> None:
    gh = Collector(["Friction: 1 note from x", "Friction triage: claim"])
    assert _triage(gh, "resolve", "--claim", "2") == EXIT_INVALID
    assert gh.hidden == {}
