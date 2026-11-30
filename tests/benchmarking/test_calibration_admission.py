"""Admitting a sample campaign: the coverage it adds and its as-found report, on synthetic samples."""

from __future__ import annotations

import json
import shutil
from collections import Counter
from pathlib import Path

import pytest

from tests.benchmark_support import synthetic_samples
from tinarrative.benchmarking.calibration import cache
from tinarrative.benchmarking.calibration.admission import AS_FOUND_FILE, admit
from tinarrative.benchmarking.calibration.coverage import THIN_TOTAL
from tinarrative.benchmarking.calibration.replay import load
from tinarrative.benchmarking.manifest import MANIFEST, update_samples

NEW = "politics-again"
COMMIT = "0123456789abcdef0123456789abcdef01234567"


@pytest.fixture(scope="module")
def admitted(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """Synthetic samples with a second campaign of the same saves, newly imported, and a table current for them."""
    root = tmp_path_factory.mktemp("admission")
    samples = synthetic_samples(root)
    shutil.copytree(samples / "politics", samples / NEW)
    manifest = update_samples(samples)
    for name in manifest["campaigns"]:
        manifest["campaigns"][name]["description"] = "Synthetic politics sequence."
    (samples / MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    cache.refresh(samples, root / "out")
    return samples, root / "out"


@pytest.fixture
def samples(admitted: tuple[Path, Path], tmp_path: Path) -> tuple[Path, Path]:
    source, out = admitted
    shutil.copytree(source, tmp_path / "samples")
    return tmp_path / "samples", out


def test_admission_names_what_the_new_campaign_stops_being_thin_for(samples: tuple[Path, Path]) -> None:
    directory, out = samples
    _, tables, _ = load(out)
    counts = Counter(row["type"] for row in tables["politics"])

    admission = admit(directory, NEW, out, commit=COMMIT)

    expected = {name for name, count in counts.items() if 2 * count >= THIN_TOTAL}
    assert expected, "the synthetic saves must give a type the second campaign covers"
    assert set(admission.delta["types"]) == expected, "the same saves twice cover every type frequent enough"
    assert admission.delta["measures"], "and a measure"


def test_admission_stores_the_as_found_report_with_its_commit_once(samples: tuple[Path, Path]) -> None:
    directory, out = samples

    admission = admit(directory, NEW, out, commit=COMMIT)

    assert admission.written and admission.report == directory / NEW / AS_FOUND_FILE
    text = admission.report.read_text(encoding="utf-8")
    assert COMMIT in text
    assert text.startswith(f"# As-found report: {NEW}\n")
    assert [line for line in _prose(text) if line.startswith("# ")] == [f"# As-found report: {NEW}"]
    for section in ("## Coverage delta", "## Calibration state", "## Coverage", "## Views"):
        assert f"\n{section}\n" in text
    for view in ("tiers view", "smells view"):
        assert view in text
    assert "must-tell view" not in text, "the campaign has no list"

    admission.report.write_text("kept\n", encoding="utf-8")
    again = admit(directory, NEW, out, commit="another")
    assert not again.written and again.delta == admission.delta
    assert admission.report.read_text(encoding="utf-8") == "kept\n", "the as-found report is never refreshed"


def test_a_must_tell_list_adds_its_view_to_the_as_found_report(samples: tuple[Path, Path]) -> None:
    directory, out = samples
    profile = json.loads((directory / MANIFEST).read_text(encoding="utf-8"))["campaigns"][NEW]["profile"]
    (directory / NEW / "must-tell.toml").write_text(
        f'cutoff = {profile["last_save"]}\n\n[[entries]]\ntitle = "Something happens"\n'
        f'period = [{profile["first_save"]}, {profile["last_save"]}]\nconcerns = ["Fixture Northland"]\n'
        'source = "recalled"\nnote = "A synthetic entry."\n',
        encoding="utf-8",
    )

    text = admit(directory, NEW, out, commit=COMMIT).report.read_text(encoding="utf-8")

    assert "must-tell view" in text


def test_a_campaign_of_one_save_is_admitted_with_its_readout_and_without_views(tmp_path: Path) -> None:
    samples = synthetic_samples(tmp_path)
    for save in sorted((samples / "politics").iterdir())[1:]:
        save.unlink()
    manifest = update_samples(samples)
    manifest["campaigns"]["politics"]["description"] = "One synthetic save."
    (samples / MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    cache.refresh(samples, tmp_path / "out")

    text = admit(samples, "politics", tmp_path / "out", commit=COMMIT).report.read_text(encoding="utf-8")

    assert "\n## Calibration state\n" in text
    assert "The views cannot be shown" in text and "tiers view" not in text


def _prose(text: str) -> list[str]:
    """The lines of ``text`` outside fenced code blocks."""
    lines, fenced = [], False
    for line in text.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        elif not fenced:
            lines.append(line)
    return lines
