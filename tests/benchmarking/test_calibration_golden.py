"""The golden calibration table is current, and holds the cases the replay and server tests rely on."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from tests.benchmarking.calibration_golden import check_golden_table, golden_tables
from tests.golden import UPDATE_OPTION
from tinarrative.benchmarking.calibration.replay import SCHEMA_VERSION, CalibrationTable, load, replay
from tinarrative.benchmarking.calibration.state import default_state
from tinarrative.benchmarking.calibration.table import ReplayError, write_campaign, write_index


def test_the_golden_calibration_table_is_current(pytestconfig: pytest.Config, tmp_path: Path) -> None:
    check_golden_table(tmp_path, update=bool(pytestconfig.getoption(UPDATE_OPTION)))


def test_the_golden_table_moves_members_and_cut_offs_when_the_state_changes(golden_table: CalibrationTable) -> None:
    index, tables = golden_table.index, golden_table.rows
    code = default_state(index)
    power = code.rises["power"]

    def verdicts(factor: float) -> set[str]:
        state = replace(code, rises={**code.rises, "power": power * factor})
        return {member["verdict"] for member in replay(index, tables, state)["campaigns"]["alpha"]["members"]}

    assert verdicts(1.0) == {"keeps_members"}
    assert verdicts(10**-0.2) == {"keeps_members", "loses_members", "falls_apart"}
    assert "could_become_member" in verdicts(10**0.5)
    assert [cutoff["step"] for cutoff in replay(index, tables, code)["cutoffs"]["power"]] == [-2, -1, 1, 2, 3]
    assert {event["decided_by"] for event in replay(index, tables, code)["campaigns"]["alpha"]["events"]} > {"land"}


def test_a_table_at_the_previous_schema_is_refused_with_the_rebuild_hint(
    golden_table: CalibrationTable, tmp_path: Path
) -> None:
    index = golden_table.index
    old = {**index, "schema_version": index["schema_version"] - 1}
    write_index(tmp_path, old)
    for name, document in golden_tables().items():
        write_campaign(tmp_path, name, document)

    with pytest.raises(ReplayError, match=rf"schema {SCHEMA_VERSION - 1}.*calibrate report --rebuild"):
        load(tmp_path)
