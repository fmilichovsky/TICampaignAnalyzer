"""Read the calibration registry's status, file a member (``file``), keep a review's record (``record``), mark a wait
(``wait``), check or repair a member (``check``) and write the status into the root issue (``dashboard``).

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
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

LABEL = "calibration"
MALFORMED_LABEL = "invalid"
TRIAGE_LABEL = "needs-triage"
READY_LABEL = "ready-for-agent"
IN_REVIEW_LABEL = "in-review"
PARENT_TITLE = "Calibration reviews"
REVIEW = "review"
SURVEY = "survey"
VALUE_PROPOSAL = "value proposal"
SCORING_PROPOSAL = "scoring proposal"
REQUEST = "request"
STRUCTURAL_FINDING = "structural finding"
KINDS = (REVIEW, SURVEY, VALUE_PROPOSAL, SCORING_PROPOSAL, STRUCTURAL_FINDING, REQUEST)
# A review or a survey owns its issue, so its record is the body; on any other item it is a comment of its own.
OWN_ISSUE_KINDS = (REVIEW, SURVEY)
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
STALE_DAYS = 3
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
RECORD_MARKER = "<!-- calibration-review-record"
RECORD_LINE = re.compile(r"<!-- calibration-review-record updated=(\S+) -->")
DASHBOARD_START = "<!-- calibration-status:start -->"
DASHBOARD_END = "<!-- calibration-status:end -->"
RANK = re.compile(r"(?m)^#+ Rank\s*\n+\s*(\d+) of \d+")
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
class Link:
    """An issue another item points at, as a parent, a child or a blocker; it need not be a registry member."""

    number: int
    title: str
    state: str

    @property
    def open(self) -> bool:
        return self.state == "open"

    def to_json(self) -> dict[str, Any]:
        return {"number": self.number, "title": self.title, "state": self.state}


@dataclass(frozen=True)
class Item:
    """One registry member as the tracker holds it, with whatever its two lines say and the issues it links."""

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
    created_at: datetime | None = None
    parent: int | None = None
    children: tuple[Link, ...] = field(default=())
    blockers: tuple[Link, ...] = field(default=())
    rank: int | None = None
    record_at: datetime | None = None

    @property
    def complete(self) -> bool:
        return not self.problems

    @property
    def in_review(self) -> bool:
        return IN_REVIEW_LABEL in self.labels

    @property
    def reference(self) -> str:
        return f"{'PR ' if self.is_pr else ''}#{self.number}"

    def to_json(self) -> dict[str, Any]:
        return {
            "number": self.number,
            "title": self.title,
            "url": self.url,
            "state": self.state,
            "pr": self.is_pr,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "closed_at": self.closed_at.isoformat() if self.closed_at else None,
            "kind": self.kind,
            "touches": {group: list(values) for group, values in self.touches.items()} if self.touches else None,
            "problems": list(self.problems),
            "labels": list(self.labels),
            "parent": self.parent,
            "children": [link.to_json() for link in self.children],
            "blocked_by": [link.to_json() for link in self.blockers],
            "record_at": self.record_at.isoformat() if self.record_at else None,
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


def own_lines(body: str) -> tuple[str | None, str | None]:
    """The body's own Calibration and Touches lines as written, the first of each outside a code block."""
    kind = next((line for line in _machine_lines(body) if KIND_LINE.match(line)), None)
    touches = next((line for line in _machine_lines(body) if TOUCHES_LINE.match(line)), None)
    return kind, touches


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


def record_date(text: str) -> datetime | None:
    """When ``record`` last wrote the record ``text`` carries, or ``None`` when it carries none."""
    match = RECORD_LINE.search(text or "")
    return _timestamp(match.group(1)) if match else None


def _links(connection: Mapping[str, Any] | None) -> tuple[Link, ...]:
    nodes = (connection or {}).get("nodes") or []
    return tuple(
        Link(int(node["number"]), str(node.get("title") or ""), str(node["state"]).lower()) for node in nodes if node
    )


