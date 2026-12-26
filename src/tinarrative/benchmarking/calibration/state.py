"""A calibration state: what the replay is asked, its checks, and its URL-hash codec (ADR-0022)."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any, Final

from tinarrative.benchmarking.calibration.table import ReplayError
from tinarrative.model.events import SIGNIFICANCE_ORDER
from tinarrative.narrative.contributions import TIERS

STATE_KEYS: Final = (
    "rise",
    "drop",
    "scaling",
    "campaigns",
    "types",
    "base",
    "rule",
    "novelty",
    "body",
    "atomic",
    "focus",
)
"""The hash keys, in the order ``encode_state`` writes them."""


LEVELS: Final = [level.value for level in SIGNIFICANCE_ORDER]
"""The levels, least significant first: the code's, not the index's."""


TIER_NAMES: Final = [tier.value for tier in TIERS]
"""The body significance tiers, least significant first: the code's."""


class CalibrationStateError(ReplayError):
    """A calibration state or state hash that names an unknown or repeated key, scaling, measure, campaign or type, or
    holds an invalid value."""


@dataclass(frozen=True)
class CalibrationState:
    """What the replay is asked: the rise share and any drop share of each scaling, the scaling each event type uses,
    the enabled campaigns, a type filter, a base level per draft share, the base levels tried on event types and the
    focus.

    ``rises`` holds every scaling of the index's ``scalings`` and every split-off one; ``drops`` those with a drop
    share, the others keeping the default width. ``scalings`` holds the reassigned types: a type mapped to its own
    name is split off into a scaling of its own, starting as a copy of its code scaling; one mapped to another
    scaling on the same measure is joined to it. ``types`` empty means every type. ``bases`` empty means each draft's
    own base. ``type_bases`` holds the switched types; a type absent, or at the code's base level (the index's
    ``kinds``), keeps the code's. ``rules_off`` holds the sorted types whose context rule is switched off: each of
    their events scores as though its kind had no rule, by the type's base level (the code's, or the one tried in
    ``type_bases``) and its own shares. ``novelties`` holds the tried novelties (ADR-0031): the occurrences a type's
    novelty lasts, or ``None`` for none on a type that declares one; a type absent, or at the novelty its kind
    declares (the index's ``kinds``), keeps the declared one. Each row keeps the occurrence the table recorded, so a
    state that moves rows into or out of trivial lifts them approximately. ``body_adjustments`` holds the tried body
    adjustments (ADR-0036): the levels a type with a place reading moves each tier it names by, or ``None`` for none
    on a type that declares one; a type absent, or at the adjustment its kind declares, keeps the declared one.
    ``atomic`` asks for the atomic and reconstructed rows beside the narrative ones in What moves, the events moved
    and the nearest rows at each cut-off, and for every atomic and reconstructed type in the level counts; without it
    those list narrative rows only, and the level counts keep an atomic or reconstructed type only where one of its
    rows decides another row's level (ADR-0035). No score depends on it. ``focus`` is the page's focused
    scaling, one of ``rises`` (a starting scaling is named after its measure); the output does not depend on it.
    """

    rises: Mapping[str, float]
    campaigns: tuple[str, ...]
    types: tuple[str, ...] = ()
    focus: str | None = None
    bases: Mapping[str, str] = field(default_factory=dict)
    type_bases: Mapping[str, str] = field(default_factory=dict)
    drops: Mapping[str, float] = field(default_factory=dict)
    scalings: Mapping[str, str] = field(default_factory=dict)
    rules_off: tuple[str, ...] = ()
    novelties: Mapping[str, int | None] = field(default_factory=dict)
    body_adjustments: Mapping[str, Mapping[str, int] | None] = field(default_factory=dict)
    atomic: bool = False


def default_state(index: Mapping[str, Any]) -> CalibrationState:
    """The code's scalings, every campaign and each draft's own base: the state whose replay is the pipeline."""
    scalings = index["scalings"]
    rises = {name: float(spec["rise"]) for name, spec in scalings.items()}
    drops = {name: float(spec["drop"]) for name, spec in scalings.items() if spec["drop"] is not None}
    bases = {draft["name"]: draft["base"] for draft in index["drafts"]}
    return CalibrationState(rises=rises, drops=drops, campaigns=tuple(index["campaigns"]), bases=bases)


