"""Golden-output and exit-code coverage for ``tinarrative events``."""

from __future__ import annotations

import io
import json
import re
import shutil
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from tests.fixtures import FIXTURES_ROOT
from tests.golden import AssertGolden
from tests.sequence.campaign_variants import write_campaign
from tinarrative import campaign_analysis, cli
from tinarrative.cli import (
    EXIT_CONFIG_ERROR,
    EXIT_INPUT_ERROR,
    EXIT_OUTPUT_ERROR,
    EXIT_SUCCESS,
    EXIT_UNSUPPORTED_INPUT,
    EXIT_USAGE_ERROR,
    main,
)
from tinarrative.config import CONFIG_ENV_VAR, DEFAULT_SETTINGS
from tinarrative.kinds import is_evidence
from tinarrative.model.events import Significance
from tinarrative.picker import PROMPT

FIXTURE_SET = "terra_invicta_json_v1"
FIXTURE_DIR = FIXTURES_ROOT / "io" / FIXTURE_SET
EXPECTED_DIR = FIXTURES_ROOT / "sequence" / FIXTURE_SET
SHUFFLED = ["politics_reverted.json", "politics_before.json", "politics_after.json"]
"""The three-save politics sequence, out of order on purpose."""
MARKDOWN_GOLDENS = [
    ("md", []),
    ("inferred.md", ["--inferred"]),
    ("changes.md", ["--changes"]),
    ("narrative.md", ["--narrative"]),
    ("narrative.major.md", ["--narrative", "--min-significance", "major"]),
    ("narrative.constituents.md", ["--narrative", "--constituents", "all"]),
    ("narrative.evidence.md", ["--narrative", "--constituents", "evidence"]),
]


@pytest.mark.parametrize(("suffix", "flags"), MARKDOWN_GOLDENS)
def test_events_matches_the_golden_report(
    suffix: str,
    flags: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    assert_golden: AssertGolden,
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)  # bare file names keep machine paths out of the golden

    assert main(["events", *flags, *SHUFFLED]) == EXIT_SUCCESS
    first = capsys.readouterr()
    assert main(["events", *flags, *reversed(SHUFFLED)]) == EXIT_SUCCESS
    second = capsys.readouterr()

    assert_golden(first.out, EXPECTED_DIR / f"politics_sequence.expected.{suffix}")
    assert second.out == first.out
    assert re.fullmatch(r"tinarrative events: parsing and processing took \d+\.\d+s\n", first.err)
    assert re.fullmatch(r"tinarrative events: parsing and processing took \d+\.\d+s\n", second.err)


def test_every_golden_report_has_a_test() -> None:
    narrator = "politics_sequence.expected.narrator_messages.json"  # tests/narrator/test_request.py
    assert sorted(path.name for path in EXPECTED_DIR.iterdir()) == sorted(
        [f"politics_sequence.expected.{suffix}" for suffix, _ in MARKDOWN_GOLDENS] + [narrator]
    )


def test_non_default_settings_are_named_in_the_narrative_section(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)
    config = tmp_path / "settings.toml"
    config.write_text("[events]\nepisode_gap_days = 0\ntop_nations = 1\n", encoding="utf-8")

    assert main(["events", "--narrative", "--config", str(config), *SHUFFLED]) == EXIT_SUCCESS

    line = "Built with non-default settings: `events.episode_gap_days = 0`, `events.top_nations = 1`.\n\n"
    assert line in capsys.readouterr().out


def test_the_config_flag_wins_over_the_environment_and_a_bad_file_exits_with_the_config_code(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)
    good = tmp_path / "good.toml"
    good.write_text("[events]\ntop_nations = 3\n", encoding="utf-8")
    bad = tmp_path / "bad.toml"
    bad.write_text("[events]\ntop_nation = 3\n", encoding="utf-8")

    monkeypatch.setenv(CONFIG_ENV_VAR, str(bad))
    assert main(["events", "--format", "json", "--narrative", "--config", str(good), *SHUFFLED]) == EXIT_SUCCESS
    assert json.loads(capsys.readouterr().out)["settings"]["events"]["top_nations"] == 3

    assert main(["events", *SHUFFLED]) == EXIT_CONFIG_ERROR
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "unknown setting 'events.top_nation'" in captured.err

    assert main(["events", "--config", str(tmp_path / "missing.toml"), *SHUFFLED]) == EXIT_CONFIG_ERROR
    assert "cannot read settings" in capsys.readouterr().err