def item_from_gh(record: Mapping[str, Any], *, is_pr: bool) -> Item:
    """An item from one GraphQL issue or pull request node, or one REST issue record."""
    body = str(record.get("body") or "")
    kind, touches, problems = parse_body(body)
    labels = record.get("labels") or []
    if isinstance(labels, Mapping):
        labels = labels.get("nodes") or []
    parent = record.get("parent")
    rank = RANK.search(body)
    state = str(record["state"]).lower()
    return Item(
        number=int(record["number"]),
        title=str(record["title"]),
        url=str(record.get("url") or record.get("html_url") or ""),
        state=state,
        is_pr=is_pr,
        closed_at=_timestamp(record.get("closedAt", record.get("closed_at"))),
        kind=kind,
        touches=touches,
        problems=problems,
        labels=tuple(sorted(str(label["name"]) for label in labels)),
        created_at=_timestamp(record.get("createdAt", record.get("created_at"))),
        parent=int(parent["number"]) if isinstance(parent, Mapping) else None,
        children=_links(record.get("subIssues")),
        blockers=_links(record.get("blockedBy")),
        rank=int(rank.group(1)) if rank else None,
        record_at=record_date(body) if kind in OWN_ISSUE_KINDS else None,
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
class Entry:
    """One item in one section of the status, with what puts it there."""

    item: Item
    detail: str = ""

    def to_json(self) -> dict[str, Any]:
        return {**self.item.to_json(), "detail": self.detail}


# Each section in the order it is printed, with its heading. An item is listed in every section that applies.
SECTIONS = (
    ("in_review", "In review"),
    ("resumable", "Resumable"),
    ("waiting", "Waiting"),
    ("ready", "Ready"),
    ("reread", "Re-read first"),
    ("other", "Other open"),
    ("closed", "Recently closed"),
)
ATTENTION = (
    ("stale", "Stale review"),
    ("triage", "Needs triage"),
    ("unsorted", f"Unsorted (Touches: {UNKNOWN_TOUCHES})"),
    ("malformed", "Malformed lines"),
    ("inconsistent", "Inconsistent"),
)


@dataclass(frozen=True)
class Status:
    """What one read of the tracker yields: the registry's members in the sections of their state."""

    now: datetime
    cutoff: datetime
    filters: Mapping[str, frozenset[str]]
    root: int | None
    sections: Mapping[str, tuple[Entry, ...]]
    attention: Mapping[str, tuple[Entry, ...]]

    def to_json(self) -> dict[str, Any]:
        return {
            "now": self.now.isoformat(),
            "since": self.cutoff.isoformat(),
            "filters": {group: sorted(values) for group, values in self.filters.items()},
            "root": self.root,
            **{key: [entry.to_json() for entry in self.sections[key]] for key, _ in SECTIONS},
            "attention": {key: [entry.to_json() for entry in self.attention[key]] for key, _ in ATTENTION},
        }


def _numbers(links: Iterable[Link]) -> str:
    return ", ".join(f"#{link.number}" for link in links)


def _stale(item: Item, now: datetime) -> bool:
    return item.record_at is None or now - item.record_at > timedelta(days=STALE_DAYS)


def _types(item: Item) -> frozenset[str]:
    return frozenset(value.casefold() for value in (item.touches or {}).get("types", ()))


def _reread_since(item: Item, merged: Sequence[Item]) -> tuple[Item, ...]:
    """The calibration PRs merged since ``item`` was filed whose event types overlap its own."""
    types = _types(item)
    if not types or item.created_at is None:
        return ()
    return tuple(
        pr
        for pr in merged
        if pr.closed_at is not None and pr.closed_at > item.created_at and not types.isdisjoint(_types(pr))
    )


def _inconsistencies(item: Item, root: int | None) -> list[str]:
    found: list[str] = []
    open_children = [child for child in item.children if child.open]
    if item.state != "open" and item.in_review:
        found.append(f"closed but still labelled {IN_REVIEW_LABEL}")
    if item.state != "open" and open_children:
        found.append(f"closed while what it raised is open: {_numbers(open_children)}")
    if root is not None and item.parent == root and item.state == "open":
        found.append(f"a sub-issue of #{root}, which holds no members")
    if (
        item.state == "open"
        and item.kind in OWN_ISSUE_KINDS
        and not item.in_review
        and not open_children
        and not any(blocker.open for blocker in item.blockers)
    ):
        found.append("its review has ended and nothing it raised is open: close it")
    if TRIAGE_LABEL in item.labels and READY_LABEL in item.labels:
        found.append(f"labelled both {TRIAGE_LABEL} and {READY_LABEL}")
    return found


def build_status(
    members: Iterable[Item],
    *,
    root: int | None,
    now: datetime,
    cutoff: datetime,
    filters: Mapping[str, frozenset[str]],
) -> Status:
    """Sort the tracker's members into the sections of their state.

    The filter narrows every section but Needs attention, whose items may touch anything or need the dev whatever
    they touch. A labelled PR with no Calibration line only asked for the evidence job and is no member.
    """
    members = sorted(
        (item for item in members if item.number != root and not (item.is_pr and NO_KIND_LINE in item.problems)),
        key=lambda item: item.number,
    )
    merged = [item for item in members if item.is_pr and item.state == "merged"]
    sections: dict[str, list[Entry]] = {key: [] for key, _ in SECTIONS}
    attention: dict[str, list[Entry]] = {key: [] for key, _ in ATTENTION}

    for item in members:
        if inconsistent := _inconsistencies(item, root):
            attention["inconsistent"].append(Entry(item, "; ".join(inconsistent)))
        if not recent(item, cutoff):
            continue
        if not item.complete:
            attention["malformed"].append(Entry(item, "; ".join(item.problems)))
            continue
        if item.touches == {} and item.state == "open":
            attention["unsorted"].append(Entry(item))
        if TRIAGE_LABEL in item.labels and item.state == "open":
            attention["triage"].append(Entry(item))
        stale = item.state == "open" and item.in_review and _stale(item, now)
        if stale:
            since = item.record_at.date().isoformat() if item.record_at else "never"
            attention["stale"].append(Entry(item, f"record last written {since}"))
        if not matches(item.touches, filters):
            continue
        if item.state != "open":
            sections["closed"].append(Entry(item, "merged" if item.state == "merged" else ""))
            continue

        open_blockers = [blocker for blocker in item.blockers if blocker.open]
        open_children = [child for child in item.children if child.open]
        if item.in_review:
            written = item.record_at.date().isoformat() if item.record_at else "no record yet"
            sections["in_review"].append(Entry(item, f"record {written}" + (", stale" if stale else "")))
        elif open_blockers or open_children:
            waits = [f"on {_numbers(open_blockers)}"] if open_blockers else []
            waits += [f"for what it raised: {_numbers(open_children)}"] if open_children else []
            sections["waiting"].append(Entry(item, "; ".join(waits)))
        elif item.blockers:
            sections["resumable"].append(Entry(item, f"every wait has ended: {_numbers(item.blockers)}"))
        elif READY_LABEL in item.labels:
            sections["ready"].append(Entry(item))
        elif TRIAGE_LABEL not in item.labels and item.touches:
            sections["other"].append(Entry(item))

        if not item.in_review and (READY_LABEL in item.labels or TRIAGE_LABEL in item.labels or item.blockers):
            if since_filed := _reread_since(item, merged):
                prs = ", ".join(pr.reference for pr in since_filed)
                sections["reread"].append(Entry(item, f"merged since it was filed: {prs}"))

    # The survey's order first, by its rank line, then the oldest.
    sections["ready"].sort(key=lambda entry: (entry.item.rank is None, entry.item.rank or 0, entry.item.number))
    return Status(
        now,
        cutoff,
        filters,
        root,
        {key: tuple(entries) for key, entries in sections.items()},
        {key: tuple(entries) for key, entries in attention.items()},
    )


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


def _api(repo: str | None, path: str) -> str:
    return f"repos/{repo or '{owner}/{repo}'}/{path}"


def resolve_repo(run: Runner, repo: str | None) -> str:
    """``OWNER/NAME``: the one given, or the one `gh` infers from the current directory."""
    return repo or run(["repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"]).strip()


_LINKED = "number title state"
ISSUES_QUERY = f"""
query($owner: String!, $name: String!, $endCursor: String) {{
  repository(owner: $owner, name: $name) {{
    issues(labels: ["{LABEL}"], first: 50, after: $endCursor) {{
      pageInfo {{ hasNextPage endCursor }}
      nodes {{
        number title url state createdAt closedAt body
        labels(first: 30) {{ nodes {{ name }} }}
        parent {{ number }}
        subIssues(first: 100) {{ nodes {{ {_LINKED} }} }}
        blockedBy(first: 50) {{ nodes {{ {_LINKED} }} }}
      }}
    }}
  }}
}}
"""
PRS_QUERY = f"""
query($owner: String!, $name: String!, $endCursor: String) {{
  repository(owner: $owner, name: $name) {{
    pullRequests(labels: ["{LABEL}"], first: 50, after: $endCursor) {{
      pageInfo {{ hasNextPage endCursor }}
      nodes {{ number title url state createdAt closedAt body labels(first: 30) {{ nodes {{ name }} }} }}
    }}
  }}
}}
"""


def _graphql(run: Runner, repo: str, query: str, connection: str) -> list[dict[str, Any]]:
    owner, name = repo.split("/", 1)
    output = run(
        [
            "api",
            "graphql",
            "--paginate",
            "-f",
            f"query={query}",
            "-f",
            f"owner={owner}",
            "-f",
            f"name={name}",
            "--jq",
            f".data.repository.{connection}.nodes[]",
        ]
    )
    return [json.loads(line) for line in output.splitlines() if line.strip()]


def _comment_record_date(run: Runner, repo: str, number: int) -> datetime | None:
    mine = f'.[] | select(.body | startswith("{RECORD_MARKER}")) | .body | capture("updated=(?<at>\\\\S+) -->").at'
    output = run(["api", "--paginate", _api(repo, f"issues/{number}/comments"), "--jq", mine])
    return max((date for line in output.split() if (date := _timestamp(line)) is not None), default=None)


def fetch(run: Runner, repo: str) -> tuple[list[Item], int | None]:
    """The labelled issues and PRs, each with its links and, when in review, its record's date; and the root."""
    issues = [item_from_gh(node, is_pr=False) for node in _graphql(run, repo, ISSUES_QUERY, "issues")]
    prs = [item_from_gh(node, is_pr=True) for node in _graphql(run, repo, PRS_QUERY, "pullRequests")]
    root = next((item.number for item in issues if item.title == PARENT_TITLE and item.state == "open"), None)
    dated = []
    for item in issues:
        if item.in_review and item.state == "open" and item.kind not in OWN_ISSUE_KINDS:
            item = replace(item, record_at=_comment_record_date(run, repo, item.number))
        dated.append(item)
    return [*dated, *prs], root


def _touches_text(touches: Touches | None) -> str:
    if touches is None:
        return ""
    if not touches:
        return UNKNOWN_TOUCHES
    return "; ".join(f"{group}={','.join(touches[group])}" for group in GROUPS if group in touches)


def _row(entry: Entry) -> str:
    item = entry.item
    triage = next((f" [{label}]" for label in (TRIAGE_LABEL, READY_LABEL) if label in item.labels), "")
    detail = f"\n{'':12}{entry.detail}" if entry.detail else ""
    return f"  {item.reference:<9} {item.kind or '?':<18} {item.title}{triage}{detail}"


def render_text(status: Status) -> str:
    lines: list[str] = []
    window = f"open, and closed since {status.cutoff.date().isoformat()}"
    if status.filters:
        wanted = "; ".join(f"{group}={','.join(sorted(values))}" for group, values in status.filters.items())
        window += f"; touching {wanted}"
    lines.append(f"Calibration registry ({window})")
    if status.root is None:
        lines.append(f'No open issue titled "{PARENT_TITLE}"')
    for key, heading in SECTIONS:
        entries = status.sections[key]
        lines += ["", f"{heading} ({len(entries)})", *(_row(entry) for entry in entries)]
        if not entries:
            lines.append("  none")
    count = sum(len(entries) for entries in status.attention.values())
    lines += ["", f"Needs attention ({count}), whatever the filter"]
    for key, heading in ATTENTION:
        if entries := status.attention[key]:
            lines += [f"  {heading} ({len(entries)})", *(f"  {_row(entry)}" for entry in entries)]
    if not count:
        lines.append("  none")
    return "\n".join(lines) + "\n"


def _markdown_row(entry: Entry) -> str:
    item = entry.item
    detail = f": {entry.detail}" if entry.detail else ""
    return f"- {item.reference} {item.kind or '?'}, {item.title}{detail}"


def render_markdown(status: Status) -> str:
    """The dashboard the root issue carries between its markers; dated by nothing, so a rerun changes nothing."""
    lines = [
        DASHBOARD_START,
        "## Status",
        "",
        "_Written by `python scripts/calibration_registry.py dashboard`; an edit between the markers is overwritten._",
    ]
    count = sum(len(entries) for entries in status.attention.values())
    if count:
        lines += ["", f"### Needs attention ({count})"]
        for key, heading in ATTENTION:
            if entries := status.attention[key]:
                lines += ["", f"**{heading}**", "", *(_markdown_row(entry) for entry in entries)]
    for key, heading in SECTIONS:
        if key == "closed":
            continue
        entries = status.sections[key]
        lines += ["", f"### {heading} ({len(entries)})", ""]
        lines += [_markdown_row(entry) for entry in entries] if entries else ["None."]
    lines += ["", DASHBOARD_END]
    return "\n".join(lines)


def with_dashboard(body: str, dashboard: str) -> str:
    """``body`` with the text between its dashboard markers replaced, or the dashboard appended when it has none."""
    start, end = body.find(DASHBOARD_START), body.find(DASHBOARD_END)
    if start != -1 and end > start:
        return body[:start] + dashboard + body[end + len(DASHBOARD_END) :]
    return f"{body.rstrip()}\n\n{dashboard}\n"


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


def judge(
    record: Mapping[str, Any],
    root: int | None,
    known: Mapping[str, frozenset[str]],
    earlier: tuple[str | None, str | None] = (None, None),
) -> Verdict:
    """The verdict on one REST issue record.

    A line an earlier version of the body carried is restored, so a body rewritten without its lines keeps its kind.
    Failing that, an issue with no Calibration line that sits under no review is a request, and a request with no
    Touches line touches ``unknown``.
    """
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
    if not is_pr:
        parent = _parent_number(record)
        converted = convert_form(body)
        if converted is not None:
            body = converted
            repairs.append("turned the form's answers into the Calibration and Touches lines")
        _, _, problems = parse_body(body)
        earlier_kind, earlier_touches = earlier
        for missing, line in ((NO_KIND_LINE, earlier_kind), (NO_TOUCHES_LINE, earlier_touches)):
            if missing in problems and line is not None:
                body = _with_line(body, line)
                repairs.append(f"restored `{line}` from an earlier version of the body")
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

    _, touches, problems = parse_body(body)
    return Verdict(number, True, body, problems, tuple(repairs), unknown_values(touches or {}, known), triage)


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
    """Write a verdict to the tracker: the repaired body, the labels and the sticky comment."""
    issue = _api(repo, f"issues/{verdict.number}")
    labels = {str(label["name"]) for label in record.get("labels", [])}
    if verdict.body != str(record.get("body") or ""):
        run(["api", "-X", "PATCH", issue, "-f", f"body={verdict.body}"])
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


EDITS_QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) { userContentEdits(first: 100) { nodes { diff } } }
  }
}
"""


def earlier_lines(run: Runner, repo: str, number: int) -> tuple[str | None, str | None]:
    """The Calibration and Touches lines of the latest earlier version of an issue's body that carried each."""
    owner, name = repo.split("/", 1)
    output = run(
        [
            "api",
            "graphql",
            "-f",
            f"query={EDITS_QUERY}",
            "-f",
            f"owner={owner}",
            "-f",
            f"name={name}",
            "-F",
            f"number={number}",
            "--jq",
            "[.data.repository.issue.userContentEdits.nodes[].diff]",
        ]
    )
    kind: str | None = None
    touches: str | None = None
    # Newest first; a line the check itself filled in is skipped, so a guessed request is never what is restored.
    for version in json.loads(output or "[]"):
        version_kind, version_touches = own_lines(str(version or ""))
        if kind is None and version_kind and parse_body(version_kind)[0] not in (None, REQUEST):
            kind = version_kind
        if touches is None and version_touches and UNKNOWN_TOUCHES not in version_touches.casefold():
            touches = version_touches
    return kind, touches


