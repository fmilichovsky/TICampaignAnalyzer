"""A calibration state: what the replay is asked, its builder and checks, its URL-hash codec and the
parsers of the page's values and the report's flags (ADR-0022)."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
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


def with_draft_bases(state: CalibrationState, index: Mapping[str, Any]) -> CalibrationState:
    """``state``, given each draft's own base when it names none."""
    return state if state.bases else replace(state, bases=default_state(index).bases)


def with_every_rule_on(state: CalibrationState) -> CalibrationState:
    """``state`` without its switched-off context rules, for a replay over rows already scored without them."""
    return replace(state, rules_off=())


@dataclass(frozen=True)
class Tried:
    """What is tried on a base state, as ``build_state`` applies it. A per-type or per-scaling lever merges onto the
    base's; ``campaigns``, ``types``, ``atomic`` and ``focus`` replace the base's when given and keep it when ``None``.
    The fields are named as ``CalibrationState``'s.
    """

    rises: Mapping[str, float] = field(default_factory=dict)
    drops: Mapping[str, float] = field(default_factory=dict)
    scalings: Mapping[str, str] = field(default_factory=dict)
    bases: Mapping[str, str] = field(default_factory=dict)
    type_bases: Mapping[str, str] = field(default_factory=dict)
    rules_off: Sequence[str] = ()
    novelties: Mapping[str, int | None] = field(default_factory=dict)
    body_adjustments: Mapping[str, Mapping[str, int] | None] = field(default_factory=dict)
    campaigns: Sequence[str] | None = None
    types: Sequence[str] | None = None
    atomic: bool | None = None
    focus: str | None = None


def build_state(base: CalibrationState, index: Mapping[str, Any], tried: Tried) -> CalibrationState:
    """``base`` with ``tried`` applied, checked by ``check_state`` and normalised: the campaigns in the index's order,
    the types and switched-off rules sorted, and a type tried at its kind's own value dropped. ``CalibrationStateError``
    for any value the check or ``with_scalings`` and ``with_shares`` refuse. The filter's types are checked against the
    rows by ``replay``. A repeated name is the adapter's to refuse (``refuse_repeated``).
    """
    state = with_scalings(base, index, tried.scalings)
    state = with_shares(state, index, rises=tried.rises, drops=tried.drops)
    state = replace(
        state,
        bases={**state.bases, **tried.bases},
        type_bases={**state.type_bases, **tried.type_bases},
        rules_off=tuple(sorted({*state.rules_off, *tried.rules_off})),
        novelties={**state.novelties, **tried.novelties},
        body_adjustments={**state.body_adjustments, **tried.body_adjustments},
        campaigns=state.campaigns if tried.campaigns is None else tuple(tried.campaigns),
        types=state.types if tried.types is None else tuple(tried.types),
        atomic=state.atomic if tried.atomic is None else tried.atomic,
        focus=state.focus if tried.focus is None else tried.focus,
    )
    check_state(state, index)
    return replace(
        state,
        campaigns=tuple(name for name in index["campaigns"] if name in state.campaigns),
        types=tuple(sorted(state.types)),
        type_bases=switched_types(state, index),
        novelties=switched_novelties(state, index),
        body_adjustments=switched_adjustments(state, index),
    )


def check_state(state: CalibrationState, index: Mapping[str, Any], *, campaigns: Collection[str] | None = None) -> None:
    """``CalibrationStateError`` for a state that names an unknown scaling, campaign, type, draft share or tier, misses
    a scaling's rise share or a draft share's base, or holds an invalid value. ``campaigns`` are those the state may
    enable, the index's by default. The type filter is the replay's to check, which has the rows.
    """
    split = sorted(name for event_type, name in state.scalings.items() if name == event_type)
    scalings = [*index["scalings"], *split]
    for name in state.drops:
        if name not in scalings:
            raise _unknown_scaling(name, scalings)
    if sorted(state.rises) != sorted(scalings):
        raise CalibrationStateError(f"the state needs a rise share for exactly the scalings {', '.join(scalings)}")
    _check_shares(state.rises, state.drops)
    if with_scalings(replace(state, scalings={}), index, state.scalings).scalings != dict(state.scalings):
        raise CalibrationStateError("the state's scalings are not reassigned types (use with_scalings)")
    _check_campaigns(state.campaigns, index["campaigns"] if campaigns is None else campaigns)
    if state.focus is not None and state.focus not in state.rises:
        raise CalibrationStateError(f"unknown focus scaling {state.focus!r} (known: {', '.join(state.rises)})")
    _check_bases(state, index)
    validate_rules_off(index, state.rules_off)
    validate_novelties(index, state.novelties)
    validate_adjustments(index, state.body_adjustments)


