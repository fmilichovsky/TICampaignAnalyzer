"""Read the calibration registry, file a member into it (``file``) and check or repair one (``check``).

Standard library plus the `gh` CLI; the two machine-readable lines are described in ``calibration_registry.md``.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

LABEL = "calibration"
MALFORMED_LABEL = "invalid"
TRIAGE_LABEL = "needs-triage"
READY_LABEL = "ready-for-agent"
PARENT_TITLE = "Calibration reviews"
REVIEW = "review"
VALUE_PROPOSAL = "value proposal"
REQUEST = "request"
STRUCTURAL_FINDING = "structural finding"
KINDS = (REVIEW, VALUE_PROPOSAL, "scoring proposal", STRUCTURAL_FINDING, REQUEST)
# The kinds the dev triages when filed: a request asks for work, a finding proposes no change and needs the dev's call.
TRIAGED_KINDS = (REQUEST, STRUCTURAL_FINDING)
UNKNOWN_TOUCHES = "unknown"
GROUPS = ("types", "measures", "scalings", "themes", "principles")
FILTER_OPTIONS = {
    "types": "type",
    "measures": "measure",
    "scalings": "scaling",
    "themes": "theme",
    "principles": "principle",
}
DEFAULT_SINCE_DAYS = 90
LIST_LIMIT = 1000

EXIT_OK = 0
EXIT_INVALID = 1
EXIT_GH_FAILED = 2

NO_KIND_LINE = "no Calibration line"
NO_TOUCHES_LINE = "no Touches line"

# A line's key may be a list item and wrapped in emphasis or backticks, in any letter case.
_MARKUP = "*_`"
_KEY_LINE = r"^(?:[-*+]\s+)?[*_`]*{key}[*_`]*\s*:(.*)$"
KIND_LINE = re.compile(_KEY_LINE.format(key="calibration"), re.IGNORECASE)
TOUCHES_LINE = re.compile(_KEY_LINE.format(key="touches"), re.IGNORECASE)
FENCE = re.compile(r"^\s*(```|~~~)")

COMMENT_MARKER = "<!-- calibration-registry-check -->"
FORM_THEME = "Theme"
FORM_TYPES = "Event types"
FORM_NOT_SURE = "Not sure"
FORM_EMPTY = "_No response_"
FORM_HEADING = re.compile(r"^### (.+?)\s*$")

# Closes every request a calibration survey files, so the next session knows how to start and what was left to it.
SURVEY_TAIL = """## Pick this up

```
/calibration-review {number}
```

## What the survey did and did not do

The survey read the events behind these rows only far enough to name the kind that decides their level. It did not
judge why they score as they do, which kind of change would fix them, or try any calibration state: that is the
review's work."""

Touches = dict[str, tuple[str, ...]]
Runner = Callable[[Sequence[str]], str]


@dataclass(frozen=True)
class Item:
    """One registry member as the tracker holds it, with whatever its two lines say."""

    number: int
    title: str
    url: str
    state: str
    is_pr: bool
    closed_at: datetime | None
    kind: str | None
    touches: Touches | None
    problems: tuple[str, ...] = field(default=())
    labels: tuple[str, ...] = field(default=())

    @property
    def complete(self) -> bool:
        return not self.problems

    def to_json(self) -> dict[str, Any]:
        return {
            "number": self.number,
            "title": self.title,
            "url": self.url,
            "state": self.state,
            "pr": self.is_pr,
            "closed_at": self.closed_at.isoformat() if self.closed_at else None,
            "kind": self.kind,
            "touches": {group: list(values) for group, values in self.touches.items()} if self.touches else None,
            "problems": list(self.problems),
            "labels": list(self.labels),
        }


def parse_touches(text: str) -> Touches:
    """The groups of a Touches line's value, none for ``unknown``; raises ``ValueError`` on a malformed one."""
    if text.strip().casefold() == UNKNOWN_TOUCHES:
        return {}
    touches: Touches = {}
    for raw_group in text.split(";"):
        group_text = raw_group.strip()
        if not group_text:
            continue
        name, separator, values_text = group_text.partition("=")
        name = name.strip()
        if not separator:
            raise ValueError(f"group {group_text!r} has no '='")
        if name not in GROUPS:
            raise ValueError(f"unknown group {name!r}; expected one of {', '.join(GROUPS)}")
        if name in touches:
            raise ValueError(f"group {name!r} appears twice")
        values = tuple(value.strip().strip("`").strip() for value in values_text.split(","))
        if not values or any(not value for value in values):
            raise ValueError(f"group {name!r} has an empty value")
        touches[name] = values
    if not touches:
        raise ValueError("no group")
    return touches


