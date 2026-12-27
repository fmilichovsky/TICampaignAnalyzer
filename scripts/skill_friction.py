"""Note a skill run's friction (``note``), post it to the collector (``post``) and triage the collector (``triage``).

Standard library plus `git` and the `gh` CLI; the entry format and the rules are in ``docs/agents/skill-friction.md``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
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
EXIT_OPEN_CLAIM = 3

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
FIELDS = ("skill", "class", "trigger", "where", "command", "saw", "expected", "workaround", "commit", "state")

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
            "skill": self.skill,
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
    multiline = [
        f"--{name}" for name in ("command", "saw", "expected", "workaround") if "\n" in (getattr(note, name) or "")
    ]
    multiline += [f"--where {key}=" for key, value in note.where if "\n" in value]
    if multiline:
        raise InvalidNote(f"{', '.join(multiline)} spans several lines; write it on one")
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
        ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, encoding="utf-8", check=False
    ).stdout.strip()
    status = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=no"],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        check=False,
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
        completed = subprocess.run(["gh", *arguments], capture_output=True, encoding="utf-8", check=False)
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


# Triage: the markers on the collector, the entries in scope, filing and reproduction.

MARKER = "Friction triage:"
CLAIM = f"{MARKER} claim"
RESULT = f"{MARKER} result"
SUPERSEDED = f"{MARKER} superseded by"
RUN_HEADER = re.compile(r"^Friction: \d+ notes? from (?P<skills>.+)$")
BLOCK = re.compile(r"```text\n(?P<body>.*?)\n```", re.DOTALL)
FIELD_LINE = re.compile(r"^(?P<key>[a-z]+):\s*(?P<value>.*)$")
WHERE_PAIR = re.compile(r"(?:^|\s)(?P<key>\w+)=(?P<value>.*?)(?=\s\w+=|$)")
LABELS: Mapping[str, str] = {TOOLING: "tooling", INSTRUCTIONS: "documentation", PACKAGE_DEFECT: "bug"}
TRIAGE_LABEL = "needs-triage"
SOURCE_URL = re.compile(r"https://github\.com/\S+?#issuecomment-\d+")
MINIMIZE = (
    "mutation($id: ID!, $classifier: ReportedContentClassifiers!) "
    "{ minimizeComment(input: {subjectId: $id, classifier: $classifier}) { minimizedComment { isMinimized } } }"
)
FEATURE_LABEL = "enhancement"

Executor = Callable[[Sequence[str], Path], tuple[int, str]]


@dataclass(frozen=True)
class Comment:
    id: int
    url: str
    body: str
    node_id: str = ""

    @property
    def first_line(self) -> str:
        return self.body.split("\n", 1)[0].strip()

    @property
    def is_claim(self) -> bool:
        return self.first_line == CLAIM

    @property
    def is_result(self) -> bool:
        return self.first_line == RESULT

    @property
    def is_run(self) -> bool:
        return RUN_HEADER.match(self.first_line) is not None


@dataclass(frozen=True)
class Scope:
    """What a claim covers: the run comments after the latest result, and the other open claims in that range."""

    claim: Comment
    runs: tuple[Comment, ...]
    open_claims: tuple[Comment, ...]
    results: tuple[Comment, ...]


def _repo_path(repo: str | None) -> str:
    return f"repos/{repo}" if repo else "repos/{owner}/{repo}"


def _comment(record: Mapping[str, object]) -> Comment:
    return Comment(
        id=int(str(record["id"])),
        url=str(record["html_url"]),
        body=str(record["body"]),
        node_id=str(record.get("node_id", "")),
    )


def list_comments(run: Runner, repo: str | None, collector: int) -> list[Comment]:
    output = run(["api", "--paginate", f"{_repo_path(repo)}/issues/{collector}/comments", "--jq", ".[]"])
    return [_comment(json.loads(line)) for line in output.splitlines() if line.strip()]


def scope_of(comments: Sequence[Comment], marker_id: int, result: bool = False) -> Scope:
    """The scope of the claim ``marker_id``, or with ``result`` of that result marker; raises ``LookupError`` when
    no such marker is on the collector."""
    position = next((index for index, comment in enumerate(comments) if comment.id == marker_id), None)
    found = position is not None and (comments[position].is_result if result else comments[position].is_claim)
    if position is None or not found:
        raise LookupError(f"comment {marker_id} is no {'result' if result else 'open claim'} on the collector")
    before = comments[:position]
    start = max((index + 1 for index, comment in enumerate(before) if comment.is_result), default=0)
    in_range = before[start:]
    return Scope(
        claim=comments[position],
        runs=tuple(comment for comment in in_range if comment.is_run),
        open_claims=tuple(comment for comment in in_range if comment.is_claim),
        results=tuple(comment for comment in before if comment.is_result),
    )


def parse_run(comment: Comment) -> tuple[list[dict[str, object]], list[str]]:
    """The entries of a run comment, each with its source url, and the text of any block that would not parse."""
    header = RUN_HEADER.match(comment.first_line)
    skills = [skill.strip() for skill in header.group("skills").split(",")] if header else []
    entries: list[dict[str, object]] = []
    unparsed: list[str] = []
    for block in BLOCK.finditer(comment.body):
        fields: dict[str, str] = {}
        for line in block.group("body").splitlines():
            match = FIELD_LINE.match(line)
            if match is None or match.group("key") not in FIELDS:
                fields = {}
                break
            fields[match.group("key")] = match.group("value").strip()
        if "class" not in fields or "saw" not in fields:
            unparsed.append(block.group("body"))
            continue
        skill = fields.get("skill") or (skills[0] if len(skills) == 1 else None)
        where = [
            [pair.group("key"), pair.group("value").strip()] for pair in WHERE_PAIR.finditer(fields.get("where", ""))
        ]
        entry: dict[str, object] = {"source": comment.url, "skill": skill}
        entry.update({name: fields.get(name) for name in FIELDS if name != "skill"})
        entry["where"] = where
        entries.append(entry)
    return entries, unparsed


def _open_claim_message(scope: Scope) -> str:
    urls = ", ".join(comment.url for comment in scope.open_claims)
    return (
        f"another triage holds this range: {urls}. Ask the dev: take it over with `triage supersede`, "
        "or wait with `triage withdraw`."
    )


def _fetch_claim(run: Runner, repo: str | None, comment_id: int) -> Comment:
    """The comment ``comment_id``; raises ``LookupError`` unless it is a claim marker, so no run comment is touched."""
    comment = _comment(json.loads(run(["api", f"{_repo_path(repo)}/issues/comments/{comment_id}"])))
    if not comment.is_claim:
        raise LookupError(f"comment {comment_id} starts {comment.first_line!r}, not {CLAIM!r}; it is left alone")
    return comment


def _edit(run: Runner, repo: str | None, comment_id: int, body: str) -> None:
    run(["api", "--method", "PATCH", f"{_repo_path(repo)}/issues/comments/{comment_id}", "-f", f"body={body}"])


def claim_command(arguments: argparse.Namespace, run: Runner) -> int:
    collector = find_collector(run, arguments.repo)
    record = json.loads(
        run(
            [
                "api",
                "--method",
                "POST",
                f"{_repo_path(arguments.repo)}/issues/{collector}/comments",
                "-f",
                f"body={CLAIM}",
            ]
        )
    )
    claim = _comment(record)
    print(f"claim {claim.id} {claim.url}")
    scope = scope_of(list_comments(run, arguments.repo, collector), claim.id)
    if scope.open_claims:
        print(f"skill_friction: {_open_claim_message(scope)}", file=sys.stderr)
        return EXIT_OPEN_CLAIM
    print(f"scope: {len(scope.runs)} run comment{'s' if len(scope.runs) != 1 else ''}")
    return EXIT_OK


def scope_command(arguments: argparse.Namespace, run: Runner) -> int:
    collector = find_collector(run, arguments.repo)
    scope = scope_of(list_comments(run, arguments.repo, collector), arguments.claim)
    entries: list[dict[str, object]] = []
    unparsed: list[dict[str, str]] = []
    for comment in scope.runs:
        parsed, failed = parse_run(comment)
        entries += parsed
        unparsed += [{"source": comment.url, "text": text} for text in failed]
    report = {
        "collector": collector,
        "claim": scope.claim.url,
        "open_claims": [comment.url for comment in scope.open_claims],
        "runs": [comment.url for comment in scope.runs],
        "entries": entries,
        "unparsed": unparsed,
        "results": [{"url": comment.url, "body": comment.body} for comment in scope.results],
    }
    print(json.dumps(report, indent=2))
    if scope.open_claims:
        print(f"skill_friction: {_open_claim_message(scope)}", file=sys.stderr)
        return EXIT_OPEN_CLAIM
    return EXIT_OK


def _minimize(run: Runner, comment: Comment, classifier: str) -> None:
    """Hide ``comment`` on GitHub as ``classifier`` (RESOLVED, OUTDATED); its text and the API's view are unchanged."""
    run(["api", "graphql", "-f", f"query={MINIMIZE}", "-f", f"id={comment.node_id}", "-f", f"classifier={classifier}"])