def test_json_report_lists_narrative_events_only_when_asked(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)

    assert main(["events", "--format", "json", *SHUFFLED]) == EXIT_SUCCESS
    plain = json.loads(capsys.readouterr().out)
    assert main(["events", "--format", "json", "--narrative", *SHUFFLED]) == EXIT_SUCCESS
    narrative = json.loads(capsys.readouterr().out)

    assert plain["narrative"] is None and plain["settings"] is None
    # Without the atomic stream, a narrative event names only the narrative events it builds on.
    listed = {event["id"] for event in narrative["narrative"]}
    assert narrative["narrative"]
    assert all(set(event.get("constituents", ())) <= listed for event in narrative["narrative"])
    assert narrative["settings"] == {"events": DEFAULT_SETTINGS.to_dict()["events"]}
    assert all(interval["inferred"] is not None for interval in narrative["intervals"])


def test_json_report_lists_saves_and_intervals_with_unique_qualified_ids(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)

    assert main(["events", "--format", "json", "--inferred", *SHUFFLED]) == EXIT_SUCCESS
    report = json.loads(capsys.readouterr().out)

    assert [save["source"] for save in report["saves"]] == [
        "politics_before.json",
        "politics_after.json",
        "politics_reverted.json",
    ]
    assert [(interval["before"], interval["after"]) for interval in report["intervals"]] == [
        ("politics_before.json", "politics_after.json"),
        ("politics_after.json", "politics_reverted.json"),
    ]
    ids = [event["id"] for interval in report["intervals"] for event in interval["events"] + interval["inferred"]]
    assert len(ids) == len(set(ids))
    for interval in report["intervals"]:
        own = {event["id"] for event in interval["events"]}
        for event in interval["events"] + interval["inferred"]:
            assert event["id"].endswith("@" + interval["key"])
            assert set(event["constituents"]) <= own
    refs = [ref for interval in report["intervals"] for event in interval["events"] for ref in event["entities"]]
    assert refs and all(ref["name"].startswith("Fixture ") for ref in refs)
    attribute_refs = [
        value
        for interval in report["intervals"]
        for event in interval["events"]
        for value in event["attributes"].values()
        if isinstance(value, dict) and "ref" in value
    ]
    assert attribute_refs and all("name" in ref for ref in attribute_refs)
    dates = [save["situation"]["date"] for save in report["saves"]]
    assert dates == [save["date"] for save in report["saves"]]
    assert all(save["situation"]["nations"] for save in report["saves"])
    assert all("situation" not in interval for interval in report["intervals"])


def test_json_report_without_inferred_says_so(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)

    assert main(["events", "--format", "json", *SHUFFLED]) == EXIT_SUCCESS
    report = json.loads(capsys.readouterr().out)

    assert [interval["inferred"] for interval in report["intervals"]] == [None, None]


def test_json_report_carries_the_literal_changes_only_when_asked(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)

    assert main(["events", "--format", "json", "--changes", *SHUFFLED]) == EXIT_SUCCESS
    report = json.loads(capsys.readouterr().out)
    assert main(["events", "--format", "json", *SHUFFLED]) == EXIT_SUCCESS
    plain = json.loads(capsys.readouterr().out)

    for interval in report["intervals"]:
        assert len(interval["state_changes"]) == interval["changes"] > 0
        for change in interval["state_changes"]:
            assert set(change) >= {"domain", "entity_id", "field", "kind", "description", "before_location"}
            assert change["after_location"]["save_id"] == interval["after"]
    assert [interval["state_changes"] for interval in plain["intervals"]] == [None, None]


def test_inferred_events_are_listed_apart_and_filtered_by_significance(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)
    argv = ["events", "--inferred", "--min-significance", "major", "politics_before.json", "politics_after.json"]

    assert main(argv) == EXIT_SUCCESS
    out = capsys.readouterr().out

    inferred = out.split("#### Inferred events\n", 1)[1].split("\n#### Objective analyzer results\n", 1)[0]
    key = "@2032-04-01T00:00:00"
    assert (
        "- Fixture Northland (nation:20) annexed 1 region of Fixture Southland (nation:21) (confidence: `medium`)\n"
        in inferred
    )
    assert (
        f"  - from `region.nation_changed/region:42{key}`: Fixture South (region:42) nation: "
        f"Fixture Southland (nation:21) -> Fixture Northland (nation:20)\n" in inferred
    )
    # The fixture world is tiny, so the share of the region lifts the territory events to major as well.
    assert "gained 1 region" in inferred
    # A faction's shifting hold on a nation is a minor event, and the filter omits it.
    assert "2 inferred events below major significance omitted." in out


