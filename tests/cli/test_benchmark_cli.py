from __future__ import annotations

import json
import lzma
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

import pytest

from tests.benchmark_support import SAVES, synthetic_samples
from tests.fixtures import fixture_path
from tinarrative import cli
from tinarrative.benchmarking import samples as sample_import
from tinarrative.benchmarking.calibration.admission import AS_FOUND_FILE
from tinarrative.benchmarking.calibration.coverage import coverage_delta
from tinarrative.benchmarking.calibration.replay import load
from tinarrative.benchmarking.manifest import verify_samples


def run_cli(argv: list[str]) -> tuple[int, str, str]:
    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


@pytest.fixture(autouse=True)
def calibration_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The calibration cache an admission refreshes, kept out of the checkout."""
    out = tmp_path / "calibration"
    monkeypatch.setattr(cli, "CALIBRATION_OUT_DIR", out)
    return out


def test_explicit_files_are_compressed_and_manifest_is_updated(tmp_path: Path, monkeypatch) -> None:
    samples = tmp_path / "samples"
    samples.mkdir()
    monkeypatch.setattr(cli, "BENCHMARK_SAMPLES_DIR", samples)
    save = fixture_path("io", "terra_invicta_json_v1", "campaign_assets.json")

    code, out, err = run_cli(["benchmark", "sample", "fixture", str(save), "--description", "Synthetic campaign."])

    imported = samples / "fixture" / f"{save.name}.xz"
    assert code == cli.EXIT_SUCCESS
    assert "Imported 1 saves" in out
    assert "matrix.toml" in out
    assert "Compressing saves" not in err
    assert lzma.decompress(imported.read_bytes()) == save.read_bytes()
    manifest = json.loads((samples / "samples.json").read_text(encoding="utf-8"))
    entry = manifest["campaigns"]["fixture"]
    assert entry["description"] == "Synthetic campaign."
    assert entry["files"][imported.name]["raw_bytes"] == save.stat().st_size
    assert verify_samples(samples) == []


def test_directory_import_selects_campaign_and_skips_unusable_files(tmp_path: Path, monkeypatch) -> None:
    samples = tmp_path / "samples"
    samples.mkdir()
    monkeypatch.setattr(cli, "BENCHMARK_SAMPLES_DIR", samples)
    saves = tmp_path / "saves"
    saves.mkdir()
    source = fixture_path("io", "terra_invicta_json_v1", "campaign_assets.json")
    (saves / source.name).write_bytes(source.read_bytes())
    (saves / "unusable.json").write_text("not a save", encoding="utf-8")

    code, out, err = run_cli(["benchmark", "sample", "fixture", str(saves), "--campaign", "latest"])

    assert code == cli.EXIT_SUCCESS
    assert (samples / "fixture" / f"{source.name}.xz").is_file()
    assert "description" in out
    assert "matrix.toml" in out
    assert f"skipped {saves / 'unusable.json'}" in err


def test_invalid_explicit_save_does_not_replace_existing_campaign(tmp_path: Path, monkeypatch) -> None:
    samples = tmp_path / "samples"
    campaign = samples / "fixture"
    campaign.mkdir(parents=True)
    sentinel = campaign / "old.json.xz"
    sentinel.write_bytes(b"existing")
    (samples / "samples.json").write_text(
        json.dumps({"max_file_bytes": 5_000_000, "campaigns": {"fixture": {"description": "old", "files": {}}}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(cli, "BENCHMARK_SAMPLES_DIR", samples)
    invalid = fixture_path("io", "terra_invicta_json_v1", "malformed_truncated.json")

    code, _, err = run_cli(["benchmark", "sample", "fixture", str(invalid)])

    assert code == cli.EXIT_UNSUPPORTED_INPUT
    assert "malformed" in err
    assert sentinel.read_bytes() == b"existing"
    assert (
        json.loads((samples / "samples.json").read_text(encoding="utf-8"))["campaigns"]["fixture"]["description"]
        == "old"
    )


def test_refresh_replaces_files_and_preserves_or_updates_description(tmp_path: Path, monkeypatch) -> None:
    samples = tmp_path / "samples"
    samples.mkdir()
    monkeypatch.setattr(cli, "BENCHMARK_SAMPLES_DIR", samples)
    first = fixture_path("io", "terra_invicta_json_v1", "campaign_assets.json")
    second = fixture_path("io", "terra_invicta_json_v1", "politics_before.json")

    assert run_cli(["benchmark", "sample", "fixture", str(first), "--description", "Original description."])[0] == 0
    code, _, _ = run_cli(["benchmark", "sample", "fixture", str(second)])
    assert code == 0
    assert not (samples / "fixture" / f"{first.name}.xz").exists()
    manifest = json.loads((samples / "samples.json").read_text(encoding="utf-8"))
    assert manifest["campaigns"]["fixture"]["description"] == "Original description."
    assert run_cli(["benchmark", "sample", "fixture", str(first), "--description", "Updated."])[0] == 0
    manifest = json.loads((samples / "samples.json").read_text(encoding="utf-8"))
    assert manifest["campaigns"]["fixture"]["description"] == "Updated."


def test_refresh_reuses_identical_file_and_recompresses_changed_content(tmp_path: Path, monkeypatch) -> None:
    samples = tmp_path / "samples"
    samples.mkdir()
    monkeypatch.setattr(cli, "BENCHMARK_SAMPLES_DIR", samples)
    source = tmp_path / "save.json"
    source.write_bytes(fixture_path("io", "terra_invicta_json_v1", "campaign_assets.json").read_bytes())

    assert run_cli(["benchmark", "sample", "fixture", str(source), "--description", "Fixture campaign."])[0] == 0
    imported = samples / "fixture" / "save.json.xz"
    original_compressed = imported.read_bytes()

    def compression_must_be_skipped(*args, **kwargs):
        raise AssertionError("unchanged save should reuse its existing compressed file")

    compressor = sample_import.lzma.LZMACompressor
    monkeypatch.setattr(sample_import.lzma, "LZMACompressor", compression_must_be_skipped)
    assert run_cli(["benchmark", "sample", "fixture", str(source)])[0] == 0
    assert imported.read_bytes() == original_compressed
    assert verify_samples(samples) == []

    monkeypatch.setattr(sample_import.lzma, "LZMACompressor", compressor)
    source.write_bytes(source.read_bytes() + b" ")
    assert run_cli(["benchmark", "sample", "fixture", str(source)])[0] == 0
    assert lzma.decompress(imported.read_bytes()) == source.read_bytes()


def test_import_profiles_the_campaign_and_a_re_import_or_update_reproduces_it(tmp_path: Path, monkeypatch) -> None:
    samples = tmp_path / "samples"
    samples.mkdir()
    monkeypatch.setattr(cli, "BENCHMARK_SAMPLES_DIR", samples)
    saves = [
        str(fixture_path("io", "terra_invicta_json_v1", name))
        for name in ("settings_standard_early.json", "settings_standard_late.json")
    ]

    def profile() -> dict[str, object]:
        manifest = json.loads((samples / "samples.json").read_text(encoding="utf-8"))
        return manifest["campaigns"]["fixture"]["profile"]

    assert run_cli(["benchmark", "sample", "fixture", *saves, "--description", "Fixture campaign."])[0] == 0
    imported = profile()
    assert (imported["player_faction"], imported["saves"], imported["non_standard"]) == ("ResistCouncil", 2, [])

    assert run_cli(["benchmark", "sample", "fixture", *saves])[0] == 0
    assert profile() == imported
    assert run_cli(["benchmark", "metrics", "samples", "--samples", str(samples), "--update"])[0] == 0
    assert profile() == imported


def test_progress_tracker_reports_phase_filename_and_count_only_on_tty(monkeypatch) -> None:
    class TerminalBuffer(StringIO):
        def isatty(self) -> bool:
            return True

    terminal = TerminalBuffer()
    monkeypatch.setattr(cli.sys, "stderr", terminal)
    tracker = cli._ProgressTracker("benchmark sample", 3)
    tracker.update("Compressing saves", 2, 3, "save.json")
    assert "Compressing saves 2/3: save.json" in terminal.getvalue()

    plain = StringIO()
    monkeypatch.setattr(cli.sys, "stderr", plain)
    tracker = cli._ProgressTracker("benchmark sample", 3)
    tracker.update("Compressing saves", 2, 3, "save.json")
    assert plain.getvalue() == ""
    tracker.advance("Measuring runs", 1)
    assert plain.getvalue() == ""


def test_metrics_defaults_resolve_from_the_working_directory() -> None:
    args = cli.build_parser().parse_args(["benchmark", "metrics", "measure", "--out", "out"])

    assert args.samples.resolve() == Path.cwd() / "benchmarks" / "samples"
    assert args.matrix.resolve() == Path.cwd() / "benchmarks" / "matrix.toml"
    assert args.config.resolve() == Path.cwd() / "benchmarks" / "config.toml"


def test_refresh_keeps_prefix_of(tmp_path: Path, monkeypatch) -> None:
    samples = tmp_path / "samples"
    samples.mkdir()
    monkeypatch.setattr(cli, "BENCHMARK_SAMPLES_DIR", samples)
    first = fixture_path("io", "terra_invicta_json_v1", "campaign_assets.json")
    second = fixture_path("io", "terra_invicta_json_v1", "politics_before.json")
    assert run_cli(["benchmark", "sample", "fixture", str(first), "--description", "Short."])[0] == 0
    manifest_path = samples / "samples.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["campaigns"]["fixture"]["prefix_of"] = "longer"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    assert run_cli(["benchmark", "sample", "fixture", str(second)])[0] == 0

    assert json.loads(manifest_path.read_text(encoding="utf-8"))["campaigns"]["fixture"]["prefix_of"] == "longer"


def test_a_directory_without_a_usable_save_fails_through_the_shared_survey(tmp_path: Path, monkeypatch) -> None:
    samples = tmp_path / "samples"
    samples.mkdir()
    monkeypatch.setattr(cli, "BENCHMARK_SAMPLES_DIR", samples)
    saves = tmp_path / "saves"
    saves.mkdir()
    (saves / "unusable.json").write_text("not a save", encoding="utf-8")

    code, _, err = run_cli(["benchmark", "sample", "fixture", str(saves)])

    assert code == cli.EXIT_INPUT_ERROR
    assert f"{saves}: the directory holds no usable save" in err
    assert not (samples / "fixture").exists()


def test_a_new_campaign_is_admitted_and_a_re_import_keeps_its_report_and_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, calibration_out: Path
) -> None:
    samples = synthetic_samples(tmp_path)
    monkeypatch.setattr(cli, "BENCHMARK_SAMPLES_DIR", samples)
    saves = [str(fixture_path("io", "terra_invicta_json_v1", name)) for name in SAVES]

    code, out, _ = run_cli(["benchmark", "sample", "again", *saves, "--description", "The same saves again."])

    assert code == cli.EXIT_SUCCESS
    index, tables, _ = load(calibration_out)
    delta = coverage_delta(index, tables, "again")
    assert delta["types"] and all(name in out for name in delta["types"] + delta["measures"])
    assert f"benchmarks/samples/again/{AS_FOUND_FILE}" in out
    report = samples / "again" / AS_FOUND_FILE
    first = report.read_text(encoding="utf-8")
    assert all(name in first for name in delta["types"])
    (samples / "again" / "must-tell.toml").write_text("# the dev's list\n", encoding="utf-8")

    code, out, _ = run_cli(["benchmark", "sample", "again", *saves[:2]])

    assert code == cli.EXIT_SUCCESS
    assert AS_FOUND_FILE not in out, "only a new campaign is admitted"
    assert report.read_text(encoding="utf-8") == first
    assert (samples / "again" / "must-tell.toml").read_text(encoding="utf-8") == "# the dev's list\n"
    assert verify_samples(samples) == []