def tries_no_lever(state: CalibrationState, index: Mapping[str, Any]) -> bool:
    """Whether ``state`` is the code's, whatever it enables, filters or shows."""
    return at_default(replace(state, campaigns=tuple(index["campaigns"]), types=()), index)


def at_default(state: CalibrationState, index: Mapping[str, Any]) -> bool:
    """Whether ``state`` is the default state apart from its focus and atomic."""
    return encode_state(replace(state, focus=None, atomic=False), index) == ""


def refuse_repeated(names: Iterable[str], where: str) -> None:
    """``CalibrationStateError`` for a name given more than once in ``where``, which names an adapter's input."""
    counts = Counter(names)
    repeated = sorted(name for name, count in counts.items() if count > 1)
    if repeated:
        raise CalibrationStateError(f"repeated in {where}: {', '.join(repeated)}")


def _unknown_scaling(name: str, known: Iterable[str]) -> CalibrationStateError:
    return CalibrationStateError(
        f"unknown scaling {name!r} (known: {', '.join(known)}; a type's own scaling is split first)"
    )


def _check_shares(rises: Mapping[str, float], drops: Mapping[str, float]) -> None:
    """Every share a positive number, and each drop share below its scaling's rise share."""
    for what, values in (("rise", rises), ("drop", drops)):
        for name, value in values.items():
            if not math.isfinite(value) or value <= 0:
                raise CalibrationStateError(f"the {what} share of {name} must be a positive number, not {value!r}")
    for name, value in drops.items():
        if name in rises and value >= rises[name]:
            raise CalibrationStateError(
                f"the drop share of {name} must be below its rise share {number_text(rises[name])}, "
                f"not {number_text(value)}"
            )


def _check_campaigns(names: Iterable[str], known: Collection[str]) -> None:
    unknown = [name for name in names if name not in known]
    if unknown:
        raise CalibrationStateError(f"unknown campaign(s): {', '.join(unknown)} (known: {', '.join(known)})")


def _check_bases(state: CalibrationState, index: Mapping[str, Any]) -> None:
    drafts = [draft["name"] for draft in index["drafts"]]
    levels = ", ".join(LEVELS)
    unknown = sorted(set(state.bases) - set(drafts))
    if unknown:
        raise CalibrationStateError(
            f"unknown draft share(s) among the base levels: {', '.join(unknown)} "
            f"(drafts: {', '.join(drafts) or '(none)'})"
        )
    if sorted(state.bases) != sorted(drafts):
        raise CalibrationStateError(
            f"the state needs a base for exactly the draft shares {', '.join(drafts) or '(none)'}"
        )
    for name, level in state.bases.items():
        if level not in LEVELS:
            raise CalibrationStateError(f"the base of draft share {name} must be a level ({levels}), not {level!r}")
    _check_known_types(state.type_bases, index, "base levels")
    for event_type, level in state.type_bases.items():
        if level not in LEVELS:
            raise CalibrationStateError(f"the base level of {event_type} must be a level ({levels}), not {level!r}")


def _check_known_types(event_types: Iterable[str], index: Mapping[str, Any], among: str) -> None:
    unknown = sorted(set(event_types) - set(index["kinds"]))
    if unknown:
        raise CalibrationStateError(f"unknown event type(s) among the {among}: {', '.join(unknown)}")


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
            raise _unknown_scaling(name, state.rises)
    merged_rises = {**state.rises, **rises}
    merged_drops = {**state.drops, **drops}
    _check_shares(merged_rises, merged_drops)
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
    _check_known_types(adjustments, index, "body adjustments")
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
    _check_known_types(novelties, index, "novelties")
    for event_type, lasts in novelties.items():
        if lasts is not None and (isinstance(lasts, bool) or not isinstance(lasts, int) or lasts < 1):
            raise _bad_novelty(event_type, lasts)