def test_duplicates_are_merged_and_one_distinct_save_compares_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    copy = tmp_path / "Exitsave.json"
    shutil.copyfile(FIXTURE_DIR / "politics_after.json", copy)

    assert main(["events", str(FIXTURE_DIR / "politics_after.json"), str(copy)]) == EXIT_SUCCESS
    out = capsys.readouterr().out

    assert "2 saves given, 1 byte-identical copy merged" in out
    assert "(identical: " in out
    assert "no interval was compared" in out

    assert main(["events", "--format", "json", str(FIXTURE_DIR / "politics_after.json"), str(copy)]) == EXIT_SUCCESS
    report = json.loads(capsys.readouterr().out)
    assert [save["situation"] for save in report["saves"]] == [None]
    assert report["intervals"] == []


def test_an_unreadable_save_stops_the_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing = tmp_path / "missing.json"

    assert main(["events", str(FIXTURE_DIR / "politics_after.json"), str(missing)]) == EXIT_INPUT_ERROR
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "cannot read" in captured.err


def test_an_unsupported_save_stops_the_run(capsys: pytest.CaptureFixture[str]) -> None:
    unsupported = FIXTURE_DIR / "malformed_truncated.json"

    assert main(["events", str(FIXTURE_DIR / "politics_after.json"), str(unsupported)]) == EXIT_UNSUPPORTED_INPUT
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith(f"tinarrative events: {unsupported}: ")


@pytest.mark.parametrize(
    ("suffix", "flags"),
    [("md", []), ("narrative.md", ["--narrative"]), ("changes.md", ["--changes"]), ("json", ["--format", "json"])],
)
def test_workers_write_the_golden_report_byte_for_byte(
    suffix: str,
    flags: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    assert_golden: AssertGolden,
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)
    monkeypatch.setattr("tinarrative.sequence.MIN_CHUNK_INTERVALS", 1)  # two chunks over the three fixture saves

    assert main(["events", *flags, "--jobs", "2", *SHUFFLED]) == EXIT_SUCCESS
    parallel = capsys.readouterr()
    assert main(["events", *flags, "--jobs", "1", *SHUFFLED]) == EXIT_SUCCESS
    serial = capsys.readouterr()

    assert parallel.out == serial.out
    if suffix != "json":
        assert_golden(parallel.out, EXPECTED_DIR / f"politics_sequence.expected.{suffix}")
    assert re.fullmatch(r"tinarrative events: parsing and processing took \d+\.\d+s\n", parallel.err)


def test_a_save_that_cannot_be_loaded_stops_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("tinarrative.sequence.MIN_CHUNK_INTERVALS", 1)
    saves = _directory(tmp_path, *SHUFFLED)
    planned = campaign_analysis.plan_sequence

    def vanish(*args: Any) -> Any:
        plan = planned(*args)
        Path(plan.saves[-1].source).unlink()  # surveyed, then gone before its chunk loads it
        return plan

    monkeypatch.setattr(campaign_analysis, "plan_sequence", vanish)

    assert main(["events", "--jobs", "1", str(saves)]) == EXIT_INPUT_ERROR
    captured = capsys.readouterr()
    assert captured.out == ""
    missing = saves / "politics_reverted.json"
    assert captured.err.splitlines()[0] == f"tinarrative events: cannot read {missing}: No such file or directory"


def _directory(root: Path, *names: str) -> Path:
    directory = root / "saves"
    directory.mkdir()
    for name in names:
        shutil.copyfile(FIXTURE_DIR / name, directory / name)
    return directory