def _machine_lines(body: str) -> Iterable[str]:
    """The body's lines outside fenced code blocks, so a quoted example is never read as the item's own line."""
    fenced = False
    for line in body.splitlines():
        if FENCE.match(line):
            fenced = not fenced
            continue
        if not fenced:
            yield line.strip()


def parse_body(body: str) -> tuple[str | None, Touches | None, tuple[str, ...]]:
    """The kind, the Touches groups and the problems found in an issue or PR body."""
    kinds: list[str] = []
    touches_texts: list[str] = []
    for line in _machine_lines(body or ""):
        if kind_match := KIND_LINE.match(line):
            kinds.append(kind_match.group(1).strip(_MARKUP + " ").casefold())
        elif touches_match := TOUCHES_LINE.match(line):
            touches_texts.append(touches_match.group(1).strip(_MARKUP + " "))
    problems: list[str] = []

    kind: str | None = None
    if not kinds:
        problems.append(NO_KIND_LINE)
    elif len(kinds) > 1:
        problems.append("more than one Calibration line")
    elif kinds[0] not in KINDS:
        problems.append(f"unknown kind {kinds[0]!r}; expected one of {', '.join(KINDS)}")
    else:
        kind = kinds[0]

    touches: Touches | None = None
    if not touches_texts:
        problems.append(NO_TOUCHES_LINE)
    elif len(touches_texts) > 1:
        problems.append("more than one Touches line")
    else:
        try:
            touches = parse_touches(touches_texts[0])
        except ValueError as error:
            problems.append(f"malformed Touches line: {error}")
    if touches == {} and kind is not None and kind != REQUEST:
        problems.append(f"only a {REQUEST} may say Touches: {UNKNOWN_TOUCHES}")
    return kind, touches, tuple(problems)