def result_rows(body: str) -> list[tuple[str, tuple[str, ...]]]:
    """Each row of a result marker's table as its outcome and its source comment urls."""
    rows: list[tuple[str, tuple[str, ...]]] = []
    columns: list[str] | None = None
    for line in body.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if columns is None:
            columns = [cell.lower() for cell in cells]
            continue
        if all(set(cell) <= set("-: ") for cell in cells) or "outcome" not in columns:
            continue
        outcome = cells[columns.index("outcome")] if len(cells) > columns.index("outcome") else ""
        rows.append((outcome, tuple(SOURCE_URL.findall(line))))
    return rows


def _filed(outcome: str) -> bool:
    return bool(outcome) and not outcome.lower().startswith("dropped")


def resolve_command(arguments: argparse.Namespace, run: Runner) -> int:
    collector = find_collector(run, arguments.repo)
    comments = list_comments(run, arguments.repo, collector)
    scope = scope_of(comments, arguments.claim, result=True)
    rows = result_rows(scope.claim.body)
    consumed = {url for _, urls in rows for url in urls}
    kept_open = {url for outcome, urls in rows if not _filed(outcome) for url in urls}
    for comment in scope.runs:
        if comment.url not in consumed:
            print(f"kept {comment.url}: no row of the result names it")
        elif comment.url in kept_open:
            print(f"kept {comment.url}: an entry of it has no filed outcome")
        else:
            _minimize(run, comment, "RESOLVED")
            print(f"hid {comment.url} as resolved")
    for url in sorted(consumed - {comment.url for comment in scope.runs}):
        print(f"skill_friction: {url} is no run comment in this result's scope; left alone", file=sys.stderr)
    return EXIT_OK


