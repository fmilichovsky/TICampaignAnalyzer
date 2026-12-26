"""The evidence block of the calibration report: the generated Markdown a value proposal carries, the reason left
to the agent."""

from __future__ import annotations

import re
from typing import Any

import pytest

from tests.benchmarking.calibration_support import DRAFTS, THIRD, hand_built_index, synthetic_kinds
from tests.benchmarking.test_calibration_crowding import LIST, TRIED, rows
from tests.benchmarking.test_calibration_must_tell import HISTORY, inputs
from tests.fixtures import FIXTURES_ROOT
from tests.golden import AssertGolden
from tinarrative.benchmarking.calibration.coverage import THIN
from tinarrative.benchmarking.calibration.evidence import (
    PROPOSAL,
    UNCONFIRMED,
    EvidenceError,
    evidence_block,
    parse_principles,
)
from tinarrative.benchmarking.calibration.replay import CalibrationTable
from tinarrative.benchmarking.calibration.state import StateFlags, encode_state, report_state
from tinarrative.benchmarking.calibration.themes import Theme
from tinarrative.model.principles import Principle

GOLDEN = FIXTURES_ROOT / "benchmarking" / "calibration_evidence"
PRINCIPLE = next(iter(Principle))
THEME = Theme(name="Milestones", description="Firsts.", event_types=(THIRD,))


def index_of(found: list[dict[str, Any]], *, drafts: bool = False) -> dict[str, Any]:
    return hand_built_index(
        ["c"],
        key="evidence",
        extracted_at="",
        kinds=synthetic_kinds({"c": found}),
        names={"c": HISTORY},
        drafts=DRAFTS if drafts else (),
    )


def block(
    bases: tuple[str, ...] = TRIED,
    *,
    principles: tuple[str, ...] = (PRINCIPLE.identifier,),
    drafts: bool = False,
    **flags: Any,
) -> str:
    found = rows()
    index = index_of(found, drafts=drafts)
    state = report_state(None, StateFlags(type_bases=list(bases), **flags), index)
    return evidence_block(
        CalibrationTable(index, {"c": found}, {"c": []}),
        state,
        state_hash=encode_state(state, index),
        must_tell=inputs(LIST),
        principles=parse_principles([",".join(principles)], index) if principles else (),
        themes=(THEME,),
    )


def section(text: str, heading: str) -> str:
    """The body under ``heading`` up to the next heading of the same or a higher level, outside code fences."""
    lines = text.splitlines()
    assert heading in lines, f"no {heading!r} in the block"
    level = len(heading) - len(heading.lstrip("#"))
    body, fenced = [], False
    for line in lines[lines.index(heading) + 1 :]:
        fenced ^= line.startswith("```")
        if not fenced and re.match(rf"#{{1,{level}}} ", line):
            break
        body.append(line)
    return "\n".join(body)


def touches(text: str) -> dict[str, list[str]]:
    line = next(line for line in text.splitlines() if line.startswith("Touches: "))
    groups = [group.split("=", 1) for group in line.removeprefix("Touches: ").split("; ")]
    return {name: values.split(",") for name, values in groups}


def test_the_reason_is_a_placeholder_under_the_principle_and_the_touches_line_names_it() -> None:
    text = block()

    reason = section(text, "### Reason")
    assert PRINCIPLE.title in reason
    assert touches(text)["principles"] == [PRINCIPLE.identifier]
    assert f"Calibration: {PROPOSAL}" in text.splitlines()


def test_the_touches_line_names_the_switched_types_and_the_themes_they_belong_to() -> None:
    found = touches(block())

    assert found["types"] == sorted(name.partition("=")[0] for name in TRIED)
    assert found["themes"] == [THEME.name]


def test_a_changed_scaling_touches_its_measure_its_kinds_and_shows_in_the_change() -> None:
    found = rows()
    index = index_of(found)
    scaled = next(name for name, kind in index["kinds"].items() if kind["scaling"])
    scaling = index["kinds"][scaled]["scaling"]
    rise = index["scalings"][scaling]["rise"] * 2

    text = block((), rises=[f"{scaling}={rise}"])

    assert touches(text)["scalings"] == [scaling]
    assert touches(text)["measures"] == [index["scalings"][scaling]["measure"]]
    assert scaled in touches(text)["types"]
    assert f"Scaling.{scaling.upper()}" in section(text, "### Change")


