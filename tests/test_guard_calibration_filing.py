"""Coverage for scripts/guard_calibration_filing.py: which shell commands the hook refuses, and how it says so."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.guard_calibration_filing import EXIT_ALLOW, EXIT_BLOCK, LABEL, creates_calibration_issue, main

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "command",
    [
        f'gh issue create --title "T" --body "B" --label {LABEL}',
        f"gh issue create -t T -b B -l {LABEL} -l needs-triage",
        f'gh issue create --title T --label "needs-triage,{LABEL}"',
        f"gh issue create --title T --label={LABEL}",
        f"cd repo && gh issue create --title T --label {LABEL}",
        f"/opt/homebrew/bin/gh issue create --repo o/n --title T --label {LABEL}",
        rf'& "C:\Program Files\GitHub CLI\gh.exe" issue create --title T --label {LABEL}',
        f"gh issue create --title T --label {LABEL} --body \"$(cat <<'EOF'\nSome text.\nEOF\n)\"",
        f"gh api repos/o/n/issues -f title=T -f 'labels[]={LABEL}'",
    ],
    ids=[
        "long flags",
        "short flags",
        "comma list",
        "equals",
        "after cd",
        "full path",
        "Windows",
        "heredoc body",
        "gh api",
    ],
)
def test_creating_a_labelled_issue_with_raw_gh_is_refused(command: str) -> None:
    assert creates_calibration_issue(command)


@pytest.mark.parametrize(
    "command",
    [
        "gh issue create --title T --label needs-triage",
        f"gh issue create --title T --label {LABEL}-evidence",
        f"gh issue list --label {LABEL}",
        f"gh issue edit 783 --add-label {LABEL}",
        f"gh pr create --title T --label {LABEL}",
        f"gh pr edit 12 --add-label {LABEL}",
        f"gh api -X POST repos/o/n/issues/12/labels -f 'labels[]={LABEL}'",
        "python scripts/calibration_registry.py file --kind request --title T --body-file b.md --touches-unknown",
        f'git commit -m "never run gh issue create --label {LABEL}"',
        f"echo unterminated ' gh issue view 1 --label {LABEL}",
        "",
    ],
    ids=[
        "another label",
        "a longer label",
        "listing",
        "labelling an existing issue",
        "a pull request",
        "labelling a pull request",
        "label endpoint",
        "the registry script",
        "quoted in a message",
        "unreadable line",
        "empty",
    ],
)
def test_everything_else_passes(command: str) -> None:
    assert not creates_calibration_issue(command)


def test_a_refusal_exits_with_the_blocking_code_and_names_the_script(capsys: pytest.CaptureFixture[str]) -> None:
    payload = {"tool_name": "Bash", "tool_input": {"command": f"gh issue create --title T --label {LABEL}"}}
    assert main(json.dumps(payload)) == EXIT_BLOCK
    assert "scripts/calibration_registry.py file" in capsys.readouterr().err


@pytest.mark.parametrize(
    "payload",
    ["not json", "[]", "{}", '{"tool_input": {"file_path": "a.py"}}', '{"tool_input": {"command": "ls"}}'],
    ids=["not json", "not an object", "no input", "no command", "harmless command"],
)
def test_a_payload_without_such_a_command_is_allowed_silently(capsys: pytest.CaptureFixture[str], payload: str) -> None:
    assert main(payload) == EXIT_ALLOW
    assert capsys.readouterr().err == ""


def test_an_antigravity_payload_is_answered_with_a_decision_on_standard_output(
    capsys: pytest.CaptureFixture[str],
) -> None:
    def decide(command: str) -> dict[str, str]:
        payload = {"toolCall": {"name": "run_command", "args": {"CommandLine": command}}}
        assert main(json.dumps(payload)) == EXIT_ALLOW
        decision: dict[str, str] = json.loads(capsys.readouterr().out)
        return decision

    refused = decide(f"gh issue create --title T --label {LABEL}")
    assert refused["decision"] == "deny" and "scripts/calibration_registry.py file" in refused["reason"]
    assert decide("ls") == {"decision": "allow"}


@pytest.mark.parametrize(
    "path",
    [".claude/settings.json", ".codex/hooks.json", ".gemini/settings.json", ".agents/hooks.json"],
)
def test_each_harness_configuration_runs_the_guard(path: str) -> None:
    configuration = (ROOT / path).read_text(encoding="utf-8")
    json.loads(configuration)
    assert "scripts/guard_calibration_filing.py" in configuration
