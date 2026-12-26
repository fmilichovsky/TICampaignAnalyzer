"""The calibration table extracts every sample campaign with a consistent row schema and replays to the pipeline, and
the report's views agree on it."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.benchmarking.calibration_support import (
    calibration_document,
    check_cached_answers,
    check_parity,
    check_rows,
    page_session,
    random_states,
)
from tests.samples import SAMPLES
from tinarrative.benchmarking.calibration.must_tell import load_inputs
from tinarrative.benchmarking.calibration.replay import load
from tinarrative.benchmarking.calibration.smells import FRAGMENTED
from tinarrative.benchmarking.calibration.state import default_state

pytestmark = pytest.mark.samples


def test_a_sample_campaign_extracts_to_consistent_rows_that_replay_to_the_pipeline(calibration_table: Path) -> None:
    table = load(calibration_table)
    tables, drafts = table.rows, table.drafts
    [rows] = tables.values()
    [shadows] = drafts.values()

    check_rows(rows, shadows)
    check_parity(rows)


def test_a_long_lived_server_answers_a_sample_campaign_as_a_fresh_server_does(calibration_table: Path) -> None:
    table = load(calibration_table)
    index, tables = table.index, table.rows

    session = page_session(index, tables)
    # Every few sweep steps, for the run time, then every state after the sweep.
    bodies = [*session[:13:3], *session[13:], *random_states(index, tables, 683, 3)]

    check_cached_answers(calibration_table, bodies)


def test_every_fragmented_must_tell_entry_of_a_sample_campaign_raises_its_smell(calibration_table: Path) -> None:
    table = load(calibration_table)
    index, tables, drafts = table.index, table.rows, table.drafts
    [name] = tables
    inputs = load_inputs(SAMPLES, [name])
    if inputs.lists[name] is None:
        pytest.skip("the campaign has no must-tell list")

    document = calibration_document(
        index, tables, drafts, default_state(index), views=("must-tell", "smells"), must_tell=inputs, period="year"
    )

    entries = document["views"]["must-tell"]["campaigns"][name]["entries"]
    raised = [item["entry"] for item in document["views"]["smells"]["smells"] if item["smell"] == "fragmentation"]
    assert raised == [entry["title"] for entry in entries if entry["fragmentation"]["replay"] >= FRAGMENTED]