def code_scaling(index: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    """The index's scaling of ``name``; for a split-off type, the code scaling it starts as a copy of.
    ``CalibrationStateError`` for a name that is neither."""
    if name in index["scalings"]:
        return index["scalings"][name]  # type: ignore[no-any-return]
    own = index["kinds"].get(name, {}).get("scaling")
    if own is None:
        raise CalibrationStateError(
            f"unknown scaling {name!r} (known: {', '.join(index['scalings'])}, or a scaled type)"
        )
    return index["scalings"][own]  # type: ignore[no-any-return]


def type_scaling(index: Mapping[str, Any], state: CalibrationState, event_type: str) -> str | None:
    """The scaling ``event_type`` uses in ``state``: its reassigned one, else its kind's (``None`` for none)."""
    if event_type in state.scalings:
        return state.scalings[event_type]
    kind = index["kinds"].get(event_type)
    return None if kind is None else kind.get("scaling")


def with_scalings(state: CalibrationState, index: Mapping[str, Any], scalings: Mapping[str, str]) -> CalibrationState:
    """``state`` with ``scalings`` reassigned on top of its own: a type at its kind's scaling is dropped, a split one
    gains its own rise and drop shares as a copy of its code scaling, and a scaling no type is split into any more
    loses them. ``CalibrationStateError`` for an unscaled type, or a scaling unknown or on another measure."""
    kinds = index["kinds"]
    merged = {**state.scalings, **scalings}
    switched: dict[str, str] = {}
    for event_type, name in sorted(merged.items()):
        own = kinds.get(event_type, {}).get("scaling")
        if own is None:
            raise CalibrationStateError(f"event type {event_type!r} has no scaling to reassign")
        if name == own:
            continue
        measure = index["scalings"][own]["measure"]
        if name != event_type and (name not in index["scalings"] and merged.get(name) != name):
            raise CalibrationStateError(
                f"unknown scaling {name!r} for {event_type} (known: {', '.join(index['scalings'])}, or a split type)"
            )
        if code_scaling(index, name)["measure"] != measure:
            raise CalibrationStateError(f"{event_type} reads {measure}; scaling {name!r} reads another measure")
        switched[event_type] = name
    split = {name for event_type, name in switched.items() if name == event_type}
    rises = {name: value for name, value in state.rises.items() if name in index["scalings"] or name in split}
    drops = {name: value for name, value in state.drops.items() if name in index["scalings"] or name in split}
    for name in sorted(split - set(state.rises)):
        spec = code_scaling(index, name)
        rises[name] = state.rises.get(kinds[name]["scaling"], float(spec["rise"]))
        copied = state.drops.get(kinds[name]["scaling"])
        if copied is not None:
            drops[name] = copied
    return replace(state, rises=rises, drops=drops, scalings=switched)


def with_shares(
    state: CalibrationState,
    index: Mapping[str, Any],
    *,
    rises: Mapping[str, float] | None = None,
    drops: Mapping[str, float] | None = None,
) -> CalibrationState:
    """``state`` with the named scalings' rise and drop shares tried; ``CalibrationStateError`` for a scaling the state
    does not hold (a split one must be split first), a share that is not a positive number, or a drop share not below
    its rise share."""
    rises, drops = dict(rises or {}), dict(drops or {})
    for name in [*rises, *drops]:
        if name not in state.rises:
            known = ", ".join(state.rises)
            raise CalibrationStateError(
                f"unknown scaling {name!r} (known: {known}; a type's own scaling is split first)"
            )
    for what, values in (("rise", rises), ("drop", drops)):
        for name, value in values.items():
            if not math.isfinite(value) or value <= 0:
                raise CalibrationStateError(f"the {what} share of {name} must be a positive number, not {value!r}")
    merged_rises = {**state.rises, **rises}
    merged_drops = {**state.drops, **drops}
    for name, value in merged_drops.items():
        if value >= merged_rises[name]:
            raise CalibrationStateError(
                f"the drop share of {name} must be below its rise share {number_text(merged_rises[name])}, "
                f"not {number_text(value)}"
            )
    return replace(state, rises=merged_rises, drops=merged_drops)


def scaling_order(index: Mapping[str, Any], state: CalibrationState) -> list[str]:
    """Every scaling of ``state``: the index's in its order, then the split-off ones sorted."""
    return [*index["scalings"], *sorted(name for name in state.rises if name not in index["scalings"])]


def switched_types(state: CalibrationState, index: Mapping[str, Any]) -> dict[str, str]:
    """The types of ``state.type_bases`` away from the code's base level, sorted by type."""
    kinds = index["kinds"]
    return {
        event_type: level
        for event_type, level in sorted(state.type_bases.items())
        if event_type not in kinds or level != kinds[event_type]["base"]
    }


def switched_novelties(state: CalibrationState, index: Mapping[str, Any]) -> dict[str, int | None]:
    """The types of ``state.novelties`` away from the novelty their kind declares, sorted by type."""
    kinds = index["kinds"]
    return {
        event_type: lasts
        for event_type, lasts in sorted(state.novelties.items())
        if event_type not in kinds or lasts != kinds[event_type].get("novelty")
    }


def novelties_of(state: CalibrationState, index: Mapping[str, Any]) -> dict[str, int]:
    """The occurrences each type's novelty lasts in ``state``: its tried one, else its kind's; a type without one is
    left out."""
    declared = {
        event_type: kind["novelty"] for event_type, kind in index["kinds"].items() if kind.get("novelty") is not None
    }
    merged: dict[str, int | None] = {**declared, **state.novelties}
    return {event_type: lasts for event_type, lasts in merged.items() if lasts is not None}


def switched_adjustments(state: CalibrationState, index: Mapping[str, Any]) -> dict[str, dict[str, int] | None]:
    """The types of ``state.body_adjustments`` away from the body adjustment their kind declares, sorted by type, each
    adjustment by tier in tier order."""
    kinds = index["kinds"]
    return {
        event_type: None if levels is None else _in_tier_order(levels)
        for event_type, levels in sorted(state.body_adjustments.items())
        if event_type not in kinds or _differs(levels, kinds[event_type].get("body_adjustment"))
    }


def _differs(levels: Mapping[str, int] | None, declared: Mapping[str, int] | None) -> bool:
    return (None if levels is None else dict(levels)) != (None if declared is None else dict(declared))


def _in_tier_order(levels: Mapping[str, int]) -> dict[str, int]:
    return {tier: levels[tier] for tier in TIER_NAMES if tier in levels}


def adjustments_of(state: CalibrationState, index: Mapping[str, Any]) -> dict[str, Mapping[str, int]]:
    """The levels each type's body adjustment moves each tier it names by in ``state``: its tried one, else its
    kind's; a type without one is left out."""
    declared = {
        event_type: kind["body_adjustment"]
        for event_type, kind in index["kinds"].items()
        if kind.get("body_adjustment") is not None
    }
    merged: dict[str, Mapping[str, int] | None] = {**declared, **state.body_adjustments}
    return {event_type: levels for event_type, levels in merged.items() if levels is not None}


def switched_scalings(state: CalibrationState, index: Mapping[str, Any]) -> dict[str, str]:
    """The types of ``state.scalings`` away from their kind's scaling, sorted by type."""
    kinds = index["kinds"]
    return {
        event_type: name
        for event_type, name in sorted(state.scalings.items())
        if kinds.get(event_type, {}).get("scaling") != name
    }


def validate_adjustments(index: Mapping[str, Any], adjustments: Mapping[str, Any]) -> None:
    """``CalibrationStateError`` for a body adjustment tried on a type the index's ``kinds`` do not hold or that has no
    place reading, or one that is neither ``None`` nor a mapping of known tiers, each to a non-zero whole number of
    levels."""
    kinds = index["kinds"]
    unknown = sorted(set(adjustments) - set(kinds))
    if unknown:
        raise CalibrationStateError(f"unknown event type(s) among the body adjustments: {', '.join(unknown)}")
    unplaced = sorted(event_type for event_type in adjustments if kinds[event_type].get("place") is None)
    if unplaced:
        raise CalibrationStateError(
            f"event type(s) without a place reading to adjust (a scoring proposal first): {', '.join(unplaced)}"
        )
    for event_type, levels in adjustments.items():
        if levels is None:
            continue
        if not isinstance(levels, Mapping) or not levels:
            raise CalibrationStateError(f"the body adjustment of {event_type} names a tier or is none, not {levels!r}")
        for tier, count in levels.items():
            if tier not in TIER_NAMES:
                raise CalibrationStateError(
                    f"the body adjustment of {event_type} names an unknown tier {tier!r} "
                    f"(known: {', '.join(TIER_NAMES)})"
                )
            if isinstance(count, bool) or not isinstance(count, int) or count == 0:
                raise CalibrationStateError(
                    f"the body adjustment of {event_type} moves {tier} by a non-zero whole number of levels, "
                    f"not {count!r}"
                )


def validate_novelties(index: Mapping[str, Any], novelties: Mapping[str, Any]) -> None:
    """``CalibrationStateError`` for a novelty tried on a type the index's ``kinds`` do not hold, or one that is
    neither a positive whole number of occurrences nor ``None``."""
    unknown = sorted(set(novelties) - set(index["kinds"]))
    if unknown:
        raise CalibrationStateError(f"unknown event type(s) among the novelties: {', '.join(unknown)}")
    for event_type, lasts in novelties.items():
        if lasts is not None and (isinstance(lasts, bool) or not isinstance(lasts, int) or lasts < 1):
            raise CalibrationStateError(
                f"the novelty of {event_type} lasts a positive whole number of occurrences or none, not {lasts!r}"
            )


def validate_rules_off(index: Mapping[str, Any], event_types: Sequence[str]) -> None:
    """``CalibrationStateError`` for an unknown type, a type given twice or a type without a context rule."""
    kinds = index["kinds"]
    unknown = sorted(set(event_types) - set(kinds))
    if unknown:
        raise CalibrationStateError(f"unknown event type(s) among the context rules switched off: {', '.join(unknown)}")
    repeated = sorted({name for name in event_types if list(event_types).count(name) > 1})
    if repeated:
        raise CalibrationStateError(f"context rule(s) switched off twice: {', '.join(repeated)}")
    ruleless = sorted(name for name in event_types if kinds[name]["rule"] is None)
    if ruleless:
        raise CalibrationStateError(f"event type(s) without a context rule to switch off: {', '.join(ruleless)}")


# --- State codec ------------------------------------------------------------------------------------------

_NUMBER = re.compile(r"(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", re.ASCII)


_NAME = re.compile(r"[A-Za-z0-9._-]+")


def encode_state(state: CalibrationState, index: Mapping[str, Any]) -> str:
    """The URL hash of ``state``, without the ``#``; ``""`` for the default state.

    ``&``-separated ``key=value`` fields, only those that differ from ``default_state``, in the order of
    ``STATE_KEYS``: ``rise=<scaling>:<number>,...`` and ``drop=<scaling>:<number>,...`` (``scaling_order``; a split
    scaling's against the code scaling it copies), ``scaling=<type>:<scaling>,...`` (sorted; a type named as its own
    scaling is split off), ``campaigns=<name>,...`` (index order; empty for none), ``types=<type>,...`` (sorted),
    ``base=<name>:<level>,...`` (the switched drafts in index order, then the switched event types sorted),
    ``rule=<type>,...`` (sorted), ``novelty=<type>:<occurrences>,...`` (the tried novelties sorted, ``none`` for none),
    ``body=<type>:<tier><+levels>/...,...`` (the tried body adjustments sorted, each by tier in tier order, ``none`` for
    none, as ``adjustment_text`` writes one), ``atomic=yes`` and ``focus=<scaling>``. A draft name is a slug and an
    event type holds a dot, so the two never meet. A number is written by ``number_text``.
    """
    default = default_state(index)
    fields: list[str] = []
    order = scaling_order(index, state)
    rises = [
        f"{name}:{number_text(state.rises[name])}"
        for name in order
        if state.rises[name] != float(code_scaling(index, name)["rise"])
    ]
    if rises:
        fields.append("rise=" + ",".join(rises))
    drops = [
        f"{name}:{number_text(state.drops[name])}"
        for name in order
        if name in state.drops and state.drops[name] != code_scaling(index, name)["drop"]
    ]
    if drops:
        fields.append("drop=" + ",".join(drops))
    switched = switched_scalings(state, index)
    if switched:
        fields.append("scaling=" + ",".join(f"{event_type}:{name}" for event_type, name in switched.items()))
    campaigns = [name for name in index["campaigns"] if name in state.campaigns]
    if campaigns != list(default.campaigns):
        fields.append("campaigns=" + ",".join(campaigns))
    if state.types:
        fields.append("types=" + ",".join(sorted(state.types)))
    bases = [
        f"{name}:{state.bases[name]}"
        for name in default.bases
        if name in state.bases and state.bases[name] != default.bases[name]
    ]
    bases += [f"{event_type}:{level}" for event_type, level in switched_types(state, index).items()]
    if bases:
        fields.append("base=" + ",".join(bases))
    if state.rules_off:
        fields.append("rule=" + ",".join(sorted(state.rules_off)))
    novelties = switched_novelties(state, index)
    if novelties:
        fields.append(
            "novelty="
            + ",".join(
                f"{event_type}:{NO_NOVELTY if lasts is None else lasts}" for event_type, lasts in novelties.items()
            )
        )
    adjustments = switched_adjustments(state, index)
    if adjustments:
        fields.append(
            "body=" + ",".join(f"{event_type}:{adjustment_text(levels)}" for event_type, levels in adjustments.items())
        )
    if state.atomic:
        fields.append(f"atomic={ATOMIC_ASKED}")
    if state.focus is not None:
        fields.append(f"focus={state.focus}")
    return "&".join(fields)


REFERENCE_RETIRED: Final = (
    "the reference was replaced by scalings: a rise share (and any drop share) per scaling; "
    "restate the link with rise=<scaling>:<share>"
)
"""The error of a state from before scalings, which held a reference per measure (``ref=``)."""


def decode_state(text: str, index: Mapping[str, Any]) -> CalibrationState:
    """The state of a URL hash written by ``encode_state``; a leading ``#`` and any key order are accepted.

    Raises ``CalibrationStateError`` for an unknown or repeated key, an unknown or repeated scaling, measure, campaign,
    type or draft, a base naming no draft or event type of the index's ``kinds``, a share that is not a positive
    number, a drop share not below its rise share, a type reassigned to a scaling on another measure, a base that is
    not a level, a novelty naming no event type of the index's ``kinds`` or neither a positive whole number nor
    ``none``, a body adjustment that ``parse_adjustment`` refuses, and a state from before scalings (``ref=``). The
    filter's type names are checked against the rows by ``replay``. A type switched to its code's base level,
    scaling, novelty or body adjustment is dropped.
    """
    default = default_state(index)
    campaigns = default.campaigns
    types: tuple[str, ...] = ()
    bases = dict(default.bases)
    type_bases: dict[str, str] = {}
    scalings: dict[str, str] = {}
    rises: dict[str, float] = {}
    drops: dict[str, float] = {}
    rules_off: list[str] = []
    novelties: dict[str, int | None] = {}
    adjustments: dict[str, dict[str, int] | None] = {}
    focus: str | None = None
    atomic = False
    body = text[1:] if text.startswith("#") else text
    seen: set[str] = set()
    for part in body.split("&") if body else ():
        key, separator, value = part.partition("=")
        if not separator:
            raise CalibrationStateError(f"state hash field {part!r} is not key=value")
        if key == "ref":
            raise CalibrationStateError(REFERENCE_RETIRED)
        if key not in STATE_KEYS:
            raise CalibrationStateError(f"unknown state hash key {key!r} (known: {', '.join(STATE_KEYS)})")
        if key in seen:
            raise CalibrationStateError(f"state hash key {key!r} is repeated")
        seen.add(key)
        if key == "rise":
            rises = _decode_shares(value, "rise")
        elif key == "drop":
            drops = _decode_shares(value, "drop")
        elif key == "scaling":
            scalings = _decode_scalings(value)
        elif key == "campaigns":
            names = _names(value, "campaign", allow_empty=True)
            unknown = [name for name in names if name not in index["campaigns"]]
            if unknown:
                known = ", ".join(index["campaigns"])
                raise CalibrationStateError(
                    f"unknown campaign(s) in the state hash: {', '.join(unknown)} (known: {known})"
                )
            campaigns = tuple(name for name in index["campaigns"] if name in names)
        elif key == "types":
            types = tuple(sorted(_names(value, "type", allow_empty=False)))
        elif key == "base":
            drafts, type_bases = _decode_bases(value, index)
            bases.update(drafts)
        elif key == "rule":
            rules_off = _names(value, "type", allow_empty=False)
        elif key == "novelty":
            novelties = _decode_novelties(value, index)
        elif key == "body":
            adjustments = _decode_adjustments(value, index)
        elif key == "atomic":
            if value != ATOMIC_ASKED:
                raise CalibrationStateError(f"state hash key 'atomic' is atomic={ATOMIC_ASKED}, not atomic={value}")
            atomic = True
        else:
            focus = value
    state = CalibrationState(rises=default.rises, drops=default.drops, campaigns=campaigns, types=types, bases=bases)
    state = with_shares(with_scalings(state, index, scalings), index, rises=rises, drops=drops)
    if focus is not None and focus not in state.rises:
        raise CalibrationStateError(
            f"unknown focus scaling {focus!r} in the state hash (known: {', '.join(state.rises)})"
        )
    validate_rules_off(index, rules_off)
    state = replace(state, focus=focus, rules_off=tuple(sorted(rules_off)), atomic=atomic)
    state = replace(state, novelties=switched_novelties(replace(state, novelties=novelties), index))
    state = replace(state, body_adjustments=switched_adjustments(replace(state, body_adjustments=adjustments), index))
    return replace(state, type_bases=switched_types(replace(state, type_bases=type_bases), index))


def _decode_shares(value: str, what: str) -> dict[str, float]:
    shares: dict[str, float] = {}
    if not value:
        raise CalibrationStateError(f"state hash key {what!r} lists no {what} share")
    for item in value.split(","):
        name, separator, number = item.partition(":")
        if not separator:
            raise CalibrationStateError(f"state hash {what} share {item!r} is not scaling:number")
        if name in shares:
            raise CalibrationStateError(f"scaling {name!r} is repeated in the state hash's {what} shares")
        parsed = float(number) if _NUMBER.fullmatch(number) else math.nan
        if not math.isfinite(parsed) or parsed <= 0:
            raise CalibrationStateError(f"the {what} share of {name} must be a positive number, not {number!r}")
        shares[name] = parsed
    return shares


def _decode_scalings(value: str) -> dict[str, str]:
    scalings: dict[str, str] = {}
    if not value:
        raise CalibrationStateError("state hash key 'scaling' lists no scaling")
    for item in value.split(","):
        event_type, separator, name = item.partition(":")
        if not separator or not name:
            raise CalibrationStateError(f"state hash scaling {item!r} is not type:scaling")
        if event_type in scalings:
            raise CalibrationStateError(f"{event_type!r} is repeated in the state hash's scalings")
        scalings[event_type] = name
    return scalings


def _decode_bases(value: str, index: Mapping[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
    """The draft bases and the event types' base levels of a ``base`` value."""
    names = [draft["name"] for draft in index["drafts"]]
    levels = LEVELS
    bases: dict[str, str] = {}
    type_bases: dict[str, str] = {}
    if not value:
        raise CalibrationStateError("state hash key 'base' lists no base")
    for item in value.split(","):
        name, separator, level = item.partition(":")
        if not separator:
            raise CalibrationStateError(f"state hash base {item!r} is not draft:level or type:level")
        if name in bases or name in type_bases:
            raise CalibrationStateError(f"{name!r} is repeated in the state hash's base levels")
        if name in names:
            if level not in levels:
                raise CalibrationStateError(
                    f"the base of draft share {name} must be a level ({', '.join(levels)}), not {level!r}"
                )
            bases[name] = level
        elif name in index["kinds"]:
            if level not in levels:
                raise CalibrationStateError(
                    f"the base level of {name} must be a level ({', '.join(levels)}), not {level!r}"
                )
            type_bases[name] = level
        else:
            raise CalibrationStateError(
                f"unknown draft share or event type {name!r} in the state hash "
                f"(drafts: {', '.join(names) or '(none)'}; types: the index's kinds)"
            )
    return bases, type_bases


ATOMIC_ASKED: Final = "yes"
"""The value of the hash key ``atomic`` when the atomic and reconstructed rows are asked for."""


NO_NOVELTY: Final = "none"
"""How the state hash writes a novelty tried as none."""


_COUNT = re.compile(r"[1-9][0-9]*", re.ASCII)


def _decode_novelties(value: str, index: Mapping[str, Any]) -> dict[str, int | None]:
    """The tried novelties of a ``novelty`` value."""
    novelties: dict[str, int | None] = {}
    if not value:
        raise CalibrationStateError("state hash key 'novelty' lists no novelty")
    for item in value.split(","):
        event_type, separator, count = item.partition(":")
        if not separator:
            raise CalibrationStateError(f"state hash novelty {item!r} is not type:occurrences")
        if event_type in novelties:
            raise CalibrationStateError(f"{event_type!r} is repeated in the state hash's novelties")
        novelties[event_type] = parse_novelty(event_type, count, index)
    return novelties


def parse_novelty(event_type: str, count: str, index: Mapping[str, Any]) -> int | None:
    """The novelty ``count`` tries on ``event_type``, as the hash and the report's flag write it: a positive whole
    number of occurrences, or ``NO_NOVELTY``. ``CalibrationStateError`` for a type the index's ``kinds`` do not hold or
    any other count."""
    if event_type not in index["kinds"]:
        raise CalibrationStateError(f"unknown event type {event_type!r} among the novelties")
    if count == NO_NOVELTY:
        return None
    if not _COUNT.fullmatch(count):
        raise CalibrationStateError(
            f"the novelty of {event_type} lasts a positive whole number of occurrences or none, not {count!r}"
        )
    return int(count)


NO_ADJUSTMENT: Final = "none"
"""How the state hash writes a body adjustment tried as none."""


_TIER_LEVELS = re.compile(r"([a-z_]+)([+-][1-9][0-9]*)", re.ASCII)


def adjustment_text(levels: Mapping[str, int] | None) -> str:
    """A body adjustment as the state hash and the report's flag write it: ``<tier><+levels>`` per tier it names, in
    tier order, joined by ``/`` (``frontier+1/ordinary-1``), or ``NO_ADJUSTMENT``."""
    if levels is None:
        return NO_ADJUSTMENT
    return "/".join(f"{tier}{levels[tier]:+d}" for tier in TIER_NAMES if tier in levels)


def _decode_adjustments(value: str, index: Mapping[str, Any]) -> dict[str, dict[str, int] | None]:
    """The tried body adjustments of a ``body`` value."""
    adjustments: dict[str, dict[str, int] | None] = {}
    if not value:
        raise CalibrationStateError("state hash key 'body' lists no body adjustment")
    for item in value.split(","):
        event_type, separator, text = item.partition(":")
        if not separator:
            raise CalibrationStateError(f"state hash body adjustment {item!r} is not type:adjustment")
        if event_type in adjustments:
            raise CalibrationStateError(f"{event_type!r} is repeated in the state hash's body adjustments")
        adjustments[event_type] = parse_adjustment(event_type, text, index)
    return adjustments


def parse_adjustment(event_type: str, text: str, index: Mapping[str, Any]) -> dict[str, int] | None:
    """The body adjustment ``text`` tries on ``event_type``, as ``adjustment_text`` writes it. ``CalibrationStateError``
    for a type the index's ``kinds`` do not hold or without a place reading, a tier given twice, and any other
    text."""
    levels: dict[str, int] | None = None
    if text != NO_ADJUSTMENT:
        levels = {}
        for part in text.split("/"):
            match = _TIER_LEVELS.fullmatch(part)
            if match is None:
                raise CalibrationStateError(
                    f"the body adjustment of {event_type} is <tier><+levels>/... or {NO_ADJUSTMENT}, not {text!r}"
                )
            if match.group(1) in levels:
                raise CalibrationStateError(f"the body adjustment of {event_type} names {match.group(1)} twice")
            levels[match.group(1)] = int(match.group(2))
    validate_adjustments(index, {event_type: levels})
    return levels


def _names(value: str, what: str, *, allow_empty: bool) -> list[str]:
    if not value:
        if allow_empty:
            return []
        raise CalibrationStateError(f"state hash lists no {what}")
    names = value.split(",")
    for name in names:
        if not _NAME.fullmatch(name):
            raise CalibrationStateError(f"state hash {what} {name!r} is not a name")
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise CalibrationStateError(f"{what}(s) repeated in the state hash: {', '.join(repeated)}")
    return names


def number_text(value: float) -> str:
    """``value`` as the state hash and the readout write it: the shortest digits that read back to it, always
    positional and without a trailing ``.0`` (``0.002``, ``0.00002``, ``5``)."""
    return format(Decimal(repr(float(value))).normalize(), "f")
