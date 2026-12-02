"""The narrator glossary: names for IDs referenced without one, the dated former names of renamed entities, and the
entities that bear another's name at the same save."""

from __future__ import annotations

from typing import Any

from tinarrative.narrative.glossary import build_glossary

DATES = ["2032-01-01T00:00:00", "2032-04-01T00:00:00", "2032-07-01T00:00:00", "2032-10-01T00:00:00"]


def _entry(document: dict[str, Any], ref: str) -> dict[str, Any]:
    return next(entry for entry in build_glossary(document) if entry["ref"] == ref)


def _listed(document: dict[str, Any]) -> list[str]:
    return [entry["ref"] for entry in build_glossary(document)]


def _document(*names: str | None, narrative: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """One interval per name, each closing at the next of ``DATES``."""
    intervals = [
        {
            "date": DATES[position],
            "events": [{"entities": [{"ref": "control_point:7", **({"name": name} if name else {})}]}],
        }
        for position, name in enumerate(names)
    ]
    return {"narrative": narrative or [], "intervals": intervals}


def _saves(*names: dict[str, str]) -> dict[str, Any]:
    """One save per mapping of ref to name, at the next of ``DATES``; each entity is named in its save's situation."""
    saves = [
        {
            "date": DATES[position],
            "situation": {"nations": [{"nation": {"ref": ref, "name": name}} for ref, name in step.items()]},
        }
        for position, step in enumerate(names)
    ]
    return {"narrative": [], "saves": saves, "intervals": []}


def test_a_renamed_entity_keeps_its_latest_name_and_lists_the_earlier_ones_dated() -> None:
    entry = _entry(
        _document("Fixture Nation (Executive)", "Fixture Nation (Unions)", "Fixture Nation (Police)"), "control_point:7"
    )

    assert entry["name"] == "Fixture Nation (Police)"
    assert entry["since"] == DATES[2]
    assert entry["former_names"] == [
        {"name": "Fixture Nation (Executive)", "from": DATES[0], "until": DATES[0]},
        {"name": "Fixture Nation (Unions)", "from": DATES[1], "until": DATES[1]},
    ]


def test_a_former_name_runs_from_its_first_save_to_its_last() -> None:
    document = _saves({"nation:1": "France"}, {"nation:1": "France"}, {"nation:1": "European Union"})

    assert _entry(document, "nation:1")["former_names"] == [{"name": "France", "from": DATES[0], "until": DATES[1]}]


def test_a_name_borne_again_is_listed_once_per_run() -> None:
    entry = _entry(_document("Fixture A", "Fixture B", "Fixture A"), "control_point:7")

    assert entry["name"] == "Fixture A"
    assert [former["name"] for former in entry["former_names"]] == ["Fixture A", "Fixture B"]


def test_a_name_that_never_changes_has_no_former_names() -> None:
    entry = _entry(_document("Fixture Nation (Executive)", None, "Fixture Nation (Executive)"), "control_point:7")

    assert entry == {"ref": "control_point:7", "domain": "control_point", "name": "Fixture Nation (Executive)"}


def test_an_entity_every_reference_names_has_no_entry() -> None:
    assert _listed(_document("Fixture Nation (Executive)", "Fixture Nation (Executive)")) == []


def test_an_entity_no_reference_names_has_no_entry() -> None:
    assert _listed(_document(None, None)) == []


def test_a_reference_without_a_name_neither_sets_nor_clears_one() -> None:
    entry = _entry(_document(None, "Fixture Nation (Executive)", None), "control_point:7")

    assert entry["name"] == "Fixture Nation (Executive)"
    assert "former_names" not in entry


def test_undated_narrative_names_never_add_a_name() -> None:
    narrative = [{"entities": [{"ref": "control_point:7", "name": "Fixture Nation (Executive)"}]}]
    entry = _entry(_document("Fixture Nation (Unions)", None, narrative=narrative), "control_point:7")

    assert entry == {"ref": "control_point:7", "domain": "control_point", "name": "Fixture Nation (Unions)"}


def test_a_narrative_name_names_an_entity_the_dated_members_name_nowhere() -> None:
    narrative = [{"entities": [{"ref": "control_point:7", "name": "Fixture Nation (Executive)"}]}]

    assert _entry(_document(None, narrative=narrative), "control_point:7")["name"] == "Fixture Nation (Executive)"


def test_ally_refs_are_glossary_entries() -> None:
    document = {
        "narrative": [],
        "saves": [
            {"date": DATES[0], "situation": {"nations": [{"nation": {"ref": "nation:1"}, "allies": ["nation:9"]}]}}
        ],
        "intervals": [{"date": DATES[1], "events": [{"entities": [{"ref": "nation:9", "name": "Fixture Ally"}]}]}],
    }

    assert _listed(document) == ["nation:9"]
    assert _entry(document, "nation:9")["name"] == "Fixture Ally"


def test_share_holders_are_glossary_entries() -> None:
    document = {
        "narrative": [],
        "saves": [{"date": DATES[0], "situation": {"control_points": [{"shares": {"faction:15": 1}}]}}],
        "intervals": [
            {"date": DATES[1], "events": [{"entities": [{"ref": "faction:15", "name": "Fixture Resistance"}]}]}
        ],
    }

    assert _listed(document) == ["faction:15"]


def test_an_entry_carries_no_state_type() -> None:
    document = {
        "narrative": [],
        "intervals": [
            {
                "date": DATES[0],
                "events": [{"entities": [{"ref": "nation:9", "name": "Fixture Ally", "state_type": "TINationState"}]}],
            },
            {"date": DATES[1], "events": [{"entities": [{"ref": "nation:9", "state_type": "TINationState"}]}]},
        ],
    }

    assert _entry(document, "nation:9") == {"ref": "nation:9", "domain": "nation", "name": "Fixture Ally"}


def test_a_nation_and_a_federation_bearing_one_name_at_a_save_name_each_other() -> None:
    document = _saves(
        {"nation:1": "France", "federation:2": "European Union"},
        {"nation:1": "European Union", "federation:2": "European Union"},
    )

    assert _entry(document, "nation:1")["same_name_as"] == [{"ref": "federation:2", "from": DATES[1]}]
    assert _entry(document, "federation:2") == {
        "ref": "federation:2",
        "domain": "federation",
        "name": "European Union",
        "same_name_as": [{"ref": "nation:1", "from": DATES[1]}],
    }


def test_entities_that_bore_one_name_at_different_saves_do_not_name_each_other() -> None:
    document = _saves(
        {"nation:1": "European Union", "federation:2": "Fixture League"},
        {"nation:1": "France", "federation:2": "European Union"},
    )

    assert "same_name_as" not in _entry(document, "nation:1")
    assert "same_name_as" not in _entry(document, "federation:2")


def test_shared_names_are_judged_only_for_nations_and_federations() -> None:
    document = _saves({"army:1": "Fixture Guard", "army:2": "Fixture Guard"})

    assert _listed(document) == []
