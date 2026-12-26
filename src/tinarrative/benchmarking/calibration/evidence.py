"""The evidence block of the calibration report: the Markdown a value proposal is written from, generated but for its
reason, which the agent writes under the principle it names. What each section holds is on the command page
(``benchmark calibrate report``, The evidence block)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import (
    Any,
    Final,
    cast,
)

from tinarrative.benchmarking.calibration.coverage import THIN, coverage
from tinarrative.benchmarking.calibration.crowding import render_crowding
from tinarrative.benchmarking.calibration.must_tell import VERDICTS, MustTellInputs
from tinarrative.benchmarking.calibration.readout import draft_lines, scaling_changed, snippet
from tinarrative.benchmarking.calibration.replay import CalibrationTable, Replay, replay
from tinarrative.benchmarking.calibration.smells import smell_text
from tinarrative.benchmarking.calibration.state import CalibrationState, code_scaling, type_scaling
from tinarrative.benchmarking.calibration.table import (
    Index,
    ReplayError,
    Tables,
)
from tinarrative.benchmarking.calibration.themes import Theme
from tinarrative.benchmarking.calibration.views import Request, Sources, document

PROPOSAL: Final = "value proposal"
"""The ``Calibration:`` line's proposal: what the calibration state can try."""
UNCONFIRMED: Final = "unconfirmed by samples"
"""How the coverage section marks a thin type or measure."""
PLACEHOLDER: Final = (
    "_Write the reason here: about the class of events, standing on its own, with the triggering event if there "
    "was one._"
)
EFFECT_VIEWS: Final = ("period", "must-tell", "crowding", "smells")
"""The views the effect section reads."""


class EvidenceError(ReplayError):
    """An unknown or repeated ``--principle``, or one given without the evidence block."""


def parse_principles(values: Sequence[str], index: Index) -> tuple[str, ...]:
    """The principle identifiers of comma-separated, repeatable ``--principle`` values, in the order given;
    ``EvidenceError`` for one the index's principles lack or one given twice."""
    names = [item.strip() for value in values for item in value.split(",") if item.strip()]
    unknown = [name for name in names if name not in index["principles"]]
    if unknown:
        raise EvidenceError(f"unknown principle(s): {', '.join(unknown)} (known: {', '.join(index['principles'])})")
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise EvidenceError(f"principle(s) given twice: {', '.join(repeated)}")
    return tuple(names)


def evidence_block(
    index: Index,
    tables: Tables,
    drafts: Tables | None,
    state: CalibrationState,
    *,
    state_hash: str,
    must_tell: MustTellInputs,
    principles: Sequence[str] = (),
    themes: Sequence[Theme] = (),
) -> str:
    """The block at ``state`` against the code's: the ``Calibration:`` and ``Touches:`` lines, then reason, change,
    state, effect, coverage and, when drafts are declared, the draft shares. ``principles`` are identifiers from
    ``parse_principles``; ``themes`` are the themes a touched type may belong to, named on the Touches line."""
    result = replay(index, tables, state, drafts)
    effect = document(
        Request(
            CalibrationTable(index, tables, drafts or {}),
            state,
            EFFECT_VIEWS,
            sources=Sources(must_tell=lambda: must_tell),
        ),
        state_hash=state_hash,
    )
    touched = _touched(index, result, state)
    named = [theme.name for theme in themes if set(theme.event_types) & set(touched["types"])]
    lines = ["## Evidence", "", f"Calibration: {PROPOSAL}", _touches({**touched, "themes": named}, principles), ""]
    lines += ["### Reason", ""]
    if principles:
        lines += [
            f"**{index['principles'][name]['title']}** (`{name}` r{index['principles'][name]['revision']})"
            for name in principles
        ]
    else:
        lines.append("_No principle named: name the one the reason applies with `--principle`._")
    lines += ["", PLACEHOLDER, "", "### Change", "", "```python", snippet(index, result), "```", ""]
    lines += ["### State", ""]
    lines.append(
        f"`{state_hash}`: the calibration page's URL hash; `--state '{state_hash}'` replays it."
        if state_hash
        else "The code's state (no hash)."
    )
    code_state = bool(effect["code_state"])
    views = effect["views"]
    lines += ["", "### Effect", "", "#### Period headline", ""]
    lines += _headline(views["period"]["campaigns"])
    lines += ["", "#### Must-tell verdict changes", ""]
    lines += _verdicts(views["must-tell"]["campaigns"])
    lines += ["", "#### Crowding", "", "```text", *render_crowding(views["crowding"], code_state), "```", ""]
    lines += ["#### Smells raised and cleared", "", "A smell is context for the dev to look at, never the reason.", ""]
    moved = [item for item in views["smells"]["smells"] if item["status"] != "standing"]
    if moved:
        lines += ["```text", *(f"{item['status']:8} {smell_text(item)}" for item in moved), "```"]
    else:
        lines.append("No smell raised or cleared.")
    lines += ["", "### Coverage", ""]
    lines += _coverage(index, tables, touched)
    if index["drafts"]:
        lines += ["", "### Draft shares", ""]
        lines += draft_lines(index, result, drafts or {}, heading="####")
    return "\n".join(lines).rstrip("\n") + "\n"