def find_root(run: Runner, repo: str | None) -> int | None:
    """The number of the open issue titled exactly "Calibration reviews"."""
    search = ["--search", f'"{PARENT_TITLE}" in:title', "--json", "number,title"]
    output = run(["issue", "list", "--label", LABEL, "--state", "open", *search, *_repo_arguments(repo)])
    return next((int(record["number"]) for record in json.loads(output) if record["title"] == PARENT_TITLE), None)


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


def _repo_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--repo", help="OWNER/NAME; defaults to the repository gh infers from the current directory")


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
    _repo_option(parser)
    return parser


def check_main(argv: list[str], run: Runner, root_dir: Path = ROOT) -> int:
    parser = build_check_parser()
    arguments = parser.parse_args(argv)
    if bool(arguments.numbers) == arguments.all:
        parser.error("give issue or PR numbers, or --all")
    known = known_values(root_dir)
    verdicts: list[Verdict] = []
    repo: str | None = None
    try:
        root = find_root(run, arguments.repo)
        for number in arguments.numbers or _open_members(run, arguments.repo):
            record = json.loads(run(["api", _api(arguments.repo, f"issues/{number}")]))
            earlier: tuple[str | None, str | None] = (None, None)
            problems = parse_body(str(record.get("body") or ""))[2]
            if "pull_request" not in record and (NO_KIND_LINE in problems or NO_TOUCHES_LINE in problems):
                repo = repo or resolve_repo(run, arguments.repo)
                earlier = earlier_lines(run, repo, number)
            verdict = judge(record, root, known, earlier)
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


