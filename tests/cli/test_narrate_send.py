"""Coverage for `tinarrative narrate --send` with a fake transport: responses, profiles, failures and the log."""

from __future__ import annotations

import io
import json
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.fake_host import FakeHost
from tests.fixtures import FIXTURES_ROOT
from tests.narrate_package import expand_package, measure_budget_window
from tinarrative.cli import (
    EXIT_INPUT_ERROR,
    EXIT_PROVIDER_ERROR,
    EXIT_SUCCESS,
    EXIT_UNSUPPORTED_INPUT,
    EXIT_USAGE_ERROR,
    main,
)
from tinarrative.host import HttpResponse
from tinarrative.narrator.request import chapter_package

FIXTURE_DIR = FIXTURES_ROOT / "io" / "terra_invicta_json_v1"
SAVES = ["politics_reverted.json", "politics_before.json", "politics_after.json"]
PACKAGE: list[str] = []
"""``--package FILE`` of the fixture saves, built once so that no test parses a save."""
SPLIT_BUDGET = 0
KEY = "sk-test-0123456789-secret"
PROSE = "The Resistance quietly took the capital."


def _cited(text: str, user: str, extra: str = "") -> str:
    """``text`` with one footnote citing every narrative event of the chapter package in ``user``, and ``extra``."""
    identifiers = [event["id"] for event in chapter_package({"messages": [{"content": user}]})["narrative"]]
    cited = "; ".join([*(f"`{identifier}`" for identifier in identifiers), *([extra] if extra else [])])
    return f"{text}[^1]\n\n[^1]: {cited}\n" if cited else f"{text}\n"


class FakeTransport:
    """Answers Anthropic or Ollama completions by URL, citing the chapter's narrative events (and ``extra``);
    ``stops`` gives the Anthropic stop reason per call (``end_turn`` when exhausted); the calls numbered in
    ``blank`` answer whitespace only."""

    def __init__(self, *stops: str) -> None:
        self.stops = list(stops)
        self.blank: set[int] = set()
        self.extra = ""
        self.calls: list[tuple[str, dict[str, str], dict[str, Any]]] = []

    def post(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float) -> HttpResponse:
        request = json.loads(body)
        self.calls.append((url, dict(headers), request))
        text = _cited(f"{PROSE} ({len(self.calls)})", request["messages"][-1]["content"], self.extra)
        if len(self.calls) in self.blank:
            text = " \n"
        document: dict[str, Any] = {
            "model": "reported-model",
            "content": [{"type": "text", "text": text}],
            "stop_reason": self.stops.pop(0) if self.stops else "end_turn",
            "usage": {"input_tokens": 2000 + len(self.calls), "output_tokens": 300},
        }
        if url.endswith("/api/chat"):
            document = {"model": "local", "message": {"content": text}, "done_reason": "stop", "eval_count": 9}
        return HttpResponse(200, {}, json.dumps(document).encode("utf-8"))


@pytest.fixture(scope="module", autouse=True)
def _package_file(tmp_path_factory: pytest.TempPathFactory, monkeypatch_module: pytest.MonkeyPatch) -> None:
    global SPLIT_BUDGET
    path = tmp_path_factory.mktemp("package") / "package.json"
    out = io.StringIO()
    args = [
        "events",
        "--format",
        "json",
        "--narrative",
        "--min-significance",
        "major",
    ]
    monkeypatch_module.chdir(FIXTURE_DIR)
    monkeypatch_module.setattr("sys.stdout", out)
    assert main([*args, *SAVES]) == EXIT_SUCCESS
    monkeypatch_module.undo()
    path.write_text(out.getvalue(), encoding="utf-8")
    expand_package(path)
    PACKAGE[:] = ["--package", str(path)]
    _, _, SPLIT_BUDGET = measure_budget_window(path, path.parent / "budget")


@pytest.fixture(scope="module")
def monkeypatch_module() -> Iterator[pytest.MonkeyPatch]:
    with pytest.MonkeyPatch.context() as patch:
        yield patch