def supersede_command(arguments: argparse.Namespace, run: Runner) -> int:
    claim = _fetch_claim(run, arguments.repo, arguments.claim)
    stale = _fetch_claim(run, arguments.repo, arguments.stale)
    _edit(run, arguments.repo, stale.id, f"{SUPERSEDED} {claim.url}")
    _minimize(run, stale, "OUTDATED")
    print(f"superseded {stale.url} and hid it as outdated")
    return EXIT_OK


def withdraw_command(arguments: argparse.Namespace, run: Runner) -> int:
    claim = _fetch_claim(run, arguments.repo, arguments.claim)
    run(["api", "--method", "DELETE", f"{_repo_path(arguments.repo)}/issues/comments/{claim.id}"])
    print(f"withdrew {claim.url}")
    return EXIT_OK


def result_command(arguments: argparse.Namespace, run: Runner) -> int:
    table = Path(arguments.body_file).read_text(encoding="utf-8").strip()
    claim = _fetch_claim(run, arguments.repo, arguments.claim)
    _edit(run, arguments.repo, claim.id, f"{RESULT}\n\n{table}\n")
    print(f"result {claim.url}")
    return EXIT_OK


def file_command(arguments: argparse.Namespace, run: Runner) -> int:
    body = Path(arguments.body_file).read_text(encoding="utf-8").strip()
    collector = find_collector(run, arguments.repo)
    sources = "\n".join(f"- {url}" for url in arguments.source)
    text = f"{body}\n\nFrom the {COLLECTOR_TITLE} collector, #{collector}:\n\n{sources}\n"
    label = FEATURE_LABEL if arguments.enhancement else LABELS[arguments.friction_class]
    command = ["issue", "create", "--title", arguments.title, "--label", label, "--label", TRIAGE_LABEL]
    print(run([*command, "--body", text, *_repo_arguments(arguments.repo)]).strip())
    return EXIT_OK


def run_process(command: Sequence[str], cwd: Path) -> tuple[int, str]:
    environment = dict(os.environ, PYTHONPATH=str(cwd / "src"), PYTHONUTF8="1")
    environment.pop("PYTHON", None)
    environment.pop("MAKEFLAGS", None)
    completed = subprocess.run(command, cwd=cwd, capture_output=True, encoding="utf-8", env=environment, check=False)
    return completed.returncode, completed.stdout + completed.stderr


def _without_campaign(arguments: Sequence[str]) -> list[str]:
    kept: list[str] = []
    skip = False
    for item in arguments:
        if skip:
            skip = False
        elif item == "--campaign":
            skip = True
        elif not item.startswith("--campaign="):
            kept.append(item)
    return kept


