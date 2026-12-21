"""`benchmark calibrate report`: argument wiring, the cache it refreshes, its exit codes and output formats."""

from __future__ import annotations

import json
import shutil
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from typing import Any

import pytest

from tests.benchmark_support import synthetic_samples
from tests.benchmarking.calibration_support import SEQUENCE
from tinarrative import cli
from tinarrative.benchmarking.calibration import drafts, table
from tinarrative.benchmarking.calibration.drafts import DraftShare
from tinarrative.benchmarking.calibration.replay import load
from tinarrative.benchmarking.manifest import MANIFEST
from tinarrative.model.principles import Principle

COMMAND = ["benchmark", "calibrate", "report"]


def run_cli(argv: list[str]) -> tuple[int, str, str]:
    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """Synthetic samples and the cache the command builds from them, once per module."""
    root = tmp_path_factory.mktemp("calibrate")
    samples = synthetic_samples(root)
    out = root / "out"
    code, _, err = run_cli([*COMMAND, "--samples", str(samples), "--out", str(out)])
    assert code == cli.EXIT_SUCCESS, err
    return samples, out


@pytest.fixture
def paths(built: tuple[Path, Path], tmp_path: Path) -> tuple[Path, Path]:
    samples, out = built
    shutil.copytree(samples, tmp_path / "samples")
    shutil.copytree(out, tmp_path / "out")
    return tmp_path / "samples", tmp_path / "out"


def report(paths: tuple[Path, Path], *flags: str) -> tuple[int, str, str]:
    samples, out = paths
    return run_cli([*COMMAND, "--samples", str(samples), "--out", str(out), *flags])


def report_json(paths: tuple[Path, Path], *flags: str) -> dict[str, Any]:
    code, stdout, stderr = report(paths, *flags, "--format", "json")
    assert code == cli.EXIT_SUCCESS, stderr
    document: dict[str, Any] = json.loads(stdout)
    return document


def test_the_first_run_builds_the_cache_and_prints_the_text_readout(paths: tuple[Path, Path]) -> None:
    _, out = paths
    shutil.rmtree(out)

    code, stdout, stderr = report(paths)

    assert code == cli.EXIT_SUCCESS
    assert "Extracting the calibration table" in stderr
    lines = stderr.splitlines()
    assert any("politics" in line for line in lines[1:-1]), "a line per finished campaign"
    assert "took" in lines[-1], "the time the extraction took"
    assert "\r" not in stderr, "no live line off a terminal"
    assert stdout.startswith("# Share calibration readout")
    assert "## Snippet" in stdout
    assert table.read_status(out / "status.js")["state"] == "fresh"