@pytest.fixture
def host(monkeypatch: pytest.MonkeyPatch) -> FakeHost:
    fake = FakeTransport()
    monkeypatch.setenv("TEST_NARRATOR_KEY", KEY)
    monkeypatch.chdir(FIXTURE_DIR)
    return FakeHost(fake, now=datetime(2026, 10, 22, 9, 0, tzinfo=UTC))


def _settings(tmp_path: Path, text: str = "") -> Path:
    path = tmp_path / "settings.toml"
    path.write_text(
        f'[llm]\nmax_input_tokens = {SPLIT_BUDGET}\nprovider = "anthropic"\nmodel = "some-model"\n'
        'api_key_env = "TEST_NARRATOR_KEY"\nchars_per_token = 3\n' + text,
        encoding="utf-8",
    )
    return path


def _narrate(tmp_path: Path, *options: str, settings: Path | None = None, host: FakeHost | None = None) -> int:
    config = settings or _settings(tmp_path)
    return main(
        ["narrate", *PACKAGE, "--config", str(config), "--output", str(tmp_path / "out"), *options],
        host=None if host is None else host.bundle(),
    )


def test_send_writes_one_response_per_chapter(
    tmp_path: Path, host: FakeHost, capsys: pytest.CaptureFixture[str]
) -> None:
    stale = tmp_path / "out" / "responses" / "07.json"
    stale.parent.mkdir(parents=True)
    stale.write_text("{}", encoding="utf-8")

    assert _narrate(tmp_path, "--send", host=host) == EXIT_SUCCESS

    out = capsys.readouterr().out
    plan = json.loads((tmp_path / "out" / "plan.json").read_text(encoding="utf-8"))
    responses = sorted((tmp_path / "out" / "responses").iterdir())
    assert [path.name for path in responses] == ["01.json", "02.json"]
    first = json.loads(responses[0].read_text(encoding="utf-8"))
    assert first == {
        "index": 1,
        "request_sha256": plan["chapters"][0]["request_sha256"],
        "provider": "anthropic",
        "model": "some-model",
        "max_output_tokens": 16000,
        "temperature": None,
        "reported_model": "reported-model",
        "finish": "complete",
        "estimate": plan["chapters"][0]["estimate"],
        "input_tokens": 2001,
        "output_tokens": 300,
        "text": first["text"],
    }
    assert first["text"].startswith(f"{PROSE} (1)[^1]")
    request = json.loads((tmp_path / "out" / "requests" / "01.json").read_text(encoding="utf-8"))
    url, headers, body = host.transport.calls[0]
    assert url == "https://api.anthropic.com/v1/messages"
    assert headers["x-api-key"] == KEY
    assert body["system"] == request["system"]
    assert body["messages"] == request["messages"]
    assert "- 1 sent: complete, 2001 input and 300 output tokens" in out
    assert f"Wrote 2 responses to {tmp_path / 'out' / 'responses'}.\n" in out
    assert out.endswith(f"Wrote history.md and manifest.json to {tmp_path / 'out'}.\n")


def test_the_provider_settings_never_change_the_plan_or_the_requests(
    tmp_path: Path, host: FakeHost, capsys: pytest.CaptureFixture[str]
) -> None:
    plain = tmp_path / "plain.toml"
    plain.write_text(f"[llm]\nmax_input_tokens = {SPLIT_BUDGET}\nchars_per_token = 3\n", encoding="utf-8")

    assert main(["narrate", *PACKAGE, "--config", str(plain), "--output", str(tmp_path / "plain")]) == EXIT_SUCCESS
    assert _narrate(tmp_path, "--send", "--model", "other-model", host=host) == EXIT_SUCCESS

    for name in ("plan.json", "requests/01.json", "requests/02.json"):
        assert (tmp_path / "plain" / name).read_bytes() == (tmp_path / "out" / name).read_bytes()