def _touches_options(parser: argparse.ArgumentParser, help_text: str) -> None:
    for group, option in FILTER_OPTIONS.items():
        parser.add_argument(
            f"--{option}",
            dest=group,
            action="append",
            default=[],
            metavar=option.upper(),
            help=help_text.format(group=group),
        )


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
    _touches_options(parser, "a value of the Touches {group}; repeatable or comma-separated")
    parser.add_argument(
        "--touches-unknown",
        action="store_true",
        help=f"a {REQUEST} whose subject is not known yet; in place of every Touches option",
    )
    parser.add_argument(
        "--parent",
        type=int,
        metavar="NUMBER",
        help=f"the survey or the item in review that raised it; a {REQUEST} under a survey closes with how to pick "
        "it up",
    )
    parser.add_argument(
        "--triage",
        action="store_true",
        help=f"a {REQUEST} the dev must decide whether to act on at all: {TRIAGE_LABEL} in place of {READY_LABEL}",
    )
    parser.add_argument(
        "--allow-unknown", action="store_true", help="accept a theme or principle this checkout does not know"
    )
    parser.add_argument("--dry-run", action="store_true", help="print the body that would be filed and file nothing")
    _repo_option(parser)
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
    if arguments.parent is not None and arguments.kind in OWN_ISSUE_KINDS:
        faults.append(f"a {arguments.kind} has no parent; drop --parent")
    if arguments.triage and arguments.kind != REQUEST:
        faults.append(f"--triage is for a {REQUEST}")
    if any(KIND_LINE.match(line) or TOUCHES_LINE.match(line) for line in _machine_lines(prose)):
        faults.append("the body already carries a Calibration or Touches line; the command writes both")
    if not prose.strip():
        faults.append("the body is empty")
    if not arguments.allow_unknown:
        faults += [f"{fault} (--allow-unknown files it anyway)" for fault in unknown_values(touches, known)]
    return faults


