"""Complete annexations from two snapshots through the narrator package."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest

from tests.reconstruction.test_territorial_rules import territory_pair
from tinarrative.config import DEFAULT_SETTINGS
from tinarrative.grouping import group_saves
from tinarrative.rendering.json_report import build_document
from tinarrative.sequence import SaveRef, narrative_events, plan_sequence, run_sequence


def narrative(
    *,
    split: bool = False,
    armed: int = 1,
    gain: int = 1,
    partial: bool = False,
    evidence: bool = True,
    second: bool = True,
) -> list[dict[str, Any]]:
    moves = {"40": ("21", "20")}
    kept = {"20": ("30",)}
    if partial:
        kept["21"] = ("31",)
    if split:
        moves["41"] = ("21", "23")
        kept["23"] = ("33",)
    flags = [key for key in moves if evidence and (key == "40" or second)]
    before, after, _ = territory_pair(
        moves,
        kept=kept,
        nation_before={"21": {"numNuclearWeapons": armed}, "20": {"numNuclearWeapons": 8}},
        nation_after={"21": {"numNuclearWeapons": 0}, "20": {"numNuclearWeapons": 8 + gain}},
        region_before={key: {"isBeingAnnexed": True} for key in flags},
        region_after={key: {"isBeingAnnexed": False} for key in flags},
    )
    saves = {save.source: save for save in (before, after)}
    plan = plan_sequence(SaveRef(key, key, datetime.fromisoformat(str(save.date))) for key, save in saves.items())
    intervals = list(run_sequence(plan, inferred=True, load=saves.__getitem__))
    document = build_document(
        plan,
        intervals,
        campaign=group_saves(plan.saves)[0],
        settings=DEFAULT_SETTINGS,
        narrative=narrative_events(intervals),
    )
    return document["narrative"]


def account(**options: Any) -> list[dict[str, Any]]:
    return [event for event in narrative(**options) if event["event_type"] == "nation.conquest"]


def test_a_whole_annexation_names_the_inherited_arsenal_and_actual_counts() -> None:
    (event,) = account()
    assert {(item["role"], item["entity"]["ref"]) for item in event["roles"]} == {
        ("actor", "nation:20"),
        ("target", "nation:21"),
        ("location", "region:40"),
    }
    facts = event["attributes"]
    assert (facts["inherited_warheads"], facts["arsenal_before"], facts["arsenal_after"]) == (1, 8, 9)


@pytest.mark.parametrize(("armed", "gain"), [(0, 0), (1, 0), (1, 2)])
def test_conquest_does_not_require_or_assume_an_arsenal_transfer(armed: int, gain: int) -> None:
    (event,) = account(armed=armed, gain=gain)
    assert "inherited_warheads" not in event["attributes"]


def test_a_partition_names_each_recipients_own_regions_without_assigning_the_arsenal() -> None:
    (event,) = account(split=True)
    assert {
        gain["recipient"]["ref"]: [region["ref"] for region in gain["regions"]]
        for gain in event["attributes"]["acquisitions"]
    } == {"nation:20": ["region:40"], "nation:23": ["region:41"]}
    assert "inherited_warheads" not in event["attributes"]


def test_a_conquest_requires_evidence_for_every_remaining_region() -> None:
    assert not account(partial=True)
    assert not account(evidence=False)
    assert not account(split=True, second=False)


def test_a_partition_does_not_credit_the_losers_arsenal_to_a_recipients_buildup() -> None:
    events = narrative(split=True, armed=2, gain=10)
    (buildup,) = [event for event in events if event["event_type"] == "nation.nuclear_buildup"]
    assert "transferred" not in buildup["attributes"]
    assert all(event["event_type"] != "nation.nuclear_disarmament" for event in events)