def _timestamp(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def item_from_gh(record: Mapping[str, Any], *, is_pr: bool) -> Item:
    """An item from one record of ``gh issue list``/``gh pr list`` JSON or of the REST sub-issues listing."""
    kind, touches, problems = parse_body(str(record.get("body") or ""))
    return Item(
        number=int(record["number"]),
        title=str(record["title"]),
        url=str(record.get("url") or record.get("html_url") or ""),
        state=str(record["state"]).lower(),
        is_pr=is_pr,
        closed_at=_timestamp(record.get("closedAt", record.get("closed_at"))),
        kind=kind,
        touches=touches,
        problems=problems,
        labels=tuple(sorted(str(label["name"]) for label in record.get("labels") or [])),
    )


def normalize_filters(raw: Mapping[str, Iterable[str]]) -> dict[str, frozenset[str]]:
    """Filter values per group, split on commas and case-folded; groups without values are dropped."""
    filters: dict[str, frozenset[str]] = {}
    for group, values in raw.items():
        folded = frozenset(part.strip().casefold() for value in values for part in value.split(",") if part.strip())
        if folded:
            filters[group] = folded
    return filters


def matches(touches: Touches | None, filters: Mapping[str, frozenset[str]]) -> bool:
    """Whether any Touches group overlaps its filter; everything matches when no filter is given."""
    if not filters:
        return True
    if touches is None:
        return False
    return any(not filters[group].isdisjoint(value.casefold() for value in touches.get(group, ())) for group in filters)


def recent(item: Item, cutoff: datetime) -> bool:
    """Open, or closed (merged included) at or after ``cutoff``."""
    if item.state == "open":
        return True
    return item.closed_at is not None and item.closed_at >= cutoff


@dataclass(frozen=True)
class Registry:
    """What one read of the tracker yields, already filtered."""

    cutoff: datetime
    filters: Mapping[str, frozenset[str]]
    parent: Item | None
    items: tuple[Item, ...]
    reviews: tuple[Item, ...]
    unsorted: tuple[Item, ...]
    needs_lines: tuple[Item, ...]

    def to_json(self) -> dict[str, Any]:
        return {
            "since": self.cutoff.isoformat(),
            "filters": {group: sorted(values) for group, values in self.filters.items()},
            "parent": None
            if self.parent is None
            else {"number": self.parent.number, "title": self.parent.title, "url": self.parent.url},
            "items": [item.to_json() for item in self.items],
            "reviews": [item.to_json() for item in self.reviews],
            "unsorted": [item.to_json() for item in self.unsorted],
            "needs_lines": [item.to_json() for item in self.needs_lines],
        }


def find_parent(issues: Iterable[Item]) -> Item | None:
    """The open issue titled exactly "Calibration reviews"."""
    return next((item for item in issues if item.title == PARENT_TITLE and item.state == "open"), None)


def build_registry(
    members: Iterable[Item],
    sub_issues: Iterable[Item],
    parent: Item | None,
    *,
    cutoff: datetime,
    filters: Mapping[str, frozenset[str]],
) -> Registry:
    """Split the tracker's members into complete items, open reviews, unsorted requests and items needing their lines.

    An unsorted request and an item without usable lines are listed whatever the filter, since they may touch
    anything. A labelled PR with no Calibration line only asked for the evidence job and is no member.
    """
    in_window = sorted(
        (
            item
            for item in members
            if recent(item, cutoff)
            and (parent is None or item.number != parent.number)
            and not (item.is_pr and NO_KIND_LINE in item.problems)
        ),
        key=lambda item: item.number,
    )
    items = tuple(item for item in in_window if item.complete and item.touches and matches(item.touches, filters))
    unsorted = tuple(item for item in in_window if item.complete and not item.touches)
    needs_lines = tuple(item for item in in_window if not item.complete)
    reviews = tuple(
        sorted(
            (
                item
                for item in sub_issues
                if item.state == "open"
                and item.kind in (REVIEW, None)
                and (item.touches is None or matches(item.touches, filters))
            ),
            key=lambda item: item.number,
        )
    )
    return Registry(cutoff, filters, parent, items, reviews, unsorted, needs_lines)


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


def fetch(run: Runner, repo: str | None) -> tuple[list[Item], list[Item], Item | None]:
    """The labelled issues and PRs, the parent, and the parent's sub-issues."""
    fields = "number,title,state,body,closedAt,url,labels"
    common = ["--label", LABEL, "--state", "all", "--limit", str(LIST_LIMIT), "--json", fields, *_repo_arguments(repo)]
    issues = [item_from_gh(record, is_pr=False) for record in json.loads(run(["issue", "list", *common]))]
    prs = [item_from_gh(record, is_pr=True) for record in json.loads(run(["pr", "list", *common]))]
    parent = find_parent(issues)
    sub_issues: list[Item] = []
    if parent is not None:
        path = f"repos/{repo or '{owner}/{repo}'}/issues/{parent.number}/sub_issues"
        output = run(["api", "--paginate", path, "--jq", ".[]"])
        sub_issues = [item_from_gh(json.loads(line), is_pr=False) for line in output.splitlines() if line.strip()]
    return [*issues, *prs], sub_issues, parent


def _touches_text(touches: Touches | None) -> str:
    if touches is None:
        return ""
    if not touches:
        return UNKNOWN_TOUCHES
    return "; ".join(f"{group}={','.join(touches[group])}" for group in GROUPS if group in touches)


def _row(item: Item) -> str:
    reference = f"{'PR ' if item.is_pr else ''}#{item.number}"
    kind = item.kind or "?"
    triage = next((f" [{label}]" for label in (TRIAGE_LABEL, READY_LABEL) if label in item.labels), "")
    return f"  {reference:<9} {item.state:<7} {kind:<18} {item.title}{triage}"


def render_text(registry: Registry) -> str:
    lines: list[str] = []
    window = f"open, and closed since {registry.cutoff.date().isoformat()}"
    if registry.filters:
        wanted = "; ".join(f"{group}={','.join(sorted(values))}" for group, values in registry.filters.items())
        window += f"; touching {wanted}"
    lines.append(f"Calibration registry ({window})")
    lines.append("")

    lines.append(f"Items ({len(registry.items)})")
    lines.extend(f"{_row(item)}\n{'':12}{_touches_text(item.touches)}" for item in registry.items)
    if not registry.items:
        lines.append("  none")
    lines.append("")

    if registry.parent is None:
        lines.append(f'Open reviews: no open issue titled "{PARENT_TITLE}"')
    else:
        lines.append(f"Open reviews under #{registry.parent.number} ({len(registry.reviews)})")
        for review in registry.reviews:
            lines.append(_row(review))
            lines.append(f"{'':12}{_touches_text(review.touches) or 'no Touches line'}")
        if not registry.reviews:
            lines.append("  none")
    lines.append("")

    lines.append(f"Unsorted requests, Touches: {UNKNOWN_TOUCHES} ({len(registry.unsorted)})")
    lines.extend(_row(item) for item in registry.unsorted)
    if not registry.unsorted:
        lines.append("  none")
    lines.append("")

    lines.append(f"No Touches line or Calibration line ({len(registry.needs_lines)})")
    for item in registry.needs_lines:
        lines.append(_row(item))
        lines.append(f"{'':12}{'; '.join(item.problems)}")
    if not registry.needs_lines:
        lines.append("  none")
    return "\n".join(lines) + "\n"


def _api(repo: str | None, path: str) -> str:
    return f"repos/{repo or '{owner}/{repo}'}/{path}"


def find_root(run: Runner, repo: str | None) -> int | None:
    """The number of the open issue titled exactly "Calibration reviews"."""
    search = ["--search", f'"{PARENT_TITLE}" in:title', "--json", "number,title"]
    output = run(["issue", "list", "--label", LABEL, "--state", "open", *search, *_repo_arguments(repo)])
    return next((int(record["number"]) for record in json.loads(output) if record["title"] == PARENT_TITLE), None)


PRINCIPLE_MARKER = re.compile(r"<!-- principle ([\w-]+) r\d+ -->")


def known_values(root: Path = ROOT) -> dict[str, frozenset[str]]:
    """The theme and principle names the checkout's files hold, which is all a Touches line is checked against; a
    group whose file is missing is absent."""
    known: dict[str, frozenset[str]] = {}
    themes = root / "benchmarks" / "themes.toml"
    if themes.is_file():
        with themes.open("rb") as handle:
            known["themes"] = frozenset(str(theme["name"]) for theme in tomllib.load(handle).get("themes", []))
    principles = root / "docs" / "calibration-principles.md"
    if principles.is_file():
        known["principles"] = frozenset(PRINCIPLE_MARKER.findall(principles.read_text(encoding="utf-8")))
    return known


def unknown_values(touches: Touches, known: Mapping[str, frozenset[str]]) -> tuple[str, ...]:
    """One sentence per Touches value the checkout does not know, with the closest known spelling."""
    found: list[str] = []
    for group in GROUPS:
        if group not in known:
            continue
        spelled = {name.casefold(): name for name in known[group]}
        for value in touches.get(group, ()):
            if value.casefold() in spelled:
                continue
            close = difflib.get_close_matches(value.casefold(), list(spelled), n=1)
            hint = f"; did you mean `{spelled[close[0]]}`?" if close else ""
            found.append(f"`{value}` is not one of the known {group}{hint}")
    return tuple(found)


def convert_form(body: str) -> str | None:
    """A filled-in request form's body with its Theme and Event types sections turned into the two lines; ``None``
    when the body is no such form or already carries a Calibration line."""
    sections: list[tuple[str | None, list[str]]] = [(None, [])]
    for line in body.splitlines():
        if heading := FORM_HEADING.match(line):
            sections.append((heading.group(1), []))
        else:
            sections[-1][1].append(line)
    answers = {heading: "\n".join(lines).strip() for heading, lines in sections if heading is not None}
    if FORM_THEME not in answers or NO_KIND_LINE not in parse_body(body)[2]:
        return None

    groups: list[str] = []
    types_answer = answers.get(FORM_TYPES, "")
    if types_answer not in ("", FORM_EMPTY):
        types = [part.strip(_MARKUP) for part in re.split(r"[,\s]+", types_answer)]
        groups.append("types=" + ",".join(part for part in types if part))
    if answers[FORM_THEME] not in ("", FORM_EMPTY, FORM_NOT_SURE):
        groups.append(f"themes={answers[FORM_THEME]}")

    kept: list[str] = []
    for title, lines in sections:
        if title in (FORM_THEME, FORM_TYPES):
            continue
        if title is not None:
            kept.append(f"### {title}")
        kept.extend(lines)
    prose = "\n".join(kept).strip()
    return f"{prose}\n\nCalibration: {REQUEST}\nTouches: {'; '.join(groups) or UNKNOWN_TOUCHES}\n"


def _with_line(body: str, line: str) -> str:
    """``body`` with a machine line appended, directly under a machine line it already ends with."""
    stripped = body.rstrip()
    if not stripped:
        return line + "\n"
    last = stripped.splitlines()[-1].strip()
    gap = "\n" if KIND_LINE.match(last) or TOUCHES_LINE.match(last) else "\n\n"
    return f"{stripped}{gap}{line}\n"


@dataclass(frozen=True)
class Verdict:
    """What ``check`` makes of one issue or PR: its faults, and what a repair changes."""

    number: int
    member: bool
    body: str
    problems: tuple[str, ...] = ()
    repairs: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    link_under: int | None = None
    triage: bool = False

    def to_json(self) -> dict[str, Any]:
        return {
            "number": self.number,
            "member": self.member,
            "problems": list(self.problems),
            "repairs": list(self.repairs),
            "notes": list(self.notes),
        }


def _parent_number(record: Mapping[str, Any]) -> int | None:
    url = record.get("parent_issue_url")
    return int(str(url).rsplit("/", 1)[1]) if url else None


def judge(record: Mapping[str, Any], root: int | None, known: Mapping[str, frozenset[str]]) -> Verdict:
    """The verdict on one REST issue record. A parentless issue goes under the root; one with no Calibration line
    that sits under no review is a request, and a request with no Touches line touches ``unknown``."""
    number = int(record["number"])
    body = str(record.get("body") or "")
    is_pr = "pull_request" in record
    labels = {str(label["name"]) for label in record.get("labels", [])}
    if LABEL not in labels or (not is_pr and record["title"] == PARENT_TITLE):
        return Verdict(number, False, body)
    if is_pr and NO_KIND_LINE in parse_body(body)[2]:
        return Verdict(number, False, body)

    repairs: list[str] = []
    triage = False
    link_under: int | None = None
    if not is_pr:
        parent = _parent_number(record)
        converted = convert_form(body)
        if converted is not None:
            body = converted
            repairs.append("turned the form's answers into the Calibration and Touches lines")
        kind, _, problems = parse_body(body)
        if NO_KIND_LINE in problems and parent in (None, root):
            body = _with_line(body, f"Calibration: {REQUEST}")
            repairs.append(f"added `Calibration: {REQUEST}`, since the issue sits under no review")
            triage = True
            kind, _, problems = parse_body(body)
        if kind == REQUEST and NO_TOUCHES_LINE in problems:
            body = _with_line(body, f"Touches: {UNKNOWN_TOUCHES}")
            repairs.append(f"added `Touches: {UNKNOWN_TOUCHES}`; replace it with what the request is about")
            triage = True
        if parent is None and root is not None:
            link_under = root
            repairs.append(f"linked as a sub-issue of #{root}")

    _, touches, problems = parse_body(body)
    return Verdict(
        number, True, body, problems, tuple(repairs), unknown_values(touches or {}, known), link_under, triage
    )


def render_comment(verdict: Verdict) -> str | None:
    """The sticky comment for a verdict's faults and notes; ``None`` when it has neither."""
    if not (verdict.problems or verdict.notes):
        return None
    lines = [COMMENT_MARKER, "**Calibration registry check**"]
    sections = (
        (f"The registry cannot read this item until these are fixed (`{MALFORMED_LABEL}`):", verdict.problems),
        ("Worth a look, and fine to leave if intended:", verdict.notes),
    )
    for heading, entries in sections:
        if entries:
            lines += ["", heading, *(f"- {entry}" for entry in entries)]
    lines += ["", "The format is in `scripts/calibration_registry.md`."]
    return "\n".join(lines)


def apply_verdict(run: Runner, repo: str | None, record: Mapping[str, Any], verdict: Verdict) -> None:
    """Write a verdict to the tracker: the repaired body, the parent link, the labels and the sticky comment."""
    issue = _api(repo, f"issues/{verdict.number}")
    labels = {str(label["name"]) for label in record.get("labels", [])}
    if verdict.body != str(record.get("body") or ""):
        run(["api", "-X", "PATCH", issue, "-f", f"body={verdict.body}"])
    if verdict.link_under is not None:
        parent = _api(repo, f"issues/{verdict.link_under}/sub_issues")
        run(["api", "-X", "POST", parent, "-F", f"sub_issue_id={record['id']}"])
    wanted = {TRIAGE_LABEL} if verdict.triage else set()
    if verdict.problems:
        wanted.add(MALFORMED_LABEL)
    if verdict.repairs:
        # A note of its own: the events that follow an issue's opening would clear it from the sticky comment.
        entries = "\n".join(f"- {repair}" for repair in verdict.repairs)
        run(
            [
                "api",
                "-X",
                "POST",
                f"{issue}/comments",
                "-f",
                f"body=**Calibration registry check** filled in:\n{entries}",
            ]
        )
    for label in sorted(wanted - labels):
        run(["api", "-X", "POST", f"{issue}/labels", "-f", f"labels[]={label}"])

    mine = f'.[] | select(.body | startswith("{COMMENT_MARKER}")) | .id'
    comments = run(["api", "--paginate", f"{issue}/comments", "--jq", mine]).split()
    # The label is shared with triage, so it is removed only where this check's own comment shows it set it.
    if MALFORMED_LABEL in labels and not verdict.problems and comments:
        run(["api", "-X", "DELETE", f"{issue}/labels/{MALFORMED_LABEL}"])
    text = render_comment(verdict)
    if text is None:
        for comment in comments:
            run(["api", "-X", "DELETE", _api(repo, f"issues/comments/{comment}")])
    elif comments:
        run(["api", "-X", "PATCH", _api(repo, f"issues/comments/{comments[0]}"), "-f", f"body={text}"])
    else:
        run(["api", "-X", "POST", f"{issue}/comments", "-f", f"body={text}"])


def _open_members(run: Runner, repo: str | None) -> list[int]:
    common = ["--label", LABEL, "--state", "open", "--limit", str(LIST_LIMIT), "--json", "number"]
    numbers = {
        int(record["number"])
        for listing in ("issue", "pr")
        for record in json.loads(run([listing, "list", *common, *_repo_arguments(repo)]))
    }
    return sorted(numbers)


def _render_verdict(verdict: Verdict, *, applied: bool) -> str:
    if not verdict.member:
        return f"#{verdict.number}: not a registry member"
    lines = [f"#{verdict.number}: {'malformed' if verdict.problems else 'ok'}"]
    lines += [f"  problem: {problem}" for problem in verdict.problems]
    lines += [f"  {'repaired' if applied else 'would repair'}: {repair}" for repair in verdict.repairs]
    lines += [f"  note: {note}" for note in verdict.notes]
    return "\n".join(lines)


def build_check_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="calibration_registry.py check",
        description="Check issues and PRs against the registry's format; --apply also repairs and marks them.",
    )
    parser.add_argument("numbers", nargs="*", type=int, metavar="NUMBER", help="issue or PR numbers to check")
    parser.add_argument("--all", action="store_true", help="check every open issue and PR labelled calibration")
    parser.add_argument(
        "--apply",
        action="store_true",
        help=f"repair what can be filled in, and keep the sticky comment and the {MALFORMED_LABEL} label current",
    )
    parser.add_argument("--json", action="store_true", help="print JSON for agents in place of text")
    parser.add_argument("--repo", help="OWNER/NAME; defaults to the repository gh infers from the current directory")
    return parser


