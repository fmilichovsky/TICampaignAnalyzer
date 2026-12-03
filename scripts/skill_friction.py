"""Note a skill run's friction as it happens (``note``) and post the run's notes as one collector comment (``post``).

Standard library plus `git` and the `gh` CLI; the entry format and the rules are in ``docs/agents/skill-friction.md``.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRATCH = ROOT / "skill-friction.local.jsonl"
SKILLS = ROOT / ".agents" / "skills"
COLLECTOR_TITLE = "Skill friction"
NONE = "Friction: none"
CODE_STATE = "code"

EXIT_OK = 0
EXIT_INVALID = 1
EXIT_GH_FAILED = 2

TOOLING = "tooling"
INSTRUCTIONS = "instructions"
PACKAGE_DEFECT = "package defect"
TRIGGERS: Mapping[str, tuple[str, ...]] = {
    TOOLING: ("command-failed", "command-misled", "command-missing"),
    INSTRUCTIONS: ("instruction-unclear", "instruction-conflict", "instruction-silent"),
    PACKAGE_DEFECT: ("event-wrong", "event-incomplete", "event-missing"),
}
EVENT_MISSING = "event-missing"
LIMITS: Mapping[str, int] = {"saw": 300, "expected": 200, "workaround": 200}
RULE = re.compile(r"^(?:a package|an event) (?:never|always)\b", re.IGNORECASE)
FIELDS = ("class", "trigger", "where", "command", "saw", "expected", "workaround", "commit", "state")

Runner = Callable[[Sequence[str]], str]


class InvalidNote(ValueError):
    """A note that names a class or trigger outside the lists, lacks a required field or overruns a limit."""


@dataclass(frozen=True)
class Note:
    skill: str
    friction_class: str
    trigger: str
    where: tuple[tuple[str, str], ...]
    command: str | None
    saw: str
    expected: str | None
    workaround: str
    commit: str
    state: str

    def to_json(self) -> dict[str, object]:
        return {
            "skill": self.skill,
            "class": self.friction_class,
            "trigger": self.trigger,
            "where": [list(pair) for pair in self.where],
            "command": self.command,
            "saw": self.saw,
            "expected": self.expected,
            "workaround": self.workaround,
            "commit": self.commit,
            "state": self.state,
        }

    @classmethod
    def from_json(cls, record: Mapping[str, object]) -> Note:
        where = record["where"]
        assert isinstance(where, list)
        return cls(
            skill=str(record["skill"]),
            friction_class=str(record["class"]),
            trigger=str(record["trigger"]),
            where=tuple((str(key), str(value)) for key, value in where),
            command=None if record["command"] is None else str(record["command"]),
            saw=str(record["saw"]),
            expected=None if record["expected"] is None else str(record["expected"]),
            workaround=str(record["workaround"]),
            commit=str(record["commit"]),
            state=str(record["state"]),
        )

    def render(self) -> str:
        values = {
            "class": self.friction_class,
            "trigger": self.trigger,
            "where": " ".join(f"{key}={value}" for key, value in self.where),
            "command": self.command,
            "saw": self.saw,
            "expected": self.expected,
            "workaround": self.workaround,
            "commit": self.commit,
            "state": self.state,
        }
        width = max(len(name) for name in FIELDS) + 2
        lines = [f"{name + ':':<{width}}{values[name]}" for name in FIELDS if values[name]]
        return "\n".join(lines)


def known_skills() -> tuple[str, ...]:
    return tuple(sorted(path.parent.name for path in SKILLS.glob("*/SKILL.md")))


def parse_where(items: Sequence[str]) -> tuple[tuple[str, str], ...]:
    pairs: list[tuple[str, str]] = []
    for item in items:
        key, separator, value = item.partition("=")
        if not separator or not key.strip() or not value.strip():
            raise InvalidNote(f"--where {item!r} is not key=value")
        if any(key.strip() == known for known, _ in pairs):
            raise InvalidNote(f"--where key {key.strip()!r} is repeated")
        pairs.append((key.strip(), value.strip()))
    return tuple(pairs)


def validate(note: Note) -> None:
    """Raise ``InvalidNote`` naming the first rule of the entry format that ``note`` breaks."""
    if note.friction_class not in TRIGGERS:
        raise InvalidNote(f"unknown class {note.friction_class!r}; expected one of: {', '.join(TRIGGERS)}")
    triggers = TRIGGERS[note.friction_class]
    if note.trigger not in triggers:
        raise InvalidNote(
            f"trigger {note.trigger!r} is not a {note.friction_class} trigger; expected one of: {', '.join(triggers)}"
        )
    keys = {key for key, _ in note.where}
    if note.friction_class == INSTRUCTIONS:
        required = ("file", "heading")
    elif note.friction_class == PACKAGE_DEFECT:
        required = ("campaign", "evidence") if note.trigger == EVENT_MISSING else ("campaign", "event")
    else:
        required = ()
    missing = [f"--where {key}=..." for key in required if key not in keys]
    if note.friction_class in (TOOLING, PACKAGE_DEFECT):
        missing += [f"--{name}" for name in ("command", "expected") if not getattr(note, name)]
    missing += [f"--{name}" for name in ("saw", "workaround") if not getattr(note, name).strip()]
    if missing:
        raise InvalidNote(f"a {note.friction_class} note needs {', '.join(missing)}")
    for name, limit in LIMITS.items():
        value = getattr(note, name)
        if value is not None and len(value) > limit:
            raise InvalidNote(f"--{name} is {len(value)} characters; at most {limit}")
    if note.friction_class == PACKAGE_DEFECT and not RULE.match(note.expected or ""):
        raise InvalidNote('a package defect\'s --expected is a rule: "a package never…" or "an event always…"')


def git_commit() -> str:
    """The checked-out commit, short, with ``-dirty`` when the working tree differs from it."""
    head = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()
    status = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()
    return f"{head or 'unknown'}{'-dirty' if status else ''}"


def read_notes(scratch: Path) -> list[Note]:
    if not scratch.exists():
        return []
    lines = scratch.read_text(encoding="utf-8").splitlines()
    return [Note.from_json(json.loads(line)) for line in lines if line.strip()]


def render_comment(notes: Sequence[Note]) -> str:
    if not notes:
        return NONE
    skills = ", ".join(dict.fromkeys(note.skill for note in notes))
    count = f"{len(notes)} note{'s' if len(notes) != 1 else ''}"
    blocks = "\n\n".join(f"```text\n{note.render()}\n```" for note in notes)
    return f"Friction: {count} from {skills}\n\n{blocks}\n"


def gh_runner(arguments: Sequence[str]) -> str:
    """Run ``gh`` and return its standard output; raises ``RuntimeError`` with its error output on failure."""
    try:
        completed = subprocess.run(["gh", *arguments], capture_output=True, text=True, check=False)
    except FileNotFoundError as error:
        raise RuntimeError("gh is not installed or not on PATH") from error
    if completed.returncode != 0:
        raise RuntimeError(f"gh {' '.join(arguments[:2])} failed: {completed.stderr.strip()}")
    return completed.stdout


def _repo_arguments(repo: str | None) -> list[str]:
    return ["--repo", repo] if repo else []


def find_collector(run: Runner, repo: str | None) -> int:
    search = ["--search", f'in:title "{COLLECTOR_TITLE}"', "--json", "number,title"]
    output = run(["issue", "list", "--state", "open", *search, *_repo_arguments(repo)])
    numbers = [record["number"] for record in json.loads(output) if record["title"] == COLLECTOR_TITLE]
    if len(numbers) != 1:
        raise RuntimeError(f"expected one open issue titled exactly {COLLECTOR_TITLE!r}, found {len(numbers)}")
    return int(numbers[0])


def note_main(argv: Sequence[str], scratch: Path, commit: Callable[[], str]) -> int:
    parser = argparse.ArgumentParser(
        prog="skill_friction.py note",
        description="Append one friction entry to the run's scratch file, at the moment it happens.",
    )
    parser.add_argument("--skill", required=True, choices=known_skills(), help="the skill being run")
    parser.add_argument("--class", dest="friction_class", required=True, metavar="CLASS", help=", ".join(TRIGGERS))
    parser.add_argument("--trigger", required=True, help="one of the class's triggers")
    parser.add_argument(
        "--where",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="repeatable: campaign=, event=, chapter=, field= for a package defect (evidence= for event-missing); "
        "file= and heading= for instructions",
    )
    parser.add_argument("--command", help="the exact command that showed it, rerunnable as written")
    parser.add_argument("--saw", required=True, help=f"what it showed, at most {LIMITS['saw']} characters")
    parser.add_argument("--expected", help=f"at most {LIMITS['expected']} characters; a package defect's is a rule")
    parser.add_argument(
        "--workaround",
        required=True,
        help=f'what you did instead, at most {LIMITS["workaround"]} characters, or "none"',
    )
    parser.add_argument("--state", default=CODE_STATE, help="the --state hash the run was trying; default: the code's")
    arguments = parser.parse_args(argv)
    try:
        note = Note(
            skill=arguments.skill,
            friction_class=arguments.friction_class,
            trigger=arguments.trigger,
            where=parse_where(arguments.where),
            command=arguments.command,
            saw=arguments.saw,
            expected=arguments.expected,
            workaround=arguments.workaround,
            commit=commit(),
            state=arguments.state,
        )
        validate(note)
    except InvalidNote as error:
        print(f"skill_friction: {error}", file=sys.stderr)
        return EXIT_INVALID
    with scratch.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(note.to_json()) + "\n")
    print(f"Noted ({len(read_notes(scratch))} this run); carry on with the workaround.")
    return EXIT_OK


def post_main(argv: Sequence[str], scratch: Path, run: Runner) -> int:
    parser = argparse.ArgumentParser(
        prog="skill_friction.py post",
        description="Post the run's notes as one comment on the collector issue, print the same text for the run's "
        "PR or issue, and clear the scratch file. With no notes it posts nothing and prints 'Friction: none'.",
    )
    parser.add_argument("--repo", help="OWNER/NAME; defaults to the repository gh infers from the current directory")
    arguments = parser.parse_args(argv)
    notes = read_notes(scratch)
    text = render_comment(notes)
    if notes:
        try:
            collector = find_collector(run, arguments.repo)
            run(["issue", "comment", str(collector), "--body", text, *_repo_arguments(arguments.repo)])
        except RuntimeError as error:
            print(f"skill_friction: {error}; the notes stay in {scratch.name}", file=sys.stderr)
            print(text, end="" if text.endswith("\n") else "\n")
            return EXIT_GH_FAILED
        scratch.unlink()
    print(text, end="" if text.endswith("\n") else "\n")
    return EXIT_OK


def main(
    argv: list[str] | None = None,
    run: Runner = gh_runner,
    scratch: Path = SCRATCH,
    commit: Callable[[], str] = git_commit,
) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["note"]:
        return note_main(argv[1:], scratch, commit)
    if argv[:1] == ["post"]:
        return post_main(argv[1:], scratch, run)
    print("usage: skill_friction.py {note,post} ... (see `note --help` and `post --help`)", file=sys.stderr)
    return EXIT_INVALID


if __name__ == "__main__":
    raise SystemExit(main())
