"""Pre-tool hook for coding agents: refuse a shell command that creates a `calibration` issue with raw `gh`.

Reads the harness's JSON payload on standard input and answers in that harness's way; ``calibration_registry.md``
lists the harnesses. It only saves a round trip: the `Calibration registry` workflow keeps the registry readable.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import PureWindowsPath
from typing import Any

LABEL = "calibration"
EXIT_ALLOW = 0
EXIT_BLOCK = 2

REASON = f"""The `{LABEL}` label is reserved on issues: a registry member needs its Calibration and Touches lines and a
parent, which `gh issue create` does not give it. File the issue with the registry script instead:

  python scripts/calibration_registry.py file --kind request --title "…" --body-file body.md --type <event.type>

Use --touches-unknown when you cannot name what it is about, and --kind/--parent for the other kinds
(`python scripts/calibration_registry.py file --help`, scripts/calibration_registry.md#filing-a-member)."""

_OPERATORS = re.compile(r"^[;&|()]+$")
_LABEL_FLAGS = ("--label", "-l")
_FIELD = re.compile(rf"^labels(\[\])?={LABEL}$")
_ISSUES_PATH = re.compile(r"/issues/?$")


def _simple_commands(command: str) -> Iterable[list[str]]:
    """The words of each simple command in a shell line; a line the lexer cannot read is split on whitespace."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:
        tokens = command.split()
    words: list[str] = []
    for token in tokens:
        if _OPERATORS.match(token):
            yield words
            words = []
        else:
            words.append(token)
    yield words


def _labels(words: Sequence[str]) -> Iterable[str]:
    for index, word in enumerate(words):
        flag, separator, value = word.partition("=")
        if flag not in _LABEL_FLAGS:
            continue
        if not separator:
            value = words[index + 1] if index + 1 < len(words) else ""
        yield from (label.strip() for label in value.split(","))


def creates_calibration_issue(command: str) -> bool:
    """Whether a shell line runs `gh issue create` with the label, or creates such an issue through `gh api`."""
    for words in _simple_commands(command):
        tools = [index for index, word in enumerate(words) if PureWindowsPath(word).name.lower() in ("gh", "gh.exe")]
        if not tools:
            continue
        arguments = words[tools[0] + 1 :]
        if arguments[:2] == ["issue", "create"] and LABEL in _labels(arguments):
            return True
        if arguments[:1] == ["api"] and any(_ISSUES_PATH.search(word) for word in arguments):
            if any(_FIELD.match(word) for word in arguments):
                return True
    return False


def _antigravity_command(payload: Mapping[str, Any]) -> str | None:
    """The shell command of an Antigravity payload; ``None`` when the payload is another harness's."""
    call = payload.get("toolCall")
    if not isinstance(call, Mapping):
        return None
    arguments = call.get("args")
    command = arguments.get("CommandLine") if isinstance(arguments, Mapping) else None
    return command if isinstance(command, str) else ""


def shell_command(payload: Mapping[str, Any]) -> str:
    """The shell command in a Claude Code, Codex or Gemini CLI payload, or an empty string when it carries none."""
    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, Mapping) else None
    return command if isinstance(command, str) else ""


def main(payload_text: str | None = None) -> int:
    try:
        payload = json.loads(sys.stdin.read() if payload_text is None else payload_text)
    except json.JSONDecodeError:
        return EXIT_ALLOW
    if not isinstance(payload, Mapping):
        return EXIT_ALLOW
    antigravity = _antigravity_command(payload)
    if antigravity is not None:
        # Antigravity reads a decision from standard output; its exit codes are undocumented.
        blocked = creates_calibration_issue(antigravity)
        print(json.dumps({"decision": "deny", "reason": REASON} if blocked else {"decision": "allow"}))
        return EXIT_ALLOW
    if creates_calibration_issue(shell_command(payload)):
        print(REASON, file=sys.stderr)
        return EXIT_BLOCK
    return EXIT_ALLOW


if __name__ == "__main__":
    raise SystemExit(main())
