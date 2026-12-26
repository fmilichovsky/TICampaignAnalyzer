"""Measure and compare the narrator package sizes produced from benchmark samples."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO, cast

from ..narrator.chapters import COST_PARTS, cost_parts
from ..rendering import cost_chart
from ..rendering.listing import EVENTS_CONSTITUENTS, EVENTS_MIN_SIGNIFICANCE
from .declared_kinds import DECLARED_KINDS, read_declared_kinds
from .manifest import MANIFEST, decompress_samples, sample_files, sha256_file

TOOL_VERSION = 1
MAX_DEPTH = 4
"""Members are broken down to this many keys below the package, ``saves[].situation.nations[].allies`` being four."""
MAX_KEYS = 30
"""A mapping with more keys than this is keyed by ID rather than by member name, and is not broken down."""
STDERR_TAIL = 1_000
OVER_BUDGET = re.compile(r"needs about (\d+) input tokens")
BUDGET = re.compile(r"max_input_tokens (\d+)")
MARKER = "<!-- package-metrics -->"
IDENTICAL = "**The packages of both sides are identical.**"
CHAPTERS_DIFFER = "**The packages of both sides are identical, but the chapters planned from them differ.**"
COMPARE_PAGE = "report.html"
"""The cost chart page ``compare`` writes beside its report."""
COMMENT_LIMIT = 65_536
"""GitHub's limit on the characters of a comment body."""
HIGHLIGHTS = 25
MEMBER_FLOOR = 1.0
"""Breakdown tables list the members holding at least this share of the package (per cent), and every changed one."""
CHART_RUN = "default"
"""The ``narrate`` run whose interval costs and planned chapters the report charts."""
BREAKDOWN_ROOM = 600
"""The characters the charts leave for the breakdowns' heading and the note that the rest did not fit."""
DATED_INTERVALS = 12
"""The most intervals an interval chart labels by date."""
HEAD_COLOUR = "#4493f8"
BASE_COLOUR = "#e16f24"
BUDGET_COLOUR = "#8b949e"
"""The trend's line colours: mid tones that keep their contrast on GitHub's light and dark themes alike."""


def compact(value: Any) -> int:
    """The characters of ``value`` as JSON in a request: compact separators, no ASCII escaping."""
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def breakdown(document: Mapping[str, Any]) -> dict[str, int]:
    """The compact characters of every member path of ``document``, key included, summed over list elements.

    A path names list elements with ``[]``: ``saves[].situation`` is the situation of every save together. The
    members of one mapping add up to the mapping but for its braces and commas.
    """
    sizes: dict[str, int] = {}

    def walk(value: Any, path: str, depth: int) -> None:
        if isinstance(value, list):
            for item in value:
                walk(item, f"{path}[]", depth)
        elif isinstance(value, dict) and depth < MAX_DEPTH and (depth == 0 or len(value) <= MAX_KEYS):
            for key, member in value.items():
                child = f"{path}.{key}" if path else str(key)
                sizes[child] = sizes.get(child, 0) + compact(key) + 1 + compact(member)
                walk(member, child, depth + 1)

    walk(document, "", 0)
    return sizes


def package_counts(package: Mapping[str, Any]) -> dict[str, int]:
    """How many entries the package lists, by kind; the narrative also by significance."""
    narrative = package.get("narrative") or []
    intervals = package.get("intervals") or []
    counts = {
        "narrative": len(narrative),
        "intervals": len(intervals),
        "interval_events": sum(len(interval.get("events") or []) for interval in intervals),
        "interval_inferred": sum(len(interval.get("inferred") or []) for interval in intervals),
        "glossary": len(package.get("glossary") or []),
        "saves": len(package.get("saves") or []),
    }
    for event in narrative:
        key = f"narrative.{event.get('significance')}"
        counts[key] = counts.get(key, 0) + 1
    return counts


def request_package(content: str) -> tuple[str, dict[str, Any]]:
    """The JSON body of a request's user message and the package it holds, as ``request.chapter_package`` reads it."""
    _, fence, rest = content.partition("```json\n")
    body, closing, _ = rest.rpartition("\n```")
    if not fence or not closing:
        raise ValueError("the request carries no narrator package")
    package = json.loads(body)
    if not isinstance(package, dict):
        raise ValueError("the request carries no narrator package")
    return body, package


# Measuring


def load_matrix(path: Path) -> dict[str, list[dict[str, Any]]]:
    """The ``events`` and ``narrate`` runs of a matrix file; raises ``ValueError`` on a malformed one."""
    matrix = tomllib.loads(path.read_text(encoding="utf-8"))
    runs: dict[str, list[dict[str, Any]]] = {"events": matrix.get("events", []), "narrate": matrix.get("narrate", [])}
    for kind, entries in runs.items():
        ids = [entry.get("id") for entry in entries]
        if len(set(ids)) != len(ids) or not all(isinstance(run_id, str) and run_id for run_id in ids):
            raise ValueError(f"{kind}: every run needs a unique id")
        for entry in entries:
            args = entry.get("args", [])
            if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
                raise ValueError(f"{kind}.{entry['id']}: args must be a list of strings")
    known = {entry["id"] for entry in runs["events"]}
    for entry in runs["narrate"]:
        if entry.get("package") not in known:
            raise ValueError(f"narrate.{entry['id']}: package must name an events run")
    if not runs["events"]:
        raise ValueError("the matrix lists no events runs")
    return runs