def _touched(index: Index, result: Replay, state: CalibrationState) -> dict[str, list[str]]:
    """The types switched, reassigned, without their context rule, with a novelty or a body adjustment tried or on a
    scaling whose shares change; the scalings changed, and those a reassigned type leaves and joins; the measures of
    those scalings."""
    changed = {name for name in state.rises if scaling_changed(index, result, name)}
    scalings = set(changed)
    for event_type, name in state.scalings.items():
        scalings |= {cast(str, index["kinds"][event_type]["scaling"]), name}
    types = set(state.type_bases) | set(state.scalings) | set(state.rules_off) | set(state.novelties)
    types |= set(state.body_adjustments)
    types |= {event_type for event_type in index["kinds"] if type_scaling(index, state, event_type) in changed}
    measures = {code_scaling(index, name)["measure"] for name in scalings}
    return {"types": sorted(types), "measures": sorted(measures), "scalings": sorted(scalings)}


def _touches(groups: Mapping[str, Sequence[str]], principles: Sequence[str]) -> str:
    named = {**groups, "principles": list(principles)}
    parts = [f"{name}={','.join(values)}" for name, values in named.items() if values]
    return "Touches: " + "; ".join(parts) if parts else "The state touches nothing and names no principle."


def _headline(campaigns: Mapping[str, Any]) -> list[str]:
    rows = []
    for name, campaign in campaigns.items():
        rows.append(_headline_row(name, "the campaign", campaign["top_level"]))
        for entry in campaign["periods"]:
            cell = entry["top_level"]
            if cell["replay"] != cell["code"]:
                low = "" if entry["low_resolution"] is None else " (low resolution)"
                rows.append(_headline_row(name, f"{entry['key']}{low}", cell))
    return [
        "Top-level events, the campaign and each period whose count changes:",
        "",
        *_table(["Campaign", "Period", "Top-level", "Code's", "Change"], rows),
    ]


def _headline_row(name: str, period: str, cell: Mapping[str, int]) -> str:
    return f"| {name} | {period} | {cell['replay']} | {cell['code']} | {_signed(cell['replay'] - cell['code'])} |"


def _verdicts(campaigns: Mapping[str, Any]) -> list[str]:
    changes: list[tuple[bool, str]] = []
    unlisted = []
    for name, campaign in campaigns.items():
        if not campaign["list"]:
            unlisted.append(name)
            continue
        for entry in campaign["entries"]:
            now, then = entry["verdict"], entry["code_verdict"]
            if now == then:
                continue
            worse = VERDICTS.index(now) > VERDICTS.index(then)
            title = entry["title"].replace("|", "\\|")
            mark = "worsened" if worse else "improved"
            changes.append((worse, f"| {name} | {title} | {now} | {then} | {mark} |"))
    changes.sort(key=lambda pair: not pair[0])
    lines = (
        _table(["Campaign", "Entry", "Verdict", "Code's", "Change"], [line for _, line in changes])
        if changes
        else ["No must-tell verdict changes."]
    )
    if unlisted:
        lines += ["", f"No must-tell list, so no verdicts: {', '.join(unlisted)}."]
    return lines


def _coverage(index: Index, tables: Tables, touched: Mapping[str, Sequence[str]]) -> list[str]:
    found = coverage(index, tables)
    campaigns = list(tables)
    rows = [
        f"| {what} | {name} | {entry['label']}{f', {UNCONFIRMED}' if entry['label'] == THIN else ''} "
        f"| {entry['total']} | " + " | ".join(str(entry["campaigns"][campaign]) for campaign in campaigns) + " |"
        for what, key in (("type", "types"), ("measure", "measures"))
        for name in touched[key]
        for entry in [found[key][name]]
    ]
    if not rows:
        return ["The state touches no event type or measure."]
    return _table(["Touched", "Name", "Coverage", "Total", *campaigns], rows)


def _table(header: Sequence[str], rows: Sequence[str]) -> list[str]:
    return ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header), *rows]


def _signed(number: int) -> str:
    return f"+{number}" if number > 0 else str(number)
