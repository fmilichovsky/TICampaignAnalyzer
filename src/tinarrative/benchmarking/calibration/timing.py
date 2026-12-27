"""How long the calibration server takes to answer a fixed list of requests, replayed through its handler."""

from __future__ import annotations

import json
import math
import os
import statistics
import subprocess
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from typing import Any, Final, Literal

from tinarrative.benchmarking.calibration.progress import CampaignStep, ProgressSnapshot
from tinarrative.benchmarking.calibration.replay import CalibrationTable
from tinarrative.benchmarking.calibration.server import Calibration, Request
from tinarrative.benchmarking.calibration.state import LEVELS
from tinarrative.benchmarking.calibration.table import (
    CalibrationTableError,
    ReplayError,
    Tables,
)
from tinarrative.benchmarking.metrics import delta

FULL: Final = "full"
SWEEP: Final = "sweep"
TYPE_FILTER: Final = "type_filter"
BASE_SWITCH: Final = "base_switch"
SWEEP_STEPS: Final = 25
"""Rise shares a sweep asks for, evenly spaced on the slider's log scale; a drag sends many more."""
SWEEP_ANSWERS: Final = "full"
"""What a sweep request asks for: a full answer, until the server has a summary answer."""
_WINDOW: Final = 1.75
"""The slider's domain around the code's midpoint, as the page's ``prepare`` draws it."""

Body = dict[str, Any]

Event = Literal["start", "warm_up", "skipped", "round", "request", "group", "round_done", "measured", "base"]
Side = Literal["head", "base"]


@dataclass(frozen=True)
class Progress:
    """One step of a measurement, told to ``on_progress`` as it happens; ``side`` is the revision it is on, and the
    fields each event fills are:

    - ``start``: ``rounds``, and ``total`` the requests of one round.
    - ``warm_up``: nothing; the untimed requests before the first round, every body of every request once on both
      sides, so no timing pays a cache's first use. The base also learns from them which types it cannot answer, so
      its ``warm_up`` comes before its ``start``.
    - ``skipped``: ``kind``, a request type the base cannot answer and does not time.
    - ``round``: ``round`` and ``rounds``; a round begins.
    - ``request``: ``kind`` and its ``done`` of ``total`` requests in this round (sent and timed already).
    - ``group``: ``kind``, ``total`` requests, and the ``seconds`` they took, as timed.
    - ``round_done``: ``round``, ``rounds`` and the ``seconds`` its requests took, as timed.
    - ``measured``: ``seconds`` of every timed request, so the warm-up and the reporting are not in it.
    - ``base`` (on the head): the other revision is about to extract its table and time it.
    """

    event: Event
    round: int = 0
    rounds: int = 0
    kind: str = ""
    done: int = 0
    total: int = 0
    seconds: float = 0.0
    side: Side = "head"


class TimingError(Exception):
    """The server could not answer a request of the list."""


def requests(table: CalibrationTable) -> dict[str, list[Body]]:
    """The requests of each type, in the bodies the page posts to ``/replay``."""
    focus = next(iter(table.index["measures"]))
    return {
        FULL: [{"state": {}}],
        SWEEP: [{"state": {"rises": {focus: share}}} for share in _sweep_shares(table, focus)],
        TYPE_FILTER: [{"state": {"types": [_commonest_type(table.rows)]}}],
        BASE_SWITCH: [{"state": {"type_bases": _switch(table)}}],
    }


