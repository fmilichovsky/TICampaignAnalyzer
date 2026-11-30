"""Admitting a new sample campaign: the coverage it adds, and the as-found report of the calibration on it, which
records how the calibration so far carries over to a campaign it was not made on."""

from __future__ import annotations

import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from tinarrative.benchmarking.calibration.cache import package_directory
from tinarrative.benchmarking.calibration.coverage import Tables, coverage_delta
from tinarrative.benchmarking.calibration.must_tell import load_inputs
from tinarrative.benchmarking.calibration.readout import override_state, render_text
from tinarrative.benchmarking.calibration.replay import default_state, encode_state, load, replay
from tinarrative.benchmarking.calibration.views import ViewError, parse_views, render_views, views_document
from tinarrative.benchmarking.manifest import non_standard_marks

AS_FOUND_FILE: Final = "as-found.md"
AS_FOUND_VIEWS: Final = ("period", "tiers", "smells")
"""The views the as-found report prints beside the readout; ``must-tell`` joins them when the campaign has a list."""
READOUT_TITLE: Final = "# Share calibration readout"


@dataclass(frozen=True)
class Admission:
    """What admitting ``campaign`` found: ``delta`` as ``coverage_delta`` gives it, and the as-found report."""

    campaign: str
    delta: dict[str, list[str]]
    report: Path
    written: bool
    """False when ``report`` was already there: it is written once and never refreshed."""


def admit(samples: Path, campaign: str, table: Path, *, commit: str) -> Admission:
    """Admit ``campaign`` of ``samples`` against the calibration table directory ``table``, which must be current for
    ``samples`` (``cache.refresh``): compute its coverage delta and write ``<campaign>/as-found.md`` unless it exists.

    ``commit`` is what the report says it was run at. Raises ``ReplayError`` for a campaign the table lacks or an
    invalid must-tell list, and ``OSError`` when the report cannot be written.
    """
    index, tables, drafts = load(table)
    delta = coverage_delta(index, tables, campaign)
    path = samples / campaign / AS_FOUND_FILE
    if path.exists():
        return Admission(campaign, delta, path, written=False)
    text = as_found_report(samples, campaign, index, tables, drafts, delta=delta, commit=commit)
    with path.open("x", encoding="utf-8", newline="\n") as file:
        file.write(text)
    return Admission(campaign, delta, path, written=True)


def as_found_report(
    samples: Path,
    campaign: str,
    index: Mapping[str, Any],
    tables: Tables,
    drafts: Tables,
    *,
    delta: dict[str, list[str]],
    commit: str,
) -> str:
    """The Markdown as-found report: the commit, the coverage delta, then what ``benchmark calibrate report
    --campaign <campaign>`` prints at the code's state, its readout and its ``AS_FOUND_VIEWS``."""
    state = override_state(default_state(index), index, campaigns=[campaign])
    state_hash = encode_state(state, index)
    readout = render_text(index, tables, replay(index, tables, state, drafts), state_hash=state_hash, drafts=drafts)
    must_tell = load_inputs(samples, state.campaigns)
    views = parse_views([*AS_FOUND_VIEWS, *(["must-tell"] if must_tell.lists[campaign] is not None else [])])
    try:
        document = views_document(
            index,
            tables,
            drafts,
            state,
            views=views,
            state_hash=state_hash,
            non_standard=non_standard_marks(samples),
            must_tell=must_tell,
        )
        shown = ["```text", render_views(document).rstrip("\n"), "```"]
    except ViewError as error:
        # A campaign of one save has no interval to place events in; what the readout found still stands.
        shown = [f"The views cannot be shown: {error}."]
    lines = [
        f"# As-found report: {campaign}",
        "",
        f"The calibration report on `{campaign}` at the code's state when the campaign was admitted, at commit "
        f"`{commit}`. It is written once and never refreshed.",
        "",
        "## Coverage delta",
        "",
        *_delta_lines(delta),
        "",
        readout.removeprefix(READOUT_TITLE).strip(),
        "",
        "## Views",
        "",
        f"`--view {','.join(views)}`",
        "",
        *shown,
        "",
    ]
    return "\n".join(lines)


def delta_text(delta: dict[str, list[str]]) -> list[str]:
    """The coverage delta as lines: the event types and the measures no longer thin, or that there are none."""
    if not any(delta.values()):
        return ["No event type or measure stops being thin."]
    return [
        f"No longer thin: {label} {', '.join(delta[key])}."
        for key, label in (("types", "event types"), ("measures", "measures"))
        if delta[key]
    ]


def _delta_lines(delta: dict[str, list[str]]) -> list[str]:
    return [f"- {line}" if any(delta.values()) else line for line in delta_text(delta)]


def package_commit() -> str:
    """The commit of the checkout this package runs from, marked when the package has uncommitted changes; a note
    instead when it is not a git checkout."""
    root = str(package_directory())
    try:
        head = _git(root, "rev-parse", "HEAD")
        dirty = _git(root, "status", "--porcelain", "--", ".")
    except (OSError, subprocess.CalledProcessError):
        return "unknown (not a git checkout)"
    return f"{head} (with uncommitted package changes)" if dirty else head


def _git(root: str, *args: str) -> str:
    return subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, check=True).stdout.strip()