def _record_line(now: datetime) -> str:
    return f"{RECORD_MARKER} updated={now.strftime('%Y-%m-%dT%H:%M:%SZ')} -->"


def file_main(argv: list[str], run: Runner, root_dir: Path = ROOT, now: datetime | None = None) -> int:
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

    picked_up = arguments.kind == REQUEST and arguments.parent is not None

    def body_for(number: str | None) -> str:
        parts = [prose.rstrip()]
        if arguments.kind in OWN_ISSUE_KINDS:
            parts.insert(0, _record_line(now or datetime.now(UTC)))
        if picked_up and number is not None:
            parts.append(SURVEY_TAIL.format(number=number))
        return "\n\n".join(parts) + f"\n\nCalibration: {arguments.kind}\nTouches: {_touches_text(touches)}\n"

    if arguments.dry_run:
        print(body_for("<number>"), end="")
        return EXIT_OK
    labels = [LABEL]
    if arguments.kind in OWN_ISSUE_KINDS:
        labels.append(IN_REVIEW_LABEL)
    elif arguments.kind == STRUCTURAL_FINDING or (
        arguments.kind == REQUEST and (arguments.triage or arguments.touches_unknown)
    ):
        labels.append(TRIAGE_LABEL)
    elif arguments.kind == REQUEST:
        labels.append(READY_LABEL)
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
        if picked_up:
            run(["api", "-X", "PATCH", _api(repo, f"issues/{number}"), "-f", f"body={body_for(str(number))}"])
        if arguments.parent is not None:
            record = json.loads(run(["api", _api(repo, f"issues/{number}")]))
            sub_issues = _api(repo, f"issues/{arguments.parent}/sub_issues")
            run(["api", "-X", "POST", sub_issues, "-F", f"sub_issue_id={record['id']}"])
    except (RuntimeError, ValueError) as error:
        print(f"calibration_registry: filed {url}, but linking it failed: {error}", file=sys.stderr)
        return EXIT_GH_FAILED
    return EXIT_OK