def measure(
    calibration: Calibration,
    *,
    repeats: int,
    base_python: str | None = None,
    base_samples: Path | None = None,
    base_jobs: int | None = None,
    on_progress: Callable[[Progress], None] | None = None,
    on_extraction: Callable[[ProgressSnapshot], None] | None = None,
) -> dict[str, Any]:
    """Each request of ``requests`` sent ``repeats`` times through ``calibration.handle``, timed one by one.

    The table is loaded, and every body answered once, first, as the other revision's script does, so neither the
    load nor a cache's first use (such as a new choice of switched base levels) is in any timing. With
    ``base_python`` (and the ``base_samples`` it extracts from with ``base_jobs`` workers) the same requests are also
    timed on that revision (``measure_revision``) and its report is under ``base``. ``on_progress`` is told each step
    (``Progress``) of both sides after the timer of the request that caused it has stopped, so reporting is never
    inside a timing; ``on_extraction`` is told the base's extraction as it goes. Raises ``TimingError`` when the table
    cannot be read or a request is not answered.
    """
    tell = on_progress or (lambda _: None)
    try:
        key, table = calibration.current()
    except (OSError, ReplayError, CalibrationTableError) as error:
        raise TimingError(str(error)) from error
    asked = requests(table)
    tell(Progress("start", rounds=repeats, total=sum(len(bodies) for bodies in asked.values())))
    tell(Progress("warm_up"))
    for bodies in asked.values():
        for body in bodies:
            _answer(calibration, body)
    seconds, sizes = collect(lambda body: _answer(calibration, body), asked, repeats=repeats, on_progress=tell)
    tell(Progress("measured", seconds=sum(sum(values) for values in seconds.values())))
    measured = report(key, table.rows, asked, seconds, sizes, repeats=repeats)
    if base_python is not None:
        assert base_samples is not None
        tell(Progress("base"))
        measured["base"] = measure_revision(
            base_python,
            base_samples,
            asked,
            repeats=repeats,
            jobs=base_jobs,
            on_progress=tell,
            on_extraction=on_extraction,
        )
    return measured


def collect(
    answer: Callable[[Body], int],
    asked: Mapping[str, Sequence[Body]],
    *,
    repeats: int,
    on_progress: Callable[[Progress], None] | None = None,
) -> tuple[dict[str, list[float]], dict[str, list[int]]]:
    """The seconds and answer bytes of each request of ``asked`` sent ``repeats`` times through ``answer``.

    ``on_progress`` hears each round begin, each request once it is timed, each group of one type and each round
    once it is done.
    """
    tell = on_progress or (lambda _: None)
    seconds: dict[str, list[float]] = {kind: [] for kind in asked}
    sizes: dict[str, list[int]] = {kind: [] for kind in asked}
    for number in range(1, repeats + 1):
        tell(Progress("round", round=number, rounds=repeats))
        round_seconds = 0.0
        for kind, bodies in asked.items():
            group_seconds = 0.0
            for position, body in enumerate(bodies, 1):
                started = time.perf_counter()
                size = answer(body)
                elapsed = time.perf_counter() - started
                seconds[kind].append(elapsed)
                sizes[kind].append(size)
                group_seconds += elapsed
                tell(Progress("request", round=number, rounds=repeats, kind=kind, done=position, total=len(bodies)))
            round_seconds += group_seconds
            tell(Progress("group", round=number, rounds=repeats, kind=kind, total=len(bodies), seconds=group_seconds))
        tell(Progress("round_done", round=number, rounds=repeats, seconds=round_seconds))
    return seconds, sizes


def report(
    key: str,
    tables: Tables,
    asked: Mapping[str, Sequence[Body]],
    seconds: Mapping[str, Sequence[float]],
    sizes: Mapping[str, Sequence[int]],
    *,
    repeats: int,
) -> dict[str, Any]:
    """The timing report of one revision; a request type with no measurement (``seconds`` empty) is ``None``."""
    return {
        "key": key,
        "campaigns": {name: len(rows) for name, rows in tables.items()},
        "repeats": repeats,
        "sweep_answers": SWEEP_ANSWERS,
        "requests": {
            kind: None
            if not seconds[kind]
            else {
                "count": len(seconds[kind]),
                "median_ms": statistics.median(seconds[kind]) * MS,
                "p95_ms": _percentile(seconds[kind], 0.95) * MS,
                "answer_bytes": int(statistics.median(sizes[kind])),
            }
            for kind in asked
        },
    }


MS: Final = 1000
"""Milliseconds in a second; the requests are timed in seconds and reported in milliseconds."""

PROGRESS_PREFIX: Final = "tinarrative-progress "
"""Starts each stderr line of the revision script that is a step of its progress, a JSON object after it; any other
line is the revision's own output, shown only when it fails."""

