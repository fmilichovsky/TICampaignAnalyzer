"""Finalizing a must-tell list: drafts become entries in the file's own text, and borrowed verdicts are named."""

from __future__ import annotations

import tomllib
from typing import Any

import pytest

from tests.benchmarking.calibration_support import MEMBER
from tests.benchmarking.test_calibration_must_tell import LIST
from tests.benchmarking.test_calibration_must_tell_drafting import DRAFTS, document
from tinarrative.benchmarking.calibration.must_tell import MustTellError, parse_list
from tinarrative.benchmarking.calibration.must_tell_finalize import finalize, finalize_list

JAPAN = "The Resistance takes Japan, recalled"
PEACE = "France and Spain make peace"
LATE = "Germany grows late"


def campaign(text: str) -> dict[str, Any]:
    found: dict[str, Any] = document(text)["views"]["must-tell"]["campaigns"]["c"]
    return found


def judge(text: str, title: str, values: str) -> str:
    marker = f'title = "{title}"\n'
    return text.replace(marker, f"{marker}judged = [{values}]\n")


def ready(text: str = LIST + DRAFTS) -> str:
    """Every draft judged, the one with a name the campaign never had narrowed to the names that resolve, and the
    peace recalled when France still has its name, so its finished entry reads."""
    text = text.replace('concerns = ["Germany", "Atlantis"]', 'concerns = ["Germany"]')
    text = text.replace("recalled_dates = [2031-06-01, 2031-09-01]", "recalled_dates = 2030-06-01")
    return judge(judge(judge(text, JAPAN, '"take-3"'), PEACE, ""), LATE, '"past"')


def finalized(text: str) -> tuple[str, dict[str, Any]]:
    return finalize_list(text, campaign(text)["drafts"]), campaign(text)


def entries(text: str) -> dict[str, dict[str, Any]]:
    return {entry["title"]: entry for entry in tomllib.loads(text)["entries"]}


def test_a_judged_draft_takes_its_period_and_its_judged_events_types() -> None:
    text, _ = finalized(ready())

    japan = entries(text)[JAPAN]
    assert [day.isoformat() for day in japan["period"]] == ["2030-10-01", "2030-10-01"]
    assert japan["types"] == [MEMBER]
    assert not {"recalled_dates", "judged"} & set(japan)


def test_a_draft_with_no_candidate_takes_its_snapped_dates_and_keeps_its_types_as_written() -> None:
    world = f"""
[[entries]]
title = "A global first"
recalled_dates = 2031-06-01
concerns = []
types = ["{MEMBER}"]
source = "recalled"
note = "A global technology."
"""
    text, before = finalized(ready(LIST + DRAFTS + world))

    printed = {draft["title"]: draft["period"] for draft in before["drafts"]}
    peace, first = entries(text)[PEACE], entries(text)["A global first"]
    assert [day.isoformat() for day in peace["period"]] == printed[PEACE]
    assert "types" not in peace
    assert first["types"] == [MEMBER]
    assert [day.isoformat() for day in first["period"]] == printed["A global first"]


def test_finalizing_keeps_the_comments_and_the_finished_entries_as_written() -> None:
    commented = "# The dev's list.\n" + ready().replace(
        f'title = "{JAPAN}"\n', f'# Asked again at the checkpoint.\ntitle = "{JAPAN}"\n'
    )

    text, _ = finalized(commented)

    assert text.startswith("# The dev's list.\n")
    assert f'# Asked again at the checkpoint.\ntitle = "{JAPAN}"\n' in text
    assert text.split("\n[[entries]]")[:7] == commented.split("\n[[entries]]")[:7], "the finished entries untouched"
    finished = parse_list(text, "c")
    assert finished.drafts == ()
    assert len(finished.entries) == len(parse_list(commented, "c").entries) + len(parse_list(commented, "c").drafts)


def test_a_judged_draft_narrowed_by_a_theme_is_narrowed_by_its_judged_types_instead() -> None:
    themed = ready().replace(
        f'title = "{JAPAN}"\njudged = ["take-3"]\n', f'title = "{JAPAN}"\njudged = ["take-3"]\ntheme = "Blocs"\n'
    )
    # The theme's types hold the judged event's: the drafts read without it judge the same.
    japan = entries(finalize_list(themed, campaign(ready())["drafts"]))[JAPAN]

    assert japan["types"] == [MEMBER]
    assert "theme" not in japan


def test_finalizing_refuses_while_a_draft_is_unjudged() -> None:
    text = ready().replace('judged = ["take-3"]\n', "")

    with pytest.raises(MustTellError, match=f"unjudged.*{JAPAN}"):
        finalized(text)


