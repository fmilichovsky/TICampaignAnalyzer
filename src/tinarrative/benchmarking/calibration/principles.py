"""What a change to the calibration principles does to the reasons, calibration issues and documentation citing them
(ADR-0024).

``make docs`` prints it when it regenerates the principles; ``main`` writes the pull request comment, which also
proposes what to re-judge next.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Protocol

COMMENT_MARKER: Final = "<!-- principle-changes -->"
TRIGGER_NOTE: Final = "_Triggered because `docs/calibration-principles.md` was edited._"
ONE_BY_ONE_AT_MOST: Final = 3
"""A raised principle with at most this many stale event types proposes ``kind-calibration`` for each; above it, one
calibration request for all of them."""

PROSE_DIRECTORIES: Final = (".agents/skills", "docs", "scripts")
PROSE_FILES: Final = ("CONTEXT.md", "CONTRIBUTING.md", "AGENTS.md", "README.md")
PROSE_EXCLUDED: Final = ("docs/calibration-principles.md", "docs/adr/")
"""The page is the principles' own source; an ADR records history and keeps naming what it named."""


@dataclass(frozen=True)
class PrincipleRecord:
    """One principle as the page or a generated module states it."""

    identifier: str
    title: str
    revision: int
    text_hash: str


@dataclass(frozen=True)
class Citation:
    """A stated reason: what owns it (``kind <type>``, ``novelty <type>``, ``body adjustment <type>`` or
    ``scaling <name>``), its principle, its revision and what applies it."""

    owner: str
    principle: str
    revision: int
    because: str = ""


@dataclass(frozen=True)
class OpenIssue:
    """An open calibration issue or PR and the principles its Touches line names."""

    number: int
    title: str
    in_review: bool
    principles: tuple[str, ...]


@dataclass(frozen=True)
class ProseHit:
    """A line of documentation that still names a removed principle or an old title."""

    path: str
    line: int


@dataclass(frozen=True)
class Raised:
    before: PrincipleRecord
    after: PrincipleRecord
    stale: tuple[str, ...]
    """The owners of the reasons judged under a revision below ``after``'s."""
    issues: tuple[OpenIssue, ...] = ()
    prose: tuple[ProseHit, ...] = ()
    """Lines still naming the old title, when the title changed."""
    scaled: tuple[str, ...] = ()
    """The event types scored on a stale scaling: its request re-judges them with it."""


@dataclass(frozen=True)
class Reworded:
    """A principle whose text or title changed while its revision did not."""

    before: PrincipleRecord
    after: PrincipleRecord
    citing: tuple[Citation, ...] = ()
    prose: tuple[ProseHit, ...] = ()


@dataclass(frozen=True)
class Removed:
    record: PrincipleRecord
    citing: tuple[str, ...]
    """The owners of the reasons still citing it: they no longer resolve."""
    issues: tuple[OpenIssue, ...] = ()
    prose: tuple[ProseHit, ...] = ()


@dataclass(frozen=True)
class NextStep:
    """What a raised principle asks to re-judge: kinds one by one, or one request; and the issues standing on it."""

    principle: PrincipleRecord
    one_by_one: tuple[str, ...]
    """Event types for ``kind-calibration``, each on its own."""
    request_types: tuple[str, ...]
    request_scalings: tuple[str, ...]
    issues: tuple[OpenIssue, ...]

    @property
    def request(self) -> bool:
        return bool(self.request_types or self.request_scalings)


@dataclass(frozen=True)
class PrincipleChanges:
    raised: tuple[Raised, ...]
    reworded: tuple[Reworded, ...]
    added: tuple[PrincipleRecord, ...]
    removed: tuple[Removed, ...]
    issues_read: bool = True
    """``False`` when the calibration issues could not be read; no issue is then listed."""

    @property
    def empty(self) -> bool:
        return not (self.raised or self.reworded or self.added or self.removed)

    @property
    def next_steps(self) -> tuple[NextStep, ...]:
        return tuple(step for step in (self._next_step(change) for change in self.raised) if step is not None)

    def _next_step(self, change: Raised) -> NextStep | None:
        if not change.stale and not change.issues:
            return None
        types = sorted(
            {owner.split(" ", 1)[1] for owner in change.stale if not owner.startswith("scaling ")} | set(change.scaled)
        )
        scalings = sorted(owner.split(" ", 1)[1] for owner in change.stale if owner.startswith("scaling "))
        if scalings or len(types) > ONE_BY_ONE_AT_MOST:
            return NextStep(change.after, (), tuple(types), tuple(scalings), change.issues)
        return NextStep(change.after, tuple(types), (), (), change.issues)