def check_main(argv: list[str], run: Runner, root_dir: Path = ROOT) -> int:
    parser = build_check_parser()
    arguments = parser.parse_args(argv)
    if bool(arguments.numbers) == arguments.all:
        parser.error("give issue or PR numbers, or --all")
    known = known_values(root_dir)
    verdicts: list[Verdict] = []
    try:
        root = find_root(run, arguments.repo)
        for number in arguments.numbers or _open_members(run, arguments.repo):
            record = json.loads(run(["api", _api(arguments.repo, f"issues/{number}")]))
            verdict = judge(record, root, known)
            if arguments.apply:
                apply_verdict(run, arguments.repo, record, verdict)
            verdicts.append(verdict)
    except (RuntimeError, json.JSONDecodeError) as error:
        print(f"calibration_registry: {error}", file=sys.stderr)
        return EXIT_GH_FAILED
    if arguments.json:
        print(json.dumps([verdict.to_json() for verdict in verdicts], indent=2))
    else:
        print("\n".join(_render_verdict(verdict, applied=arguments.apply) for verdict in verdicts))
    malformed = any(verdict.problems for verdict in verdicts)
    return EXIT_INVALID if malformed and not arguments.apply else EXIT_OK


def build_file_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="calibration_registry.py file",
        description="File an issue into the registry: writes the two lines, labels it and links its parent.",
    )
    filed = [kind for kind in KINDS if kind != VALUE_PROPOSAL]
    parser.add_argument("--kind", required=True, choices=filed, help="the member's kind; a value proposal is a PR")
    parser.add_argument("--title", required=True, help="the issue's title")
    parser.add_argument(
        "--body-file", required=True, metavar="PATH", help="the prose, without the two lines; - is stdin"
    )
    for group, option in FILTER_OPTIONS.items():
        parser.add_argument(
            f"--{option}",
            dest=group,
            action="append",
            default=[],
            metavar=option.upper(),
            help=f"a value of the Touches {group}; repeatable or comma-separated",
        )
    parser.add_argument(
        "--touches-unknown",
        action="store_true",
        help=f"a {REQUEST} whose subject is not known yet; in place of every Touches option",
    )
    parser.add_argument(
        "--parent", type=int, metavar="NUMBER", help="the review that raised it; default the root issue"
    )
    parser.add_argument(
        "--seed",
        type=int,
        metavar="NUMBER",
        help="the request a review sets out from; it is marked blocked by the review",
    )
    parser.add_argument(
        "--raised-by",
        type=int,
        metavar="NUMBER",
        help=f"the calibration survey that raised this {REQUEST}: the body opens with a line naming it and closes "
        "with how to pick it up",
    )
    parser.add_argument(
        "--ready",
        action="store_true",
        help=f"a {REQUEST} the dev approved: labelled {READY_LABEL} in place of {TRIAGE_LABEL}",
    )
    parser.add_argument(
        "--allow-unknown", action="store_true", help="accept a theme or principle this checkout does not know"
    )
    parser.add_argument("--dry-run", action="store_true", help="print the body that would be filed and file nothing")
    parser.add_argument("--repo", help="OWNER/NAME; defaults to the repository gh infers from the current directory")
    return parser


