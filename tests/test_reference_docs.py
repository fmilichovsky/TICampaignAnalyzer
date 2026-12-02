"""Coverage for the generated regions of the command pages: they are current and the generator is strict."""

from __future__ import annotations

from pathlib import Path

import pytest

from tinarrative import cli
from tinarrative.reference_docs import (
    DocsError,
    config_example,
    generate,
    principle_records,
    principles_module,
    request_form,
    theme_names,
)

COMMANDS = Path(__file__).resolve().parents[1] / "docs" / "commands"


def test_command_pages_are_current() -> None:
    stale = [page.name for page, text in generate(COMMANDS).items() if page.read_text(encoding="utf-8") != text]
    assert not stale, f"stale command pages {stale}; run make docs"


def _pages(tmp_path: Path, extra: str) -> Path:
    for page in COMMANDS.glob("*.md"):
        (tmp_path / page.name).write_text(page.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "extra.md").write_text(extra, encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ("<!-- generated: options nosuch -->\n<!-- end generated -->\n", "unknown command"),
        ("<!-- generated: summary events -->\n<!-- end generated -->\n", "unknown region kind"),
        ("<!-- generated: options events -->\n<!-- end generated -->\n", "already generated"),
        ("<!-- generated: options save -->\n<!-- end generated -->\n", "command group"),
        ("<!-- generated: options events -->\n", "malformed or unclosed"),
    ],
)
def test_broken_regions_fail(tmp_path: Path, extra: str, message: str) -> None:
    with pytest.raises(DocsError, match=message):
        generate(_pages(tmp_path, extra))


def test_a_missing_region_fails(tmp_path: Path) -> None:
    (tmp_path / "empty.md").write_text("# Nothing generated\n", encoding="utf-8")
    with pytest.raises(DocsError, match="no page generates"):
        generate(tmp_path)


def test_a_restated_static_default_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    build = cli.build_parser

    def restating() -> object:
        parser = build()
        parser.add_argument("--extra", default="x", help="An extra option (default x).")
        return parser

    monkeypatch.setattr("tinarrative.reference_docs.build_parser", restating)
    with pytest.raises(DocsError, match="%\\(default\\)s"):
        generate(_pages(tmp_path, ""))


def test_every_leaf_command_has_exit_codes() -> None:
    assert generate(COMMANDS)
    assert all(codes[0][0] == cli.EXIT_SUCCESS for codes in cli.EXIT_CODES.values())


EXAMPLE = COMMANDS.parent / "configuration.example.toml"


def test_the_settings_example_is_current() -> None:
    text = EXAMPLE.read_text(encoding="utf-8")
    assert config_example(text) == text, "the settings example is stale; run make docs"


def test_a_changed_default_rewrites_only_its_value() -> None:
    text = EXAMPLE.read_text(encoding="utf-8")
    stale = text.replace("rivals_per_faction = 2", "rivals_per_faction = 7")
    assert stale != text
    assert config_example(stale) == text


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (("rivals_per_faction = 2\n", ""), "add councilors.rivals_per_faction by hand"),
        (("article_words = 300\n", "article_words = 300\n# A retired key.\nretired = 1\n"), "not a setting"),
        (("# More rivals adds more councilors from other factions.\n", ""), "needs a comment line"),
        (("rivals_per_faction = 2", "# rivals_per_faction = 2"), "set it instead"),
        (("# jobs = 4", "jobs = 4"), "comment it out"),
        (("[councilors]", "[councillors]"), "unknown table"),
    ],
)
def test_a_broken_settings_example_fails(change: tuple[str, str], message: str) -> None:
    text = EXAMPLE.read_text(encoding="utf-8")
    assert change[0] in text
    with pytest.raises(DocsError, match=message):
        config_example(text.replace(change[0], change[1], 1))


PRINCIPLES_PAGE = Path(__file__).resolve().parents[1] / "docs" / "calibration-principles.md"
PRINCIPLES_MODULE = Path(__file__).resolve().parents[1] / "src" / "tinarrative" / "model" / "principles.py"


def test_the_principles_module_is_current() -> None:
    generated = principles_module(principle_records(PRINCIPLES_PAGE.read_text(encoding="utf-8")))
    assert generated == PRINCIPLES_MODULE.read_text(encoding="utf-8"), "stale principles module; run make docs"


def test_a_principle_record_carries_its_marker_and_a_hash_of_its_text() -> None:
    page = "## A\n\n- **Both ways.** <!-- principle both-ways r2 -->\n  It rises\n  and drops.\n\nAfter.\n"
    (record,) = principle_records(page)
    assert (record.identifier, record.title, record.revision) == ("both-ways", "Both ways", 2)
    rewrapped = "## A\n\n- **Both ways.** <!-- principle both-ways r2 --> It rises and\n  drops.\n"
    assert principle_records(rewrapped)[0].text_hash == record.text_hash
    reworded = page.replace("drops", "falls")
    assert principle_records(reworded)[0].text_hash != record.text_hash


@pytest.mark.parametrize(
    ("page", "message"),
    [
        ("- **Both ways.** It rises.\n", "no principle marker"),
        ("- **Both ways.** <!-- principle both-ways r0 -->\n", "no principle marker"),
        ("- **Both ways.** <!-- principle Both_Ways r1 -->\n", "no principle marker"),
        ("- **A.** <!-- principle a r1 -->\n- **B.** <!-- principle a r1 -->\n", "appears twice"),
        ("Text <!-- principle a r1 -->\n", "outside a principle"),
    ],
    ids=["no marker", "revision zero", "malformed identifier", "repeated identifier", "stray marker"],
)
def test_a_broken_principle_marker_fails(page: str, message: str) -> None:
    with pytest.raises(DocsError, match=message):
        principle_records(page)


ROOT = Path(__file__).resolve().parents[1]


def test_the_calibration_request_form_is_current() -> None:
    form = ROOT / ".github" / "ISSUE_TEMPLATE" / "calibration-request.yml"
    themes = theme_names((ROOT / "benchmarks" / "themes.toml").read_text(encoding="utf-8"))
    generated = request_form(form.read_text(encoding="utf-8"), themes)
    assert generated == form.read_text(encoding="utf-8"), "stale calibration request form; run make docs"


def test_the_request_form_lists_themes_in_file_order_after_not_sure() -> None:
    form = ".x\n  - type: dropdown\n    attributes:\n      label: Theme\n      options:\n        - Old\n    v: 1\n"
    form += "  - type: dropdown\n    attributes:\n      label: Event types\n      options:\n        - old.kind\n"
    generated = request_form(form, ["Zeta", "Nations' fortunes"])
    assert '        - Not sure\n        - Zeta\n        - "Nations\' fortunes"\n    v: 1\n' in generated
    assert "        - old.kind" not in generated