def test_a_fresh_cache_is_reused_and_rebuild_forces_an_extraction(
    paths: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[Path] = []
    real = table.extract_all

    def counting(samples: Path, directory: Path, **kwargs: Any) -> list[str]:
        calls.append(directory)
        return real(samples, directory, **kwargs)

    monkeypatch.setattr(table, "extract_all", counting)

    code, _, stderr = report(paths)
    assert (code, calls, stderr) == (cli.EXIT_SUCCESS, [], "")

    code, _, stderr = report(paths, "--rebuild")
    assert code == cli.EXIT_SUCCESS
    assert len(calls) == 1
    assert "Rebuilding the calibration table" in stderr


def test_a_table_at_an_older_schema_is_refused_with_the_rebuild_hint(paths: tuple[Path, Path]) -> None:
    _, out = paths
    index = table.read_index(out / "index.js")
    table.write_index(out, {**index, "schema_version": table.SCHEMA_VERSION - 1})

    code, stdout, stderr = report(paths)

    assert (code, stdout) == (cli.EXIT_USAGE_ERROR, "")
    assert f"schema {table.SCHEMA_VERSION - 1}" in stderr
    assert "--rebuild" in stderr


def test_rise_and_drop_shares_accumulate_over_commas_and_repeats(paths: tuple[Path, Path]) -> None:
    document = report_json(paths, "--rise", "power=0.002,hab=0.03", "--rise", "battle=0.001", "--drop", "power=0.0001")

    assert {key: document["state"]["rises"][key] for key in ("power", "hab", "battle")} == {
        "power": 0.002,
        "hab": 0.03,
        "battle": 0.001,
    }
    # The code's own drop shares stay; the hash names only what the flags changed.
    assert document["state"]["drops"]["power"] == 0.0001
    assert document["hash"] == "rise=power:0.002,hab:0.03,battle:0.001&drop=power:0.0001"


def test_a_scaling_flag_splits_a_type_off_and_its_rise_share_follows(paths: tuple[Path, Path]) -> None:
    _, out = paths
    index, _, _ = load(out)
    scaled = next(name for name, kind in index["kinds"].items() if kind["scaling"] is not None)

    document = report_json(paths, "--scaling", f"{scaled}={scaled}", "--rise", f"{scaled}=0.5")

    assert document["state"]["scalings"] == {scaled: scaled}
    assert document["state"]["rises"][scaled] == 0.5
    assert document["hash"] == f"rise={scaled}:0.5&scaling={scaled}:{scaled}"


def test_campaign_and_type_flags_reach_the_state(paths: tuple[Path, Path]) -> None:
    samples, out = paths
    index, tables, _ = load(out)
    types = sorted({row["type"] for rows in tables.values() for row in rows})[:2]

    document = report_json(paths, "--campaign", index["campaigns"][0], "--type", ",".join(types))

    assert document["state"]["campaigns"] == index["campaigns"][:1]
    assert document["state"]["types"] == types
    assert set(document["level_counts"]) <= set(types)


def test_explicit_flags_override_the_state_hash(paths: tuple[Path, Path]) -> None:
    document = report_json(paths, "--state", "#rise=power:0.002,hab:0.03", "--rise", "power=0.005")

    assert document["state"]["rises"]["power"] == 0.005
    assert document["state"]["rises"]["hab"] == 0.03
    assert report_json(paths, "--state", document["hash"])["state"] == document["state"]


def test_base_flags_switch_event_types_and_override_the_state_hash(paths: tuple[Path, Path]) -> None:
    _, out = paths
    index, _, _ = load(out)
    first, second = list(index["kinds"])[:2]
    other = {level for level in index["constants"]["level_bands"] if level != index["kinds"][first]["base"]}
    level = sorted(other)[0]
    code = index["kinds"][second]["base"]

    document = report_json(
        paths,
        "--state",
        f"base={second}:{sorted(other)[-1]}",
        "--base",
        f"{first}={level}",
        "--base",
        f"{second}={code}",
    )

    assert document["state"]["type_bases"] == {first: level}
    assert document["hash"] == f"base={first}:{level}"


def test_the_json_readout_carries_the_state_aggregates_and_edges(paths: tuple[Path, Path]) -> None:
    _, out = paths
    document = report_json(paths)

    assert document["key"] == table.read_index(out / "index.js")["key"]
    assert document["hash"] == ""
    assert document["moved"] == []
    assert {"totals", "moves", "level_counts", "members", "cutoffs"} <= set(document)


@pytest.mark.parametrize(
    "flags",
    [
        ["--rise", "warp=0.1"],
        ["--rise", "power=0.1", "--rise", "power=0.2"],
        ["--rise", "power=-1"],
        ["--drop", "power=1"],
        ["--scaling", "no.such_type=power"],
        ["--state", "ref=power:0.1"],
        ["--campaign", "nowhere"],
        ["--type", "no.such_type"],
        ["--state", "speed=1"],
        ["--state", "rise=power:0.1,power:0.2"],
        ["--base", "no.such_type=major"],
        ["--base", "region.nation_changed=huge"],
        ["--state", "base=no.such_type:major"],
    ],
)
def test_an_invalid_state_is_a_usage_error(paths: tuple[Path, Path], flags: list[str]) -> None:
    code, stdout, stderr = report(paths, *flags)

    assert code == cli.EXIT_USAGE_ERROR
    assert stdout == ""
    assert stderr


@pytest.mark.parametrize("flags", [["--clamp", "off"], ["--format", "yaml"]])
def test_an_invalid_choice_is_a_usage_error(paths: tuple[Path, Path], flags: list[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        report(paths, *flags)

    assert raised.value.code == cli.EXIT_USAGE_ERROR


def test_a_sample_that_does_not_match_its_manifest_is_a_usage_error(paths: tuple[Path, Path]) -> None:
    samples, _ = paths
    sample = next(samples.rglob("*.xz"))
    sample.write_bytes(sample.read_bytes() + b"\0")

    code, _, stderr = report(paths)

    assert code == cli.EXIT_USAGE_ERROR
    assert sample.name in stderr


def test_a_failed_extraction_is_a_usage_error_and_keeps_the_old_table(
    paths: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, out = paths
    before = (out / "index.js").read_bytes()

    def broken(*args: Any, **kwargs: Any) -> list[str]:
        raise RuntimeError("the pipeline broke")

    monkeypatch.setattr(table, "extract_all", broken)

    code, stdout, stderr = report(paths, "--rebuild")

    assert code == cli.EXIT_USAGE_ERROR
    assert stdout == ""
    assert "the pipeline broke" in stderr
    assert (out / "index.js").read_bytes() == before
    assert table.read_status(out / "status.js")["state"] == "failed"


def test_an_invalid_draft_share_is_a_usage_error(paths: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    invalid = DraftShare(name="ghost", label="Ghost", issue=1, event_types=("nation.ghost",), readings=())
    monkeypatch.setattr(drafts, "DRAFT_SHARES", (invalid,))

    code, stdout, stderr = report(paths, "--rebuild")

    assert code == cli.EXIT_USAGE_ERROR
    assert stdout == ""
    assert "ghost" in stderr


def test_a_state_naming_an_unknown_draft_is_a_usage_error(paths: tuple[Path, Path]) -> None:
    code, stdout, stderr = report(paths, "--state", "base=ghost:major")

    assert code == cli.EXIT_USAGE_ERROR
    assert stdout == ""
    assert "unknown draft share or event type 'ghost'" in stderr


@pytest.mark.parametrize("broken", ["missing", "no-manifest"])
def test_unreadable_samples_are_an_input_error(paths: tuple[Path, Path], broken: str) -> None:
    samples, _ = paths
    if broken == "missing":
        shutil.rmtree(samples)
    else:
        (samples / MANIFEST).unlink()

    code, _, stderr = report(paths)

    assert code == cli.EXIT_INPUT_ERROR
    assert stderr


def test_an_unwritable_out_is_an_output_error(paths: tuple[Path, Path], tmp_path: Path) -> None:
    samples, _ = paths
    blocker = tmp_path / "file"
    blocker.write_text("", encoding="utf-8")

    code, _, stderr = run_cli([*COMMAND, "--samples", str(samples), "--out", str(blocker / "out")])

    assert code == cli.EXIT_OUTPUT_ERROR
    assert stderr


def test_views_replace_the_readout_in_text_and_json(paths: tuple[Path, Path]) -> None:
    code, stdout, stderr = report(paths, "--view", "period,tiers", "--period", "quarter")

    assert code == cli.EXIT_SUCCESS, stderr
    assert stdout.strip() and "# Share calibration readout" not in stdout
    document = report_json(paths, "--view", "tiers", "--view", "period", "--period", "quarter")
    assert set(document["views"]) == {"period", "tiers"}
    assert {campaign["period"] for campaign in document["views"]["period"]["campaigns"].values()} == {"quarter"}


@pytest.mark.parametrize(
    ("flags", "message"),
    [
        (["--view", "shape"], "shape"),
        (["--period", "year"], "choose the periods of a --view"),
        (["--periods", "2031"], "choose the periods of a --view"),
        (["--view", "period", "--periods", "1999"], "unknown period"),
        (["--view", "period", "--include-non-standard"], "belongs to the distribution view"),
        (["--view", "deciders", "--include-atomic"], "--include-atomic belongs to"),
        (["--view", "smells", "--include-atomic"], "--include-atomic belongs to"),
        (["--view", "distribution", "--periods", "2031"], "no periods"),
    ],
)
def test_invalid_view_flags_are_usage_errors(paths: tuple[Path, Path], flags: list[str], message: str) -> None:
    code, _, stderr = report(paths, *flags)

    assert code == cli.EXIT_USAGE_ERROR
    assert message in stderr


def test_the_distribution_view_leaves_a_non_standard_sample_out_unless_asked_for(paths: tuple[Path, Path]) -> None:
    samples, _ = paths
    manifest = json.loads((samples / "samples.json").read_text(encoding="utf-8"))
    name = next(iter(manifest["campaigns"]))
    entry = manifest["campaigns"][name]
    entry["profile"] = {**(entry.get("profile") or {}), "non_standard": ["research_speed"]}
    (samples / "samples.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    left = report_json(paths, "--view", "distribution", "--campaign", name)["views"]["distribution"]
    kept = report_json(paths, "--view", "distribution", "--campaign", name, "--include-non-standard")["views"][
        "distribution"
    ]

    assert left["campaigns"] == [] and left["left_out"] == {name: ["research_speed"]}
    assert kept["campaigns"] == [name] and kept["left_out"] == {name: ["research_speed"]}


def test_include_atomic_asks_the_views_and_the_readout_for_the_atomic_rows(paths: tuple[Path, Path]) -> None:
    narrative = report_json(paths, "--view", "tiers")
    every = report_json(paths, "--view", "tiers", "--include-atomic")
    readout = report_json(paths, "--include-atomic")

    assert narrative["state"]["atomic"] is False and every["state"]["atomic"] is True
    assert set(narrative["views"]["tiers"]["types"]) < set(every["views"]["tiers"]["types"])
    assert readout["state"]["atomic"] is True and "atomic=yes" in readout["hash"]


def test_the_must_tell_view_says_a_campaign_has_no_list(paths: tuple[Path, Path]) -> None:
    view = report_json(paths, "--view", "must-tell")["views"]["must-tell"]

    assert view["campaigns"] == {"politics": {"list": False}}


def test_an_invalid_must_tell_list_is_a_usage_error_naming_the_entry(paths: tuple[Path, Path]) -> None:
    samples, _ = paths
    (samples / "politics" / "must-tell.toml").write_text(
        'cutoff = 2026-01-01\n[[entries]]\ntitle = "A coup"\nperiod = [2026-01-01, 2026-01-01]\n'
        'concerns = ["France"]\nsource = "remembered"\nnote = "Why."\n',
        encoding="utf-8",
    )

    code, _, stderr = report(paths, "--view", "must-tell")

    assert code == cli.EXIT_USAGE_ERROR
    assert "'A coup'" in stderr and "remembered" in stderr


def test_the_must_tell_view_reads_a_list_against_the_extracted_table(paths: tuple[Path, Path]) -> None:
    samples, _ = paths
    (samples / "politics" / "must-tell.toml").write_text(
        """
cutoff = 2032-07-01

[[entries]]
title = "The Resistance takes Northland"
period = [2032-04-01, 2032-04-01]
concerns = ["Fixture Resistance", "Fixture Northland"]
source = "recalled"
note = "Why."
""",
        encoding="utf-8",
    )

    view = report_json(paths, "--view", "must-tell")["views"]["must-tell"]["campaigns"]["politics"]

    # The names, dates and roles of a real extraction resolve; the matcher's rules are the stage tests'. The verdict
    # depends on the takeover's calibrated level, so it is not asserted here.
    (entry,) = view["entries"]
    assert [concern["ids"] for concern in entry["concerns"]] == [["faction:15"], ["nation:20"]]
    assert entry["window"] == ["2032-01-01", "2032-07-01"]
    assert entry["best"]["id"] == "faction.takeover/nation:20/faction:15@2032-04-01T00:00:00"
    assert entry["crowd"]


def test_the_crowding_view_reads_the_must_tell_lists(paths: tuple[Path, Path]) -> None:
    code, _, stderr = report(paths, "--view", "crowding")

    assert code == cli.EXIT_SUCCESS, stderr
    # The lists were read: the campaign has none, and the view says which.
    assert report_json(paths, "--view", "crowding")["views"]["crowding"]["campaigns"]["politics"]["list"] is False


def test_the_smells_view_reads_the_must_tell_lists_and_skips_their_smells_without_one(
    paths: tuple[Path, Path],
) -> None:
    code, _, stderr = report(paths, "--view", "smells")

    assert code == cli.EXIT_SUCCESS, stderr
    assert report_json(paths, "--view", "smells")["views"]["smells"]["skipped"] == ["politics"]


def write_themes(paths: tuple[Path, Path], types: list[str]) -> None:
    samples, _ = paths
    listed = ", ".join(f'"{name}"' for name in types)
    (samples.parent / "themes.toml").write_text(
        f'[[themes]]\nname = "Politics"\ndescription = "Politics."\nevent_types = [{listed}]\n'
        "[unthemed]\nevent_types = []\n",
        encoding="utf-8",
    )


def test_theme_narrows_the_period_tiers_and_events_views_to_its_types(paths: tuple[Path, Path]) -> None:
    every = report_json(paths, "--view", "tiers")["views"]["tiers"]["types"]
    chosen = sorted(every)[0]
    write_themes(paths, [chosen, "nation.nothing"])

    for view in ("tiers", "events"):
        document = report_json(paths, "--view", view, "--theme", "Politics")
        found = document["views"][view]
        assert set(found["types"] if view == "tiers" else found["reasons"]) <= {chosen}
    themed = report_json(paths, "--view", "period", "--theme", "Politics")
    typed = report_json(paths, "--view", "period", "--type", chosen)
    assert themed["views"] == typed["views"] and themed["views"]["period"]["campaigns"]["politics"]["rows"]


def test_the_theme_view_prints_per_theme(paths: tuple[Path, Path]) -> None:
    chosen = sorted(report_json(paths, "--view", "tiers")["views"]["tiers"]["types"])[0]
    write_themes(paths, [chosen])

    code, stdout, stderr = report(paths, "--view", "theme", "--theme", "Politics")

    assert code == cli.EXIT_SUCCESS, stderr
    assert "theme Politics" in stdout and chosen in stdout and "no must-tell list" in stdout
    document = report_json(paths, "--view", "theme", "--theme", "Politics")["views"]["theme"]["themes"]
    assert list(document["Politics"]["types"]) == [chosen]


@pytest.mark.parametrize(
    ("flags", "message"),
    [
        (["--view", "theme"], "needs --theme"),
        (["--theme", "Nowhere"], "unknown theme"),
        (["--theme", "Politics,Politics"], "given twice"),
        (["--theme", "Empty"], "no event of the theme"),
    ],
)
def test_invalid_theme_flags_are_usage_errors(paths: tuple[Path, Path], flags: list[str], message: str) -> None:
    write_themes(paths, [sorted(report_json(paths, "--view", "tiers")["views"]["tiers"]["types"])[0]])
    samples, _ = paths
    with (samples.parent / "themes.toml").open("a", encoding="utf-8") as handle:
        handle.write('[[themes]]\nname = "Empty"\ndescription = "Nothing."\nevent_types = ["nation.nothing"]\n')

    code, _, stderr = report(paths, *flags)

    assert code == cli.EXIT_USAGE_ERROR
    assert message in stderr


def test_the_markdown_format_prints_the_evidence_block_with_the_named_principle(paths: tuple[Path, Path]) -> None:
    chosen = sorted(report_json(paths, "--view", "tiers")["views"]["tiers"]["types"])[0]
    principle = next(iter(Principle)).identifier
    write_themes(paths, [chosen])

    code, stdout, stderr = report(
        paths, "--format", "markdown", "--base", f"{chosen}=trivial", "--principle", principle
    )

    assert code == cli.EXIT_SUCCESS, stderr
    assert stdout.startswith("## Evidence")
    touches = next(line for line in stdout.splitlines() if line.startswith("Touches: "))
    assert f"types={chosen}" in touches and "themes=Politics" in touches and f"principles={principle}" in touches


@pytest.mark.parametrize(
    ("flags", "message"),
    [
        (["--format", "markdown", "--view", "period"], "not views"),
        (["--principle", "both-ways"], "--format markdown"),
        (["--format", "markdown", "--principle", "nowhere"], "unknown principle"),
    ],
)
def test_invalid_evidence_flags_are_usage_errors(paths: tuple[Path, Path], flags: list[str], message: str) -> None:
    code, _, stderr = report(paths, *flags)

    assert code == cli.EXIT_USAGE_ERROR
    assert message in stderr


def test_concern_and_one_line_belong_to_the_events_view(paths: tuple[Path, Path]) -> None:
    for flags in (("--concern", "Nowhere"), ("--one-line",)):
        code, stdout, stderr = report(paths, "--view", "tiers", *flags)
        assert (code, stdout) == (cli.EXIT_USAGE_ERROR, "")
        assert flags[0] in stderr

    code, stdout, stderr = report(paths, "--view", "events", "--concern", "No Such Entity")
    assert (code, stdout) == (cli.EXIT_USAGE_ERROR, "")
    assert "No Such Entity" in stderr

    code, stdout, stderr = report(paths, "--view", "events", "--one-line")
    assert code == cli.EXIT_SUCCESS, stderr
    assert "decided by" not in stdout


def test_group_belongs_to_the_blind_spots_view(paths: tuple[Path, Path]) -> None:
    code, stdout, stderr = report(paths, "--view", "tiers", "--group")
    assert (code, stdout) == (cli.EXIT_USAGE_ERROR, "")
    assert "--group" in stderr


def _labels(paths: tuple[Path, Path], *flags: str) -> list[str]:
    document = report_json(paths, "--view", "events", *flags)
    return sorted(
        event["label"]
        for campaign in document["views"]["events"]["campaigns"].values()
        for period in campaign["periods"]
        for event in period["events"]
    )


def test_text_keeps_events_whose_label_has_the_word_in_any_tier_whatever_its_case(paths: tuple[Path, Path]) -> None:
    every = ("--tier", "all", "--include-atomic")
    assert _labels(paths, "--text", "GDP RANK") == []
    # The ranking change is atomic: listed only when the atomic rows are asked for.
    assert _labels(paths, "--tier", "all", "--text", "GDP RANK") == []
    assert _labels(paths, *every, "--text", "GDP RANK") == ["Fixture Southland GDP rank: unranked -> 2"]
    assert _labels(paths, *every, "--text", "no such word") == []


def test_text_words_are_alternatives_and_combine_with_the_other_filters(paths: tuple[Path, Path]) -> None:
    either = _labels(
        paths, "--tier", "all", "--include-atomic", "--text", "gdp rank,entered the top", "--text", "claims list"
    )
    assert either == [
        "Fixture Southland GDP rank: unranked -> 2",
        "Fixture Southland entered the top 10 by GDP",
        "Fixture Westland claims list +1/-0: +[Fixture North]",
    ]
    assert _labels(
        paths, "--tier", "all", "--include-atomic", "--type", "world.ranking_changed", "--text", "gdp,claims list"
    ) == ["Fixture Southland entered the top 10 by GDP"]


def test_text_belongs_to_the_events_view_and_refuses_an_empty_word(paths: tuple[Path, Path]) -> None:
    code, stdout, stderr = report(paths, "--view", "tiers", "--text", "GDP")
    assert (code, stdout) == (cli.EXIT_USAGE_ERROR, "")
    assert "--text" in stderr

    for word in ("", "GDP,", " "):
        code, stdout, stderr = report(paths, "--view", "events", "--text", word)
        assert (code, stdout) == (cli.EXIT_USAGE_ERROR, "")
        assert "--text" in stderr


def test_tier_lists_the_events_below_top_level_and_a_view_that_ignores_types_refuses_them(
    paths: tuple[Path, Path],
) -> None:
    chosen = sorted(report_json(paths, "--view", "tiers")["views"]["tiers"]["types"])[0]
    document = report_json(paths, "--view", "events", "--tier", "cited-only,below")
    assert document["views"]["events"]["tiers"] == ["cited only", "below"]

    for flags in (
        ("--view", "narrative", "--type", chosen),
        ("--view", "tiers", "--tier", "member"),
        ("--tier", "all"),
    ):
        code, stdout, stderr = report(paths, *flags)
        assert (code, stdout) == (cli.EXIT_USAGE_ERROR, "")
        assert flags[-2] in stderr


DRAFTED = """
# The dev's list.
cutoff = 2032-07-01

[[entries]]
title = "The Resistance takes Northland"
recalled_dates = 2032-04-01
concerns = ["Fixture Resistance", "Fixture Northland"]
source = "recalled"
note = "Why."
"""
FINALIZE = ["benchmark", "calibrate", "must-tell", "finalize"]


def write_list(paths: tuple[Path, Path], text: str) -> Path:
    samples, _ = paths
    path = samples / "politics" / "must-tell.toml"
    path.write_text(text, encoding="utf-8")
    return path


def finalize(paths: tuple[Path, Path], *flags: str) -> tuple[int, str, str]:
    samples, out = paths
    return run_cli([*FINALIZE, "--samples", str(samples), "--out", str(out), *flags])


def test_entry_prints_one_must_tell_entry_or_draft(paths: tuple[Path, Path]) -> None:
    write_list(paths, DRAFTED)

    view = report_json(paths, "--view", "must-tell", "--entry", "The Resistance takes Northland")["views"]["must-tell"]

    assert [draft["title"] for draft in view["campaigns"]["politics"]["drafts"]] == ["The Resistance takes Northland"]
    for flags in (("--entry", "Nothing"), ("--view", "tiers", "--entry", "The Resistance takes Northland")):
        code, stdout, stderr = report(paths, *(() if "--view" in flags else ("--view", "must-tell")), *flags)
        assert (code, stdout) == (cli.EXIT_USAGE_ERROR, ""), stderr
    code, _, stderr = report(paths, "--entry", "The Resistance takes Northland")
    assert code == cli.EXIT_USAGE_ERROR, "without --view"


def test_finalize_writes_the_list_and_reports_its_borrowed_verdicts(paths: tuple[Path, Path]) -> None:
    path = write_list(paths, DRAFTED)
    draft = report_json(paths, "--view", "must-tell")["views"]["must-tell"]["campaigns"]["politics"]["drafts"][0]
    # Judged by id: a real extraction's labels may repeat among the candidates.
    judged = draft["candidates"][-1]["id"]
    write_list(
        paths, DRAFTED.replace("recalled_dates = 2032-04-01\n", f'recalled_dates = 2032-04-01\njudged = ["{judged}"]\n')
    )

    code, stdout, stderr = finalize(paths, "--campaign", "politics")

    assert code == cli.EXIT_SUCCESS, stderr
    text = path.read_text(encoding="utf-8")
    assert text.startswith("\n# The dev's list.\n")
    assert "period = " in text and "recalled_dates" not in text and "judged" not in text
    # The finished list reads.
    assert report_json(paths, "--view", "must-tell")["views"]["must-tell"]["campaigns"]["politics"]["drafts"] == []


def test_finalize_refuses_an_unjudged_draft_and_writes_nothing(paths: tuple[Path, Path]) -> None:
    path = write_list(paths, DRAFTED)

    code, stdout, stderr = finalize(paths, "--campaign", "politics")

    assert (code, stdout) == (cli.EXIT_USAGE_ERROR, "")
    assert "The Resistance takes Northland" in stderr
    assert path.read_text(encoding="utf-8") == DRAFTED


def test_finalize_needs_a_campaign_with_a_list(paths: tuple[Path, Path]) -> None:
    code, _, stderr = finalize(paths, "--campaign", "politics")

    assert code == cli.EXIT_USAGE_ERROR
    assert "must-tell.toml" in stderr


def test_the_nation_field_view_prints_a_row_per_save_and_the_same_values_in_json(paths: tuple[Path, Path]) -> None:
    flags = ("--view", "nation-field", "--name", "Fixture Northland", "--field", "armies", "--campaign", "politics")
    campaign = report_json(paths, *flags)["views"]["nation-field"]["campaigns"]["politics"]
    code, text, stderr = report(paths, *flags)

    assert code == cli.EXIT_SUCCESS, stderr
    assert len(campaign["saves"]) == len(SEQUENCE)
    assert [column["name"] for column in campaign["columns"]] == ["Fixture Northland"]
    for save in campaign["saves"]:
        assert save["save"] in text
        assert all(isinstance(value, int) or value in {"absent", "unknown"} for value in save["values"])


@pytest.mark.parametrize(
    ("flags", "message"),
    [
        (["--view", "nation-field", "--name", "Fixture Northland"], "needs --field and --name"),
        (["--view", "nation-field", "--field", "armies"], "needs --field and --name"),
        (["--field", "armies"], "--field belongs to the nation-field view"),
        (["--view", "period", "--field", "armies"], "--field belongs to the nation-field view"),
        (["--view", "period", "--name", "Fixture Northland"], "--name belongs"),
        (["--view", "nation-field", "--name", "Fixture Northland", "--field", "nope"], "accepted fields"),
        (["--view", "nation-field", "--name", "Fixture Northland", "--field", "publicOpinion"], "is a map"),
        (["--view", "nation-field", "--name", "Atlantis", "--field", "armies"], "--view names --name"),
    ],
)
def test_invalid_nation_field_flags_are_usage_errors(paths: tuple[Path, Path], flags: list[str], message: str) -> None:
    code, _, stderr = report(paths, *flags)

    assert code == cli.EXIT_USAGE_ERROR
    assert message in stderr