def reproduce_command(arguments: argparse.Namespace, execute: Executor) -> int:
    tinarrative = list(arguments.tinarrative)
    if tinarrative[:1] == ["--"]:
        tinarrative = tinarrative[1:]
    if tinarrative[:1] == ["tinarrative"]:
        tinarrative = tinarrative[1:]
    if not tinarrative:
        print("skill_friction: give the tinarrative arguments after --", file=sys.stderr)
        return EXIT_INVALID
    commit = arguments.at.removesuffix("-dirty")
    if commit != arguments.at:
        print(f"note: {arguments.at} was dirty; reproducing at its base {commit}")
    status, output = execute(["make", "-s", "env"], ROOT)
    if status != 0:
        print(f"skill_friction: .venv setup failed: {output.strip()}", file=sys.stderr)
        return EXIT_INVALID
    interpreter = str(ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
    runs = [[*_without_campaign(tinarrative), "--campaign", campaign] for campaign in arguments.campaign] or [
        tinarrative
    ]
    worktree = Path(tempfile.mkdtemp(prefix="friction-")) / commit.replace("/", "-")
    status, output = execute(["git", "worktree", "add", "--detach", str(worktree), commit], ROOT)
    if status != 0:
        print(f"skill_friction: git worktree add failed: {output.strip()}", file=sys.stderr)
        return EXIT_INVALID
    try:
        for command in runs:
            status, output = execute([interpreter, "-m", "tinarrative.cli", *command], worktree)
            print(f"== tinarrative {' '.join(command)} @ {commit}: exit {status}")
            print(output.rstrip())
    finally:
        execute(["git", "worktree", "remove", "--force", str(worktree)], ROOT)
        if worktree.parent.exists() and not any(worktree.parent.iterdir()):
            worktree.parent.rmdir()
    return EXIT_OK


def triage_main(argv: Sequence[str], run: Runner, execute: Executor) -> int:
    parser = argparse.ArgumentParser(
        prog="skill_friction.py triage",
        description="The collector's triage markers, its scope, filing and reproduction.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name: str, help_text: str, repo: bool = True) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=help_text, description=help_text)
        if repo:
            sub.add_argument("--repo", help="OWNER/NAME; defaults to the repository gh infers")
        return sub

    command("claim", "Post a claim marker and print its id; exit 3 when another claim holds the range.")
    scope = command("scope", "Print the claim's scope as JSON: its run comments' entries and the earlier results.")
    scope.add_argument("--claim", type=int, required=True, help="your claim's comment id")
    supersede = command("supersede", "Edit a stale claim into 'superseded by' your claim.")
    supersede.add_argument("stale", type=int, help="the stale claim's comment id")
    supersede.add_argument("--claim", type=int, required=True, help="your claim's comment id")
    withdraw = command("withdraw", "Delete your claim.")
    withdraw.add_argument("--claim", type=int, required=True, help="your claim's comment id")
    result = command("result", "Edit your claim into the result: the marker line, then the body file's table.")
    result.add_argument("--claim", type=int, required=True, help="your claim's comment id")
    result.add_argument("--body-file", required=True, help="the result table, without the marker line")
    resolve = command(
        "resolve", "Hide as resolved each run comment of your result whose entries all have a filed outcome."
    )
    resolve.add_argument("--claim", type=int, required=True, help="your claim's comment id, now the result")
    filing = command("file", "File an approved cluster as a needs-triage issue labelled by its class.")
    filing.add_argument("--class", dest="friction_class", required=True, choices=list(LABELS), metavar="CLASS")
    filing.add_argument("--title", required=True)
    filing.add_argument("--enhancement", action="store_true", help="the dev called it a feature: label enhancement")
    filing.add_argument("--body-file", required=True, help="the issue's prose; the source links are appended")
    filing.add_argument("--source", action="append", required=True, help="a collector comment url; repeatable")
    reproduce = command("reproduce", "Run tinarrative arguments in a throwaway worktree of a commit.", repo=False)
    reproduce.add_argument("--at", required=True, help="the commit, as noted (a -dirty suffix is dropped)")
    reproduce.add_argument("--campaign", action="append", default=[], help="run once per campaign; repeatable")
    reproduce.add_argument("tinarrative", nargs=argparse.REMAINDER, help="-- then the noted command")

    arguments = parser.parse_args(argv)
    handlers: Mapping[str, Callable[[argparse.Namespace, Runner], int]] = {
        "claim": claim_command,
        "scope": scope_command,
        "supersede": supersede_command,
        "withdraw": withdraw_command,
        "result": result_command,
        "resolve": resolve_command,
        "file": file_command,
    }
    if arguments.command == "reproduce":
        return reproduce_command(arguments, execute)
    try:
        return handlers[arguments.command](arguments, run)
    except LookupError as error:
        print(f"skill_friction: {error}", file=sys.stderr)
        return EXIT_INVALID
    except RuntimeError as error:
        print(f"skill_friction: {error}", file=sys.stderr)
        return EXIT_GH_FAILED


def main(
    argv: list[str] | None = None,
    run: Runner = gh_runner,
    scratch: Path = SCRATCH,
    commit: Callable[[], str] = git_commit,
    execute: Executor = run_process,
) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["note"]:
        return note_main(argv[1:], scratch, commit)
    if argv[:1] == ["post"]:
        return post_main(argv[1:], scratch, run)
    if argv[:1] == ["triage"]:
        return triage_main(argv[1:], run, execute)
    print("usage: skill_friction.py {note,post,triage} ... (see each command's --help)", file=sys.stderr)
    return EXIT_INVALID


if __name__ == "__main__":
    raise SystemExit(main())
