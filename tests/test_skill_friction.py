"""Coverage for scripts/skill_friction.py: what ``note`` refuses and what ``post`` sends, on a recorded `gh`."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from scripts.skill_friction import (
    COLLECTOR_TITLE,
    EXIT_GH_FAILED,
    EXIT_INVALID,
    EXIT_OK,
    LIMITS,
    NONE,
    PACKAGE_DEFECT,
    TRIGGERS,
    main,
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