def _bad_novelty(event_type: str, lasts: object) -> CalibrationStateError:
    return CalibrationStateError(
        f"the novelty of {event_type} lasts a positive whole number of occurrences or none, not {lasts!r}"
    )


def validate_rules_off(index: Mapping[str, Any], event_types: Sequence[str]) -> None:
    """``CalibrationStateError`` for an unknown type, a type given twice or a type without a context rule."""
    kinds = index["kinds"]
    _check_known_types(event_types, index, "context rules switched off")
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


def decode_state(text: object, index: Mapping[str, Any]) -> CalibrationState:
    """The state of a URL hash written by ``encode_state``, applied to the code's state; a leading ``#`` and any key
    order are accepted.

    Raises ``CalibrationStateError`` for what is wrong with the hash's own shape (not a string, a field that is not
    ``key=value``, an unknown or repeated key, an empty list, a malformed item, a repeated name), for a state from
    before scalings (``ref=``) and for what ``build_state`` refuses. The filter's type names are checked against the
    rows by ``replay``.
    """
    return build_state(default_state(index), index, _parse_hash(text, index))


def _parse_hash(text: object, index: Mapping[str, Any]) -> Tried:
    if not isinstance(text, str):
        raise CalibrationStateError("the state hash is not a string")
    fields: dict[str, Any] = {}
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
            fields["rises"] = _decode_shares(value, "rise")
        elif key == "drop":
            fields["drops"] = _decode_shares(value, "drop")
        elif key == "scaling":
            fields["scalings"] = _decode_scalings(value)
        elif key == "campaigns":
            fields["campaigns"] = _names(value, "campaign", allow_empty=True)
        elif key == "types":
            fields["types"] = _names(value, "type", allow_empty=False)
        elif key == "base":
            fields["bases"], fields["type_bases"] = _decode_bases(value, index)
        elif key == "rule":
            fields["rules_off"] = _names(value, "type", allow_empty=False)
        elif key == "novelty":
            fields["novelties"] = _decode_novelties(value, index)
        elif key == "body":
            fields["body_adjustments"] = _decode_adjustments(value, index)
        elif key == "atomic":
            if value != ATOMIC_ASKED:
                raise CalibrationStateError(f"state hash key 'atomic' is atomic={ATOMIC_ASKED}, not atomic={value}")
            fields["atomic"] = True
        else:
            fields["focus"] = value
    return Tried(**fields)


def _items(value: str, key: str, noun: str, plural: str, shape: str) -> dict[str, str]:
    """The ``name:text`` items of the hash key ``key``, by name; ``noun`` and ``plural`` name them and ``shape`` is how
    one reads."""
    if not value:
        raise CalibrationStateError(f"state hash key {key!r} lists no {noun}")
    pairs: list[tuple[str, str]] = []
    for item in value.split(","):
        name, separator, text = item.partition(":")
        if not separator or not name or not text:
            raise CalibrationStateError(f"state hash {noun} {item!r} is not {shape}")
        pairs.append((name, text))
    refuse_repeated([name for name, _ in pairs], f"the state hash's {plural}")
    return dict(pairs)


def _decode_shares(value: str, what: str) -> dict[str, float]:
    shares: dict[str, float] = {}
    for name, number in _items(value, what, f"{what} share", f"{what} shares", "scaling:number").items():
        if not _NUMBER.fullmatch(number):
            raise CalibrationStateError(f"state hash {what} share {f'{name}:{number}'!r} is not scaling:number")
        shares[name] = float(number)
    return shares


def _decode_scalings(value: str) -> dict[str, str]:
    return _items(value, "scaling", "scaling", "scalings", "type:scaling")