def run_command(command: Sequence[str]) -> subprocess.CompletedProcess[str]:
    """Run a tinarrative command with no settings file from the environment."""
    environment = {key: value for key, value in os.environ.items() if key != "TINARRATIVE_CONFIG"}
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", env=environment, check=False)


Timed = tuple[subprocess.CompletedProcess[str], float]


def _timed_run(command: Sequence[str]) -> Timed:
    """``run_command``, and the seconds the command took."""
    started = time.perf_counter()
    completed = run_command(command)
    return completed, time.perf_counter() - started


def _events_help(cli: Sequence[str]) -> str:
    """The ``events --help`` of the revision measured, which tells the options it takes."""
    return run_command([*cli, "events", "--help"]).stdout


OUTPUT_OPTION = "--output MIN_SIGNIFICANCE"
"""``events --help`` shows this when the revision writes several reports from one analysis."""
CUT_DEFAULTS = {"--min-significance": EVENTS_MIN_SIGNIFICANCE.value, "--constituents": EVENTS_CONSTITUENTS}
"""The ``events`` options ``--output`` sets per report, and their defaults. They are the defaults of this checkout; a
revision measured with ``--python`` has ``--output`` only from the release that brought it, whose defaults these are."""


@dataclass(frozen=True)
class EventsGroup:
    """Matrix entries measured by one ``events`` process: the args they share, and each entry's id and cut.

    A per-entry process has one output, a cut of ``None``, and the entry's own args; it prints its package.
    """

    args: tuple[str, ...]
    outputs: tuple[tuple[str, str | None, str | None], ...]

    @property
    def ids(self) -> list[str]:
        return [run_id for run_id, _, _ in self.outputs]

    @property
    def name(self) -> str:
        """The group's name in the log: its entries' ids."""
        return ", ".join(self.ids)

    def command(self, cli: Sequence[str], saves: Path, packages: Path) -> list[str]:
        """The ``events`` command, ``--jobs`` and ``--config`` aside; a grouped one writes each package itself."""
        outputs = [
            part
            for run_id, minimum, constituents in self.outputs
            if minimum is not None
            for part in ("--output", f"{minimum}:{constituents}:{packages / f'{run_id}.json'}")
        ]
        return [*cli, "events", str(saves), *self.args, *outputs]


def group_events(entries: Sequence[Mapping[str, Any]]) -> list[EventsGroup]:
    """The ``events`` entries grouped by their args without ``--min-significance`` and ``--constituents``, in matrix
    order; each entry is cut as its args say, or as ``events`` does by default."""
    groups: dict[tuple[str, ...], list[tuple[str, str | None, str | None]]] = {}
    for entry in entries:
        shared: list[str] = []
        cut = dict(CUT_DEFAULTS)
        args = list(entry.get("args", []))
        while args:
            arg = args.pop(0)
            option, equals, value = arg.partition("=")
            if option in CUT_DEFAULTS and equals:
                cut[option] = value
            elif arg in CUT_DEFAULTS and args:
                cut[arg] = args.pop(0)
            else:
                shared.append(arg)
        groups.setdefault(tuple(shared), []).append((entry["id"], cut["--min-significance"], cut["--constituents"]))
    return [EventsGroup(args, tuple(outputs)) for args, outputs in groups.items()]