def test_a_profile_and_flags_override_the_narrator_keys(
    tmp_path: Path, host: FakeHost, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = _settings(
        tmp_path,
        '\n[llm.profiles.local]\nprovider = "ollama"\nmodel = "local-model"\nbase_url = "http://box:11434"\n'
        "max_input_tokens = 200000\nmax_output_tokens = 4000\ntemperature = 0.4\n",
    )

    code = _narrate(
        tmp_path,
        "--send",
        "--profile",
        "local",
        "--max-output-tokens",
        "5000",
        "--length",
        "500",
        settings=settings,
        host=host,
    )

    assert code == EXIT_SUCCESS
    url, headers, body = host.transport.calls[0]
    assert url == "http://box:11434/api/chat"
    assert body["model"] == "local-model"
    assert body["options"] == {"num_ctx": 205_000, "num_predict": 5000, "temperature": 0.4}
    assert headers["authorization"] == f"Bearer {KEY}"
    assert "1 chapter, max_input_tokens 200000" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("options", "settings_text", "message"),
    [
        (["--send", "--profile", "absent"], None, "unknown profile 'absent' (the settings define: none)"),
        (["--max-input-tokens", "10"], None, "--max-input-tokens: 'llm.max_input_tokens' must be at least 1000"),
        (["--send", "--model", ""], None, "--model: 'llm.model' must be a non-empty string"),
        (["--send"], "[llm]\nprovider = 'ollama'\n", "no model"),
    ],
)
def test_send_usage_errors_contact_nothing(
    tmp_path: Path,
    host: FakeHost,
    capsys: pytest.CaptureFixture[str],
    options: list[str],
    settings_text: str | None,
    message: str,
) -> None:
    config = tmp_path / "settings.toml"
    config.write_text(settings_text or "", encoding="utf-8")

    assert main(["narrate", *PACKAGE, "--config", str(config), "--output", str(tmp_path / "out"), *options]) == (
        EXIT_USAGE_ERROR
    )

    captured = capsys.readouterr()
    assert message in captured.err
    assert captured.out == ""
    assert host.transport.calls == []
    assert not (tmp_path / "out").exists()


def test_send_needs_an_output_directory(tmp_path: Path, host: FakeHost, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["narrate", *PACKAGE, "--config", str(_settings(tmp_path)), "--send"]) == EXIT_USAGE_ERROR

    assert "--send needs --output DIR" in capsys.readouterr().err
    assert host.transport.calls == []