def build_record_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="calibration_registry.py record",
        description="Write a review's record on the item it works: the body of a review or a survey, keeping its two "
        "lines, or one comment of its own on any other item. --take starts the review, --end ends it.",
    )
    parser.add_argument("number", type=int, metavar="NUMBER", help="the item in review")
    parser.add_argument("--body-file", required=True, metavar="PATH", help="the whole record, as prose; - is stdin")
    moment = parser.add_mutually_exclusive_group()
    moment.add_argument(
        "--take",
        action="store_true",
        help=f"start the review: label the item {IN_REVIEW_LABEL}, drop its triage labels and its ended waits",
    )
    moment.add_argument("--end", action="store_true", help=f"end the review: the item is no longer {IN_REVIEW_LABEL}")
    parser.add_argument("--dry-run", action="store_true", help="print the record that would be written; write nothing")
    _repo_option(parser)
    return parser


def _record_comment(run: Runner, repo: str | None, number: int) -> str | None:
    mine = f'.[] | select(.body | startswith("{RECORD_MARKER}")) | .id'
    found = run(["api", "--paginate", _api(repo, f"issues/{number}/comments"), "--jq", mine]).split()
    return found[0] if found else None


def record_main(argv: list[str], run: Runner, now: datetime | None = None) -> int:
    arguments = build_record_parser().parse_args(argv)
    prose = sys.stdin.read() if arguments.body_file == "-" else Path(arguments.body_file).read_text(encoding="utf-8")
    repo, number = arguments.repo, arguments.number
    issue = _api(repo, f"issues/{number}")
    try:
        record = json.loads(run(["api", issue]))
    except (RuntimeError, json.JSONDecodeError) as error:
        print(f"calibration_registry: {error}", file=sys.stderr)
        return EXIT_GH_FAILED
    body = str(record.get("body") or "")
    labels = {str(label["name"]) for label in record.get("labels", [])}
    kind = parse_body(body)[0]
    faults: list[str] = []
    if LABEL not in labels:
        faults.append(f"#{number} is not a registry member")
    if arguments.take and IN_REVIEW_LABEL in labels:
        faults.append(f"#{number} is already {IN_REVIEW_LABEL}; to go on with that review, record without --take")
    if any(KIND_LINE.match(line) or TOUCHES_LINE.match(line) for line in _machine_lines(prose)):
        faults.append("the record carries a Calibration or Touches line; the item's own are kept as they are")
    if not prose.strip():
        faults.append("the record is empty")
    kind_line, touches_line = own_lines(body)
    if kind in OWN_ISSUE_KINDS and (kind_line is None or touches_line is None):
        faults.append(f"#{number} has lost a line; restore it first with `check {number} --apply`")
    if faults:
        for fault in faults:
            print(f"calibration_registry: {fault}", file=sys.stderr)
        return EXIT_INVALID

    text = f"{_record_line(now or datetime.now(UTC))}\n\n{prose.strip()}\n"
    if kind in OWN_ISSUE_KINDS:
        text = f"{text}\n{kind_line}\n{touches_line}\n"
    if arguments.dry_run:
        print(text, end="")
        return EXIT_OK
    try:
        if kind in OWN_ISSUE_KINDS:
            run(["api", "-X", "PATCH", issue, "-f", f"body={text}"])
        elif comment := _record_comment(run, repo, number):
            run(["api", "-X", "PATCH", _api(repo, f"issues/comments/{comment}"), "-f", f"body={text}"])
        else:
            run(["api", "-X", "POST", f"{issue}/comments", "-f", f"body={text}"])
        if arguments.take:
            run(["api", "-X", "POST", f"{issue}/labels", "-f", f"labels[]={IN_REVIEW_LABEL}"])
            for label in sorted(labels & {TRIAGE_LABEL, READY_LABEL}):
                run(["api", "-X", "DELETE", f"{issue}/labels/{label}"])
            blockers = json.loads(run(["api", f"{issue}/dependencies/blocked_by"]) or "[]")
            for blocker in blockers:
                if str(blocker.get("state")).lower() != "open":
                    run(["api", "-X", "DELETE", f"{issue}/dependencies/blocked_by/{blocker['id']}"])
        if arguments.end and IN_REVIEW_LABEL in labels:
            run(["api", "-X", "DELETE", f"{issue}/labels/{IN_REVIEW_LABEL}"])
    except (RuntimeError, json.JSONDecodeError) as error:
        print(f"calibration_registry: {error}", file=sys.stderr)
        return EXIT_GH_FAILED
    print(record.get("html_url") or f"#{number}")
    return EXIT_OK


