"""What a change to the calibration principles does to the reasons, calibration issues and documentation that cite
them: the report `make docs` prints and the pull request comment."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from tinarrative.benchmarking.calibration.principles import (
    COMMENT_MARKER,
    TRIGGER_NOTE,
    Citation,
    OpenIssue,
    PrincipleRecord,
    ProseHit,
    citations,
    compare,
    documents,
    load_records,
    open_issues,
    read_issues,
    records_of,
    render_comment,
    render_lines,
    scaling_kinds,
)
from tinarrative.kinds.registry import KINDS
from tinarrative.model.kinds import UNEXAMINED, Measure, Novelty, Reason, Scaling
from tinarrative.model.principles import Principle
from tinarrative.narrative.scalings import ScalingSpec

ROLE = PrincipleRecord("trivial-is-a-role", "Trivial is a role", 1, "aaaa")
BOTH = PrincipleRecord("both-ways", "Both ways", 1, "bbbb")
CITED = (
    Citation("kind control.org_churn", "trivial-is-a-role", 1, "churn changes no hands"),
    Citation("kind campaign.log", "trivial-is-a-role", 2, "a log line is housekeeping"),
    Citation("scaling power", "both-ways", 1, "power moves either way"),
)


def _records(*records: PrincipleRecord) -> dict[str, PrincipleRecord]:
    return {record.identifier: record for record in records}


def test_a_raised_revision_lists_the_reasons_it_made_stale() -> None:
    raised = PrincipleRecord("trivial-is-a-role", "Trivial is a role", 3, "cccc")
    changes = compare(_records(ROLE, BOTH), _records(raised, BOTH), CITED)

    assert [(change.before, change.after, change.stale) for change in changes.raised] == [
        (ROLE, raised, ("kind campaign.log", "kind control.org_churn"))
    ]
    assert changes.reworded == () and changes.added == () and changes.removed == ()
    (line,) = render_lines(changes)
    assert all(
        part in line for part in ("trivial-is-a-role", "r1", "r3", "kind campaign.log", "kind control.org_churn")
    )


def test_a_text_change_without_a_raised_revision_is_reported_apart() -> None:
    reworded = PrincipleRecord("both-ways", "Both ways", 1, "dddd")
    changes = compare(_records(ROLE, BOTH), _records(ROLE, reworded), CITED)

    assert changes.raised == ()
    assert [(change.before, change.after, change.citing) for change in changes.reworded] == [
        (BOTH, reworded, (CITED[2],))
    ]
    (line,) = render_lines(changes)
    assert "both-ways" in line and "scaling power" not in line
    comment = render_comment(changes, base="b", head="h")
    assert "scaling power: power moves either way" in comment and "Nothing to re-judge." in comment


def test_a_removed_principle_names_the_reasons_still_citing_it_and_an_added_one_is_listed() -> None:
    added = PrincipleRecord("no-density", "No density", 1, "eeee")
    changes = compare(_records(ROLE, BOTH), _records(ROLE, added), CITED)

    assert [(change.record, change.citing) for change in changes.removed] == [(BOTH, ("scaling power",))]
    assert changes.added == (added,)
    added_line, removed_line = render_lines(changes)
    assert "no-density" in added_line
    assert "both-ways" in removed_line and "scaling power" in removed_line


def test_no_change_reports_nothing() -> None:
    changes = compare(_records(ROLE), _records(ROLE), CITED)
    assert changes.empty and render_lines(changes) == []


def test_the_comment_starts_with_its_marker_and_says_when_nothing_changed() -> None:
    raised = PrincipleRecord("trivial-is-a-role", "Trivial is a role", 2, "cccc")
    comment = render_comment(compare(_records(ROLE), _records(raised), CITED), base="main abc1234", head="pr def5678")

    assert comment.startswith(COMMENT_MARKER + "\n") and TRIGGER_NOTE in comment
    assert all(part in comment for part in ("Trivial is a role", "r1", "r2", "kind control.org_churn", "main abc1234"))
    quiet = render_comment(compare(_records(ROLE), _records(ROLE), CITED), base="b", head="h")
    assert quiet.startswith(COMMENT_MARKER + "\n") and "kind" not in quiet


def test_the_codes_citations_are_its_stated_reasons(monkeypatch: pytest.MonkeyPatch) -> None:
    stated = Reason(Principle.THE_ORDINARY_INSTANCE, "the rise of a regional power", revision=1)
    some = next(iter(KINDS.values()))
    kinds = {
        "kind.stated": replace(some, reason=stated),
        "kind.unexamined": replace(some, reason=UNEXAMINED, novelty=Novelty(2, UNEXAMINED)),
        "kind.novel": replace(some, reason=UNEXAMINED, novelty=Novelty(2, stated)),
    }
    scalings = {
        Scaling.POWER: ScalingSpec(Measure.POWER, rise=0.1, reason=stated),
        Scaling.HAB: ScalingSpec(Measure.HAB, rise=0.1, reason=UNEXAMINED),
    }
    monkeypatch.setattr("tinarrative.kinds.registry.KINDS", kinds)
    monkeypatch.setattr("tinarrative.narrative.scalings.SCALINGS", scalings)

    assert citations() == [
        Citation("kind kind.stated", Principle.THE_ORDINARY_INSTANCE.identifier, 1, stated.because),
        Citation("novelty kind.novel", Principle.THE_ORDINARY_INSTANCE.identifier, 1, stated.because),
        Citation("scaling power", Principle.THE_ORDINARY_INSTANCE.identifier, 1, stated.because),
    ]


def test_loading_the_generated_module_from_a_path_reads_its_records(tmp_path: Path) -> None:
    module = Path(__file__).resolve().parents[2] / "src" / "tinarrative" / "model" / "principles.py"
    assert load_records(module) == records_of(Principle)
    assert load_records(tmp_path / "missing.py") == {}


def _raised(revision: int = 2) -> PrincipleRecord:
    return PrincipleRecord("trivial-is-a-role", "Trivial is a role", revision, "cccc")


def test_open_issues_standing_on_a_raised_principle_are_listed_and_proposed_for_re_reading() -> None:
    issues = [
        OpenIssue(12, "Org churn reads loud", False, ("trivial-is-a-role",)),
        OpenIssue(13, "Logs crowd the year", True, ("trivial-is-a-role", "both-ways")),
        OpenIssue(14, "Power swings", False, ("both-ways",)),
    ]
    changes = compare(_records(ROLE, BOTH), _records(_raised(), BOTH), (), issues=issues)

    assert [issue.number for issue in changes.raised[0].issues] == [12, 13]
    comment = render_comment(changes, base="b", head="h")
    assert "#12 Org churn reads loud" in comment and "#13 Logs crowd the year (in review)" in comment
    assert "#14" not in comment
    assert "Re-read #12 under r2 before it is reviewed" in comment
    assert "#13 is in review: its record may need re-reading under r2" in comment


def test_unread_calibration_issues_are_said_so_and_never_fail() -> None:
    changes = compare(_records(ROLE), _records(_raised()), CITED, issues=None)

    assert not changes.issues_read
    assert "Open calibration issues: could not be read" in render_comment(changes, base="b", head="h")


def test_a_few_stale_kinds_are_proposed_one_by_one_and_a_novelty_counts_with_its_kind() -> None:
    cited = (
        Citation("kind a.one", "trivial-is-a-role", 1),
        Citation("novelty a.one", "trivial-is-a-role", 1),
        Citation("kind a.two", "trivial-is-a-role", 1),
    )
    (step,) = compare(_records(ROLE), _records(_raised()), cited).next_steps

    assert step.one_by_one == ("a.one", "a.two") and not step.request
    comment = render_comment(compare(_records(ROLE), _records(_raised()), cited), base="b", head="h")
    assert "`kind-calibration a.one`: its stale-reason branch" in comment


def test_many_stale_kinds_are_proposed_as_one_request() -> None:
    cited = tuple(Citation(f"kind a.k{number}", "trivial-is-a-role", 1) for number in range(4))
    changes = compare(_records(ROLE), _records(_raised()), cited)
    (step,) = changes.next_steps

    assert step.one_by_one == () and step.request_types == ("a.k0", "a.k1", "a.k2", "a.k3")
    comment = render_comment(changes, base="b", head="h")
    assert "--principle trivial-is-a-role --type a.k0,a.k1,a.k2,a.k3" in comment
    assert "`calibration-review` it" in comment


def test_a_stale_scaling_is_always_a_request_with_the_kinds_scored_on_it() -> None:
    cited = (Citation("scaling power", "trivial-is-a-role", 1),)
    changes = compare(
        _records(ROLE), _records(_raised()), cited, kinds_of_scaling={"power": ("war.arc", "war.declared")}
    )
    (step,) = changes.next_steps

    assert changes.raised[0].stale == ("scaling power",)
    assert step.request_types == ("war.arc", "war.declared") and step.request_scalings == ("power",)
    assert "--type war.arc,war.declared --scaling power" in render_comment(changes, base="b", head="h")


def test_documentation_naming_a_removed_principle_or_an_old_title_is_listed() -> None:
    docs = {
        "docs/a.md": "See [both ways](calibration-principles.md#both-ways).\nNothing here: both-ways-ish.\n",
        "docs/b.md": "Under *Trivial is a role*, a log is trivial.\n",
    }
    renamed = PrincipleRecord("trivial-is-a-role", "Trivial is a part", 1, "aaaa")
    changes = compare(_records(ROLE, BOTH), _records(renamed), CITED, docs=docs)

    assert changes.removed[0].prose == (ProseHit("docs/a.md", 1),)
    assert changes.reworded[0].prose == (ProseHit("docs/b.md", 1),)
    comment = render_comment(changes, base="b", head="h")
    assert "`docs/a.md:1`" in comment and "Old title “Trivial is a role” still in" in comment


def test_the_scanned_documentation_leaves_out_the_page_and_the_adrs(tmp_path: Path) -> None:
    for name in ("docs/calibration-principles.md", "docs/adr/0001-x.md", "docs/commands/a.md", "CONTEXT.md", "x.md"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("text\n", encoding="utf-8")

    assert sorted(documents(tmp_path)) == ["CONTEXT.md", "docs/commands/a.md"]


def test_open_issues_are_read_from_the_registry_status_once_each(tmp_path: Path) -> None:
    def entry(number: int, state: str, principles: list[str], labels: list[str]) -> dict[str, object]:
        return {
            "number": number,
            "title": f"t{number}",
            "state": state,
            "touches": {"principles": principles},
            "labels": labels,
        }

    status = {
        "now": "2026-12-17T00:00:00+00:00",
        "in_review": [entry(1, "open", ["both-ways"], ["calibration", "in-review"])],
        "closed": [entry(2, "closed", ["both-ways"], [])],
        "other": [entry(3, "open", [], [])],
        "attention": {"triage": [entry(1, "open", ["both-ways"], ["in-review"]), entry(4, "open", ["no-density"], [])]},
    }
    assert open_issues(status) == [
        OpenIssue(1, "t1", True, ("both-ways",)),
        OpenIssue(4, "t4", False, ("no-density",)),
    ]
    path = tmp_path / "issues.json"
    path.write_text(json.dumps(status), encoding="utf-8")
    assert read_issues(path) == open_issues(status)
    assert read_issues(tmp_path / "missing.json") is None and read_issues(None) is None
    path.write_text("not json", encoding="utf-8")
    assert read_issues(path) is None


def test_scaling_kinds_are_the_types_scored_on_each_scaling() -> None:
    kinds = scaling_kinds()
    assert all(KINDS[event_type].scaling.value == scaling for scaling, types in kinds.items() for event_type in types)  # type: ignore[union-attr]
