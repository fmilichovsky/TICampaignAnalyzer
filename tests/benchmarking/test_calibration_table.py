"""The calibration table over the synthetic politics sequence: rows, wrapper files and the index."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from tests.benchmark_support import synthetic_samples
from tests.benchmarking.calibration_support import SEQUENCE, check_rows, saves
from tests.narrative.support import atomic, faction, nation, situation, unification
from tests.narrative.test_body_significance import EARTH, JUPITER, operation
from tinarrative.benchmarking.calibration import table
from tinarrative.benchmarking.calibration.progress import ProgressSnapshot
from tinarrative.benchmarking.calibration.table import (
    SCHEMA_VERSION,
    CalibrationTableError,
    _row,
    build_index,
    explained_by,
    extract_all,
    extract_campaign,
    kind_entry,
    name_history,
    read_campaign,
    read_index,
    read_nation_fields,
    reason_entry,
    type_kinds,
    write_campaign,
    write_nation_fields,
)
from tinarrative.benchmarking.manifest import MANIFEST, extractable_campaigns, prefix_of
from tinarrative.kinds import KINDS
from tinarrative.kinds.registry import kind_for
from tinarrative.model.body_significance import BodySignificance
from tinarrative.model.events import SIGNIFICANCE_ORDER, Role
from tinarrative.model.kinds import Novelty, Reason
from tinarrative.model.principles import Principle
from tinarrative.model.values import FrozenMap
from tinarrative.narrative import NARRATIVE_RULES, default_member_gates
from tinarrative.narrative.measures import MEASURES
from tinarrative.narrative.novelty import occurrences
from tinarrative.narrative.scalings import DEFAULT_WIDTH, SCALINGS, UNEXAMINED
from tinarrative.narrative.shares import SaveShares
from tinarrative.narrative.significance import IntervalShares, decide
from tinarrative.sequence import narrative_events, plan_sequence, run_sequence, survey


@pytest.fixture(scope="module")
def rows() -> list[dict]:
    return extract_campaign(saves())["events"]


def test_every_event_becomes_a_row_with_its_own_score_and_level(rows: list[dict]) -> None:
    intervals = list(run_sequence(plan_sequence([survey(path) for path in saves()]), inferred=True))
    events = [event for interval in intervals for event in interval.events()] + narrative_events(intervals)

    assert [row["id"] for row in rows].count(events[0].id) == 1
    assert sorted(row["id"] for row in rows) == sorted(event.id for event in events)
    expected = {event.id: (event.score, event.significance.value) for event in events}
    assert {row["id"]: (row["score"], row["level"]) for row in rows} == expected
    assert {row["id"]: row["rule"] for row in rows} == {event.id: event.context_rule for event in events}
    check_rows(rows)


def test_every_row_carries_its_occurrence_as_the_code_counts_it_and_a_trivial_one_none(rows: list[dict]) -> None:
    intervals = list(run_sequence(plan_sequence([survey(path) for path in saves()]), inferred=True))
    events = [event for interval in intervals for event in interval.events()] + narrative_events(intervals)
    places = occurrences(events)

    assert {row["id"]: row["occurrence"] for row in rows} == {event.id: places.get(event.id) for event in events}
    assert all((row["occurrence"] is None) is (row["level"] == "trivial") for row in rows)
    assert any(row["occurrence"] == 2 for row in rows)


def test_the_kinds_map_holds_a_declared_novelty_as_its_occurrences(monkeypatch: pytest.MonkeyPatch) -> None:
    plain = next(kind for kind in KINDS.values() if not kind.is_prefix)
    novel = replace(plain, novelty=Novelty(4, UNEXAMINED))
    # No real kind declares a novelty, and the registry the table reads has no public seam to declare one.
    monkeypatch.setattr(table, "kind_for", lambda event_type: novel if event_type == plain.event_type else None)

    assert type_kinds([plain.event_type])[plain.event_type]["novelty"] == 4


def test_a_share_row_keeps_the_unrounded_share(rows: list[dict]) -> None:
    shares = [share["share"] for row in rows for share in row["shares"]]

    assert all(isinstance(share, float) for share in shares)
    assert all(not row["shares"] or len(row["shares"]) == 1 for row in rows)


def test_a_campaign_file_round_trips_exactly(tmp_path: Path, rows: list[dict]) -> None:
    path = write_campaign(tmp_path, "politics", {"events": rows, "drafts": []})

    assert path.read_text(encoding="utf-8").startswith('window.TI_CALIBRATION.campaigns["politics"] = {')
    assert read_campaign(path) == {"events": json.loads(json.dumps(rows)), "drafts": []}


@pytest.mark.parametrize(
    "text",
    [
        "{}",
        'window.TI_CALIBRATION.campaigns["politics"] = {"events":[]}',
        'window.TI_CALIBRATION.campaigns["other"] = {"events":[]};',
        'window.TI_CALIBRATION.campaigns["politics"] = {"events":[;',
        'window.TI_CALIBRATION.campaigns["politics"] = [];',
    ],
)
def test_a_malformed_wrapper_fails_with_a_clear_error(tmp_path: Path, text: str) -> None:
    path = tmp_path / "politics.js"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(CalibrationTableError, match="politics.js"):
        read_campaign(path)


def test_the_index_carries_the_registry_the_rules_and_the_caller_key() -> None:
    # A test of build_index itself.
    index = build_index(["politics"], key="k1", extracted_at="2030-01-01T00:00:00+00:00", kinds={}, drafts=())

    assert set(index) == {
        "names",
        "world",
        "schema_version",
        "campaigns",
        "key",
        "extracted_at",
        "layers",
        "member_gates",
        "constants",
        "measures",
        "principles",
        "scalings",
        "kinds",
        "drafts",
    }
    assert index["schema_version"] == SCHEMA_VERSION
    assert index["key"] == "k1"
    assert set(index["measures"]) == {measure.value for measure in MEASURES}
    assert {name: spec["measure"] for name, spec in index["scalings"].items()} == {
        scaling.value: spec.measure.value for scaling, spec in SCALINGS.items()
    }
    assert {name: (spec["rise"], spec["drop"], spec["reason"]) for name, spec in index["scalings"].items()} == {
        scaling.value: (spec.rise, spec.drop, reason_entry(spec.reason)) for scaling, spec in SCALINGS.items()
    }
    assert {gate["member_type"] for gate in index["member_gates"]} == {
        gate.member_type for gate in default_member_gates().values()
    }
    emitted = {rule.name: sorted(rule.emitted_types) for rule in NARRATIVE_RULES}
    assert all(gate["group_types"] == emitted[gate["rule"]] for gate in index["member_gates"])
    assert index["layers"] and min(index["layers"].values()) >= 1
    assert index["constants"]["score_min"] == 0
    assert index["constants"]["score_max"] == 100
    assert index["constants"]["neighbours"] == 5
    assert index["constants"]["default_width"] == DEFAULT_WIDTH
    assert index["constants"]["package_level"] in index["constants"]["level_bands"]


def test_extraction_writes_the_index_and_skips_a_prefix_campaign(tmp_path: Path) -> None:
    samples = synthetic_samples(tmp_path)
    manifest = json.loads((samples / MANIFEST).read_text(encoding="utf-8"))
    manifest["campaigns"]["politics"]["prefix_of"] = "longer"
    (samples / MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    assert prefix_of(samples, "politics") == "longer"
    assert extractable_campaigns(samples) == {}

    del manifest["campaigns"]["politics"]["prefix_of"]
    (samples / MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    out = tmp_path / "out"
    names = extract_all(samples, out, key="k", now=datetime(2030, 1, 1, tzinfo=UTC))

    assert names == ["politics"]
    index = read_index(out / "index.js")
    events = read_campaign(out / "tables" / "politics.js")["events"]
    assert index["campaigns"] == ["politics"]
    assert set(index["kinds"]) == {row["type"] for row in events}
    check_rows(events)


def test_workers_extract_the_same_table_as_one_process_and_report_every_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tinarrative.sequence.MIN_CHUNK_INTERVALS", 1)  # two chunks over the three fixture saves
    samples = synthetic_samples(tmp_path)
    stamp = datetime(2030, 1, 1, tzinfo=UTC)
    snapshots: list[ProgressSnapshot] = []

    extract_all(samples, tmp_path / "one", key="k", now=stamp, jobs=1)
    extract_all(samples, tmp_path / "two", key="k", now=stamp, jobs=2, on_progress=snapshots.append)

    def written(directory: Path) -> dict[Path, bytes]:
        return {path.relative_to(directory): path.read_bytes() for path in sorted(directory.rglob("*.js"))}

    assert written(tmp_path / "two") == written(tmp_path / "one")
    # Each save is credited by its own phase as it finishes, not topped up when the phase ends.
    reported = {
        phase: max(step.done for snapshot in snapshots for step in snapshot.campaigns if step.phase == phase)
        for phase in ("survey", "sequence")
    }
    assert reported == {"survey": len(SEQUENCE), "sequence": len(SEQUENCE)}


def test_the_kinds_map_holds_each_types_code_base_level_rule_and_scaling() -> None:
    # Whichever kinds have a rule, none and a scaling today: a calibration change picks others, never fails it.
    exact = [kind for kind in KINDS.values() if not kind.is_prefix]
    ruled = next(kind for kind in exact if kind.rule is not None)
    plain = next(kind for kind in exact if kind.rule is None)
    scaled = next(kind for kind in exact if kind.scaling is not None)
    adjusted = next(kind for kind in exact if kind.body_adjustment is not None)
    kinds = type_kinds([ruled.event_type, plain.event_type, ruled.event_type, scaled.event_type, adjusted.event_type])

    assert kinds == {
        kind.event_type: {
            "base": kind.base.value,
            "reason": reason_entry(kind.reason),
            "rule": None if kind.rule is None else kind.rule.value,
            "scaling": None if kind.scaling is None else kind.scaling.value,
            "novelty": None if kind.novelty is None else kind.novelty.lasts,
            "place": None if kind.place is None else kind.place.value,
            "body_adjustment": None
            if kind.body_adjustment is None
            else {tier.value: levels for tier, levels in kind.body_adjustment.levels},
        }
        for kind in sorted((ruled, plain, scaled, adjusted), key=lambda kind: kind.event_type)
    }
    assert ruled.rule is not None and kinds[ruled.event_type]["rule"] == ruled.rule.value
    assert plain.rule is None and kinds[plain.event_type]["rule"] is None
    assert scaled.scaling is not None and kinds[scaled.event_type]["scaling"] == scaled.scaling.value
    with pytest.raises(CalibrationTableError, match="no.such"):
        type_kinds(["no.such"])


def test_a_kind_entry_at_a_base_alone_declares_nothing_else() -> None:
    assert kind_entry("minor") == {
        "base": "minor",
        "reason": reason_entry(UNEXAMINED),
        "rule": None,
        "scaling": None,
        "novelty": None,
        "place": None,
        "body_adjustment": None,
    }


def test_a_reason_entry_holds_its_principle_what_applies_it_its_revision_and_its_status() -> None:
    stated = Reason(Principle.THE_ORDINARY_INSTANCE, "the rise of a regional power", revision=1)
    assert reason_entry(stated) == {
        "principle": stated.principle.identifier,
        "because": stated.because,
        "revision": stated.revision,
        "status": "stale" if stated.stale else "examined",
    }
    assert reason_entry(UNEXAMINED) == {"principle": None, "because": None, "revision": None, "status": "unexamined"}
    principles = build_index([], key="k", extracted_at="", kinds={})["principles"]  # a test of build_index itself
    assert principles == {
        principle.identifier: {"title": principle.title, "revision": principle.revision} for principle in Principle
    }


def test_a_narrative_row_without_a_share_keeps_its_own_base_when_cited_events_raise_its_level() -> None:
    intervals = list(run_sequence(plan_sequence([survey(path) for path in saves()]), inferred=True))
    event = next(item for item in narrative_events(intervals) if item.significance_basis is None)
    own = decide(kind_for(event.event_type), event)[0]
    top = SIGNIFICANCE_ORDER[-1]
    # Through the row seam: no fixture has a share-less narrative event that its cited events raise.
    raised = _row(replace(event, significance=top, score=top.band[1]), "narrative")

    assert own is not top
    assert raised["base"] == own.base


def test_a_row_lists_its_entities_as_id_and_name_or_null() -> None:
    # Through the row seam: the plain label itself is covered in tests/kinds/test_plain_lines.py.
    named, unnamed = nation("20", "Northland"), nation("21")
    event = atomic(
        "nation.appeared/nation:20", "2032-01-01T00:00:00", entities=(named, unnamed), attributes=(("side", "after"),)
    )
    row = _row(event, "atomic")

    assert row["entities"] == [
        {"id": "nation:20", "name": "Northland", "role": None},
        {"id": "nation:21", "name": None, "role": None},
    ]


def test_a_narrative_row_names_each_entitys_role_the_holders_of_each_role_and_its_interval_dates(
    rows: list[dict],
) -> None:
    takeover = next(row for row in rows if row["id"].startswith("faction.takeover/nation:20/faction:15@"))
    claims = next(row for row in rows if row["id"].startswith("nation.claims_declared/"))
    atomic_row = next(row for row in rows if row["tier"] == "atomic")

    assert {entity["id"]: entity["role"] for entity in takeover["entities"]} == {
        "faction:15": "actor",
        "nation:20": "target",
        "faction:16": "loser",
    }
    assert takeover["roles"] == {"actor": ["faction:15"], "target": ["nation:20"], "loser": ["faction:16"]}
    assert len(claims["roles"]["target"]) == 1
    assert takeover["intervals"] == [
        {"key": "2032-04-01T00:00:00", "start": "2032-01-01T00:00:00", "end": "2032-04-01T00:00:00"}
    ]
    assert {entity["role"] for entity in atomic_row["entities"]} <= {None}
    assert atomic_row["roles"] is None
    assert [item["key"] for item in atomic_row["intervals"]] == [atomic_row["interval"]]


def test_a_multi_interval_row_lists_every_interval_with_its_own_dates(rows: list[dict]) -> None:
    wave = next(row for row in rows if len(row["intervals"]) > 1)

    assert all(item["start"] < item["end"] for item in wave["intervals"])
    assert [item["end"] for item in wave["intervals"]] == sorted(item["end"] for item in wave["intervals"])


def test_an_event_a_reading_or_a_shift_covers_is_explained_by_it() -> None:
    key = "2032-04-01T00:00:00"
    north, south, resistance = nation("20", "North"), nation("21", "South"), faction("15", "Resistance")
    gain = atomic("nation.territory_gained/nation:21", key, entities=(south,), attributes=(("counterparts", (north,)),))
    elsewhere = atomic("nation.territory_gained/nation:20", key, entities=(north,))
    reading = unification(key, south, north, not_before="2032-01-01T00:00:00")
    crossing = atomic(
        "nation.band_crossed/nation:20",
        key,
        entities=(north,),
        attributes=(
            ("statistic", "unrest"),
            ("before", 2.5),
            ("after", 3.5),
            ("causes", FrozenMap((("UnrestReason_Coup", 1.0),))),
        ),
    )
    takeover = replace(
        atomic(
            "faction.takeover/nation:20/faction:15", key, entities=(resistance, north), attributes=(("cause", "Coup"),)
        ),
        intervals=(key,),
        roles=((Role.ACTOR, resistance), (Role.TARGET, north)),
    )

    found = explained_by([gain, elsewhere, crossing], [reading, takeover])

    assert found == {gain.id: reading.id, crossing.id: takeover.id}


def test_a_renamed_entity_lists_its_names_with_the_saves_that_show_them() -> None:
    old, new = nation("30", "Russia"), nation("30", "Eurasian Union")
    steady = nation("31", "Steady")
    reports = [
        situation("2032-01-01T00:00:00", nations=[old, steady]),
        situation("2032-04-01T00:00:00", nations=[old, steady]),
        situation("2032-07-01T00:00:00", nations=[new, steady]),
    ]

    assert name_history(reports) == {
        "nation:30": [
            {"name": "Russia", "first": "2032-01-01T00:00:00", "last": "2032-04-01T00:00:00"},
            {"name": "Eurasian Union", "first": "2032-07-01T00:00:00", "last": "2032-07-01T00:00:00"},
        ]
    }


def test_the_index_carries_each_campaigns_name_history() -> None:
    history = {"politics": {"nation:30": [{"name": "Russia", "first": "a", "last": "b"}]}}
    # A test of build_index itself.
    index = build_index(["politics"], key="k", extracted_at="t", kinds={}, names=history)

    assert index["names"] == history
    assert build_index(["politics"], key="k", extracted_at="t", kinds={})["names"] == {}


def test_the_extraction_keeps_each_saves_nation_values_in_the_tables_order(tmp_path: Path) -> None:
    document = extract_campaign(saves())
    kept = document["nation_fields"]

    assert [save["save"] for save in kept] == [path.name for path in saves()]
    assert all(save["nations"] for save in kept)
    for save in kept:
        for values in save["nations"].values():
            assert all(not isinstance(value, dict) for value in values.values())
            assert not any(name == "publicOpinion" or name.startswith("tracker_") for name in values)
    out = tmp_path / "out"
    write_nation_fields(out, "politics", kept)
    assert read_nation_fields(out, "politics") == kept
    with pytest.raises(CalibrationTableError, match="--rebuild"):
        read_nation_fields(out, "missing")


def test_a_row_of_a_kind_with_a_place_reading_records_its_most_significant_theatre_tier() -> None:
    # The fixture saves hold no space operation, so the row's tier is read through the step that fills it in.
    tiers = {JUPITER: BodySignificance.FRONTIER, EARTH: BodySignificance.NOTABLE}
    interval = IntervalShares(SaveShares(theatres=tiers), SaveShares(theatres=tiers))
    placed = replace(operation(EARTH, JUPITER), intervals=("i",))
    unplaced = replace(placed, event_type="nation.renamed")

    assert table._theatre_tier(placed, True, {"i": interval}) == BodySignificance.FRONTIER.value
    assert table._theatre_tier(placed, True, {}) is None
    assert kind_for(unplaced.event_type).place is None  # type: ignore[union-attr]
    assert table._theatre_tier(unplaced, True, {"i": interval}) is None