def build_wait_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="calibration_registry.py wait",
        description="Mark an item blocked by the issue it cannot go on without, or with --remove take the mark off.",
    )
    parser.add_argument("number", type=int, metavar="NUMBER", help="the item that waits")
    parser.add_argument("--on", required=True, type=int, metavar="NUMBER", help="the issue it waits on")
    parser.add_argument("--remove", action="store_true", help="the item no longer waits on it")
    _repo_option(parser)
    return parser


def wait_main(argv: list[str], run: Runner) -> int:
    arguments = build_wait_parser().parse_args(argv)
    repo = arguments.repo
    blocked_by = _api(repo, f"issues/{arguments.number}/dependencies/blocked_by")
    try:
        blocker = json.loads(run(["api", _api(repo, f"issues/{arguments.on}")]))
        if arguments.remove:
            run(["api", "-X", "DELETE", f"{blocked_by}/{blocker['id']}"])
        else:
            run(["api", "-X", "POST", blocked_by, "-F", f"issue_id={blocker['id']}"])
    except (RuntimeError, json.JSONDecodeError, KeyError) as error:
        print(f"calibration_registry: {error}", file=sys.stderr)
        return EXIT_GH_FAILED
    verb = "no longer waits" if arguments.remove else "waits"
    print(f"#{arguments.number} {verb} on #{arguments.on}")
    return EXIT_OK


