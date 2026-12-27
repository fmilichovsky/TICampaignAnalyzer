"""Generated docs: the command pages' synopsis, options and exit codes, the settings example's values, and the
principles module from the calibration principles page (ADR-0024), and the calibration request form's theme and
event type options. ``make docs`` rewrites them; ``--check`` fails
when one is stale. Everything else stays hand-written."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tomllib
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from .benchmarking.calibration.principles import PrincipleRecord, citations, compare, load_records, render_lines
from .cli import EXIT_CODES, build_parser
from .config import DEFAULT_SETTINGS, SETTING_KEYS
from .kinds.registry import KINDS as EVENT_KINDS

COMMANDS_DIR = Path("docs/commands")
CONFIG_EXAMPLE = Path("docs/configuration.example.toml")
PRINCIPLES_PAGE = Path("docs/calibration-principles.md")
PRINCIPLES_MODULE = Path("src/tinarrative/model/principles.py")
REQUEST_FORM = Path(".github/ISSUE_TEMPLATE/calibration-request.yml")
THEMES_FILE = Path("benchmarks/themes.toml")
FORM_NOT_SURE = "Not sure"
KINDS = ("synopsis", "options", "exit-codes")
USAGE_WIDTH = 100
ROOT = "tinarrative"
_REGION = re.compile(
    r"<!-- generated: (?P<kind>[a-z-]+) (?P<command>[a-z -]+?) -->\n(?P<body>.*?)<!-- end generated -->",
    re.DOTALL,
)
_MARKER = re.compile(r"<!-- (?:generated:|end generated)")


class DocsError(ValueError):
    """A page, the example, the parser or the settings break a rule of the generated docs; the message says the fix."""


@dataclass(frozen=True)
class Region:
    kind: str
    command: str


def parsers(parser: argparse.ArgumentParser) -> Iterator[argparse.ArgumentParser]:
    """``parser`` and every parser below it."""
    yield parser
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for child in dict.fromkeys(action.choices.values()):
                yield from parsers(child)


def _is_leaf(parser: argparse.ArgumentParser) -> bool:
    return not any(isinstance(action, argparse._SubParsersAction) for action in parser._actions)


def _documented(parser: argparse.ArgumentParser) -> list[argparse.Action]:
    return [
        action
        for action in parser._actions
        if not isinstance(action, (argparse._HelpAction, argparse._SubParsersAction))
    ]


def _check_help(command: str, action: argparse.Action) -> None:
    name = "/".join(action.option_strings) or action.dest
    text = action.help
    if not text or text == argparse.SUPPRESS:
        raise DocsError(f"{command} {name}: every option needs a help string")
    static = action.default not in (None, False, [], argparse.SUPPRESS)
    if static and "%(default)s" not in text:
        raise DocsError(f"{command} {name}: a static default is shown with %(default)s, not restated")
    if not static and "%(default)s" in text:
        raise DocsError(f"{command} {name}: %(default)s needs a static default; name the setting instead")


def synopsis(parser: argparse.ArgumentParser) -> str:
    formatter = argparse.HelpFormatter(prog=parser.prog, width=USAGE_WIDTH)
    actions = [action for action in parser._actions if not isinstance(action, argparse._HelpAction)]
    formatter.add_usage(parser.usage, actions, parser._mutually_exclusive_groups, prefix="")
    return f"```\n{formatter.format_help().strip()}\n```"


def _option(action: argparse.Action) -> str:
    if action.choices is not None and not isinstance(action, argparse._SubParsersAction):
        value = "|".join(str(choice) for choice in action.choices)
    elif action.nargs == 0:
        value = ""
    else:
        metavar = action.metavar if isinstance(action.metavar, str) else action.dest.upper()
        value = f"{metavar}..." if action.nargs in ("+", "*") else metavar
    if not action.option_strings:
        return f"`{value}`"
    flags = ", ".join(action.option_strings)
    return f"`{flags} {value}`" if value else f"`{flags}`"


def options(command: str, parser: argparse.ArgumentParser) -> str:
    formatter = argparse.HelpFormatter(prog=parser.prog)
    rows = ["| Option | Meaning |", "| --- | --- |"]
    for action in _documented(parser):
        _check_help(command, action)
        meaning = formatter._expand_help(action)
        if isinstance(action.default, Path):
            meaning = meaning.replace(str(action.default), action.default.as_posix())
        rows.append(f"| {_cell(_option(action))} | {_cell(meaning)} |")
    return "\n".join(rows)


def exit_codes(command: str) -> str:
    rows = ["| Code | When |", "| --- | --- |"]
    for code, meaning in EXIT_CODES[command]:
        rows.append(f"| {code} | {_cell(meaning[0].upper() + meaning[1:])} |")
    return "\n".join(rows)


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def render(region: Region, by_command: dict[str, argparse.ArgumentParser]) -> str:
    parser = by_command.get(region.command)
    if parser is None:
        raise DocsError(f"generated region names an unknown command: {region.command!r}")
    if region.kind not in KINDS:
        raise DocsError(f"{region.command}: unknown region kind {region.kind!r}; use one of {', '.join(KINDS)}")
    if region.command == ROOT:
        if region.kind != "options":
            raise DocsError(f"{ROOT}: only the global options are generated")
        return options(ROOT, parser)
    if not _is_leaf(parser):
        raise DocsError(f"{region.command}: a command group has no generated regions; document its commands")
    if region.kind == "synopsis":
        return synopsis(parser)
    if region.kind == "options":
        return options(region.command, parser)
    return exit_codes(region.command)


def _commands() -> dict[str, argparse.ArgumentParser]:
    by_command = {}
    for parser in parsers(build_parser()):
        command = parser.prog.removeprefix(f"{ROOT} ") if parser.prog != ROOT else ROOT
        by_command[command] = parser
    leaves = {command for command, parser in by_command.items() if command != ROOT and _is_leaf(parser)}
    if leaves != set(EXIT_CODES):
        raise DocsError(
            f"EXIT_CODES must list exactly the leaf commands; differs by {sorted(leaves ^ set(EXIT_CODES))}"
        )
    return by_command


def generate(directory: Path) -> dict[Path, str]:
    """Every page in ``directory`` with its generated regions rendered; raises ``DocsError`` on any broken rule."""
    by_command = _commands()
    seen: dict[Region, Path] = {}
    pages = {}
    for page in sorted(directory.glob("*.md")):
        text = page.read_text(encoding="utf-8")

        def replace(match: re.Match[str], page: Path = page) -> str:
            region = Region(match["kind"], match["command"])
            if region in seen:
                raise DocsError(f"{page}: {region.kind} {region.command} is already generated in {seen[region]}")
            seen[region] = page
            opening = f"<!-- generated: {region.kind} {region.command} -->"
            return f"{opening}\n{render(region, by_command)}\n<!-- end generated -->"

        rendered = _REGION.sub(replace, text)
        if len(_MARKER.findall(text)) != 2 * len(_REGION.findall(text)):
            raise DocsError(f"{page}: a generated marker is malformed or unclosed")
        pages[page] = rendered
    required = {Region(kind, command) for command in EXIT_CODES for kind in KINDS} | {Region("options", ROOT)}
    missing = sorted(f"{region.kind} {region.command}" for region in required - set(seen))
    if missing:
        raise DocsError(f"no page generates: {', '.join(missing)}")
    return pages


_TABLE = re.compile(r"^\[(?P<table>[a-z_.]+)\]")
_SETTING = re.compile(r"^(?P<commented># )?(?P<key>[a-z_]+) = (?P<value>.*)$")


def _toml(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    raise DocsError(f"no TOML form for the default {value!r}")


def config_example(text: str) -> str:
    """``text`` with every set key at its default; raises ``DocsError`` for a missing, extra, uncommented or misset key.

    A key with a default is set; a key without one is commented out with an example value. Every key has a comment
    line above it written for players, which ``make docs`` never writes.
    """
    defaults = DEFAULT_SETTINGS.to_dict()
    lines = text.split("\n")
    seen: set[str] = set()
    table = ""
    for index, line in enumerate(lines):
        header = _TABLE.match(line)
        if header:
            table = header["table"]
            if table not in SETTING_KEYS and table != "llm.profiles":
                raise DocsError(f"configuration example: unknown table [{table}]")
            continue
        setting = _SETTING.match(line)
        if setting is None or table == "llm.profiles":
            continue
        key, name = setting["key"], f"{table}.{setting['key']}"
        if key not in SETTING_KEYS[table]:
            raise DocsError(f"configuration example: {name} is not a setting; remove it")
        if name in seen:
            raise DocsError(f"configuration example: {name} appears twice")
        seen.add(name)
        above = lines[index - 1] if index else ""
        if not above.startswith("# ") or _SETTING.match(above):
            raise DocsError(f"configuration example: {name} needs a comment line above it, written by hand")
        default = defaults[table].get(key)
        if default is None:
            if not setting["commented"]:
                raise DocsError(f"configuration example: {name} has no default; comment it out with an example value")
            continue
        if setting["commented"]:
            raise DocsError(f"configuration example: {name} has a default; set it instead of commenting it out")
        if tomllib.loads(f"v = {setting['value']}")["v"] != default:
            lines[index] = f"{key} = {_toml(default)}"
    missing = sorted({f"{table}.{key}" for table, keys in SETTING_KEYS.items() for key in keys} - seen)
    if missing:
        raise DocsError(f"configuration example: add {', '.join(missing)} by hand, with a comment")
    return "\n".join(lines)


_PRINCIPLE = re.compile(
    r"^- \*\*(?P<name>[^*]+?)\.\*\* "
    r"<!-- principle (?P<identifier>[a-z0-9]+(?:-[a-z0-9]+)*) r(?P<revision>[1-9][0-9]*) -->(?P<rest>.*)$"
)
_PRINCIPLE_MARKER = re.compile(r"<!-- principle \S+ r[0-9]+ -->")


def principle_records(page: str) -> list[PrincipleRecord]:
    """Every principle on the page, in page order: a top-level bold bullet carrying its marker. The hash is of its
    name and wording with whitespace collapsed, so rewrapping keeps it."""
    lines = page.split("\n")
    records: list[PrincipleRecord] = []
    for index, line in enumerate(lines):
        if not line.startswith("- **"):
            if _PRINCIPLE_MARKER.search(line):
                raise DocsError(f"calibration principles: a marker outside a principle's bullet: {line.strip()!r}")
            continue
        found = _PRINCIPLE.match(line)
        if found is None:
            raise DocsError(
                f"calibration principles: no principle marker in {line[:60]!r}; "
                "write - **Name.** <!-- principle <identifier> r<revision> -->"
            )
        body = [found["name"], found["rest"]]
        for following in lines[index + 1 :]:
            if following and not following[0].isspace():
                break
            body.append(following)
        text = " ".join(" ".join(body).split())
        record = PrincipleRecord(
            found["identifier"],
            found["name"],
            int(found["revision"]),
            hashlib.sha256(text.encode("utf-8")).hexdigest()[:16],
        )
        if any(seen.identifier == record.identifier for seen in records):
            raise DocsError(f"calibration principles: the identifier {record.identifier} appears twice")
        records.append(record)
    return records


_PRINCIPLES_HEAD = '''"""The calibration principles, generated from docs/calibration-principles.md (ADR-0024).