_REVISION_SCRIPT: Final = (
    f"PREFIX = {PROGRESS_PREFIX!r}\n"
    """
import inspect, json, sys, threading, time
from pathlib import Path
from http import HTTPStatus
from tinarrative.benchmarking.calibration import cache
from tinarrative.benchmarking.calibration.server import Calibration, Request

samples, out, result = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
asked, repeats, jobs = json.loads(sys.argv[4]), int(sys.argv[5]), json.loads(sys.argv[6])
lock = threading.Lock()


def tell(event, **fields):
    line = PREFIX + json.dumps({"event": event, **fields}) + "\\n"
    with lock:
        sys.stderr.write(line)
        sys.stderr.flush()


def extracted(snapshot):
    tell(
        "extraction",
        campaigns=[[step.name, step.phase, step.done, step.total] for step in snapshot.campaigns],
        done_work=snapshot.done_work,
        total_work=snapshot.total_work,
        elapsed=snapshot.elapsed,
    )


accepted = inspect.signature(cache.refresh).parameters
options = {}
if jobs is not None and "jobs" in accepted:
    options["jobs"] = jobs
if "on_progress" in accepted:
    options["on_progress"] = extracted
cache.refresh(samples, out, **options)
calibration = Calibration(out)
key, _, tables, _ = calibration.load()


def answer(body):
    response = calibration.handle(Request("POST", "/replay", json.dumps(body).encode("utf-8")))
    if response.status != HTTPStatus.OK or "error" in json.loads(response.body):
        return None
    return len(response.body)


seconds = {kind: [] for kind in asked}
sizes = {kind: [] for kind in asked}
tell("warm_up")
for kind, bodies in asked.items():
    if any(answer(body) is None for body in bodies):
        seconds[kind] = sizes[kind] = None
        tell("skipped", kind=kind)
timed = {kind: bodies for kind, bodies in asked.items() if seconds[kind] is not None}
tell("start", rounds=repeats, total=sum(len(bodies) for bodies in timed.values()))
measured = 0.0
for number in range(1, repeats + 1):
    tell("round", round=number, rounds=repeats)
    round_seconds = 0.0
    for kind, bodies in timed.items():
        group_seconds = 0.0
        for position, body in enumerate(bodies, 1):
            started = time.perf_counter()
            size = answer(body)
            elapsed = time.perf_counter() - started
            seconds[kind].append(elapsed)
            sizes[kind].append(size)
            group_seconds += elapsed
            tell("request", round=number, rounds=repeats, kind=kind, done=position, total=len(bodies))
        round_seconds += group_seconds
        tell("group", round=number, rounds=repeats, kind=kind, total=len(bodies), seconds=group_seconds)
    measured += round_seconds
    tell("round_done", round=number, rounds=repeats, seconds=round_seconds)
tell("measured", seconds=measured)
campaigns = {name: len(rows) for name, rows in tables.items()}
document = {"key": key, "campaigns": campaigns, "seconds": seconds, "sizes": sizes}
result.write_text(json.dumps(document), encoding="utf-8")
"""
)
"""Run by another revision's interpreter: its own table extraction and its own request handler, timed as ``collect``
times the head's and telling the same steps on stderr behind ``PROGRESS_PREFIX``, its extraction's as ``extraction``.

It passes ``jobs`` and ``on_progress`` to the revision's ``cache.refresh`` only if that takes them, so an older
revision is timed with no extraction progress. A request type that revision does not answer (any body refused, or
answered with an ``error``) has ``null`` figures.
"""