def build_dashboard_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="calibration_registry.py dashboard",
        description=f'Write the unfiltered status into the body of the issue titled "{PARENT_TITLE}", between its '
        "markers; nothing is written when it has not changed.",
    )
    parser.add_argument("--dry-run", action="store_true", help="print the dashboard; write nothing")
    _repo_option(parser)
    return parser


def dashboard_main(argv: list[str], run: Runner, now: datetime | None = None) -> int:
    arguments = build_dashboard_parser().parse_args(argv)
    now = now or datetime.now(UTC)
    try:
        repo = resolve_repo(run, arguments.repo)
        members, root = fetch(run, repo)
        status = build_status(members, root=root, now=now, cutoff=now - timedelta(days=DEFAULT_SINCE_DAYS), filters={})
        dashboard = render_markdown(status)
        if arguments.dry_run:
            print(dashboard)
            return EXIT_OK
        if root is None:
            print(f'calibration_registry: no open issue titled "{PARENT_TITLE}"', file=sys.stderr)
            return EXIT_INVALID
        issue = _api(repo, f"issues/{root}")
        body = str(json.loads(run(["api", issue])).get("body") or "")
        updated = with_dashboard(body, dashboard)
        if updated == body:
            print(f"#{root}: unchanged")
            return EXIT_OK
        run(["api", "-X", "PATCH", issue, "-f", f"body={updated}"])
    except (RuntimeError, json.JSONDecodeError) as error:
        print(f"calibration_registry: {error}", file=sys.stderr)
        return EXIT_GH_FAILED
    print(f"#{root}: updated")
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read the calibration registry's status: the `calibration` issues and PRs in the sections of "
        "their state, and what needs attention.",
        epilog="More commands take their own options: `file`, `record`, `wait`, `check` and `dashboard`, each with "
        "--help.",
    )
    parser.add_argument(
        "--since",
        type=int,
        default=DEFAULT_SINCE_DAYS,
        metavar="DAYS",
        help=f"also list items closed within this many days (default {DEFAULT_SINCE_DAYS})",
    )
    _touches_options(parser, "keep items whose Touches {group} include this; repeatable or comma-separated")
    parser.add_argument("--json", action="store_true", help="print JSON for agents in place of text")
    _repo_option(parser)
    return parser


def main(argv: list[str] | None = None, run: Runner = gh_runner, now: datetime | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    commands: dict[str, Callable[[list[str]], int]] = {
        "file": lambda rest: file_main(rest, run, now=now),
        "check": lambda rest: check_main(rest, run),
        "record": lambda rest: record_main(rest, run, now=now),
        "wait": lambda rest: wait_main(rest, run),
        "dashboard": lambda rest: dashboard_main(rest, run, now=now),
    }
    if argv[:1] and argv[0] in commands:
        return commands[argv[0]](argv[1:])
    arguments = build_parser().parse_args(argv)
    filters = normalize_filters({group: getattr(arguments, group) for group in GROUPS})
    now = now or datetime.now(UTC)
    try:
        members, root = fetch(run, resolve_repo(run, arguments.repo))
    except (RuntimeError, json.JSONDecodeError) as error:
        print(f"calibration_registry: {error}", file=sys.stderr)
        return EXIT_GH_FAILED
    status = build_status(members, root=root, now=now, cutoff=now - timedelta(days=arguments.since), filters=filters)
    if arguments.json:
        print(json.dumps(status.to_json(), indent=2))
    else:
        print(render_text(status), end="")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
