"""The calibration state: its builder, its check and the state hash."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from typing import Any

import pytest

from tests.benchmarking.calibration_support import DRAFTS, FIRST, MAJOR_ON_POWER, hand_built_index, row
from tinarrative.benchmarking.calibration.replay import replay
from tinarrative.benchmarking.calibration.state import (
    CalibrationState,
    CalibrationStateError,
    StateFlags,
    Tried,
    at_default,
    build_state,
    check_state,
    decode_state,
    default_state,
    encode_state,
    number_text,
    report_state,
    state_from_values,
    tries_no_lever,
    with_scalings,
)

PLACED = "atomic.placed"
"""A type with a place reading, declaring a body adjustment."""
NOVEL = "atomic.novel"
"""A type declaring a novelty."""

INDEX = hand_built_index(
    ["one", "two"],
    key="",
    extracted_at="",
    drafts=DRAFTS,
    kinds={
        "war.arc": MAJOR_ON_POWER,
        "faction.takeover": MAJOR_ON_POWER,
        "atomic.thing": {**MAJOR_ON_POWER, "rule": "judged"},
        "atomic.plain": {**MAJOR_ON_POWER, "scaling": None},
        FIRST: {**MAJOR_ON_POWER, "place": "theatres"},
        PLACED: {**MAJOR_ON_POWER, "place": "theatres", "body_adjustment": {"frontier": 1}},
        NOVEL: {**MAJOR_ON_POWER, "novelty": 3},
    },
)
CODE = default_state(INDEX)


def build(**levers: Any) -> CalibrationState:
    return build_state(CODE, INDEX, Tried(**levers))


# --- Builder ----------------------------------------------------------------------------------------------


def test_nothing_tried_is_the_base_state() -> None:
    assert build() == CODE


def test_the_builder_normalises_what_is_tried() -> None:
    state = build(
        campaigns=("two", "one"),
        types=("war.arc", "atomic.thing"),
        type_bases={"atomic.thing": "major", "atomic.plain": "minor"},
        rules_off=("atomic.thing",),
        novelties={NOVEL: 3, "atomic.thing": 2},
        body_adjustments={PLACED: {"frontier": 1}, FIRST: {"frontier": 2, "ordinary": -1}},
    )

    assert state.campaigns == ("one", "two")
    assert state.types == ("atomic.thing", "war.arc")
    assert state.type_bases == {"atomic.plain": "minor"}
    assert state.rules_off == ("atomic.thing",)
    assert state.novelties == {"atomic.thing": 2}
    assert state.body_adjustments == {FIRST: {"ordinary": -1, "frontier": 2}}
    assert list(state.body_adjustments[FIRST] or ()) == ["ordinary", "frontier"]


def test_levers_merge_onto_the_base_and_campaigns_and_types_replace_it() -> None:
    base = build(
        campaigns=("one",),
        types=("war.arc",),
        type_bases={"atomic.plain": "minor"},
        rules_off=("atomic.thing",),
        bases={"held": "minor"},
        novelties={"atomic.thing": 2},
        atomic=True,
        focus="hab",
    )

    state = build_state(base, INDEX, Tried(type_bases={"atomic.thing": "minor"}, types=("atomic.thing",)))

    assert state == replace(
        base, types=("atomic.thing",), type_bases={"atomic.plain": "minor", "atomic.thing": "minor"}
    )
    cleared = build_state(base, INDEX, Tried(type_bases={"atomic.plain": "major"}, campaigns=()))
    assert (cleared.type_bases, cleared.campaigns) == ({}, ())


def test_a_split_scaling_takes_its_shares_from_the_same_record() -> None:
    state = build(scalings={"war.arc": "war.arc"}, rises={"war.arc": 0.3})

    assert state.rises["war.arc"] == 0.3
    assert state.scalings == {"war.arc": "war.arc"}


REFUSALS: list[tuple[dict[str, Any], str]] = [
    ({"rises": {"warp": 0.1}}, "unknown scaling 'warp' (known: "),
    ({"drops": {"war.arc": 0.1}}, "a type's own scaling is split first"),
    ({"rises": {"power": 0.0}}, "the rise share of power must be a positive number, not 0.0"),
    ({"drops": {"power": float("inf")}}, "the drop share of power must be a positive number, not inf"),
    ({"drops": {"power": 1.0}}, "the drop share of power must be below its rise share"),
    ({"scalings": {"atomic.plain": "power"}}, "event type 'atomic.plain' has no scaling to reassign"),
    ({"scalings": {"war.arc": "nobody"}}, "unknown scaling 'nobody' for war.arc"),
    ({"scalings": {"war.arc": "population"}}, "war.arc reads power; scaling 'population' reads another measure"),
    ({"campaigns": ("one", "three")}, "unknown campaign(s): three (known: one, two)"),
    ({"focus": "warp"}, "unknown focus scaling 'warp' (known: "),
    ({"bases": {"nope": "major"}}, "unknown draft share(s) among the base levels: nope (drafts: held, moved)"),
    ({"bases": {"held": "huge"}}, "the base of draft share held must be a level (trivial, "),
    ({"type_bases": {"nobody": "major"}}, "unknown event type(s) among the base levels: nobody"),
    ({"type_bases": {"atomic.thing": "huge"}}, "the base level of atomic.thing must be a level (trivial, "),
    ({"rules_off": ("nobody",)}, "unknown event type(s) among the context rules switched off: nobody"),
    ({"rules_off": ("atomic.plain",)}, "without a context rule to switch off: atomic.plain"),
    ({"novelties": {"nobody": 3}}, "unknown event type(s) among the novelties: nobody"),
    ({"body_adjustments": {"nobody": None}}, "unknown event type(s) among the body adjustments: nobody"),
    ({"body_adjustments": {"atomic.thing": None}}, "without a place reading to adjust"),
    ({"body_adjustments": {PLACED: {}}}, "the body adjustment of atomic.placed names a tier or is none"),
    ({"body_adjustments": {PLACED: {"moon": 1}}}, "names an unknown tier 'moon'"),
    *(
        ({"novelties": {NOVEL: lasts}}, "the novelty of atomic.novel lasts a positive whole number")
        for lasts in (0, -2, 1.5, True, "3")
    ),
    *(
        ({"body_adjustments": {PLACED: {"frontier": count}}}, "moves frontier by a non-zero whole number")
        for count in (0, True, 1.5)
    ),
]


@pytest.mark.parametrize(("levers", "message"), REFUSALS)
def test_the_builder_refuses_a_value_naming_the_lever(levers: dict[str, Any], message: str) -> None:
    with pytest.raises(CalibrationStateError, match=re.escape(message)):
        build(**levers)


HAND_BUILT: list[tuple[dict[str, Any], str]] = [
    ({"rises": {"power": 0.1}}, "the state needs a rise share for exactly the scalings "),
    ({"drops": {"warp": 0.1}}, "unknown scaling 'warp'"),
    ({"scalings": {"war.arc": "power"}}, "the state's scalings are not reassigned types (use with_scalings)"),
    ({"bases": {"held": "major"}}, "the state needs a base for exactly the draft shares held, moved"),
    ({"rules_off": ("atomic.thing", "atomic.thing")}, "context rule(s) switched off twice: atomic.thing"),
]


@pytest.mark.parametrize(("changes", "message"), HAND_BUILT)
def test_the_check_refuses_what_only_a_hand_built_state_can_hold(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(CalibrationStateError, match=re.escape(message)):
        check_state(replace(CODE, **changes), INDEX)


def test_the_check_takes_the_campaigns_it_is_given() -> None:
    with pytest.raises(CalibrationStateError, match=re.escape("unknown campaign(s): two (known: one)")):
        check_state(CODE, INDEX, campaigns=("one",))


def test_no_lever_tried_and_the_default_state_are_two_tests() -> None:
    shown = replace(CODE, atomic=True, focus="hab")
    narrowed = replace(CODE, campaigns=("one",), types=("war.arc",))

    assert (tries_no_lever(shown, INDEX), at_default(shown, INDEX)) == (True, True)
    assert (tries_no_lever(narrowed, INDEX), at_default(narrowed, INDEX)) == (True, False)
    tried = build(type_bases={"atomic.plain": "minor"})
    assert (tries_no_lever(tried, INDEX), at_default(tried, INDEX)) == (False, False)


# --- State hash -------------------------------------------------------------------------------------------


def test_the_default_state_encodes_to_an_empty_hash() -> None:
    assert encode_state(CODE, INDEX) == ""
    assert decode_state("", INDEX) == CODE
    assert decode_state("#", INDEX) == CODE


def test_a_state_round_trips_through_its_hash_in_a_stable_key_order() -> None:
    state = build(
        rises={"hab": 0.00002, "power": 0.002},
        campaigns=("two",),
        types=("war.arc", "faction.takeover"),
        focus="hab",
    )

    text = encode_state(state, INDEX)

    assert text == "rise=power:0.002,hab:0.00002&campaigns=two&types=faction.takeover,war.arc&focus=hab"
    assert decode_state(f"#{text}", INDEX) == state
    reordered = "focus=hab&types=war.arc,faction.takeover&campaigns=two&rise=hab:0.00002,power:0.002"
    assert encode_state(decode_state(reordered, INDEX), INDEX) == text


def test_every_lever_round_trips_through_the_hash() -> None:
    state = build(
        rises={"power": 0.3},
        drops={"power": 0.003},
        scalings={"war.arc": "war.arc"},
        bases={"moved": "major"},
        type_bases={"atomic.thing": "minor"},
        rules_off=("atomic.thing",),
        novelties={NOVEL: None, FIRST: 2},
        body_adjustments={PLACED: None, FIRST: {"notable": 1, "frontier": -2}},
        atomic=True,
    )

    text = encode_state(state, INDEX)

    assert text == (
        "rise=power:0.3&drop=power:0.003&scaling=war.arc:war.arc&base=moved:major,atomic.thing:minor"
        f"&rule=atomic.thing&novelty={NOVEL}:none,{FIRST}:2"
        f"&body={PLACED}:none,{FIRST}:notable+1/frontier-2&atomic=yes"
    )
    assert decode_state(text, INDEX) == state


def test_a_type_tried_at_its_kinds_own_value_leaves_the_hash_empty() -> None:
    state = decode_state(f"base=atomic.thing:major&novelty={NOVEL}:3&body={PLACED}:frontier+1", INDEX)

    assert state == CODE
    assert encode_state(state, INDEX) == ""


def test_no_enabled_campaign_round_trips() -> None:
    state = build(campaigns=())

    assert decode_state(encode_state(state, INDEX), INDEX) == state


def test_a_joined_type_follows_the_scaling_it_joins_and_joining_back_is_no_change() -> None:
    split = build(scalings={"war.arc": "war.arc"}, rises={"war.arc": 0.3})
    joined = with_scalings(split, INDEX, {"faction.takeover": "war.arc"})

    assert encode_state(joined, INDEX) == "rise=war.arc:0.3&scaling=faction.takeover:war.arc,war.arc:war.arc"
    assert decode_state(encode_state(joined, INDEX), INDEX) == joined
    back = with_scalings(joined, INDEX, {"faction.takeover": "power", "war.arc": "power"})
    assert back == CODE


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (0.1, "0.1"),
        (0.002, "0.002"),
        (0.00002, "0.00002"),
        (1e-7, "0.0000001"),
        (100.0, "100"),
        (5, "5"),
        (1e22, "10000000000000000000000"),
        (1 / 7, "0.14285714285714285"),
    ],
)
def test_a_number_is_written_in_its_shortest_positional_digits_that_decode_back(value: float, text: str) -> None:
    assert number_text(value) == text
    assert decode_state(f"rise=power:{text}", INDEX).rises["power"] == value


SHAPE_REFUSALS = [
    ("speed=1", "unknown state hash key 'speed'"),
    ("clamp=off", "unknown state hash key 'clamp'"),
    ("rise=power:0.2&clamp=on", "unknown state hash key 'clamp'"),
    ("ref=power:0.002", "the reference was replaced by scalings"),
    ("campaigns", "is not key=value"),
    ("rise=power:1&rise=hab:1", "state hash key 'rise' is repeated"),
    ("rise=", "lists no rise share"),
    ("drop=", "lists no drop share"),
    ("scaling=", "lists no scaling"),
    ("types=", "lists no type"),
    ("base=", "lists no base"),
    ("rule=", "lists no type"),
    ("novelty=", "lists no novelty"),
    ("body=", "lists no body adjustment"),
    ("rise=power", "is not scaling:number"),
    ("rise=power:-1", "is not scaling:number"),
    ("rise=power:1_0", "is not scaling:number"),
    ("scaling=war.arc", "is not type:scaling"),
    ("base=held", "is not draft:level or type:level"),
    (f"novelty={NOVEL}", "is not type:occurrences"),
    (f"body={PLACED}", "is not type:adjustment"),
    (f"novelty={NOVEL}:-1", "lasts a positive whole number"),
    (f"novelty={NOVEL}:1.5", "lasts a positive whole number"),
    (f"body={PLACED}:frontier", "is <tier><+levels>/"),
    (f"body={PLACED}:frontier+0", "is <tier><+levels>/"),
    (f"body={PLACED}:frontier+1/frontier-1", "names frontier twice"),
    ("atomic=no", "atomic=yes"),
    ("types=a b", "is not a name"),
    ("rise=power:0.1,power:0.2", "repeated in the state hash's rise shares: power"),
    ("drop=power:0.1,power:0.2", "repeated in the state hash's drop shares: power"),
    ("scaling=war.arc:war.arc,war.arc:power", "repeated in the state hash's scalings: war.arc"),
    ("campaigns=one,one", "repeated in the state hash's campaigns: one"),
    ("types=war.arc,war.arc", "repeated in the state hash's types: war.arc"),
    ("base=held:major,held:minor", "repeated in the state hash's base levels: held"),
    ("rule=atomic.thing,atomic.thing", "repeated in the state hash's types: atomic.thing"),
    (f"novelty={NOVEL}:2,{NOVEL}:3", "repeated in the state hash's novelties: atomic.novel"),
    (f"body={PLACED}:none,{PLACED}:frontier+1", "repeated in the state hash's body adjustments: atomic.placed"),
]


@pytest.mark.parametrize(("text", "message"), SHAPE_REFUSALS)
def test_the_hash_refuses_what_is_wrong_with_its_own_shape(text: str, message: str) -> None:
    with pytest.raises(CalibrationStateError, match=re.escape(message)):
        decode_state(text, INDEX)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("rise=power:0", "must be a positive number"),
        ("rise=power:1e999", "must be a positive number"),
        ("campaigns=three", "unknown campaign(s): three"),
        ("base=nobody:major", "unknown event type(s) among the base levels: nobody"),
        ("novelty=nobody:3", "unknown event type(s) among the novelties: nobody"),
        ("body=nobody:frontier+1", "unknown event type(s) among the body adjustments: nobody"),
    ],
)
def test_the_hash_reaches_the_builders_refusals(text: str, message: str) -> None:
    with pytest.raises(CalibrationStateError, match=re.escape(message)):
        decode_state(text, INDEX)


# --- The page's values ------------------------------------------------------------------------------------


def test_values_left_out_keep_the_codes_state() -> None:
    assert state_from_values({}, INDEX) == CODE
    assert state_from_values({"focus": None, "atomic": False}, INDEX) == CODE


def test_a_replays_state_read_back_as_values_is_the_same_state() -> None:
    state = build(
        rises={"power": 0.3},
        drops={"power": 0.003},
        scalings={"war.arc": "war.arc"},
        campaigns=("two",),
        types=("war.arc",),
        bases={"moved": "major"},
        type_bases={"atomic.thing": "minor"},
        rules_off=("atomic.thing",),
        novelties={NOVEL: None, FIRST: 2},
        body_adjustments={PLACED: None, FIRST: {"notable": 1, "frontier": -2}},
        atomic=True,
        focus="hab",
    )

    result = replay(INDEX, {"one": [row("a", "war.arc")], "two": []}, state)

    assert state_from_values(json.loads(json.dumps(result["state"])), INDEX) == state


VALUE_REFUSALS: list[tuple[Any, str]] = [
    ([], "the state is not an object"),
    ({"references": {"power": 0.1}}, "the reference was replaced by scalings"),
    ({"colour": "red", "clamp": False}, "unknown state key(s): clamp, colour"),
    *(
        ({key: []}, f"the state's {key} is not an object")
        for key in ("rises", "drops", "scalings", "bases", "type_bases", "novelties", "body_adjustments")
    ),
    *(({key: "one"}, f"the state's {key} is not a list of names") for key in ("campaigns", "types", "rules_off")),
    ({"campaigns": None}, "the state's campaigns is not a list of names"),
    ({"types": [3]}, "the state's types is not a list of names"),
    ({"scalings": {"war.arc": ["power"]}}, "the state's scalings do not name scalings"),
    ({"focus": ["power"]}, "the focus names a scaling, not ['power']"),
    ({"rises": {"power": True}}, "the rise share of power must be a positive number, not True"),
    ({"drops": {"power": "0.1"}}, "the drop share of power must be a positive number, not '0.1'"),
    ({"atomic": "yes"}, "the state's atomic is true or false, not 'yes'"),
    ({"atomic": None}, "the state's atomic is true or false, not None"),
    ({"campaigns": ["one", "one"]}, "repeated in the state's campaigns: one"),
    ({"types": ["war.arc", "war.arc"]}, "repeated in the state's types: war.arc"),
    ({"rules_off": ["atomic.thing", "atomic.thing"]}, "repeated in the state's rules_off: atomic.thing"),
]


@pytest.mark.parametrize(("values", "message"), VALUE_REFUSALS)
def test_the_values_refuse_what_is_wrong_with_their_own_shape(values: Any, message: str) -> None:
    with pytest.raises(CalibrationStateError, match=re.escape(message)):
        state_from_values(values, INDEX)


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"rises": {"power": -1}}, "must be a positive number"),
        ({"focus": "warp"}, "unknown focus scaling 'warp'"),
    ],
)
def test_the_values_reach_the_builders_refusals(values: dict[str, Any], message: str) -> None:
    with pytest.raises(CalibrationStateError, match=re.escape(message)):
        state_from_values(values, INDEX)


def test_a_state_hash_that_is_not_a_string_is_refused() -> None:
    with pytest.raises(CalibrationStateError, match="the state hash is not a string"):
        decode_state(3, INDEX)


# --- The report's flags -----------------------------------------------------------------------------------


def flagged(state_hash: str | None = None, **flags: list[str]) -> CalibrationState:
    return report_state(state_hash, StateFlags(**flags), INDEX)


def test_no_flag_leaves_the_codes_state_or_the_hashs() -> None:
    assert flagged() == CODE
    assert flagged("rise=power:0.3") == build(rises={"power": 0.3})


def test_every_flag_reads_comma_separated_and_repeated_values() -> None:
    state = flagged(
        rises=["war.arc=0.3, hab=0.03"],
        drops=["power=0.003"],
        scalings=["war.arc=war.arc"],
        campaigns=["two", "one"],
        types=["war.arc,atomic.thing"],
        type_bases=["atomic.thing=minor", "atomic.plain=minor"],
        rules_off=["atomic.thing"],
        novelties=[f"{NOVEL}=none,{FIRST}=2"],
        body_adjustments=[f"{PLACED}=none", f"{FIRST}=frontier-2/notable+1"],
    )

    assert state == build(
        rises={"war.arc": 0.3, "hab": 0.03},
        drops={"power": 0.003},
        scalings={"war.arc": "war.arc"},
        campaigns=("one", "two"),
        types=("atomic.thing", "war.arc"),
        type_bases={"atomic.thing": "minor", "atomic.plain": "minor"},
        rules_off=("atomic.thing",),
        novelties={NOVEL: None, FIRST: 2},
        body_adjustments={PLACED: None, FIRST: {"notable": 1, "frontier": -2}},
    )


def test_flags_merge_onto_the_state_of_the_hash_and_campaigns_and_types_replace_it() -> None:
    held = encode_state(
        build(
            rises={"power": 0.3},
            campaigns=("one",),
            types=("war.arc",),
            type_bases={"atomic.plain": "minor"},
            novelties={"atomic.thing": 2},
            focus="hab",
        ),
        INDEX,
    )

    state = flagged(
        held, rises=["hab=0.03"], campaigns=["two"], types=["atomic.thing"], type_bases=["atomic.thing=minor"]
    )

    assert state == build(
        rises={"power": 0.3, "hab": 0.03},
        campaigns=("two",),
        types=("atomic.thing",),
        type_bases={"atomic.plain": "minor", "atomic.thing": "minor"},
        novelties={"atomic.thing": 2},
        focus="hab",
    )


def test_a_flag_at_the_kinds_own_value_clears_the_hashs_try() -> None:
    held = f"base=atomic.thing:minor&novelty={NOVEL}:none&body={PLACED}:none"

    state = flagged(
        held, type_bases=["atomic.thing=major"], novelties=[f"{NOVEL}=3"], body_adjustments=[f"{PLACED}=frontier+1"]
    )

    assert state == CODE


FLAG_REFUSALS: list[tuple[dict[str, list[str]], str]] = [
    ({"rises": ["power"]}, "--rise 'power' is not SCALING=VALUE"),
    ({"rises": ["power=nan"]}, "--rise 'power=nan' is not SCALING=VALUE"),
    ({"drops": ["power=-1"]}, "--drop 'power=-1' is not SCALING=VALUE"),
    ({"scalings": ["war.arc"]}, "--scaling 'war.arc' is not TYPE=SCALING"),
    ({"scalings": ["war.arc="]}, "--scaling 'war.arc=' is not TYPE=SCALING"),
    ({"type_bases": ["atomic.thing"]}, "--base 'atomic.thing' is not TYPE=LEVEL"),
    ({"novelties": [NOVEL]}, "--novelty 'atomic.novel' is not TYPE=OCCURRENCES"),
    ({"body_adjustments": [PLACED]}, "--body-adjustment 'atomic.placed' is not TYPE=TIER+LEVELS/..."),
    ({"rises": ["power=0.1,power=0.2"]}, "repeated in --rise: power"),
    ({"drops": ["power=0.01", "power=0.02"]}, "repeated in --drop: power"),
    ({"scalings": ["war.arc=power", "war.arc=power"]}, "repeated in --scaling: war.arc"),
    ({"campaigns": ["one", "one"]}, "repeated in --campaign: one"),
    ({"types": ["war.arc,war.arc"]}, "repeated in --type: war.arc"),
    ({"type_bases": ["atomic.thing=major", "atomic.thing=minor"]}, "repeated in --base: atomic.thing"),
    ({"rules_off": ["atomic.thing,atomic.thing"]}, "repeated in --rule-off: atomic.thing"),
    ({"novelties": [f"{NOVEL}=3", f"{NOVEL}=none"]}, "repeated in --novelty: atomic.novel"),
    ({"body_adjustments": [f"{PLACED}=none,{PLACED}=none"]}, "repeated in --body-adjustment: atomic.placed"),
]


@pytest.mark.parametrize(("flags", "message"), FLAG_REFUSALS)
def test_the_flags_refuse_what_is_wrong_with_their_own_shape(flags: dict[str, list[str]], message: str) -> None:
    with pytest.raises(CalibrationStateError, match=re.escape(message)):
        flagged(**flags)


@pytest.mark.parametrize(
    ("flags", "message"),
    [
        ({"rises": ["power=0"]}, "must be a positive number"),
        ({"campaigns": ["three"]}, "unknown campaign(s): three"),
        ({"type_bases": ["held=major"]}, "unknown event type(s) among the base levels: held"),
    ],
)
def test_the_flags_reach_the_builders_refusals(flags: dict[str, list[str]], message: str) -> None:
    with pytest.raises(CalibrationStateError, match=re.escape(message)):
        flagged(**flags)