def test_the_state_section_carries_the_hash() -> None:
    found = rows()
    index = index_of(found)
    state = report_state(None, StateFlags(type_bases=list(TRIED)), index)

    assert f"`{encode_state(state, index)}`" in section(block(), "### State")


def test_verdict_changes_list_the_worsened_ones_first() -> None:
    verdicts = section(block(), "#### Must-tell verdict changes")
    changes = [line for line in verdicts.splitlines() if line.startswith("| c |")]

    assert changes, "the tried state changes a verdict"
    marks = [line.rstrip(" |").rsplit("| ", 1)[-1] for line in changes]
    assert marks == sorted(marks, key=lambda mark: mark != "worsened")
    assert "worsened" in marks


def test_the_effect_carries_the_period_headline_crowding_and_smells() -> None:
    effect = section(block(), "### Effect")

    assert "#### Period headline" in effect
    assert "entered" in section(effect, "#### Crowding")
    assert "#### Smells raised and cleared" in effect


def test_coverage_labels_each_touched_type_and_marks_a_thin_one_unconfirmed() -> None:
    coverage = section(block(), "### Coverage")

    for name in TRIED:
        line = next(line for line in coverage.splitlines() if f"| {name.partition('=')[0]} |" in line)
        assert THIN in line and UNCONFIRMED in line


def test_a_declared_draft_share_adds_its_own_section() -> None:
    assert "### Draft shares" not in block()
    drafted = section(block(drafts=True), "### Draft shares")
    assert all(draft.name in drafted for draft in DRAFTS)


def test_without_a_principle_the_reason_asks_for_one_and_the_touches_line_has_no_principles() -> None:
    text = block(principles=())

    assert "--principle" in section(text, "### Reason")
    assert "principles" not in touches(text)


def test_an_unknown_or_repeated_principle_is_an_error() -> None:
    index = index_of(rows())
    with pytest.raises(EvidenceError, match="nowhere"):
        parse_principles(["nowhere"], index)
    with pytest.raises(EvidenceError, match="twice"):
        parse_principles([PRINCIPLE.identifier, PRINCIPLE.identifier], index)


def test_at_the_codes_state_nothing_is_touched_but_the_principle() -> None:
    text = block(())

    assert set(touches(text)) == {"principles"}
    assert "Every scaling" in section(text, "### Change")


def test_the_evidence_block_is_current(assert_golden: AssertGolden) -> None:
    assert_golden(block(), GOLDEN / "tried.md")


def test_a_context_rule_switched_off_touches_its_type_and_the_snippet_says_to_remove_the_rule() -> None:
    found = rows()
    index = index_of(found)
    ruled = next(iter(index["kinds"]))
    index["kinds"][ruled] = {**index["kinds"][ruled], "rule": "judged"}
    state = report_state(None, StateFlags(rules_off=[ruled]), index)
    text = evidence_block(
        CalibrationTable(index, {"c": found}, {"c": []}),
        state,
        state_hash=encode_state(state, index),
        must_tell=inputs(LIST),
        principles=(),
    )

    assert ruled in touches(text)["types"]
    assert "rules=" not in text.split("\n", 4)[3]
    assert f"# {ruled}: remove" in section(text, "### Change")
    assert f"rule={ruled}" in section(text, "### State")


def test_a_tried_novelty_touches_its_type_and_the_snippet_states_it() -> None:
    found = rows()
    index = index_of(found)
    novel = next(iter(index["kinds"]))
    state = report_state(None, StateFlags(novelties=[f"{novel}=3"]), index)
    text = evidence_block(
        CalibrationTable(index, {"c": found}, {"c": []}),
        state,
        state_hash=encode_state(state, index),
        must_tell=inputs(LIST),
        principles=(),
    )

    assert novel in touches(text)["types"]
    assert f"# {novel}: novelty=Novelty(3, ...)" in section(text, "### Change")
    assert f"novelty={novel}:3" in section(text, "### State")