def events_jobs(jobs: int, processes: int) -> int:
    """The workers of each grouped ``events`` process when ``processes`` of them share ``jobs`` CPUs."""
    return max(1, jobs // processes)


def _failure(completed: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    error = completed.stderr.strip()[-STDERR_TAIL:]
    failure: dict[str, Any] = {"exit": completed.returncode, "error": error}
    if (match := OVER_BUDGET.search(error)) is not None:
        failure["needs_tokens"] = int(match.group(1))
        if (budget := BUDGET.search(error)) is not None:
            failure["max_input_tokens"] = int(budget.group(1))
    return failure


def run_failure(completed: subprocess.CompletedProcess[str]) -> str:
    """Why a command failed, in one line: the budget it needed, or the last line it wrote to stderr."""
    failure = _failure(completed)
    if "needs_tokens" in failure:
        return _failed(failure)
    lines = failure["error"].splitlines()
    return lines[-1] if lines else _failed(failure)


def _tree(groups: Sequence[tuple[str, Sequence[tuple[str, str]]]]) -> list[str]:
    """The lines of a two-level tree: each group's label above its ``(name, note)`` rows, names padded to one width
    within the group."""
    lines = []
    for index, (label, rows) in enumerate(groups):
        last = index == len(groups) - 1
        width = max((len(name) for name, _ in rows), default=0)
        lines.append(f"{'└─' if last else '├─'} {label}")
        for row, (name, note) in enumerate(rows):
            branch = "└─" if row == len(rows) - 1 else "├─"
            lines.append(f"{'   ' if last else '│  '}{branch} {name.ljust(width)}  {note}")
    return lines


def measure_package(text: str, chars_per_token: float) -> dict[str, Any]:
    """The metrics of one narrator package, given as the text ``events`` wrote."""
    package = json.loads(text)
    chars = compact(package)
    return {
        "bytes": len(text.encode("utf-8")),
        "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "chars": chars,
        "est_tokens": math.ceil(chars / chars_per_token),
        "counts": package_counts(package),
        "members": breakdown(package),
    }


def interval_costs(directory: Path) -> list[dict[str, Any]] | None:
    """The minimum interval costs of a ``narrate --output`` directory, ``None`` when the revision wrote none."""
    path = directory / "costs.json"
    if not path.is_file():
        return None
    costs = json.loads(path.read_text(encoding="utf-8"))
    return [{key: cost[key] for key in ("key", "date", "total", "parts")} for cost in costs["intervals"]]


def measure_narration(directory: Path, planned: Mapping[str, Any]) -> dict[str, Any]:
    """The metrics of a ``narrate --output`` directory: the plan, the characters of its requests and the parts of
    each, placed among the intervals of the ``planned`` package by its narrative entries."""
    plan = json.loads((directory / "plan.json").read_text(encoding="utf-8"))
    chapters = plan["chapters"]
    keys = [interval["key"] for interval in planned.get("intervals") or ()]
    position_of = {key: position for position, key in enumerate(keys)}
    entries = {event["id"]: event for event in planned.get("narrative") or ()}
    chars_per_token = plan["settings"]["chars_per_token"]
    totals = {"system": 0, "block": 0, "package": 0}
    members: dict[str, int] = {}
    per_chapter = []
    for chapter, path in zip(chapters, sorted((directory / "requests").glob("*.json")), strict=True):
        request = json.loads(path.read_text(encoding="utf-8"))
        content = request["messages"][0]["content"]
        body, package = request_package(content)
        totals["system"] += len(request["system"])
        totals["block"] += len(content) - len(body)
        totals["package"] += len(body)
        for member, size in breakdown(package).items():
            members[member] = members.get(member, 0) + size
        places = [position_of[interval["key"]] for interval in package.get("intervals") or ()]
        parts = (
            cost_parts(
                package,
                request,
                position_of,
                min(places),
                max(places),
                chars_per_token,
                entries=entries,
            )
            if places
            else None
        )
        per_chapter.append(
            {
                **{
                    key: chapter[key]
                    for key in ("index", "part", "narrative_events", "continuing", "recalled", "estimate")
                },
                "parts": parts,
            }
        )
    estimates = [chapter["estimate"] for chapter in chapters]
    return {
        "prompt_version": plan["prompt_version"],
        "settings": plan["settings"],
        "max_input_tokens": plan["settings"]["max_input_tokens"],
        "chapters": len(chapters),
        "estimate_total": sum(estimates),
        "estimate_max": max(estimates, default=0),
        "chars": {**totals, "total": sum(totals.values())},
        "members": members,
        "per_chapter": per_chapter,
    }


def _measure_campaign(
    campaign: str,
    files: Sequence[Path],
    matrix: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    cli: Sequence[str],
    groups: Sequence[EventsGroup],
    workers: Sequence[str] = (),
    config: Path,
    scratch: Path,
    out: Path,
    chars_per_token: float,
    runs: ThreadPoolExecutor,
    on_progress: Callable[[int], None] | None,
) -> tuple[dict[str, Any], list[str]]:
    """Run the matrix against one campaign on ``runs``; its results, in matrix order, and the lines of its log.

    Every ``events`` process, one per group, starts at once, each with ``workers`` (its ``--jobs``), and each
    ``narrate`` run as soon as the package it plans is written.
    """
    started = time.perf_counter()
    saves = scratch / campaign
    saves.mkdir()
    decompress_samples(files, saves)
    decompressed = time.perf_counter() - started
    packages = out / "packages" / campaign
    packages.mkdir(parents=True)
    results: dict[str, dict[str, Any]] = {"events": {}, "narrate": {}}
    seconds: dict[tuple[str, str], float] = {}
    events: dict[Future[Timed], EventsGroup] = {
        runs.submit(_timed_run, [*group.command(cli, saves, packages), *workers, "--config", str(config)]): group
        for group in groups
    }
    narrations: dict[Future[Timed], Mapping[str, Any]] = {}
    for future in as_completed(events):
        group = events[future]
        completed, took = future.result()
        seconds["events", group.name] = took
        planned = [entry for entry in matrix["narrate"] if entry["package"] in group.ids]
        if completed.returncode != 0:
            for run_id in group.ids:
                results["events"][run_id] = _failure(completed)
                (packages / f"{run_id}.json").unlink(missing_ok=True)
            for entry in planned:
                results["narrate"][entry["id"]] = {"exit": None, "error": f"events {entry['package']} failed"}
            if on_progress is not None:
                on_progress(len(group.ids) + len(planned))
            continue
        for run_id, minimum, _ in group.outputs:
            package = packages / f"{run_id}.json"
            if minimum is None:
                package.write_text(completed.stdout, encoding="utf-8", newline="\n")
            results["events"][run_id] = measure_package(package.read_text(encoding="utf-8"), chars_per_token)
        for entry in planned:
            package = packages / f"{entry['package']}.json"
            target = out / "narrate" / campaign / entry["id"]
            command = [*cli, "narrate", "--package", str(package), "--output", str(target)]
            narrations[runs.submit(_timed_run, [*command, *entry.get("args", []), "--config", str(config)])] = entry
        if on_progress is not None:
            on_progress(len(group.ids))
    for future in as_completed(narrations):
        entry = narrations[future]
        completed, seconds["narrate", entry["id"]] = future.result()
        target = out / "narrate" / campaign / entry["id"]
        costs = interval_costs(target)
        if completed.returncode != 0:
            result = {**_failure(completed), "package": entry["package"]}
        else:
            planned_package = json.loads((packages / f"{entry['package']}.json").read_text(encoding="utf-8"))
            result = {"package": entry["package"], **measure_narration(target, planned_package)}
        results["narrate"][entry["id"]] = result if costs is None else {**result, "costs": costs}
        if on_progress is not None:
            on_progress(1)
    shutil.rmtree(saves)

    ordered = {kind: {entry["id"]: results[kind][entry["id"]] for entry in matrix[kind]} for kind in results}

    def row(kind: str, name: str, result: Mapping[str, Any]) -> tuple[str, str]:
        if (kind, name) not in seconds:
            return name, f"skipped: {result['error']}"
        took = f"{seconds[kind, name]:6.1f}s"
        return name, took if _ok(result) else f"{took}  {_failed(result)}"

    header = (
        f"package_metrics: {campaign} · {len(files)} saves · {time.perf_counter() - started:.1f}s "
        f"(decompressing {decompressed:.1f}s)"
    )
    rows = {
        "events": [row("events", group.name, ordered["events"][group.ids[0]]) for group in groups],
        "narrate": [row("narrate", run_id, result) for run_id, result in ordered["narrate"].items()],
    }
    tree = _tree([(kind, rows[kind]) for kind in rows if rows[kind]])
    return ordered, [header, *tree]


def measure(
    *,
    python: str,
    samples: Path,
    matrix_path: Path,
    config: Path,
    out: Path,
    label: str,
    chars_per_token: float,
    jobs: int = os.cpu_count() or 1,
    log: TextIO | None = sys.stderr,
    on_progress: Callable[[int], None] | None = None,
    on_campaign_complete: Callable[[Sequence[str]], None] | None = None,
    campaigns: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Run the matrix against the sample campaigns and return the metrics; packages, plans and the measured
    revision's kind declarations go under ``out``.

    ``campaigns`` limits the measurement to the named ones (every campaign by default); an unknown name raises
    ``ValueError``.

    The campaigns are measured at once, with at most ``jobs`` commands running. Each campaign's log is written in one
    piece when it is done, so the logs of campaigns never interleave.
    """
    matrix = load_matrix(matrix_path)
    for kept in ("packages", "narrate"):
        shutil.rmtree(out / kept, ignore_errors=True)
    (out / DECLARED_KINDS).unlink(missing_ok=True)
    found = select_campaigns(sample_files(samples), campaigns)
    cli = [python, "-m", "tinarrative.cli"]
    usage = _events_help(cli)
    if OUTPUT_OPTION in usage:
        groups = group_events(matrix["events"])
        workers = events_jobs(jobs, len(found) * len(groups))
    else:
        # The runs already fill the CPUs; workers per run would multiply processes and memory.
        groups = [EventsGroup(tuple(entry.get("args", [])), ((entry["id"], None, None),)) for entry in matrix["events"]]
        workers = 1
    print(
        f"package_metrics: measuring {len(found)} campaigns ({', '.join(found)}), {len(matrix['events'])} events "
        f"entries in {len(groups)} processes and {len(matrix['narrate'])} narrate runs each, {jobs} jobs",
        file=log,
        flush=True,
    )
    started = time.perf_counter()
    measured: dict[str, Any] = {}
    with (
        tempfile.TemporaryDirectory(prefix="package-metrics-") as scratch,
        ThreadPoolExecutor(max_workers=jobs) as runs,
        ThreadPoolExecutor(max_workers=max(len(found), 1)) as coordinators,
    ):
        # A campaign waits for its runs on a thread of its own, so it never holds one of the ``jobs`` slots.
        futures = {
            coordinators.submit(
                _measure_campaign,
                campaign,
                files,
                matrix,
                cli=cli,
                groups=groups,
                workers=["--jobs", str(workers)] if "--jobs" in usage else [],
                config=config,
                scratch=Path(scratch),
                out=out,
                chars_per_token=chars_per_token,
                runs=runs,
                on_progress=on_progress,
            ): campaign
            for campaign, files in found.items()
        }
        for future in as_completed(futures):
            measured[futures[future]], lines = future.result()
            if on_campaign_complete is None:
                print("\n".join(lines), file=log, flush=True)
            else:
                on_campaign_complete(lines)
    kinds = read_declared_kinds(python)
    if kinds is None:
        print(f"package_metrics: no {DECLARED_KINDS}, this revision's kinds cannot be read", file=log, flush=True)
    else:
        text = json.dumps(kinds, ensure_ascii=False, indent=2) + "\n"
        (out / DECLARED_KINDS).write_text(text, encoding="utf-8", newline="\n")
    print(f"package_metrics: done in {time.perf_counter() - started:.1f}s", file=log, flush=True)
    return {
        "tool_version": TOOL_VERSION,
        "label": label,
        "chars_per_token": chars_per_token,
        "matrix_sha256": sha256_file(matrix_path),
        "samples_sha256": sha256_file(samples / MANIFEST),
        "matrix": {kind: [entry["id"] for entry in entries] for kind, entries in matrix.items()},
        "campaigns": {campaign: measured[campaign] for campaign in found},
    }


def select_campaigns(found: Mapping[str, Any], names: Sequence[str] | None) -> dict[str, Any]:
    """The entries of ``found`` named in ``names``, in ``found`` order; all of them when ``names`` is None."""
    for name in names or ():
        if name not in found:
            raise ValueError(f"unknown campaign {name!r}; the samples hold {', '.join(found)}")
    return {name: value for name, value in found.items() if names is None or name in names}


def merge(documents: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """One metrics file from per-campaign ones, as a single measurement of all the campaigns would have written it.

    Raises ``ValueError`` when the files differ in any metadata or when a campaign is in more than one of them.
    """
    if not documents:
        raise ValueError("nothing to merge")
    first = documents[0]
    for document in documents[1:]:
        for key in sorted({*first, *document} - {"campaigns"}):
            if first.get(key) != document.get(key):
                raise ValueError(f"the metrics files differ in {key}: {first.get(key)!r} and {document.get(key)!r}")
    campaigns: dict[str, Any] = {}
    for document in documents:
        for name, result in document["campaigns"].items():
            if name in campaigns:
                raise ValueError(f"campaign {name!r} appears in more than one input")
            campaigns[name] = result
    return {
        **{key: value for key, value in first.items() if key != "campaigns"},
        "campaigns": dict(sorted(campaigns.items())),
    }


# Comparing


def _number(value: int | None) -> str:
    return "–" if value is None else f"{value:,}"


def delta(base: float | None, head: float | None, *, digits: int = 0, unit: str = "") -> str:
    """``▲ +12 (+3.4%)`` for the change from ``base`` to ``head``, ``0`` when none, ``–`` when either is missing."""
    if base is None or head is None:
        return "–"
    change = head - base
    if change == 0:
        return "0"
    mark = "▲" if change > 0 else "▼"
    percent = f" ({change / base:+.1%})" if base else ""
    return f"{mark} {change:+,.{digits}f}{unit}{percent}"


def _failed(result: Mapping[str, Any] | None) -> str:
    if result is None:
        return "not run"
    if "needs_tokens" in result:
        return f"over budget: needs ~{result['needs_tokens']:,} tokens"
    if result.get("exit") is None:
        return str(result.get("error", "not run"))
    return f"failed (exit {result['exit']})"


def _ok(result: Mapping[str, Any] | None) -> bool:
    return result is not None and "exit" not in result


def _runs(metrics: Mapping[str, Any]) -> Iterable[tuple[str, str, str, Mapping[str, Any]]]:
    for campaign, results in metrics["campaigns"].items():
        for kind in ("events", "narrate"):
            for run_id, result in results[kind].items():
                yield campaign, kind, run_id, result


def _parent(member: str) -> str:
    return member.rpartition(".")[0].removesuffix("[]")


def member_changes(before: Mapping[str, int], after: Mapping[str, int]) -> list[tuple[str, int]]:
    """The changed members, largest change first, each left out when one of its own members explains its change.

    A member explains its parent's change when it moved the same way by at least nine tenths as much, so dropping a
    field reads as that field and not as every mapping above it.
    """
    deltas = {member: after.get(member, 0) - before.get(member, 0) for member in set(before) | set(after)}
    deltas = {member: delta for member, delta in deltas.items() if delta}
    explained = {
        _parent(member)
        for member, delta in deltas.items()
        if _parent(member) in deltas
        and delta * deltas[_parent(member)] > 0
        and abs(delta) >= 0.9 * abs(deltas[_parent(member)])
    }
    return sorted(
        ((member, delta) for member, delta in deltas.items() if member not in explained),
        key=lambda change: (-abs(change[1]), change[0]),
    )


def _highlights(base: Mapping[str, Any], head: Mapping[str, Any], threshold: float) -> list[tuple[float, str]]:
    """One row per run whose estimate, or one of whose members, changed by at least ``threshold`` per cent.

    The estimate is weighed against its base value and a member against the base package, so a small member that
    doubles does not count as much as a large one that shrinks by a fifth. Largest change first.
    """
    rows: list[tuple[float, str]] = []
    for campaign, kind, run_id, after in _runs(head):
        before = base["campaigns"].get(campaign, {}).get(kind, {}).get(run_id)
        if not (_ok(before) and _ok(after)):
            continue
        key = "est_tokens" if kind == "events" else "estimate_total"
        old, new = before[key], after[key]
        weight = before["chars"] if kind == "events" else before["chars"]["package"]
        changes = member_changes(before["members"], after["members"])
        shares = [abs(new - old) / old * 100 if old else 0.0]
        shares += [abs(delta) / weight * 100 for _, delta in changes if weight]
        if max(shares) < threshold:
            continue
        listed = ", ".join(f"`{member}` {delta:+,}" for member, delta in changes[:3])
        if kind == "narrate" and before["chapters"] != after["chapters"]:
            listed = f"{before['chapters']} → {after['chapters']} chapters; {listed}"
        cells = f"{_number(old)} → {_number(new)} | {delta(old, new)} | {listed or '–'}"
        rows.append((max(shares), f"| {campaign} · {kind} `{run_id}` | {cells} |"))
    rows.sort(key=lambda row: -row[0])
    return rows


def _members_table(before: Mapping[str, int], after: Mapping[str, int], total: int) -> list[str]:
    lines = ["| Member | Base | Head | Δ | Share of head |", "| --- | ---: | ---: | ---: | ---: |"]
    for member in sorted(set(before) | set(after), key=lambda name: (-(after.get(name) or before.get(name, 0)), name)):
        old, new = before.get(member), after.get(member)
        share = (new or 0) / total * 100 if total else 0.0
        if old == new and share < MEMBER_FLOOR:
            continue
        change = delta(old or 0, new or 0)
        lines.append(f"| `{member}` | {_number(old)} | {_number(new)} | {change} | {share:.1f}% |")
    return lines


def _prompt_versions(metrics: Mapping[str, Any]) -> set[str]:
    return {result["prompt_version"] for _, kind, _, result in _runs(metrics) if kind == "narrate" and _ok(result)}


def _prompt_changed(base: Mapping[str, Any], head: Mapping[str, Any]) -> bool:
    before, after = _prompt_versions(base), _prompt_versions(head)
    return bool(before and after and before != after)


def packages_differ(base: Mapping[str, Any], head: Mapping[str, Any]) -> bool:
    """Whether any run's package, or its chapter plan, differs. The plans are not compared when the narrator prompt
    changed, because its length alone changes every plan's figures."""
    kinds = ("events",) if _prompt_changed(base, head) else ("events", "narrate")

    def results(metrics: Mapping[str, Any]) -> dict[tuple[str, str, str], Any]:
        # A failure's error text can hold a temporary path, so a failed run is compared by its summary.
        return {
            (campaign, kind, run_id): result if _ok(result) else _failed(result)
            for campaign, kind, run_id, result in _runs(metrics)
            if kind in kinds
        }

    return results(base) != results(head)


def compare(
    base: Mapping[str, Any],
    head: Mapping[str, Any],
    *,
    threshold: float = 1.0,
    run_url: str | None = None,
    charts_url: str | None = None,
    chapters_differ: bool = False,
) -> str:
    """The Markdown report of ``head`` against ``base``, at most ``COMMENT_LIMIT`` characters; ``charts_url`` links
    the cost chart page at its top. ``chapters_differ`` says that both sides' code plans one package differently."""
    campaigns = sorted(set(base["campaigns"]) | set(head["campaigns"]))
    per_campaign = len(head["matrix"]["events"]), len(head["matrix"]["narrate"])
    header = [
        MARKER,
        "## Narrator package size",
        "",
        f"`{base['label']}` → `{head['label']}` · {len(campaigns)} sample campaigns · {per_campaign[0]} `events` and "
        f"{per_campaign[1]} `narrate` runs each. Sizes are characters of the compact JSON a request carries; tokens "
        f"are estimated at {head['chars_per_token']} characters per token.",
        "",
        *([] if packages_differ(base, head) else [CHAPTERS_DIFFER if chapters_differ else IDENTICAL, ""]),
        *(
            [f"**[Open the charts]({charts_url})** of every campaign's request costs, base against head.", ""]
            if charts_url
            else []
        ),
    ]
    notes = []
    if base["matrix_sha256"] != head["matrix_sha256"] or base["samples_sha256"] != head["samples_sha256"]:
        notes.append("The two sides were measured with different matrices or samples; the numbers are not comparable.")
    if _prompt_changed(base, head):
        notes.append("The narrator prompt changed, so every request's system text changed with it.")
    for campaign, kind, run_id, result in _runs(head):
        before = base["campaigns"].get(campaign, {}).get(kind, {}).get(run_id)
        if not _ok(result) and _ok(before):
            notes.append(f"{campaign} · {kind} `{run_id}` now fails: {_failed(result)}.")
        elif _ok(result) and before is not None and not _ok(before):
            notes.append(f"{campaign} · {kind} `{run_id}` failed on the base: {_failed(before)}.")

    highlights = _highlights(base, head, threshold)
    summary = ["### Highlights", ""]
    if highlights:
        summary += [
            f"Runs whose estimate, or one of whose members, changed by at least {threshold:g}% of the run, largest "
            "first, with the members that changed most (characters).",
            "",
            "| Run | Est. tokens | Δ | Largest member changes |",
            "| --- | ---: | ---: | --- |",
            *(row for _, row in highlights[:HIGHLIGHTS]),
        ]
        if len(highlights) > HIGHLIGHTS:
            summary += ["", f"{len(highlights) - HIGHLIGHTS} more in the tables below."]
    else:
        summary.append(f"No change in package sizes above {threshold:g}%.")
    summary.append("")

    events = [
        "### `events` packages",
        "",
        "| Campaign | Run | Est. tokens | Δ | Narrative events | Atomic events | Glossary |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    narrate = [
        "### `narrate` plans",
        "",
        "| Campaign | Run | Chapters | Est. tokens, all chapters | Δ | Largest chapter |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    details: list[tuple[bool, bool, list[str]]] = []
    for campaign in campaigns:
        for kind, table in (("events", events), ("narrate", narrate)):
            ids = list(head["campaigns"].get(campaign, {}).get(kind, {}))
            ids += [run_id for run_id in base["campaigns"].get(campaign, {}).get(kind, {}) if run_id not in ids]
            for run_id in ids:
                before = base["campaigns"].get(campaign, {}).get(kind, {}).get(run_id)
                after = head["campaigns"].get(campaign, {}).get(kind, {}).get(run_id)
                if not (_ok(before) or _ok(after)):
                    table.append(f"| {campaign} | `{run_id}` | {_failed(after)} | | | | |")
                    continue
                table.append(_row(kind, campaign, run_id, before, after))
                if _ok(before) and _ok(after):
                    total = after["chars"] if kind == "events" else after["chars"]["package"]
                    section = [
                        f"<details><summary>{campaign} · {kind} <code>{run_id}</code> members</summary>",
                        "",
                        *_members_table(before["members"], after["members"], total),
                        "",
                        "</details>",
                        "",
                    ]
                    changed = bool(member_changes(before["members"], after["members"]))
                    details.append((changed, kind == "events" and run_id == ids[0], section))
    tables = ["<details><summary>Detailed package tables</summary>", "", *events, "", *narrate, ""]
    if notes:
        tables += ["### Notes", "", *(f"- {note}" for note in notes), ""]
    footer = []
    if run_url:
        footer.append(f"Packages, plans and requests of both sides are in the [`package-metrics` artifact]({run_url}).")
    # The charts come before the member breakdowns for the room a comment has.
    room = COMMENT_LIMIT - len("\n".join([*header, *summary, *tables, *footer])) - BREAKDOWN_ROOM
    report = "\n".join([*header, *summary, *_charts(base, head, campaigns, room), *tables])
    # The runs whose members changed; when none did, the first events package of each campaign as it stands.
    shown = [section for changed, _, section in details if changed]
    title = "### Member changes"
    if not shown:
        shown = [section for _, first, section in details if first]
        title = "### Package members"
    breakdowns = [title, ""]
    for section in shown:
        text = "\n".join(section)
        if len(report) + len("\n".join(breakdowns)) + len(text) + 400 > COMMENT_LIMIT:
            breakdowns.append("The remaining breakdowns did not fit in a comment; they are in `metrics.json`.")
            break
        breakdowns.append(text)
    return "\n".join([report, *(breakdowns if shown else []), *footer, "", "</details>"]) + "\n"


def _row(
    kind: str, campaign: str, run_id: str, before: Mapping[str, Any] | None, after: Mapping[str, Any] | None
) -> str:
    def get(result: Mapping[str, Any] | None, *keys: str) -> Any:
        value: Any = result if _ok(result) else None
        for key in keys:
            value = None if value is None else value.get(key)
        return value

    def pair(*keys: str) -> str:
        old, new = get(before, *keys), get(after, *keys)
        if old == new:
            return _number(new)
        return f"{_failed(before) if old is None else _number(old)} → {_failed(after) if new is None else _number(new)}"

    if kind == "events":
        token_change = delta(get(before, "est_tokens"), get(after, "est_tokens"))
        counts = [pair("counts", name) for name in ("narrative", "interval_events", "glossary")]
        return f"| {campaign} | `{run_id}` | {pair('est_tokens')} | {token_change} | {' | '.join(counts)} |"
    total_change = delta(get(before, "estimate_total"), get(after, "estimate_total"))
    return (
        f"| {campaign} | `{run_id}` | {pair('chapters')} | {pair('estimate_total')} | {total_change} | "
        f"{pair('estimate_max')} |"
    )


# Charts


def _chart_run(metrics: Mapping[str, Any], campaign: str) -> Mapping[str, Any] | None:
    result: Mapping[str, Any] | None = metrics["campaigns"].get(campaign, {}).get("narrate", {}).get(CHART_RUN)
    return result


def _base_costs(
    before: Mapping[str, Any] | None, head_costs: Sequence[Mapping[str, Any]], missing: list[str]
) -> Sequence[Mapping[str, Any]] | None:
    """The base's interval costs where they cover the head's intervals; otherwise why not, added to ``missing``."""
    base_costs: Sequence[Mapping[str, Any]] | None = (before or {}).get("costs")
    if base_costs is None:
        missing.append("base interval costs")
    elif [cost["key"] for cost in base_costs] != [cost["key"] for cost in head_costs]:
        missing.append("base interval costs (its intervals differ)")
        return None
    return base_costs


def _planned_chapters(result: Mapping[str, Any] | None) -> Sequence[Mapping[str, Any]] | None:
    """A run's planned chapters when each carries its parts."""
    chapters = result.get("per_chapter") if result is not None and _ok(result) else None
    if not chapters or any(chapter.get("parts") is None for chapter in chapters):
        return None
    return cast("Sequence[Mapping[str, Any]]", chapters)


def _budgets(head: Mapping[str, Any], campaign: str, package: Any) -> list[int]:
    """Every budget the matrix plans ``package`` with on the head side."""
    runs = head["campaigns"][campaign]["narrate"].values()
    return sorted(
        {run["max_input_tokens"] for run in runs if run.get("package") == package and "max_input_tokens" in run}
    )


def _interval_columns(
    costs: Sequence[Mapping[str, Any]], base: Sequence[Mapping[str, Any]] | None
) -> tuple[cost_chart.Column, ...]:
    return tuple(
        cost_chart.Column(
            label=str(cost["date"])[:7],
            heading=f"Closes {str(cost['date'])[:10]}",
            notes=(),
            parts={part: int(cost["parts"][part]) for part in COST_PARTS},
            base_total=None if base is None else int(base[index]["total"]),
        )
        for index, cost in enumerate(costs)
    )


def _chapter_columns(chapters: Sequence[Mapping[str, Any]], budget: int | None) -> tuple[cost_chart.Column, ...]:
    return tuple(
        cost_chart.Column(
            label=str(chapter["index"]),
            heading=f"Chapter {chapter['index']}",
            notes=(f"{chapter['narrative_events']:,} narrative events",) if "narrative_events" in chapter else (),
            parts={part: int(chapter["parts"].get(part, 0)) for part in COST_PARTS},
            headroom=budget,
        )
        for chapter in chapters
    )


def _campaign_sections(campaign: str, base: Mapping[str, Any], head: Mapping[str, Any]) -> list[cost_chart.Section]:
    """The interval chart at full width, then both sides' chapter charts side by side on one scale; what a side
    lacks is named as missing, never drawn as zeros."""
    before, after = _chart_run(base, campaign), _chart_run(head, campaign)
    head_costs = (after or {}).get("costs")
    missing: list[str] = []
    intervals: tuple[cost_chart.Chart, ...] = ()
    if head_costs is None:
        missing.append("head interval costs")
    else:
        assert after is not None
        package = after.get("package")
        intervals = (
            cost_chart.Chart(
                f"Minimum interval costs, {package} package",
                "Each interval's smallest possible request on the head, in estimated tokens, split into its parts, "
                "in front of the base's total.",
                COST_PARTS,
                _interval_columns(head_costs, _base_costs(before, head_costs, missing)),
                tuple(
                    cost_chart.Budget(budget, f"{cost_chart.tick(budget)} budget")
                    for budget in _budgets(head, campaign, package)
                ),
            ),
        )
    chapters = []
    chapter_missing = []
    for side, label, result in (("base", base["label"], before), ("head", head["label"], after)):
        planned = _planned_chapters(result)
        if planned is None:
            chapter_missing.append(f"{side} planned chapters")
            continue
        assert result is not None
        budget = result.get("max_input_tokens")
        chapters.append(
            cost_chart.Chart(
                f"{side.capitalize()} chapters, {label}",
                f"Each chapter the {side} plans for the {CHART_RUN} run, in estimated tokens, split into its parts.",
                COST_PARTS,
                _chapter_columns(planned, budget),
                () if budget is None else (cost_chart.Budget(budget, f"{cost_chart.tick(budget)} budget"),),
            )
        )
    return [
        cost_chart.Section(campaign, intervals, missing=tuple(missing)),
        cost_chart.Section(None, tuple(chapters), missing=tuple(chapter_missing), side_by_side=True),
    ]


def compare_page(base: Mapping[str, Any], head: Mapping[str, Any], *, run_url: str | None = None) -> str:
    """The cost chart page of ``head`` against ``base`` (ADR-0026): charts only, the tables stay in the report."""
    campaigns = sorted(set(base["campaigns"]) | set(head["campaigns"]))
    sections = [section for campaign in campaigns for section in _campaign_sections(campaign, base, head)]
    page = cost_chart.Page(
        "Request costs, base against head",
        "Package metrics",
        tuple(sections),
        keys=(f"base {base['label']}", f"head {head['label']}"),
        links=() if run_url is None else (("Workflow run", run_url),),
    )
    return cost_chart.render(page)


def _xychart(x_axis: str, series: Sequence[tuple[str, Sequence[int]]]) -> list[str]:
    """A Mermaid ``xychart-beta`` block of ``(colour, values)`` lines, drawn in that order, along the ``x-axis``
    statement ``x_axis``. It has no title: the campaign heading names it and the key above names the lines."""
    palette = ", ".join(colour for colour, _ in series)
    init = json.dumps({"themeVariables": {"xyChart": {"plotColorPalette": palette}}})
    return [
        "```mermaid",
        f"%%{{init: {init}}}%%",
        "xychart-beta",
        f"    x-axis {x_axis}",
        '    y-axis "Estimated tokens"',
        *(f"    line [{', '.join(str(value) for value in values)}]" for _, values in series),
        "```",
        "",
    ]


def _interval_axis(costs: Sequence[Mapping[str, Any]]) -> str:
    """The intervals' end months as categories, made unique since ``xychart`` merges equal ones; past
    ``DATED_INTERVALS``, which run into each other, the interval numbers on a numeric axis that ticks only some."""
    months = [str(cost["date"])[:7] for cost in costs]
    if len(costs) > DATED_INTERVALS:
        return f"{json.dumps(f'Interval, ending {months[0]} to {months[-1]}')} 1 --> {len(costs)}"
    labels: list[str] = []
    for month in months:
        labels.append(month if month not in labels else f"{month} ({len(labels) + 1})")
    return f"[{', '.join(json.dumps(label) for label in labels)}]"


def _campaign_trend(campaign: str, base: Mapping[str, Any], head: Mapping[str, Any]) -> list[str]:
    """One line chart of the head's and the base's interval totals against the ``CHART_RUN`` budget; what a side
    lacks is named as missing, never drawn as zeros."""
    before, after = _chart_run(base, campaign), _chart_run(head, campaign)
    lines = [f"#### {campaign}", ""]
    missing: list[str] = []
    head_costs = (after or {}).get("costs")
    if head_costs is None:
        missing.append("head interval costs")
    else:
        assert after is not None
        # The head is drawn last, so that it stays visible where the base equals it.
        series: list[tuple[str, Sequence[int]]] = []
        if "max_input_tokens" in after:
            series.append((BUDGET_COLOUR, [after["max_input_tokens"]] * len(head_costs)))
        base_costs = _base_costs(before, head_costs, missing)
        if base_costs is not None:
            series.append((BASE_COLOUR, [cost["total"] for cost in base_costs]))
        series.append((HEAD_COLOUR, [cost["total"] for cost in head_costs]))
        lines += _xychart(_interval_axis(head_costs), series)
    if missing:
        lines += [f"Missing: {', '.join(missing)}.", ""]
    return lines


def _charts(base: Mapping[str, Any], head: Mapping[str, Any], campaigns: Sequence[str], room: int) -> list[str]:
    """The collapsed request cost trends, at most about ``room`` characters."""
    opening = [
        "<details><summary>Request cost trends</summary>",
        "",
        f"The minimum cost of each interval of the `{CHART_RUN}` run's package: the head `{HEAD_COLOUR}`, the base "
        f"`{BASE_COLOUR}` and the run's budget `{BUDGET_COLOUR}`. Where the two sides are equal, the head's line hides "
        "the base's.",
        "",
    ]
    closing = ["</details>", ""]
    section = list(opening)
    used = len("\n".join([*opening, *closing]))
    for campaign in campaigns:
        charts = _campaign_trend(campaign, base, head)
        size = len("\n".join(charts)) + 1
        if used + size > room:
            section += ["The remaining charts did not fit in a comment.", ""]
            break
        section += charts
        used += size
    return [*section, *closing]