def test_a_directory_is_expanded_and_its_invalid_files_are_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _directory(tmp_path, *SHUFFLED, "malformed_truncated.json", "representative_campaign.json")
    monkeypatch.chdir(tmp_path)

    assert main(["events", "saves"]) == EXIT_SUCCESS
    captured = capsys.readouterr()
    assert re.fullmatch(r"tinarrative events: parsing and processing took \d+\.\d+s\n", captured.err)
    assert "3 saves given, 2 skipped; ordered by serialized game time." in captured.out
    assert "\n- `saves/malformed_truncated.json`: MalformedSaveError: " in captured.out
    assert "\n- `saves/representative_campaign.json`: UnknownChronologyError: " in captured.out
    assert captured.out.count("\n### ") == 2

    assert main(["events", "--format", "json", "saves"]) == EXIT_SUCCESS
    report = json.loads(capsys.readouterr().out)
    assert report["inputs"] == 3
    assert [(skipped["source"], skipped["error_class"]) for skipped in report["skipped"]] == [
        ("saves/malformed_truncated.json", "MalformedSaveError"),
        ("saves/representative_campaign.json", "UnknownChronologyError"),
    ]
    assert [interval["after"] for interval in report["intervals"]] == [
        "saves/politics_after.json",
        "saves/politics_reverted.json",
    ]