class _Member(Protocol):
    identifier: str
    title: str
    revision: int
    text_hash: str


def records_of(principles: Iterable[_Member]) -> dict[str, PrincipleRecord]:
    """The records of a generated ``Principle`` enum, by identifier."""
    return {
        member.identifier: PrincipleRecord(member.identifier, member.title, member.revision, member.text_hash)
        for member in principles
    }


def load_records(path: Path) -> dict[str, PrincipleRecord]:
    """The records of the generated module at ``path``, imported apart from this package; none when it is missing."""
    if not path.is_file():
        return {}
    spec = importlib.util.spec_from_file_location("_principles_at_path", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return records_of(module.Principle)


def citations() -> list[Citation]:
    """Every stated reason of the code's kinds, their novelties and body adjustments, and the scalings."""
    from tinarrative.kinds.registry import KINDS
    from tinarrative.model.kinds import Reason
    from tinarrative.narrative.scalings import SCALINGS

    owned = [(f"kind {event_type}", kind.reason) for event_type, kind in KINDS.items()]
    owned += [(f"novelty {event_type}", kind.novelty.reason) for event_type, kind in KINDS.items() if kind.novelty]
    owned += [
        (f"body adjustment {event_type}", kind.body_adjustment.reason)
        for event_type, kind in KINDS.items()
        if kind.body_adjustment
    ]
    owned += [(f"scaling {scaling.value}", spec.reason) for scaling, spec in SCALINGS.items()]
    return [
        Citation(owner, reason.principle.identifier, reason.revision, reason.because)
        for owner, reason in owned
        if isinstance(reason, Reason)
    ]


def scaling_kinds() -> dict[str, tuple[str, ...]]:
    """The event types scored on each scaling, by the scaling's name."""
    from tinarrative.kinds.registry import KINDS

    kinds: dict[str, list[str]] = {}
    for event_type, kind in KINDS.items():
        if kind.scaling is not None:
            kinds.setdefault(kind.scaling.value, []).append(event_type)
    return {scaling: tuple(sorted(types)) for scaling, types in kinds.items()}


def open_issues(status: Mapping[str, Any]) -> list[OpenIssue]:
    """The open members of a ``calibration_registry.py --json`` status that name a principle on their Touches line."""
    entries: list[Mapping[str, Any]] = []
    for key, value in status.items():
        if key == "attention" and isinstance(value, Mapping):
            entries += [entry for section in value.values() for entry in section]
        elif isinstance(value, list):
            entries += value
    found: dict[int, OpenIssue] = {}
    for entry in entries:
        principles = tuple((entry.get("touches") or {}).get("principles") or ())
        if entry.get("state") != "open" or not principles or entry["number"] in found:
            continue
        found[entry["number"]] = OpenIssue(
            entry["number"], entry["title"], "in-review" in (entry.get("labels") or ()), principles
        )
    return sorted(found.values(), key=lambda issue: issue.number)


def read_issues(path: Path | None) -> list[OpenIssue] | None:
    """The open issues of the status JSON at ``path``; ``None`` when there is none or it cannot be read."""
    if path is None or not path.is_file():
        return None
    try:
        return open_issues(json.loads(path.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError):
        return None


def documents(root: Path) -> dict[str, str]:
    """The documentation the prose scan reads, by path relative to ``root``."""
    paths = [root / name for name in PROSE_FILES if (root / name).is_file()]
    for directory in PROSE_DIRECTORIES:
        if (root / directory).is_dir():
            paths += sorted((root / directory).rglob("*.md"))
    texts = {}
    for path in paths:
        relative = path.relative_to(root).as_posix()
        if not any(relative == excluded or relative.startswith(excluded) for excluded in PROSE_EXCLUDED):
            texts[relative] = path.read_text(encoding="utf-8")
    return texts


def _prose(
    docs: Mapping[str, str], *, identifiers: Sequence[str] = (), titles: Sequence[str] = ()
) -> tuple[ProseHit, ...]:
    patterns = [re.compile(rf"(?<![a-z0-9-]){re.escape(name)}(?![a-z0-9-])") for name in identifiers]
    patterns += [re.compile(rf"\b{re.escape(title)}\b", re.IGNORECASE) for title in titles]
    if not patterns:
        return ()
    return tuple(
        ProseHit(path, number)
        for path, text in sorted(docs.items())
        for number, line in enumerate(text.splitlines(), start=1)
        if any(pattern.search(line) for pattern in patterns)
    )


def compare(
    before: Mapping[str, PrincipleRecord],
    after: Mapping[str, PrincipleRecord],
    cited: Sequence[Citation],
    *,
    issues: Sequence[OpenIssue] | None = (),
    docs: Mapping[str, str] | None = None,
    kinds_of_scaling: Mapping[str, Sequence[str]] | None = None,
) -> PrincipleChanges:
    """How ``after`` differs from ``before``, with the citations, open issues (``None`` when unread) and lines of
    ``docs`` each change affects. ``kinds_of_scaling`` adds the kinds scored on a stale scaling to its request."""
    docs = docs or {}
    kinds_of_scaling = kinds_of_scaling or {}

    def citing(identifier: str, below: int | None = None) -> list[Citation]:
        return sorted(
            (
                citation
                for citation in cited
                if citation.principle == identifier and (below is None or citation.revision < below)
            ),
            key=lambda citation: citation.owner,
        )

    def owners(identifier: str, below: int | None = None) -> tuple[str, ...]:
        return tuple(citation.owner for citation in citing(identifier, below))

    def standing(identifier: str) -> tuple[OpenIssue, ...]:
        return tuple(issue for issue in issues or () if identifier in issue.principles)

    def old_title(old: PrincipleRecord, new: PrincipleRecord) -> tuple[str, ...]:
        return (old.title,) if old.title.casefold() != new.title.casefold() else ()

    raised, reworded = [], []
    for identifier, new in after.items():
        old = before.get(identifier)
        if old is None:
            continue
        if new.revision > old.revision:
            stale = owners(identifier, below=new.revision)
            scalings = [owner.split(" ", 1)[1] for owner in stale if owner.startswith("scaling ")]
            scaled = sorted({kind for scaling in scalings for kind in kinds_of_scaling.get(scaling, ())})
            raised.append(
                Raised(old, new, stale, standing(identifier), _prose(docs, titles=old_title(old, new)), tuple(scaled))
            )
        elif new.text_hash != old.text_hash or new.title != old.title:
            reworded.append(Reworded(old, new, tuple(citing(identifier)), _prose(docs, titles=old_title(old, new))))
    return PrincipleChanges(
        raised=tuple(raised),
        reworded=tuple(reworded),
        added=tuple(record for identifier, record in after.items() if identifier not in before),
        removed=tuple(
            Removed(
                record,
                owners(identifier),
                standing(identifier),
                _prose(docs, identifiers=(identifier,), titles=(record.title,)),
            )
            for identifier, record in before.items()
            if identifier not in after
        ),
        issues_read=issues is not None,
    )


def render_lines(changes: PrincipleChanges) -> list[str]:
    """One line per change, for ``make docs``."""
    lines = [
        f"principle {change.after.identifier} rose r{change.before.revision}→r{change.after.revision}; "
        f"stale: {', '.join(change.stale) or 'nothing'}"
        for change in changes.raised
    ]
    lines += [
        f"principle {change.after.identifier} changed its text at r{change.after.revision}; raise its revision if a "
        "reason judged under the old text could now be wrong"
        for change in changes.reworded
    ]
    lines += [f"principle {record.identifier} added at r{record.revision}" for record in changes.added]
    lines += [
        f"principle {change.record.identifier} removed; still cited by: {', '.join(change.citing) or 'nothing'}"
        for change in changes.removed
    ]
    return lines


def _title(record: PrincipleRecord) -> str:
    return f"**{record.title}** (`{record.identifier}`)"


def _issue(issue: OpenIssue) -> str:
    return f"#{issue.number} {issue.title}" + (" (in review)" if issue.in_review else "")


def _group(label: str, items: Sequence[str], none: str | None = None) -> list[str]:
    """A sub-bullet ``label`` with its items nested under it; ``none`` in place of them when there are none, or no
    sub-bullet at all when ``none`` is ``None``."""
    if not items:
        return [] if none is None else [f"  - {label}: {none}"]
    return [f"  - {label}:", *(f"    - {item}" for item in items)]


def _issues(changes: PrincipleChanges, issues: Sequence[OpenIssue]) -> list[str]:
    if not changes.issues_read:
        return ["  - Open calibration issues: could not be read"]
    return _group("Open calibration issues", [_issue(issue) for issue in issues], "none")


def _prose_lines(label: str, hits: Sequence[ProseHit]) -> list[str]:
    return _group(label, [f"`{hit.path}:{hit.line}`" for hit in hits])


def _next(step: NextStep) -> list[str]:
    revision = f"r{step.principle.revision}"
    lines = [f"- {_title(step.principle)} {revision}:"]
    lines += [f"  - `kind-calibration {event_type}`: its stale-reason branch" for event_type in step.one_by_one]
    if step.request:
        command = (
            "python scripts/calibration_registry.py file --kind request "
            f'--title "Re-judge the reasons on {step.principle.title} {revision}" --body-file body.md '
            f"--principle {step.principle.identifier}"
        )
        if step.request_types:
            command += f" --type {','.join(step.request_types)}"
        if step.request_scalings:
            command += f" --scaling {','.join(step.request_scalings)}"
        lines.append(f"  - File the stale reasons as one request, then `calibration-review` it: `{command}`")
    for issue in step.issues:
        if issue.in_review:
            lines.append(f"  - #{issue.number} is in review: its record may need re-reading under {revision}")
        else:
            lines.append(f"  - Re-read #{issue.number} under {revision} before it is reviewed")
    return lines


def render_comment(changes: PrincipleChanges, *, base: str, head: str) -> str:
    """The pull request comment: every change, what each one touches and what to re-judge next; it starts with the
    marker."""
    lines = [COMMENT_MARKER, "## Calibration principles", "", TRIGGER_NOTE, "", f"Comparing {base} with {head}.", ""]
    if changes.empty:
        lines.append("No principle changed its revision, text or presence.")
    if changes.raised:
        lines += ["### Revision raised", ""]
        for change in changes.raised:
            lines.append(f"- {_title(change.after)} r{change.before.revision} → r{change.after.revision}")
            lines += _group("Stale", change.stale, "no reason cites an earlier revision")
            lines += _issues(changes, change.issues)
            lines += _prose_lines(f"Old title “{change.before.title}” still in", change.prose)
        lines.append("")
    if changes.reworded:
        lines += ["### Text changed, revision kept", ""]
        for reworded in changes.reworded:
            lines.append(
                f"- {_title(reworded.after)} r{reworded.after.revision}: raise the revision if a reason judged under "
                "the old text could now be wrong"
            )
            lines += _group(
                "Cited by", [f"{citation.owner}: {citation.because}" for citation in reworded.citing], "no reason"
            )
            lines += _prose_lines(f"Old title “{reworded.before.title}” still in", reworded.prose)
        lines.append("")
    if changes.added:
        lines += ["### Added", ""]
        lines += [f"- {_title(record)} r{record.revision}" for record in changes.added]
        lines.append("")
    if changes.removed:
        lines += ["### Removed", ""]
        for gone in changes.removed:
            lines.append(f"- {_title(gone.record)}")
            lines += _group("Still cited by", gone.citing, "nothing")
            lines += _issues(changes, gone.issues)
            lines += _prose_lines("Still named in", gone.prose)
        lines.append("")
    if not changes.empty:
        lines += ["### Next", ""]
        steps = changes.next_steps
        if steps:
            for step in steps:
                lines += _next(step)
        else:
            lines.append("Nothing to re-judge.")
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tinarrative.benchmarking.calibration.principles",
        description="Compare a base revision's generated principles with this package's and write the comment.",
    )
    parser.add_argument("--base", type=Path, required=True, help="The base revision's generated principles module.")
    parser.add_argument("--base-label", default="base", help="How the comment names the base revision.")
    parser.add_argument("--head-label", default="head", help="How the comment names this revision.")
    parser.add_argument(
        "--issues",
        type=Path,
        help="The `calibration_registry.py --json` status; when missing or unreadable, the comment says so.",
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="The checkout whose documentation is scanned.")
    parser.add_argument("--out", type=Path, required=True, help="Where to write the comment.")
    args = parser.parse_args(argv)
    from tinarrative.model.principles import Principle

    changes = compare(
        load_records(args.base),
        records_of(Principle),
        citations(),
        issues=read_issues(args.issues),
        docs=documents(args.root),
        kinds_of_scaling=scaling_kinds(),
    )
    args.out.write_text(render_comment(changes, base=args.base_label, head=args.head_label), encoding="utf-8")
    for line in render_lines(changes):
        print(line, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