def measure_revision(
    python: str,
    samples: Path,
    asked: Mapping[str, Sequence[Body]],
    *,
    repeats: int,
    jobs: int | None = None,
    on_progress: Callable[[Progress], None] | None = None,
    on_extraction: Callable[[ProgressSnapshot], None] | None = None,
) -> dict[str, Any]:
    """The timing report of the revision whose interpreter is ``python``, for the requests ``asked``.

    That interpreter extracts its own table from ``samples`` with ``jobs`` workers and times its own server handler;
    an answer type it cannot give is ``None``. ``on_progress`` is told each step of its timing (``side`` ``base``) and
    ``on_extraction`` each step of its extraction as it reports them. Raises ``TimingError`` when it cannot be run,
    does not extract, or reports a step that cannot be read.
    """
    if os.path.dirname(python):
        python = os.path.abspath(python)  # not resolved: a virtual environment's interpreter is a symlink
    with tempfile.TemporaryDirectory(prefix="calibration-base-") as scratch:
        result = Path(scratch) / "measured.json"
        arguments = [str(samples.resolve()), str(Path(scratch) / "table"), str(result), json.dumps(asked)]
        try:
            child = subprocess.Popen(
                [python, "-c", _REVISION_SCRIPT, *arguments, str(repeats), json.dumps(jobs)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=scratch,
            )
        except OSError as error:
            raise TimingError(f"cannot run {python}: {error}") from error
        try:
            said = _follow(child, on_progress or (lambda _: None), on_extraction or (lambda _: None))
            returncode = child.wait()
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
        if returncode != 0:
            tail = said[-1:] or [f"exit code {returncode}"]
            raise TimingError(f"{python} could not extract and time its table: {tail[0]}")
        try:
            measured = json.loads(result.read_text(encoding="utf-8"))
            seconds = {kind: measured["seconds"][kind] or [] for kind in asked}
            sizes = {kind: measured["sizes"][kind] or [] for kind in asked}
            tables: Tables = {name: [{}] * count for name, count in measured["campaigns"].items()}
            return report(str(measured["key"]), tables, asked, seconds, sizes, repeats=repeats)
        except (OSError, json.JSONDecodeError, KeyError, TypeError) as error:
            raise TimingError(f"{python} gave no readable timing: {error}") from error


def _follow(
    child: subprocess.Popen[str],
    on_progress: Callable[[Progress], None],
    on_extraction: Callable[[ProgressSnapshot], None],
) -> list[str]:
    """Tell each progress line of ``child``'s stderr as it comes, until it closes; its other non-blank lines."""
    assert child.stderr is not None
    said: list[str] = []
    for line in child.stderr:
        if not line.startswith(PROGRESS_PREFIX):
            if line.strip():
                said.append(line.strip())
            continue
        try:
            fields = json.loads(line.removeprefix(PROGRESS_PREFIX))
            if fields.get("event") == "extraction":
                on_extraction(
                    ProgressSnapshot(
                        tuple(CampaignStep(*step) for step in fields["campaigns"]),
                        done_work=float(fields["done_work"]),
                        total_work=float(fields["total_work"]),
                        elapsed=float(fields["elapsed"]),
                    )
                )
            else:
                on_progress(Progress(**fields, side="base"))
        except (json.JSONDecodeError, AttributeError, KeyError, TypeError, ValueError) as error:
            raise TimingError(f"the other revision reported progress that cannot be read: {line.strip()}") from error
    return said


MARKER: Final = "<!-- calibration-metrics -->"
NOT_AVAILABLE: Final = "n/a"
TIMING_THRESHOLD: Final = 0.15
"""The change of a median that is flagged; CI runs of one unchanged revision against itself differed by up to 14%."""
BYTES_THRESHOLD: Final = 0.01
"""The change of an answer's size that is flagged; sizes do not vary between runs."""
_KINDS: Final = {
    FULL: "full answer",
    SWEEP: "sweep request",
    TYPE_FILTER: "type filter",
    BASE_SWITCH: "base switch",
}


def markdown(
    head: Mapping[str, Any],
    base: Mapping[str, Any],
    *,
    head_label: str,
    base_label: str,
    run_url: str | None = None,
) -> str:
    """The PR comment: ``MARKER``, the changes worth a look, then per request type the change of the median and p95
    milliseconds and of the answer bytes, and under them the base and head figures and the tables' row counts."""

    def figures(side: Mapping[str, Any], kind: str) -> Mapping[str, Any] | None:
        found: Mapping[str, Any] | None = side["requests"].get(kind)
        return found

    def value(found: Mapping[str, Any] | None, key: str) -> float | None:
        return None if found is None else float(found[key])

    def cells(found: Mapping[str, Any] | None) -> list[str]:
        if found is None:
            return [NOT_AVAILABLE] * 3
        return [f"{found['median_ms']:,.1f}", f"{found['p95_ms']:,.1f}", f"{found['answer_bytes']:,}"]

    def change(old: Mapping[str, Any] | None, new: Mapping[str, Any] | None, key: str) -> float | None:
        before, after = value(old, key), value(new, key)
        return None if not before or after is None else after / before - 1

    flagged = []
    deltas = ["| Request | Δ median ms | Δ p95 ms | Δ bytes |", "| --- | ---: | ---: | ---: |"]
    raw = [
        "| Request | Median ms (base) | Median ms (head) | p95 ms (base) | p95 ms (head) "
        "| Bytes (base) | Bytes (head) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for kind, name in _KINDS.items():
        old, new = figures(base, kind), figures(head, kind)
        steps = [
            delta(value(old, key), value(new, key), digits=digits, unit=unit)
            for key, digits, unit in (("median_ms", 1, " ms"), ("p95_ms", 1, " ms"), ("answer_bytes", 0, ""))
        ]
        deltas.append(f"| {name} | {steps[0]} | {steps[1]} | {steps[2]} |")
        slower = change(old, new, "median_ms")
        if slower is not None and abs(slower) >= TIMING_THRESHOLD:
            flagged.append(f"{name} median {steps[0]}")
        resized = change(old, new, "answer_bytes")
        if resized is not None and abs(resized) >= BYTES_THRESHOLD:
            flagged.append(f"{name} bytes {steps[2]}")
        before, after = cells(old), cells(new)
        raw.append(f"| {name} | {before[0]} | {after[0]} | {before[1]} | {after[1]} | {before[2]} | {after[2]} |")
    base_rows, head_rows = sum(base["campaigns"].values()), sum(head["campaigns"].values())
    summary = (
        "Changed: " + "; ".join(flagged) + "."
        if flagged
        else f"No median change of {TIMING_THRESHOLD:.0%}+ nor answer size change of {BYTES_THRESHOLD:.0%}+."
    )
    lines = [
        MARKER,
        "## Calibration requests timing",
        "",
        *([f"[View workflow run]({run_url})"] if run_url else []),
        "",
        summary,
        "",
        *deltas,
        "",
        "<details><summary>Base and head figures</summary>",
        "",
        *raw,
        "",
        f"Base `{base_label}`: {base_rows:,} table rows.",
        "",
        f"Head `{head_label}`: {head_rows:,} table rows.",
        "",
        "</details>",
    ]
    return "\n".join(lines) + "\n"


def _answer(calibration: Calibration, body: Body) -> int:
    response = calibration.handle(Request("POST", "/replay", json.dumps(body).encode("utf-8")))
    if response.status != HTTPStatus.OK:
        raise TimingError(f"{response.status}: {response.body.decode('utf-8', 'replace')}")
    document = json.loads(response.body)
    if "error" in document:
        raise TimingError(f"the server did not read {body}: {document['error']}")
    return len(response.body)


def _percentile(values: Sequence[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[max(math.ceil(fraction * len(ordered)) - 1, 0)]


def _sweep_shares(table: CalibrationTable, measure: str) -> list[float]:
    """Rise shares from one end of the focus ``measure``'s slider domain to the other."""
    scaling = table.index["scalings"][measure]
    midpoint = math.log10(scaling["rise"]) - math.log10(table.index["constants"]["default_width"]) / 2
    low, high = midpoint - _WINDOW, midpoint + _WINDOW
    for rows in table.rows.values():
        for row in rows:
            for share in row["shares"]:
                if share["measure"] == measure and share["share"] > 0:
                    low, high = min(low, math.log10(share["share"])), max(high, math.log10(share["share"]))
    low, high = math.floor(low), math.ceil(high)
    drop = scaling["drop"] or 0.0
    shares = {float(f"{10 ** (low + (high - low) * step / (SWEEP_STEPS - 1)):.3g}") for step in range(SWEEP_STEPS)}
    return sorted(share for share in shares if share > drop)


def _commonest_type(tables: Tables) -> str:
    counts: dict[str, int] = {}
    for rows in tables.values():
        for row in rows:
            counts[row["type"]] = counts.get(row["type"], 0) + 1
    return min(counts, key=lambda name: (-counts[name], name))


def _switch(table: CalibrationTable) -> dict[str, str]:
    """The commonest type the index can switch, moved to the top level, or to the bottom one if it already is there."""
    counts = {name: 0 for name in table.index["kinds"]}
    for rows in table.rows.values():
        for row in rows:
            if row["type"] in counts:
                counts[row["type"]] += 1
    event_type = min(counts, key=lambda name: (-counts[name], name))
    level = LEVELS[-1] if table.index["kinds"][event_type]["base"] != LEVELS[-1] else LEVELS[0]
    return {event_type: level}