def _decode_bases(value: str, index: Mapping[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
    """The draft bases and the event types' base levels of a ``base`` value: a name that is no draft share's is read
    as an event type's."""
    drafts = {draft["name"] for draft in index["drafts"]}
    items = _items(value, "base", "base", "base levels", "draft:level or type:level")
    bases = {name: level for name, level in items.items() if name in drafts}
    return bases, {name: level for name, level in items.items() if name not in drafts}


ATOMIC_ASKED: Final = "yes"
"""The value of the hash key ``atomic`` when the atomic and reconstructed rows are asked for."""


NO_NOVELTY: Final = "none"
"""How the state hash writes a novelty tried as none."""


_COUNT = re.compile(r"[1-9][0-9]*", re.ASCII)


def _decode_novelties(value: str, index: Mapping[str, Any]) -> dict[str, int | None]:
    """The tried novelties of a ``novelty`` value."""
    items = _items(value, "novelty", "novelty", "novelties", "type:occurrences")
    return {event_type: parse_novelty(event_type, count, index) for event_type, count in items.items()}


def parse_novelty(event_type: str, count: str, index: Mapping[str, Any]) -> int | None:
    """The novelty ``count`` tries on ``event_type``, as the hash and the report's flag write it: a positive whole
    number of occurrences, or ``NO_NOVELTY``. ``CalibrationStateError`` for a type the index's ``kinds`` do not hold or
    any other count."""
    _check_known_types([event_type], index, "novelties")
    if count == NO_NOVELTY:
        return None
    if not _COUNT.fullmatch(count):
        raise _bad_novelty(event_type, count)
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
    items = _items(value, "body", "body adjustment", "body adjustments", "type:adjustment")
    return {event_type: parse_adjustment(event_type, text, index) for event_type, text in items.items()}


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
    refuse_repeated(names, f"the state hash's {what}s")
    return names


# --- The report's flags -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class StateFlags:
    """The state flags of ``benchmark calibrate report`` as the command line gives them: each value a comma-separated
    list, repeats accumulating."""

    rises: Sequence[str] = ()
    drops: Sequence[str] = ()
    scalings: Sequence[str] = ()
    campaigns: Sequence[str] = ()
    types: Sequence[str] = ()
    type_bases: Sequence[str] = ()
    rules_off: Sequence[str] = ()
    novelties: Sequence[str] = ()
    body_adjustments: Sequence[str] = ()


def report_state(state_hash: str | None, flags: StateFlags, index: Mapping[str, Any]) -> CalibrationState:
    """The report's state: ``flags`` applied to the state of ``state_hash``, or to the code's state without one.

    Raises ``CalibrationStateError`` for what is wrong with a flag's own shape, for a repeated name and for what
    ``decode_state`` and ``build_state`` refuse. The filter's type names are checked against the rows by ``replay``.
    """
    base = default_state(index) if state_hash is None else decode_state(state_hash, index)
    return build_state(base, index, _parse_flags(flags, index))


def _parse_flags(flags: StateFlags, index: Mapping[str, Any]) -> Tried:
    novelties = _assignments(flags.novelties, "--novelty", "TYPE=OCCURRENCES")
    adjustments = _assignments(flags.body_adjustments, "--body-adjustment", "TYPE=TIER+LEVELS/...")
    return Tried(
        rises=_flag_shares(flags.rises, "--rise"),
        drops=_flag_shares(flags.drops, "--drop"),
        scalings=_assignments(flags.scalings, "--scaling", "TYPE=SCALING", value_required=True),
        type_bases=_assignments(flags.type_bases, "--base", "TYPE=LEVEL"),
        rules_off=_flag_names(flags.rules_off, "--rule-off"),
        novelties={name: parse_novelty(name, count, index) for name, count in novelties.items()},
        body_adjustments={name: parse_adjustment(name, text, index) for name, text in adjustments.items()},
        campaigns=_flag_names(flags.campaigns, "--campaign") if flags.campaigns else None,
        types=_flag_names(flags.types, "--type") if flags.types else None,
    )


def _flag_items(values: Sequence[str]) -> list[str]:
    return [item.strip() for value in values for item in value.split(",") if item.strip()]


def _flag_names(values: Sequence[str], flag: str) -> list[str]:
    names = _flag_items(values)
    refuse_repeated(names, flag)
    return names


def _assignments(values: Sequence[str], flag: str, shape: str, *, value_required: bool = False) -> dict[str, str]:
    """The ``name=text`` items of ``flag``, by name; ``shape`` is how one reads."""
    pairs: list[tuple[str, str]] = []
    for item in _flag_items(values):
        name, separator, text = item.partition("=")
        if not separator or (value_required and not text):
            raise CalibrationStateError(f"{flag} {item!r} is not {shape}")
        pairs.append((name, text))
    refuse_repeated([name for name, _ in pairs], flag)
    return dict(pairs)


def _flag_shares(values: Sequence[str], flag: str) -> dict[str, float]:
    shares: dict[str, float] = {}
    for name, number in _assignments(values, flag, "SCALING=VALUE").items():
        if not _NUMBER.fullmatch(number):
            raise CalibrationStateError(f"{flag} {f'{name}={number}'!r} is not SCALING=VALUE")
        shares[name] = float(number)
    return shares


# --- The page's values ------------------------------------------------------------------------------------

_OBJECT_KEYS: Final = ("rises", "drops", "scalings", "bases", "type_bases", "novelties", "body_adjustments")
_NAME_LIST_KEYS: Final = ("campaigns", "types", "rules_off")


def state_from_values(values: object, index: Mapping[str, Any]) -> CalibrationState:
    """The state of the values the calibration page sends, shaped as the replay's ``StateResult``, applied to the
    code's state; keys left out keep the code's.

    Raises ``CalibrationStateError`` for what is wrong with the values' own shape (not an object, an unknown key, a
    value that is not an object, a list of names, a number or a boolean where one is expected, a repeated name), for
    values from before scalings (``references``) and for what ``build_state`` refuses. The filter's type names are
    checked against the rows by ``replay``.
    """
    return build_state(default_state(index), index, _parse_values(values))


def _parse_values(values: object) -> Tried:
    if not isinstance(values, dict):
        raise CalibrationStateError("the state is not an object")
    if "references" in values:
        raise CalibrationStateError(REFERENCE_RETIRED)
    known = (*_OBJECT_KEYS, *_NAME_LIST_KEYS, "atomic", "focus")
    unknown = sorted(set(values) - set(known))
    if unknown:
        raise CalibrationStateError(f"unknown state key(s): {', '.join(unknown)}")
    fields: dict[str, Any] = {}
    for key in _OBJECT_KEYS:
        if key in values:
            if not isinstance(values[key], dict):
                raise CalibrationStateError(f"the state's {key} is not an object")
            fields[key] = values[key]
    for key in _NAME_LIST_KEYS:
        if key in values:
            names = values[key]
            if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
                raise CalibrationStateError(f"the state's {key} is not a list of names")
            refuse_repeated(names, f"the state's {key}")
            fields[key] = names
    if not all(isinstance(name, str) for name in fields.get("scalings", {}).values()):
        raise CalibrationStateError("the state's scalings do not name scalings")
    for key, what in (("rises", "rise"), ("drops", "drop")):
        if key not in fields:
            continue
        for name, number in fields[key].items():
            if isinstance(number, bool) or not isinstance(number, int | float):
                raise CalibrationStateError(f"the {what} share of {name} must be a positive number, not {number!r}")
        fields[key] = {name: float(number) for name, number in fields[key].items()}
    if "atomic" in values:
        if not isinstance(values["atomic"], bool):
            raise CalibrationStateError(f"the state's atomic is true or false, not {values['atomic']!r}")
        fields["atomic"] = values["atomic"]
    focus = values.get("focus")
    if focus is not None and not isinstance(focus, str):
        raise CalibrationStateError(f"the focus names a scaling, not {focus!r}")
    return Tried(**fields, focus=focus)


def number_text(value: float) -> str:
    """``value`` as the state hash and the readout write it: the shortest digits that read back to it, always
    positional and without a trailing ``.0`` (``0.002``, ``0.00002``, ``5``)."""
    return format(Decimal(repr(float(value))).normalize(), "f")
