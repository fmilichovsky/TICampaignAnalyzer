"""Coverage for `tinarrative narrate`: package input, the written plan and requests, and exit codes."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from tests.fixtures import FIXTURES_ROOT
from tests.narrate_package import expand_package, measure_budget_window, settings_file
from tinarrative.cli import (
    EXIT_CONFIG_ERROR,
    EXIT_INPUT_ERROR,
    EXIT_OUTPUT_ERROR,
    EXIT_SUCCESS,
    EXIT_UNSUPPORTED_INPUT,
    EXIT_USAGE_ERROR,
    main,
)
from tinarrative.narrator.request import chapter_package

FIXTURE_DIR = FIXTURES_ROOT / "io" / "terra_invicta_json_v1"
SAVES = ["politics_reverted.json", "politics_before.json", "politics_after.json"]


def _files(directory: Path) -> dict[str, bytes]:
    return {path.relative_to(directory).as_posix(): path.read_bytes() for path in sorted(directory.rglob("*.json"))}


def _package(tmp_path: Path, capsys: pytest.CaptureFixture[str], constituents: str = "none") -> Path:
    args = ["events", "--format", "json", "--narrative", "--constituents", constituents, "--min-significance", "major"]
    assert main([*args, *SAVES]) == EXIT_SUCCESS
    path = tmp_path / f"package.{constituents}.json"
    path.write_text(capsys.readouterr().out, encoding="utf-8")
    return path


def _settings(tmp_path: Path, budget: int) -> Path:
    path = tmp_path / "settings.toml"
    path.write_text(f"[llm]\nmax_input_tokens = {budget}\nchars_per_token = 3\n", encoding="utf-8")
    return path


@pytest.fixture
def in_fixtures(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(FIXTURE_DIR)


@pytest.mark.usefixtures("in_fixtures")
def test_saves_a_package_file_and_stdin_give_the_same_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    package = _package(tmp_path, capsys)
    options = ["--style", "headlines", "--length", "1500", "--config", str(_settings(tmp_path, 200000))]

    assert main(["narrate", *SAVES, *options, "--output", str(tmp_path / "saves")]) == EXIT_SUCCESS
    assert main(["narrate", "--package", str(package), *options, "--output", str(tmp_path / "file")]) == EXIT_SUCCESS
    monkeypatch.setattr("sys.stdin", io.StringIO(package.read_text(encoding="utf-8")))
    assert main(["narrate", "--package", "-", *options, "--output", str(tmp_path / "stdin")]) == EXIT_SUCCESS
    out = capsys.readouterr().out

    written = _files(tmp_path / "saves")
    assert list(written) == ["costs.json", "plan.json", "requests/01.json"]
    assert written == _files(tmp_path / "file") == _files(tmp_path / "stdin")
    plan = json.loads(written["plan.json"])
    assert [chapter["part"] for chapter in plan["chapters"]] == ["whole"]
    assert plan["request"] == {"style": "headlines", "length": 1500}
    request = json.loads(written["requests/01.json"])
    assert request["messages"][0]["content"].startswith(
        "chapter: 1 of 1\npart: whole\ncovers: 2032-01-01 to 2032-07-01\n"
    )
    assert out.startswith("1 chapter, max_input_tokens 200000 at 3 characters per token:\n- 1 (whole) ")


@pytest.mark.usefixtures("in_fixtures")
def test_a_two_chapter_budget_has_ten_percent_headroom(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    package = _package(tmp_path, capsys)
    expand_package(package)
    options = ["--style", "headlines", "--length", "1500"]
    lower, upper, budget = measure_budget_window(package, tmp_path, options=options)

    assert budget - lower > budget // 10
    assert upper - budget > budget // 10
    for label, candidate in (("low", budget - budget // 10), ("high", budget + budget // 10)):
        output = tmp_path / label
        settings = settings_file(tmp_path / f"{label}.toml", candidate)
        assert (
            main(
                [
                    "narrate",
                    "--package",
                    str(package),
                    *options,
                    "--config",
                    str(settings),
                    "--output",
                    str(output),
                ]
            )
            == EXIT_SUCCESS
        )
        plan = json.loads((output / "plan.json").read_text(encoding="utf-8"))
        assert len(plan["chapters"]) == 2


@pytest.mark.usefixtures("in_fixtures")
def test_a_request_carries_no_atomic_event_whatever_the_package_holds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    every = _package(tmp_path, capsys, "all")
    bare = _package(tmp_path, capsys, "none")

    assert main(["narrate", *SAVES, "--output", str(tmp_path / "saves")]) == EXIT_SUCCESS
    assert main(["narrate", "--package", str(every), "--output", str(tmp_path / "all")]) == EXIT_SUCCESS
    assert main(["narrate", "--package", str(bare), "--output", str(tmp_path / "none")]) == EXIT_SUCCESS

    def requests(name: str) -> dict[str, bytes]:
        return {path: data for path, data in _files(tmp_path / name).items() if path.startswith("requests/")}

    assert requests("saves") == requests("all") == requests("none")
    request = json.loads(requests("all")["requests/01.json"])
    package = chapter_package(request)
    assert "constituents" not in package
    assert not {"events", "inferred"} & {key for interval in package["intervals"] for key in interval}


@pytest.mark.usefixtures("in_fixtures")
def test_a_rerun_rewrites_the_same_files_and_removes_stale_requests(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "narration"
    (output / "requests").mkdir(parents=True)
    (output / "requests" / "07.json").write_text("{}", encoding="utf-8")
    (output / "requests" / "notes.json").write_text("{}", encoding="utf-8")

    assert main(["narrate", *SAVES, "--output", str(output)]) == EXIT_SUCCESS
    first = _files(output)
    assert main(["narrate", *SAVES, "--output", str(output)]) == EXIT_SUCCESS

    assert _files(output) == first
    assert sorted(first) == ["costs.json", "plan.json", "requests/01.json", "requests/notes.json"]
    assert json.loads(first["plan.json"])["chapters"][0]["part"] == "whole"
    assert "Wrote plan.json and 1 request to" in capsys.readouterr().out


@pytest.mark.usefixtures("in_fixtures")
def test_without_output_only_the_plan_is_printed(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["narrate", *SAVES]) == EXIT_SUCCESS

    out = capsys.readouterr().out
    assert out.startswith("1 chapter, max_input_tokens 200000 at 2.4 characters per token:\n- 1 (whole) ")
    assert out.endswith("Nothing written; give --output DIR for the plan and the requests.\n")


@pytest.mark.usefixtures("in_fixtures")
def test_an_interval_whose_length_needs_more_output_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "narration"

    code = main(["narrate", *SAVES, "--max-output-tokens", "3", "--output", str(output)])

    captured = capsys.readouterr()
    assert code == EXIT_USAGE_ERROR
    assert captured.out == ""
    assert "over max_output_tokens 3; raise llm.max_output_tokens or give a smaller --length" in captured.err
    assert list(_files(output)) == ["costs.json"]


@pytest.mark.usefixtures("in_fixtures")
def test_an_interval_over_the_budget_is_a_usage_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    output = tmp_path / "narration"

    code = main(["narrate", *SAVES, "--config", str(_settings(tmp_path, 1000)), "--output", str(output)])

    captured = capsys.readouterr()
    assert code == EXIT_USAGE_ERROR
    assert captured.out == ""
    assert "needs about" in captured.err and "over max_input_tokens 1000" in captured.err
    assert (
        f"the cost of every interval is in {output / 'costs.json'}, charted in {output / 'costs.html'}" in captured.err
    )
    assert list(_files(output)) == ["costs.json"]
    chart = (output / "costs.html").read_text(encoding="utf-8")
    assert "No chapters were planned" in chart and "Planned chapters" not in chart


@pytest.mark.usefixtures("in_fixtures")
def test_over_budget_without_output_names_no_costs_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["narrate", *SAVES, "--config", str(_settings(tmp_path, 1000))])

    assert code == EXIT_USAGE_ERROR
    assert "costs.json" not in capsys.readouterr().err


@pytest.mark.usefixtures("in_fixtures")
def test_costs_and_their_chart_are_written_with_the_plan(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    output = tmp_path / "narration"

    assert main(["narrate", *SAVES, "--output", str(output)]) == EXIT_SUCCESS

    text = (output / "costs.json").read_text(encoding="utf-8")
    assert json.loads(text)["intervals"]
    assert text.endswith("}\n")
    chart = (output / "costs.html").read_text(encoding="utf-8")
    assert "Minimum interval costs" in chart and "Planned chapters" in chart


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ([], "give save paths or --package FILE"),
        (["--min-significance", "minor"], "--package is narrated as it was built"),
        (["save.json"], "--package is narrated as it was built"),
        (["--jobs", "2"], "--package is narrated as it was built"),
    ],
)
def test_usage_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str], args: list[str], message: str) -> None:
    package = tmp_path / "package.json"
    package.write_text("{}", encoding="utf-8")

    assert main(["narrate", *(["--package", str(package), *args] if args else [])]) == EXIT_USAGE_ERROR
    assert message in capsys.readouterr().err


def test_a_package_without_intervals_is_a_usage_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    package = tmp_path / "package.json"
    package.write_text(json.dumps({"saves": [], "intervals": [], "narrative": [], "glossary": []}), encoding="utf-8")

    assert main(["narrate", "--package", str(package)]) == EXIT_USAGE_ERROR
    assert "nothing to narrate" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("text", "message"),
    [("not json", "not valid JSON"), ('{"narrative": []}', "not a narrator package"), ("[]", "not a narrator package")],
)
def test_a_bad_package_is_unsupported_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str, message: str
) -> None:
    package = tmp_path / "package.json"
    package.write_text(text, encoding="utf-8")

    assert main(["narrate", "--package", str(package)]) == EXIT_UNSUPPORTED_INPUT
    captured = capsys.readouterr()
    assert message in captured.err and captured.out == ""


def test_a_missing_package_is_an_input_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["narrate", "--package", str(tmp_path / "absent.json")]) == EXIT_INPUT_ERROR
    assert "cannot read" in capsys.readouterr().err


def test_an_invalid_budget_is_a_config_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    settings = _settings(tmp_path, 10)

    assert main(["narrate", "--package", "-", "--config", str(settings)]) == EXIT_CONFIG_ERROR
    assert "'llm.max_input_tokens' must be at least 1000" in capsys.readouterr().err


@pytest.mark.usefixtures("in_fixtures")
def test_an_unwritable_output_is_an_output_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("", encoding="utf-8")

    assert main(["narrate", *SAVES, "--output", str(blocker)]) == EXIT_OUTPUT_ERROR
    captured = capsys.readouterr()
    assert "cannot write" in captured.err and captured.out == ""


def test_one_save_has_no_interval_to_narrate(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["narrate", str(FIXTURE_DIR / "politics_after.json")]) == EXIT_USAGE_ERROR
    assert "nothing to narrate" in capsys.readouterr().err