def _filing_faults(
    arguments: argparse.Namespace, prose: str, touches: Touches, known: Mapping[str, frozenset[str]]
) -> list[str]:
    faults: list[str] = []
    options = ", ".join(f"--{option}" for option in FILTER_OPTIONS.values())
    if arguments.touches_unknown and (touches or arguments.kind != REQUEST):
        faults.append(f"--touches-unknown is for a {REQUEST} and replaces {options}")
    elif not touches and not arguments.touches_unknown:
        faults.append(f"name what it touches with at least one of {options}")
    if arguments.parent is not None and arguments.kind in (REVIEW, REQUEST):
        faults.append(f"a {arguments.kind} always goes under the root issue; drop --parent")
    if arguments.seed is not None and arguments.kind != REVIEW:
        faults.append(f"--seed is for a {REVIEW}")
    if arguments.raised_by is not None and arguments.kind != REQUEST:
        faults.append(f"--raised-by is for a {REQUEST}; anything else a review raises goes under it with --parent")
    if arguments.ready and arguments.kind != REQUEST:
        faults.append(f"--ready is for a {REQUEST}")
    lines = list(_machine_lines(prose))
    if any(KIND_LINE.match(line) or TOUCHES_LINE.match(line) for line in lines):
        faults.append("the body already carries a Calibration or Touches line; the command writes both")
    if not prose.strip():
        faults.append("the body is empty")
    if not arguments.allow_unknown:
        faults += [f"{fault} (--allow-unknown files it anyway)" for fault in unknown_values(touches, known)]
    return faults