def test_the_log_carries_no_request_response_or_key(
    tmp_path: Path, host: FakeHost, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(
        ["--log-level", "debug", "narrate", *PACKAGE, "--config", str(_settings(tmp_path)),
         "--output", str(tmp_path / "out"), "--send"],
        host=host.bundle(),
    ) == EXIT_SUCCESS  # fmt: skip

    err = capsys.readouterr().err
    request = json.loads((tmp_path / "out" / "requests" / "01.json").read_text(encoding="utf-8"))
    lines = err.splitlines()
    assert any("narrate sent" in line and "chapter=1" in line for line in lines)
    assert any("provider response" in line and "status=200" in line for line in lines)
    assert KEY not in err
    assert PROSE not in err
    assert request["system"].splitlines()[0] not in err
    assert "Fixture Resistance" not in err


def test_send_assembles_the_history_and_a_clean_audit_keeps_stderr_empty(
    tmp_path: Path, host: FakeHost, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _narrate(tmp_path, "--send", host=host) == EXIT_SUCCESS

    captured = capsys.readouterr()
    assert captured.err == ""
    out = tmp_path / "out"
    history = (out / "history.md").read_text(encoding="utf-8")
    plan = json.loads((out / "plan.json").read_text(encoding="utf-8"))
    assert history.startswith(
        "# Campaign history\n\n- Provider: anthropic\n- Model: reported-model (requested some-model)\n"
    )
    assert f"- Prompt version: {plan['prompt_version']}\n" in history
    assert "- Generated: 2026-10-22T09:00:00Z\n" in history
    assert f"{PROSE} (1)[^1]" in history and f"{PROSE} (2)[^2]" in history
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["package_sha256"] == plan["package_sha256"]
    assert [chapter["request_sha256"] for chapter in manifest["chapters"]] == [
        chapter["request_sha256"] for chapter in plan["chapters"]
    ]
    assert manifest["tokens"]["input_tokens"] == 2001 + 2002
    assert manifest["audit"]["unmatched"] == [] and manifest["audit"]["uncited"] == []
    assert manifest["audit"]["cited_ids"] > 0


def test_audit_findings_are_one_stderr_line_and_never_fail_the_run(
    tmp_path: Path, host: FakeHost, capsys: pytest.CaptureFixture[str]
) -> None:
    host.transport.extra = "`no.such/event@2030-01-01T00:00:00`"

    assert _narrate(tmp_path, "--send", host=host) == EXIT_SUCCESS

    err = capsys.readouterr().err
    manifest = tmp_path / "out" / "manifest.json"
    assert err == f"tinarrative narrate: citation audit: 2 unmatched citations; see {manifest}\n"


def test_a_failed_chapter_is_a_provider_error_naming_the_chapter(
    tmp_path: Path, host: FakeHost, capsys: pytest.CaptureFixture[str]
) -> None:
    host.transport.stops = ["max_tokens"]

    assert _narrate(tmp_path, "--send", host=host) == EXIT_PROVIDER_ERROR

    assert capsys.readouterr().err.startswith("tinarrative narrate: chapter 1: anthropic: ")


def test_force_needs_send(tmp_path: Path, host: FakeHost, capsys: pytest.CaptureFixture[str]) -> None:
    assert _narrate(tmp_path, "--force", host=host) == EXIT_USAGE_ERROR

    assert "--force re-sends chapters, so it needs --send" in capsys.readouterr().err


def test_assemble_rebuilds_the_history_from_the_directory_without_sending(
    tmp_path: Path, host: FakeHost, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _narrate(tmp_path, "--send", host=host) == EXIT_SUCCESS
    out = tmp_path / "out"
    sent = {name: (out / name).read_bytes() for name in ("history.md", "manifest.json")}
    for name in sent:
        (out / name).unlink()
    capsys.readouterr()

    assert main(["narrate", "--assemble", str(out)], host=host.bundle()) == EXIT_SUCCESS

    captured = capsys.readouterr()
    assert captured.out == f"Wrote history.md and manifest.json to {out}.\n"
    assert captured.err == ""
    assert len(host.transport.calls) == 2
    assert {name: (out / name).read_bytes() for name in sent} == sent


def test_assemble_names_a_missing_response(tmp_path: Path, host: FakeHost, capsys: pytest.CaptureFixture[str]) -> None:
    assert _narrate(tmp_path, "--send", host=host) == EXIT_SUCCESS
    (tmp_path / "out" / "responses" / "02.json").unlink()
    capsys.readouterr()

    assert main(["narrate", "--assemble", str(tmp_path / "out")]) == EXIT_UNSUPPORTED_INPUT

    assert "chapter 2: no response; send it with --send" in capsys.readouterr().err


def test_assemble_without_a_plan_is_an_input_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["narrate", "--assemble", str(tmp_path / "absent")]) == EXIT_INPUT_ERROR

    assert "cannot read" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("options", "dropped"),
    [
        (["--send"], "--send"),
        (["--output", "x", "--model", "m"], "--output, --model"),
        (["--min-significance", "minor"], "--min-significance"),
        (SAVES, "PATH"),
    ],
)
def test_assemble_takes_no_other_option(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], options: list[str], dropped: str
) -> None:
    assert main(["narrate", "--assemble", str(tmp_path), *options]) == EXIT_USAGE_ERROR

    assert f"--assemble reads DIR only; drop {dropped}" in capsys.readouterr().err