Do not edit: change the page and run ``make docs``.
"""

from __future__ import annotations

from enum import Enum


class Principle(Enum):
    """A calibration principle: its identifier, its name as the page writes it, its revision and a hash of its text."""

    identifier: str
    title: str
    revision: int
    text_hash: str

    def __init__(self, identifier: str, title: str, revision: int, text_hash: str) -> None:
        self.identifier = identifier
        self.title = title
        self.revision = revision
        self.text_hash = text_hash
'''


def principles_module(records: Sequence[PrincipleRecord]) -> str:
    """The source of the generated principles module: one ``Principle`` member per record."""
    members = [
        f"\n    {record.identifier.replace('-', '_').upper()} = (\n"
        f"        {json.dumps(record.identifier)},\n"
        f"        {json.dumps(record.title, ensure_ascii=False)},\n"
        f"        {record.revision},\n"
        f"        {json.dumps(record.text_hash)},\n"
        "    )\n"
        for record in records
    ]
    return _PRINCIPLES_HEAD + "".join(members)


def _yaml_option(value: str) -> str:
    return json.dumps(value, ensure_ascii=False) if re.search(r"['\":#]", value) else value


def _form_field(text: str, label: str, options: Sequence[str]) -> str:
    """``text`` with the option list of the field labelled ``label`` replaced by ``options``."""
    blocks = text.split("  - type: ")
    found = [index for index, block in enumerate(blocks) if f"label: {label}\n" in block]
    if len(found) != 1:
        raise DocsError(f"calibration request form: expected one field labelled {label!r}, found {len(found)}")
    block = blocks[found[0]]
    marker = "      options:\n"
    head, separator, rest = block.partition(marker)
    if not separator:
        raise DocsError(f"calibration request form: the field {label!r} has no options list")
    tail = re.sub(r"(?m)\A(?:        - .*\n)+", "", rest)
    listed = "".join(f"        - {_yaml_option(option)}\n" for option in options)
    blocks[found[0]] = head + separator + listed + tail
    return "  - type: ".join(blocks)


def request_form(text: str, themes: Sequence[str]) -> str:
    """The calibration request form with its Theme options (``Not sure`` first, then ``themes`` in file order) and its
    Event types options (every event kind, sorted) written from the code."""
    text = _form_field(text, "Theme", [FORM_NOT_SURE, *themes])
    return _form_field(text, "Event types", sorted(EVENT_KINDS))


def theme_names(text: str) -> list[str]:
    """The theme names of ``benchmarks/themes.toml``, in file order."""
    return [str(theme["name"]) for theme in tomllib.loads(text).get("themes", [])]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="make docs", description="Rewrite the generated parts of the docs.")
    parser.add_argument("--check", action="store_true", help="Fail when a file is stale instead of rewriting it.")
    args = parser.parse_args(argv)
    try:
        files = generate(COMMANDS_DIR)
        files[CONFIG_EXAMPLE] = config_example(CONFIG_EXAMPLE.read_text(encoding="utf-8"))
        records = principle_records(PRINCIPLES_PAGE.read_text(encoding="utf-8"))
        files[PRINCIPLES_MODULE] = principles_module(records)
        files[REQUEST_FORM] = request_form(
            REQUEST_FORM.read_text(encoding="utf-8"), theme_names(THEMES_FILE.read_text(encoding="utf-8"))
        )
    except DocsError as error:
        print(f"make docs: {error}", file=sys.stderr)
        return 1
    stale = [path for path, text in files.items() if not path.is_file() or path.read_text(encoding="utf-8") != text]
    if args.check:
        for path in stale:
            print(f"{path} is stale; run make docs", file=sys.stderr)
        return 1 if stale else 0
    if PRINCIPLES_MODULE in stale:
        changes = compare(
            load_records(PRINCIPLES_MODULE), {record.identifier: record for record in records}, citations()
        )
        for line in render_lines(changes):
            print(line)
    for path in stale:
        path.write_text(files[path], encoding="utf-8", newline="\n")
        print(f"updated {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