@pytest.mark.parametrize(
    ("names", "message"),
    [((), "the directory holds no files"), (("malformed_truncated.json",), "the directory holds no usable save")],
)
def test_a_directory_without_a_usable_save_is_an_input_error(
    names: tuple[str, ...], message: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    directory = _directory(tmp_path, *names)

    assert main(["events", str(directory), str(FIXTURE_DIR / "politics_before.json")]) == EXIT_INPUT_ERROR
    captured = capsys.readouterr()
    assert captured.out == ""
    assert message in captured.err


def test_directory_runs_log_counts_and_no_paths(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    directory = _directory(tmp_path, *SHUFFLED, "malformed_truncated.json")

    assert main(["--log-level", "debug", "events", str(directory)]) == EXIT_SUCCESS
    err = capsys.readouterr().err

    assert "skipped=1" in err
    assert str(tmp_path) not in err


def _two_campaigns(root: Path) -> Path:
    directory = root / "saves"
    write_campaign(directory, "r", faction_name="The Resistance", started=datetime(2026, 1, 4, 11, 37, 51))
    write_campaign(directory, "p", faction_name="The Protectorate", started=datetime(2026, 10, 14, 15, 26, 24))
    return directory


def test_several_campaigns_without_a_selector_is_a_usage_error_with_the_listing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _two_campaigns(tmp_path)
    monkeypatch.chdir(tmp_path)

    assert main(["events", "saves"]) == EXIT_USAGE_ERROR
    captured = capsys.readouterr()

    assert captured.out == ""
    assert "the input holds 2 campaigns; choose one with --campaign" in captured.err
    assert "1. resistance-20260104-113751\n" in captured.err
    assert "2. protectorate-20261014-152624\n" in captured.err


def test_the_campaign_option_selects_one_campaign_and_counts_the_saves_left_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _two_campaigns(tmp_path)
    monkeypatch.chdir(tmp_path)

    assert main(["events", "--format", "json", "--campaign", "protectorate", "saves"]) == EXIT_SUCCESS
    report = json.loads(capsys.readouterr().out)

    assert report["campaign"]["key"].startswith("protectorate")
    assert all(Path(save["source"]).name.startswith("p_") for save in report["saves"])

    assert main(["events", "--campaign", "protectorate", "saves"]) == EXIT_SUCCESS
    assert "3 given saves belong to other campaigns." in capsys.readouterr().out


@pytest.fixture
def interactive(monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    """Make ``events`` treat the session as a terminal and answer the picker with ``answers``."""

    def answer(answers: str) -> None:
        monkeypatch.setattr(cli, "_interactive", lambda: True)
        monkeypatch.setattr(sys, "stdin", io.StringIO(answers))

    return answer


def test_several_campaigns_in_a_terminal_open_the_picker_and_continue(
    interactive: Callable[[str], None],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _two_campaigns(tmp_path)
    monkeypatch.chdir(tmp_path)
    interactive("protector\n")

    assert main(["events", "--format", "json", "saves"]) == EXIT_SUCCESS
    captured = capsys.readouterr()

    report = json.loads(captured.out)  # the prompt never reaches the report
    assert report["campaign"]["key"].startswith("protectorate")
    assert len(report["intervals"]) == 2
    assert "2 campaigns:\n" in captured.err
    assert PROMPT in captured.err


def test_an_unmatched_selector_in_a_terminal_opens_the_picker(
    interactive: Callable[[str], None],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _two_campaigns(tmp_path)
    monkeypatch.chdir(tmp_path)
    interactive("1\n")

    assert main(["events", "--format", "json", "--campaign", "academy", "saves"]) == EXIT_SUCCESS
    captured = capsys.readouterr()

    assert json.loads(captured.out)["campaign"]["key"].startswith("resistance")
    assert "no campaign matches 'academy'" in captured.err


@pytest.mark.parametrize("answers", ["\n", ""])
def test_a_cancelled_picker_is_a_usage_error(
    answers: str,
    interactive: Callable[[str], None],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _two_campaigns(tmp_path)
    monkeypatch.chdir(tmp_path)
    interactive(answers)

    assert main(["events", "saves"]) == EXIT_USAGE_ERROR
    captured = capsys.readouterr()

    assert captured.out == ""
    assert "tinarrative events: no campaign chosen" in captured.err


def _json(capsys: pytest.CaptureFixture[str], *flags: str) -> dict[str, Any]:
    assert main(["events", "--format", "json", *flags, *SHUFFLED]) == EXIT_SUCCESS
    return json.loads(capsys.readouterr().out)  # type: ignore[no-any-return]


def _references(node: Any, *, bare: bool = False) -> set[str]:
    """Every ``ref`` in a document, plus the faction IDs keying a nation's ``shares`` and its ``allies`` refs; with
    ``bare``, only the refs given somewhere without a name (those keys and strings, and ref objects without
    ``name``)."""
    found: set[str] = set()
    if isinstance(node, dict):
        if isinstance(node.get("ref"), str) and not (bare and "name" in node):
            found.add(node["ref"])
        for key, value in node.items():
            if key == "shares" and isinstance(value, dict):
                found.update(value)
            elif key == "allies" and isinstance(value, list):
                found.update(item for item in value if isinstance(item, str))
            else:
                found |= _references(value, bare=bare)
    elif isinstance(node, list):
        for item in node:
            found |= _references(item, bare=bare)
    return found


@pytest.mark.parametrize(
    "flags",
    [
        [],
        ["--min-significance", "major"],
        ["--min-significance", "campaign_defining"],
        ["--constituents", "all"],
        ["--constituents", "evidence", "--min-significance", "major"],
    ],
)
def test_the_glossary_holds_only_ids_referenced_without_a_name_and_renamed_or_same_named_entities(
    flags: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)

    document = _json(capsys, "--narrative", *flags)

    glossary = document["glossary"]
    listed = [entry["ref"] for entry in glossary]
    assert listed == sorted(set(listed), key=lambda text: (text.partition(":")[0], len(text), text))
    without = {key: value for key, value in document.items() if key != "glossary"}
    bare = _references(without, bare=True)
    assert set(listed) <= _references(without)
    assert all({"former_names", "same_name_as"} & set(entry) or entry["ref"] in bare for entry in glossary)
    assert all(entry["domain"] == entry["ref"].partition(":")[0] for entry in glossary)
    assert all(set(entry) <= {"ref", "domain", "name", "since", "former_names", "same_name_as"} for entry in glossary)


def test_the_glossary_names_share_holders_and_leaves_out_entities_named_inline(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)

    document = _json(capsys, "--narrative")

    entries = {entry["ref"]: entry for entry in document["glossary"]}
    assert entries["faction:15"] == {"ref": "faction:15", "domain": "faction", "name": "Fixture Resistance"}
    assert "nation:20" not in entries
    assert not any(ref.startswith("region:") for ref in entries)


def test_the_json_has_no_glossary_without_narrative(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)

    document = _json(capsys)

    assert document["glossary"] is None and document["narrative_omitted"] is None
    assert document["min_significance"] == "trivial" and document["constituents"] is None
    assert all(interval["omitted"] == {"objective": 0, "inferred": None} for interval in document["intervals"])


def test_the_json_drops_narrative_events_below_the_minimum_and_counts_them(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)
    everything = _json(capsys, "--narrative")

    assert everything["narrative"]
    for minimum in (Significance.MAJOR, Significance.CAMPAIGN_DEFINING):
        document = _json(capsys, "--narrative", "--min-significance", minimum.value)
        kept = [event for event in everything["narrative"] if Significance(event["significance"]).rank >= minimum.rank]
        assert document["min_significance"] == minimum.value
        assert document["narrative"] == kept
        assert document["narrative_omitted"] == len(everything["narrative"]) - len(kept)


def test_without_narrative_the_json_drops_atomic_events_below_the_minimum_and_counts_them(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)
    everything = _json(capsys, "--inferred")

    major = _json(capsys, "--inferred", "--min-significance", "major")

    assert major["min_significance"] == "major" and major["narrative_omitted"] is None
    assert major["intervals"][0]["omitted"]["objective"] > 0
    for full, kept in zip(everything["intervals"], major["intervals"], strict=True):
        assert kept["omitted"]["objective"] == len(full["events"]) - len(kept["events"])
        assert kept["omitted"]["inferred"] == len(full["inferred"]) - len(kept["inferred"])
        assert {event["significance"] for event in kept["events"] + kept["inferred"]} <= {"major", "campaign_defining"}
        assert kept["state_changes"] == full["state_changes"]
        assert kept["changes"] == full["changes"]


@pytest.mark.parametrize(
    ("period", "headings"),
    [("year", ["### 2032"]), ("half", ["### 2032 H1"]), ("quarter", ["### 2032 Q1", "### 2032 Q2"])],
)
def test_period_groups_the_narrative_section(
    period: str, headings: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)

    assert main(["events", "--narrative", "--period", period, *SHUFFLED]) == EXIT_SUCCESS

    narrative = capsys.readouterr().out.partition("## Narrative")[2].partition("## Intervals")[0]
    assert [line for line in narrative.splitlines() if line.startswith("### ")] == headings


def _keys(node: Any) -> set[str]:
    if isinstance(node, dict):
        return set(node).union(*(_keys(value) for value in node.values()))
    if isinstance(node, list):
        return set().union(*(_keys(item) for item in node))
    return set()


def _ids(document: dict[str, Any]) -> list[str]:
    return [event["id"] for interval in document["intervals"] for event in interval["events"] + interval["inferred"]]


@pytest.mark.parametrize("flags", [[], ["--min-significance", "major"], ["--constituents", "all"]])
def test_the_narrator_package_carries_ids_but_no_provenance_or_paths(
    flags: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)

    package = _json(capsys, "--narrative", *flags)

    assert main(["events", "--format", "json", "--narrative", *flags, *SHUFFLED]) == EXIT_SUCCESS
    assert capsys.readouterr().out == json.dumps(package, indent=2, ensure_ascii=True) + "\n"
    text = json.dumps(package)
    assert ".json" not in text
    without = {key: value for key, value in package.items() if key != "glossary"}
    assert not _keys(without) & {"sources", "source", "aliases", "before_location", "after_location", "state_type"}
    assert "significance_basis" not in _keys(without)
    assert "significance_basis" in _keys(_json(capsys))
    assert all(set(interval) >= {"not_before", "date"} for interval in package["intervals"])
    assert all("before" not in interval and "after" not in interval for interval in package["intervals"])
    assert not _keys(package["glossary"]) & {"kind", "regions"}
    assert {entry["ref"] for entry in package["glossary"]} <= _references(without)


@pytest.mark.parametrize("level", ["trivial", "major"])
def test_every_narrator_package_id_resolves_in_the_audit_report(
    level: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)

    package = _json(capsys, "--narrative", "--constituents", "all", "--min-significance", level)
    audit = _json(capsys, "--inferred")

    assert set(_ids(package)) <= set(_ids(audit))
    assert [save["key"] for save in package["saves"]] == [save["key"] for save in audit["saves"]]
    assert all(save["source"] for save in audit["saves"])
    audited = {
        event["id"]: event for interval in audit["intervals"] for event in interval["events"] + interval["inferred"]
    }
    assert all(event["sources"] for event in audited.values())
    for event in package["narrative"]:
        assert set(event["constituents"]) <= set(audited) | {narrative["id"] for narrative in package["narrative"]}


def _assert_resolving(narrower: dict[str, Any], package: dict[str, Any]) -> None:
    """``narrower`` lists ``package``'s narrative events, each naming only the listed constituents it had."""
    listed = {*_ids(narrower), *(event["id"] for event in narrower["narrative"])}
    assert [event["id"] for event in narrower["narrative"]] == [event["id"] for event in package["narrative"]]
    for event, full in zip(narrower["narrative"], package["narrative"], strict=True):
        assert set(event.get("constituents", ())) == set(full.get("constituents", ())) & listed


@pytest.mark.parametrize("level", ["trivial", "major", "campaign_defining"])
def test_the_package_lists_exactly_the_constituents_of_its_narrative_events(
    level: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)

    package = _json(capsys, "--narrative", "--constituents", "all", "--min-significance", level)
    evidence = _json(capsys, "--narrative", "--constituents", "evidence", "--min-significance", level)
    without = _json(capsys, "--narrative", "--min-significance", level)
    audit = _json(capsys, "--inferred")

    by_id = {
        event["id"]: event for interval in package["intervals"] for event in interval["events"] + interval["inferred"]
    }
    by_id.update((event["id"], event) for event in package["narrative"])
    reached: set[str] = set()
    pending = [constituent for event in package["narrative"] for constituent in event["constituents"]]
    while pending:
        current = pending.pop()
        if current not in reached:
            reached.add(current)
            pending.extend(by_id[current]["constituents"])  # every citation resolves inside the package
    assert set(_ids(package)) == reached - {event["id"] for event in package["narrative"]}
    assert package["constituents"] == "all" and without["constituents"] == "none"
    assert evidence["constituents"] == "evidence"
    _assert_resolving(evidence, package)
    assert _ids(evidence) == [
        event["id"]
        for interval in package["intervals"]
        for event in interval["events"] + interval["inferred"]
        if is_evidence(event["event_type"])
    ]
    assert _ids(without) == []
    _assert_resolving(without, package)
    for kept, empty, full in zip(package["intervals"], without["intervals"], audit["intervals"], strict=True):
        assert kept["omitted"]["objective"] == len(full["events"]) - len(kept["events"])
        assert kept["omitted"]["inferred"] == len(full["inferred"]) - len(kept["inferred"])
        assert empty["omitted"] == {"objective": len(full["events"]), "inferred": len(full["inferred"])}
        assert kept["changes"] == full["changes"]


@pytest.mark.parametrize("mode", ["all", "evidence"])
def test_constituents_change_nothing_without_narrative(
    mode: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)

    assert _json(capsys, "--inferred", "--constituents", mode) == _json(capsys, "--inferred")
    assert main(["events", "--inferred", "--constituents", mode, *SHUFFLED]) == EXIT_SUCCESS
    with_flag = capsys.readouterr().out
    assert main(["events", "--inferred", *SHUFFLED]) == EXIT_SUCCESS
    assert with_flag == capsys.readouterr().out


def test_the_narrator_package_leaves_out_nations_without_regions_that_nothing_references(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)

    def listed(document: dict[str, Any]) -> list[list[str]]:
        return [[nation["nation"]["ref"] for nation in save["situation"]["nations"]] for save in document["saves"]]

    audit = _json(capsys, "--inferred", "--min-significance", "major")
    everything = _json(capsys, "--narrative", "--constituents", "all")
    major = _json(capsys, "--narrative", "--min-significance", "major")

    assert listed(everything) == listed(major)
    # nation:22 holds no region and only uncited events name it; nation:21 holds none in April but does elsewhere
    for full, slim in zip(listed(audit), listed(everything), strict=True):
        assert "nation:22" in full and "nation:22" not in slim
        assert "nation:21" in slim and set(slim) < set(full)
    assert [save["situation"]["world"] for save in major["saves"]] == [
        save["situation"]["world"] for save in audit["saves"]
    ]


def test_the_narrator_package_slims_the_situation_reports_and_the_audit_form_does_not(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)

    audit = _json(capsys, "--inferred")
    package = _json(capsys, "--narrative", "--min-significance", "major")

    def reports(document: dict[str, Any]) -> list[dict[str, Any]]:
        return [save["situation"] for save in document["saves"] if save["situation"] is not None]

    audited = [nation for report in reports(audit) for nation in report["nations"]]
    assert all({"seat_basis", "unresolved_points"} <= set(nation) for nation in audited)
    assert all(ally.get("ref") for nation in audited for ally in nation["allies"])
    assert all("other_bodies" not in faction for report in reports(audit) for faction in report["factions"])
    for nation in (nation for report in reports(package) for nation in report["nations"]):
        assert "seat_basis" not in nation
        assert nation.get("unresolved_points") != 0
        assert "allies" not in nation
    for faction in (faction for report in reports(package) for faction in report["factions"]):
        assert all(entry["habs"] > 1 for entry in faction["habs_by_body"])
        assert faction["habs"] >= sum(entry["habs"] for entry in faction["habs_by_body"]) + faction["other_bodies"]


def test_the_narrator_package_refuses_literal_changes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)

    assert main(["events", "--format", "json", "--narrative", "--changes", *SHUFFLED]) == EXIT_USAGE_ERROR

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "carries no state changes" in captured.err


OUTPUT_RUNS = [
    ("major", "evidence"),
    ("minor", "none"),
    ("trivial", "all"),
]
"""``--output`` values with the significance cut and constituents each separate run is given."""


@pytest.mark.parametrize("flags", [["--narrative"], ["--narrative", "--format", "json"], ["--inferred"]])
def test_each_output_file_is_the_report_of_a_separate_run(
    flags: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)
    outputs = [f"{minimum}:{constituents}:{tmp_path / f'{minimum}.out'}" for minimum, constituents in OUTPUT_RUNS]

    assert main(["events", *flags, *(f"--output={value}" for value in outputs), *SHUFFLED]) == EXIT_SUCCESS
    assert capsys.readouterr().out == ""

    for minimum, constituents in OUTPUT_RUNS:
        assert (
            main(["events", *flags, "--min-significance", minimum, "--constituents", constituents, *SHUFFLED])
            == EXIT_SUCCESS
        )
        assert (tmp_path / f"{minimum}.out").read_bytes() == capsys.readouterr().out.encode("utf-8")


def test_the_campaign_is_analyzed_once_for_every_output(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)
    analyzed = cli.analyze_campaign
    calls: list[object] = []

    def counted(*args: Any, **kwargs: Any) -> Any:
        calls.append(args)
        return analyzed(*args, **kwargs)

    monkeypatch.setattr(cli, "analyze_campaign", counted)  # no public way to count analyses but timing
    outputs = [f"--output={minimum}:{constituents}:{tmp_path / minimum}" for minimum, constituents in OUTPUT_RUNS]

    assert main(["events", "--narrative", *outputs, *SHUFFLED]) == EXIT_SUCCESS

    assert len(calls) == 1
    assert sorted(path.name for path in tmp_path.iterdir()) == sorted(minimum for minimum, _ in OUTPUT_RUNS)


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("huge:none:report.md", "unknown significance 'huge'"),
        ("major:some:report.md", "unknown constituents 'some'"),
        ("major:none:", "no path"),
        ("major:none", "expected MIN_SIGNIFICANCE:CONSTITUENTS:PATH"),
    ],
)
def test_a_malformed_output_is_a_usage_error_before_any_save_is_read(
    value: str, message: str, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    with pytest.raises(SystemExit) as result:
        main(["events", f"--output={value}", str(tmp_path / "missing.json")])

    assert result.value.code == EXIT_USAGE_ERROR
    assert message in capsys.readouterr().err


@pytest.mark.parametrize("flag", [["--min-significance", "major"], ["--constituents", "all"]])
def test_output_with_a_single_report_option_is_a_usage_error(
    flag: list[str], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    code = main(["events", *flag, f"--output=major:none:{tmp_path / 'a.md'}", str(tmp_path / "missing.json")])

    assert code == EXIT_USAGE_ERROR
    captured = capsys.readouterr()
    assert captured.out == ""
    assert f"{flag[0]} with --output" in captured.err
    assert not (tmp_path / "a.md").exists()


def test_an_unwritable_output_is_an_output_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.chdir(FIXTURE_DIR)
    blocker = tmp_path / "file"
    blocker.write_text("", encoding="utf-8")

    assert main(["events", f"--output=major:none:{blocker / 'report.md'}", *SHUFFLED]) == EXIT_OUTPUT_ERROR

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.splitlines()[-1].startswith(f"tinarrative events: cannot write {blocker / 'report.md'}: ")