def test_finalizing_refuses_a_draft_with_a_name_the_campaign_never_had() -> None:
    text = ready().replace(
        'recalled_dates = 2034-06-01\nconcerns = ["Germany"]',
        'recalled_dates = 2034-06-01\nconcerns = ["Germany", "Atlantis"]',
    )

    with pytest.raises(MustTellError, match=f"{LATE}.*Atlantis"):
        finalized(text)


def borrowed(text: str) -> dict[str, dict[str, Any]]:
    return {item["title"]: item for item in finalize(text, campaign).borrowed}


def test_a_verdict_from_a_judged_event_is_not_borrowed() -> None:
    assert JAPAN not in borrowed(ready())


def test_a_verdict_from_an_event_no_one_judged_is_borrowed() -> None:
    # Judged none: the finished entry's best candidate is the wave, which no one judged for it.
    text = judge(ready().replace('judged = ["take-3"]\n', ""), JAPAN, "")

    found = borrowed(text)[JAPAN]

    assert found["judged"] == []
    assert found["best"] is not None
    finished = campaign(finalize(text, campaign).text)["entries"]
    assert found["verdict"] == next(entry["verdict"] for entry in finished if entry["title"] == JAPAN)


def test_an_event_of_a_judged_type_can_still_win_and_is_borrowed() -> None:
    # Narrowed to the Resistance alone, its other takeovers of the judged type tie with Japan's.
    text = ready().replace(
        'concerns = ["Resistance", "Japan"]\nsource = "recalled"\nnote = "Recalled',
        'concerns = ["Resistance"]\nsource = "recalled"\nnote = "Recalled',
    )

    found = borrowed(text)[JAPAN]

    assert found["judged"] == ["take-3"]
    assert found["best"]["type"] == MEMBER and found["best"]["id"] != "take-3"


def test_an_entry_with_no_candidate_borrows_nothing() -> None:
    assert PEACE not in borrowed(ready())


def test_a_known_gap_draft_becomes_an_entry_unjudged_keeping_its_marker() -> None:
    gap = 'known_gap = "https://github.com/fmilichovsky/TICampaignAnalyzer/issues/174"\n'
    # Matching no event, the draft needs no judgement to make an entry.
    text = ready().replace(f'title = "{JAPAN}"\njudged = ["take-3"]\n', f'title = "{JAPAN}"\n{gap}')

    found = finalize(text, campaign)

    assert JAPAN not in {item["title"] for item in found.borrowed}
    assert entries(found.text)[JAPAN]["known_gap"] == "https://github.com/fmilichovsky/TICampaignAnalyzer/issues/174"


def test_only_the_entries_made_from_drafts_are_checked_whatever_their_titles() -> None:
    # The finished entry of this title is decided by the wave; the draft sharing it judged its own event.
    text = ready().replace(f'title = "{JAPAN}"', 'title = "The Resistance takes Japan"')

    assert borrowed(text) == {}


def test_finalize_counts_the_entries_it_made() -> None:
    text = ready()

    found = finalize(text, campaign)

    assert found.text == finalize_list(text, campaign(text)["drafts"])
    assert found.entries_made == len(campaign(text)["drafts"])


def test_finalize_refuses_a_list_that_would_not_read_once_finished() -> None:
    # Snapped to the recalled dates, the peace's period is past every save naming France.
    text = ready().replace("recalled_dates = 2030-06-01", "recalled_dates = [2031-06-01, 2031-09-01]")

    with pytest.raises(MustTellError, match=f"would not read.*{PEACE}"):
        finalize(text, campaign)


def test_a_draft_with_roles_and_a_series_becomes_an_entry_keeping_them() -> None:
    series = """
[[entries]]
title = "The Resistance takes Japan and Korea"
recalled_dates = 2030-10-01
concerns = [{ name = "Resistance", role = "actor" }]
series = ["Japan", "Korea"]
judged = ["wave"]
source = "recalled"
note = "One wave, two nations."
"""
    text, before = finalized(ready(LIST + DRAFTS + series))

    draft = next(item for item in before["drafts"] if item["title"] == "The Resistance takes Japan and Korea")
    assert draft["concerns"] == [{"name": "Resistance", "role": "actor", "ids": ["faction:1"]}]
    assert [part["name"] for part in draft["series"]] == ["Japan", "Korea"]
    # Each part's takeovers and the wave telling both are candidates; the Academy's takeover of Japan is not.
    assert {item["id"] for item in draft["candidates"]} == {"take-3", "take-10", "wave"}
    entry = entries(text)["The Resistance takes Japan and Korea"]
    assert entry["concerns"] == [{"name": "Resistance", "role": "actor"}]
    assert entry["series"] == ["Japan", "Korea"]
    finished = next(item for item in parse_list(text, "c").entries if item.series)
    assert [part.name for part in finished.series] == ["Japan", "Korea"]