def file_main(argv: list[str], run: Runner, root_dir: Path = ROOT) -> int:
    arguments = build_file_parser().parse_args(argv)
    prose = sys.stdin.read() if arguments.body_file == "-" else Path(arguments.body_file).read_text(encoding="utf-8")
    known = known_values(root_dir)
    touches: Touches = {}
    for group in GROUPS:
        values = [part.strip() for value in getattr(arguments, group) for part in value.split(",") if part.strip()]
        spelled = {name.casefold(): name for name in known.get(group, ())}
        if values:
            touches[group] = tuple(spelled.get(value.casefold(), value) for value in values)
    faults = _filing_faults(arguments, prose, touches, known)
    if faults:
        for fault in faults:
            print(f"calibration_registry: {fault}", file=sys.stderr)
        return EXIT_INVALID

    def body_for(number: str | None) -> str:
        parts = [prose.rstrip()]
        if arguments.raised_by is not None:
            parts.insert(0, f"Raised by calibration survey #{arguments.raised_by}.")
            if number is not None:
                parts.append(SURVEY_TAIL.format(number=number))
        return "\n\n".join(parts) + f"\n\nCalibration: {arguments.kind}\nTouches: {_touches_text(touches)}\n"

    if arguments.dry_run:
        print(body_for("<number>"), end="")
        return EXIT_OK
    labels = [LABEL]
    if arguments.ready:
        labels.append(READY_LABEL)
    elif arguments.kind in TRIAGED_KINDS:
        labels.append(TRIAGE_LABEL)
    label_arguments = [argument for label in labels for argument in ("--label", label)]
    repo = arguments.repo
    try:
        created = run(
            [
                "issue",
                "create",
                "--title",
                arguments.title,
                "--body",
                body_for(None),
                *label_arguments,
                *_repo_arguments(repo),
            ]
        )
    except RuntimeError as error:
        print(f"calibration_registry: {error}", file=sys.stderr)
        return EXIT_GH_FAILED
    url = created.strip().splitlines()[-1]
    print(url)
    try:
        number = int(url.rsplit("/", 1)[1])
        record = json.loads(run(["api", _api(repo, f"issues/{number}")]))
        if arguments.raised_by is not None:
            run(["api", "-X", "PATCH", _api(repo, f"issues/{number}"), "-f", f"body={body_for(str(number))}"])
        parent = arguments.parent if arguments.parent is not None else find_root(run, repo)
        if parent is None:
            print(f'calibration_registry: no open issue titled "{PARENT_TITLE}"; not linked', file=sys.stderr)
        else:
            run(["api", "-X", "POST", _api(repo, f"issues/{parent}/sub_issues"), "-F", f"sub_issue_id={record['id']}"])
        if arguments.seed is not None:
            blocked = _api(repo, f"issues/{arguments.seed}/dependencies/blocked_by")
            run(["api", "-X", "POST", blocked, "-F", f"issue_id={record['id']}"])
    except (RuntimeError, ValueError) as error:
        print(f"calibration_registry: filed {url}, but linking it failed: {error}", file=sys.stderr)
        return EXIT_GH_FAILED
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read the calibration registry: the `calibration` issues and PRs, their kind and what they touch.",
        epilog="Two more commands take their own options: `file --help` and `check --help`.",
    )
    parser.add_argument(
        "--since",
        type=int,
        default=DEFAULT_SINCE_DAYS,
        metavar="DAYS",
        help=f"also list items closed within this many days (default {DEFAULT_SINCE_DAYS})",
    )
    for group, option in FILTER_OPTIONS.items():
        parser.add_argument(
            f"--{option}",
            dest=group,
            action="append",
            default=[],
            metavar=option.upper(),
            help=f"keep items whose Touches {group} include this; repeatable or comma-separated",
        )
    parser.add_argument("--json", action="store_true", help="print JSON for agents in place of text")
    parser.add_argument("--repo", help="OWNER/NAME; defaults to the repository gh infers from the current directory")
    return parser


def main(argv: list[str] | None = None, run: Runner = gh_runner, now: datetime | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["file"]:
        return file_main(argv[1:], run)
    if argv[:1] == ["check"]:
        return check_main(argv[1:], run)
    arguments = build_parser().parse_args(argv)
    filters = normalize_filters({group: getattr(arguments, group) for group in GROUPS})
    cutoff = (now or datetime.now(UTC)) - timedelta(days=arguments.since)
    try:
        members, sub_issues, parent = fetch(run, arguments.repo)
    except (RuntimeError, json.JSONDecodeError) as error:
        print(f"calibration_registry: {error}", file=sys.stderr)
        return EXIT_GH_FAILED
    registry = build_registry(members, sub_issues, parent, cutoff=cutoff, filters=filters)
    if arguments.json:
        print(json.dumps(registry.to_json(), indent=2))
    else:
        print(render_text(registry), end="")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
