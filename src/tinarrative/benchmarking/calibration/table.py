"""The per-event calibration table of the sample campaigns, written as ``.js`` files the page loads as scripts."""

from __future__ import annotations

import json
import tempfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, TypedDict, cast

from tinarrative.benchmarking.calibration import drafts as draft_shares
from tinarrative.benchmarking.calibration.drafts import (
    DraftShare,
    draft_base,
    draft_row_id,
    draft_scalings,
    validate_drafts,
)
from tinarrative.benchmarking.calibration.progress import CampaignProgress, ExtractionProgress, ProgressSnapshot
from tinarrative.benchmarking.calibration.stats import percentiles
from tinarrative.benchmarking.manifest import decompress_samples, extractable_campaigns, raw_sizes
from tinarrative.kinds.describe import describe_event
from tinarrative.kinds.registry import kind_for
from tinarrative.model.entities import EntityId
from tinarrative.model.events import (
    ROLE_ORDER,
    SCORE_BANDS,
    SCORE_MAX,
    SCORE_MIN,
    SIGNIFICANCE_ORDER,
    Event,
    Role,
    Significance,
)
from tinarrative.model.kinds import UNEXAMINED, EventKind, Measure, Reason, Unexamined, reason_status
from tinarrative.model.principles import Principle
from tinarrative.narrative import NARRATIVE_RULES, default_member_gates, rule_layers
from tinarrative.narrative.aggregation import interval_shares
from tinarrative.narrative.chronology import interval_of
from tinarrative.narrative.geopolitics import TERRITORY_GAINED, readings
from tinarrative.narrative.measures import MEASURES
from tinarrative.narrative.nation_metrics import BAND_CROSSED, band_explainers, explainer_of
from tinarrative.narrative.novelty import occurrences
from tinarrative.narrative.scalings import DEFAULT_WIDTH, SCALINGS, ScalingSpec
from tinarrative.narrative.shares import SaveShares
from tinarrative.narrative.significance import IntervalShares, decide, place_tier, score_event
from tinarrative.narrative.situation import SituationReport
from tinarrative.sequence import (
    IntervalResult,
    SaveRef,
    SurveyFailure,
    narrative_events,
    nation_value_saves,
    plan_sequence,
    run_sequence,
    save_shares,
    situations,
    survey_all,
)
from tinarrative.workers import default_jobs

SCHEMA_VERSION: Final = 16
CAMPAIGN_PREFIX: Final = 'window.TI_CALIBRATION.campaigns["'
NATIONS_PREFIX: Final = 'window.TI_CALIBRATION.nations["'
INDEX_PREFIX: Final = "window.TI_CALIBRATION.index = "
STATUS_PREFIX: Final = "window.TI_CALIBRATION.status = "
SUFFIX: Final = ";"
NEIGHBOURS: Final = 5
"""Events the calibration page lists on each side of a cut-off."""
PACKAGE_LEVEL: Final = Significance.MAJOR.value
"""The lowest level of a narrative event the narrator package carries."""


class CalibrationTableError(ValueError):
    """A calibration table file that does not follow the wrapper contract, or a campaign that cannot be extracted."""


class ReplayError(ValueError):
    """A calibration table the replay cannot evaluate: an unknown cited row, or a citation that is not to an earlier
    layer."""


Tables = Mapping[str, Sequence[Mapping[str, Any]]]
"""The rows, or the draft rows, of each campaign."""


class ReasonEntry(TypedDict):
    """A reason as the index holds it (``reason_entry``)."""

    principle: str | None
    because: str | None
    revision: int | None
    status: str


class PrincipleEntry(TypedDict):
    title: str
    revision: int


class MeasureEntry(TypedDict):
    label: str
    description: str


class ScalingEntry(TypedDict):
    measure: str
    rise: float
    drop: float | None
    reason: ReasonEntry


class KindEntry(TypedDict):
    """A kind's calibration as the index holds it (``kind_entry``)."""

    base: str
    reason: ReasonEntry
    rule: str | None
    scaling: str | None
    novelty: int | None
    place: str | None
    body_adjustment: dict[str, int] | None


class DraftEntry(TypedDict):
    name: str
    label: str
    issue: int
    base: str
    measures: list[str]
    scalings: dict[str, str]
    """The name of the draft's scaling of each measure."""


class MemberGateEntry(TypedDict):
    rule: str
    group_types: list[str]
    member_type: str
    admitted_levels: list[str]
    minimum: int


class ConstantsEntry(TypedDict):
    level_bands: dict[str, list[int]]
    default_width: float
    score_min: int
    score_max: int
    neighbours: int
    package_level: str


class Index(TypedDict):
    """The ``index.js`` document (``build_index``)."""

    schema_version: int
    campaigns: list[str]
    key: str
    extracted_at: str
    layers: dict[str, int]
    member_gates: list[MemberGateEntry]
    constants: ConstantsEntry
    measures: dict[str, MeasureEntry]
    principles: dict[str, PrincipleEntry]
    scalings: dict[str, ScalingEntry]
    kinds: dict[str, KindEntry]
    names: dict[str, dict[str, Any]]
    world: dict[str, dict[str, Any]]
    drafts: list[DraftEntry]


def declared_drafts(drafts: Sequence[DraftShare] | None = None) -> tuple[DraftShare, ...]:
    """``drafts``, else the declared ``DRAFT_SHARES``, validated (``DraftShareError``)."""
    chosen = tuple(draft_shares.DRAFT_SHARES if drafts is None else drafts)
    validate_drafts(chosen)
    return chosen


def extract_campaign(
    saves: Sequence[Path],
    drafts: Sequence[DraftShare] | None = None,
    progress: CampaignProgress | None = None,
    *,
    jobs: int = 1,
) -> dict[str, Any]:
    """The campaign document from a separate run at code defaults: one row per finished event, one shadow row per
    draft share and event of its types (``drafts``, by default the declared ones), and the ``names`` of the entities
    that were renamed (``name_history``). ``jobs`` worker processes survey and analyze the saves; the document is the
    same for any number. ``progress`` is told each phase and each save a phase finishes."""
    chosen = declared_drafts(drafts)
    paths = list(saves)
    if progress is not None:
        progress.phase("survey")
    surveyed = None if progress is None else _surveyed(progress)
    outcomes = list(survey_all(paths, jobs=jobs, on_save=surveyed))
    failures = [outcome for outcome in outcomes if isinstance(outcome, SurveyFailure)]
    if failures:
        raise CalibrationTableError(f"cannot survey {len(failures)} save(s): {failures[0]}")
    refs = [outcome for outcome in outcomes if isinstance(outcome, SaveRef)]
    plan = plan_sequence(refs)
    if progress is not None:
        progress.phase("sequence")
    analyzed = None if progress is None else _analyzed(progress)
    intervals = list(run_sequence(plan, inferred=True, jobs=jobs, on_save=analyzed))
    if progress is not None:
        progress.phase("narrative")
    narrative = narrative_events(intervals)
    dates = {interval.key: (interval.before.date, interval.after.date) for interval in intervals}
    explainers = explained_by((event for interval in intervals for event in interval.objective), narrative)
    found = [
        *(("atomic", event) for interval in intervals for event in interval.objective),
        *(("reconstructed", event) for interval in intervals for event in interval.inferred or ()),
        *(("narrative", event) for event in narrative),
    ]
    # One count per kind over the whole line, every type's whether or not its kind declares a novelty (ADR-0031).
    places = occurrences(event for _, event in found)
    rows = [_row(event, tier, dates, explainers, places) for tier, event in found]
    by_id = {event.id: event for interval in intervals for event in interval.events()}
    by_id.update((event.id, event) for event in narrative)
    shares = interval_shares(situations(intervals), save_shares(intervals))
    for row, (tier, event) in zip(rows, found, strict=True):
        if event.context_rule is not None:
            row["kind_shares"] = _kind_shares(event, tier == "narrative", by_id, shares)
        row["theatre_tier"] = _theatre_tier(event, tier == "narrative", shares)
    shadows = [
        _draft_row(draft, event, by_id, shares, dates, places.get(event.id))
        for draft in chosen
        for event in narrative
        if event.event_type in draft.event_types
    ]
    return {
        "events": rows,
        "drafts": shadows,
        "names": name_history(situations(intervals)),
        "world": world_quantities(save_shares(intervals)),
        "nation_fields": nation_field_saves(intervals),
    }


def _theatre_tier(event: Event, narrative: bool, shares: Mapping[str, IntervalShares]) -> str | None:
    """The most significant tier among the event's theatres, read where its kind's place reading says, as the
    pipeline reads it; ``None`` for a kind without a place reading or an event with no theatre the saves know."""
    kind = kind_for(event.event_type)
    if kind is None:
        raise CalibrationTableError(f"event type {event.event_type} is declared by no kind")
    if kind.place is None:
        return None
    first = shares.get(event.intervals[0] if narrative else interval_of(event.id))
    last = shares.get(event.intervals[-1]) if narrative else first
    found = place_tier(kind.place, event, first, last)
    return None if found is None else found.value


def _kind_shares(
    event: Event, narrative: bool, by_id: Mapping[str, Event], shares: Mapping[str, IntervalShares]
) -> list[dict[str, Any]]:
    """The shares ``event`` would score by were its kind without its context rule: the kind's own share on its
    scaling, read as the pipeline reads it. Empty for a kind without one."""
    kind = kind_for(event.event_type)
    if kind is None:
        raise CalibrationTableError(f"event type {event.event_type} is declared by no kind")
    cited = [by_id[item] for item in event.constituents if item in by_id]
    first = shares.get(event.intervals[0] if narrative else interval_of(event.id))
    last = shares.get(event.intervals[-1]) if narrative else first
    scored = score_event(replace(kind, rule=None), event, cited, shares=first, last=last, floored=False)
    basis = scored.basis
    return [] if basis is None else [{"measure": basis.measure.value, "share": basis.share}]


def nation_field_saves(intervals: Sequence[IntervalResult]) -> list[dict[str, Any]]:
    """Per save the table analyses, in its order: its file name, its game date (``None`` where unknown) and the parsed
    nation values of every nation in it (``parsing.nation_values``), by nation ID."""
    refs = [intervals[0].before, *(interval.after for interval in intervals)] if intervals else []
    return [
        {"save": Path(ref.source).name, "date": report.date if isinstance(report.date, str) else None, "nations": found}
        for ref, report, found in zip(refs, situations(intervals), nation_value_saves(intervals), strict=True)
    ]


WORLD_MEASURES: Final = (
    Measure.POWER,
    Measure.POPULATION,
    Measure.REGION_WEIGHT,
    Measure.ORGANIZATION,
    Measure.HAB,
    Measure.FLEET,
    Measure.FACTION,
)
"""The measures whose entities have shares at a save; a battle's or an arc's share is read from an event."""


def world_quantities(saves: Sequence[SaveShares]) -> dict[str, dict[str, Any]]:
    """How each measure's shares are spread over the entities of the campaign's first save and of its last, and how
    far an entity in both moved (its last share over its first, where the first is above 0): percentiles of each,
    under ``first``, ``last`` and ``moved``. Empty for a campaign of no save; a measure no entity has a share on is
    left out."""
    if not saves:
        return {}
    first, last = saves[0], saves[-1]
    found: dict[str, dict[str, Any]] = {}
    for measure in WORLD_MEASURES:
        before, after = first.of(measure), last.of(measure)
        moved = [after[entity] / share for entity, share in before.items() if share > 0 and entity in after]
        entry = {
            "first": percentiles(list(before.values())),
            "last": percentiles(list(after.values())),
            "moved": percentiles(moved),
        }
        if any(entry.values()):
            found[measure.value] = entry
    return found


def _surveyed(progress: CampaignProgress) -> Callable[[Path], None]:
    return lambda path: progress.saves_done([path.name])


def _analyzed(progress: CampaignProgress) -> Callable[[SaveRef], None]:
    return lambda save: progress.saves_done(Path(path).name for path in (save.source, *save.aliases))


def _draft_row(
    draft: DraftShare,
    event: Event,
    by_id: Mapping[str, Event],
    shares: Mapping[str, IntervalShares],
    dates: Mapping[str, tuple[str, str]],
    occurrence: int | None,
) -> dict[str, Any]:
    """The event scored by the draft's candidates, each as the pipeline would score it with its novelty read at the
    event's ``occurrence``; the score is the highest of the candidates with a share, as the replay takes it."""
    kind = kind_for(event.event_type)
    if kind is None:
        raise CalibrationTableError(f"event type {event.event_type} is declared by no kind")
    cited = [by_id[item] for item in event.constituents]
    first, last = shares.get(event.intervals[0]), shares.get(event.intervals[-1])
    base = draft_base(draft)
    scalings = draft_scalings(draft)
    results = [
        score_event(
            kind,
            event,
            cited,
            reading=reading,
            scaling=scalings[reading.measure][1],
            base=base,
            shares=first,
            last=last,
            occurrence=occurrence,
        )
        for reading in draft.readings
    ]
    scored = [result for result in results if result.basis is not None]
    score = max(result.score for result in scored) if scored else results[0].score
    unruled = _unruled_draft_shares(replace(kind, rule=None), draft, event, cited, first, last)
    return {
        **_row(event, "narrative", dates, {}, {} if occurrence is None else {event.id: occurrence}),
        "id": draft_row_id(draft.name, event.id),
        "theatre_tier": _theatre_tier(event, True, shares),
        "base": results[0].level.base,
        "shares": [
            {"measure": result.basis.measure.value, "share": result.basis.share}
            for result in scored
            if result.basis is not None
        ],
        "score": score,
        "rule": None if results[0].rule is None else results[0].rule.value,
        "level": Significance.of(score).value,
        "ruled": results[0].ruled,
        "kind_shares": unruled if results[0].ruled else None,
    }


def _unruled_draft_shares(
    kind: EventKind,
    draft: DraftShare,
    event: Event,
    cited: Sequence[Event],
    first: IntervalShares | None,
    last: IntervalShares | None,
) -> list[dict[str, Any]]:
    """The shares the draft's candidates read from ``event`` were its kind without its context rule."""
    scalings = draft_scalings(draft)
    found = [
        score_event(
            kind,
            event,
            cited,
            reading=reading,
            scaling=scalings[reading.measure][1],
            shares=first,
            last=last,
            floored=False,
        ).basis
        for reading in draft.readings
    ]
    return [{"measure": basis.measure.value, "share": basis.share} for basis in found if basis is not None]


def explained_by(atomic: Iterable[Event], narrative: Sequence[Event]) -> dict[str, str]:
    """The ID of the narrative event that explains each atomic event the narrative rules leave out for it, by the
    rules' own tests: a band crossing is explained by a shift covering its nation and interval, a territory gain by
    a reading of its nation and interval."""
    covering = readings(narrative)
    found: dict[str, str] = {}
    for event in atomic:
        if not event.entities:
            continue
        nation = event.entities[0].entity_id
        if event.event_type == TERRITORY_GAINED:
            reading = covering.get((nation, interval_of(event.id)))
            if reading is not None:
                found[event.id] = reading.id
        elif event.event_type == BAND_CROSSED:
            statistic = event.attribute("statistic")
            explainers = [
                item
                for item in narrative
                if isinstance(statistic, str) and item.event_type in band_explainers(statistic)
            ]
            explainer = explainer_of(event, nation, explainers)
            if explainer is not None:
                found[event.id] = explainer.id
    return found


def _row(
    event: Event,
    tier: str,
    dates: Mapping[str, tuple[str, str]] | None = None,
    explainers: Mapping[str, str] | None = None,
    places: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """One row of a campaign file. Beside the id, type, tier, scores and citations, it carries:

    - ``entities[].role`` and ``roles``: a narrative event's highest-ranking role for each entity (``actor``,
      ``target``, ...) and the entity ids holding each of its roles, by role in rank order; ``None`` for an atomic or
      reconstructed event, which has no roles;
    - ``declared_roles``: a narrative event's split and shared roles as its kind declares them, ``split`` or
      ``shared`` by role in rank order, whether or not the event holds them; ``None`` for an atomic or reconstructed
      event (the role rule, ``concerns``);
    - ``explained_by``: the ID of the narrative event that explains the event without citing it, ``None`` for an
      event nothing explains (the rules' own tests, see ``explained_by`` above);
    - ``intervals``: the key, start and end date (the dates of its two saves) of each interval the event spans;
    - ``start``, ``start_basis`` and ``end``: a narrative event's start, how the start is known (``record``, ...) and
      end, by which the views place it in a period; all ``None`` for an atomic or reconstructed event;
    - ``occurrence``: the event's place among the non-trivial events of its kind in the campaign (``places``, as
      ``narrative.novelty.occurrences`` counts them), whether or not its kind declares a novelty; ``None`` for a
      trivial event, which takes none;
    - ``theatre_tier``: the most significant body significance among the event's theatres, for a kind with a place
      reading whether or not it declares a body adjustment (ADR-0036); ``None`` here, and filled in once the
      interval shares are known.

    A renamed entity's names are in the index (``name_history``), not repeated in the rows.
    """
    basis = event.significance_basis
    narrative = tier == "narrative"
    roles = _roles(event) if narrative else {}
    dates, explainers = dates or {}, explainers or {}
    return {
        "id": event.id,
        "type": event.event_type,
        "tier": tier,
        "interval": event.intervals[0] if narrative else interval_of(event.id),
        "date": event.date if isinstance(event.date, str) else None,
        "label": describe_event(event, plain=True),
        "base": basis.base if basis is not None else _own_base(event, narrative),
        "rule": None if event.context_rule is None else event.context_rule.value,
        "shares": [{"measure": basis.measure.value, "share": basis.share}] if basis is not None else [],
        "kind_shares": None,
        "entities": [
            {"id": str(ref.entity_id), "name": ref.name or None, "role": roles.get(ref.entity_id)}
            for ref in event.entities
        ],
        "roles": _holders(event) if narrative else None,
        "declared_roles": _declared_roles(event) if narrative else None,
        "explained_by": explainers.get(event.id),
        "intervals": [
            {"key": key, "start": dates[key][0], "end": dates[key][1]}
            for key in (event.intervals if narrative else (interval_of(event.id),))
            if key in dates
        ],
        "start": _date_text(event.start) if narrative else None,
        "start_basis": None if not narrative or event.start_basis is None else event.start_basis.value,
        "end": _date_text(event.end) if narrative else None,
        "cited": list(event.constituents) if narrative else [],
        "occurrence": (places or {}).get(event.id),
        "theatre_tier": None,
        "score": event.score,
        "level": event.significance.value,
    }


def _date_text(value: object) -> str | None:
    """A date as the narrator package writes it; ``None`` for an unknown one."""
    return value if isinstance(value, str) else None


def _roles(event: Event) -> dict[EntityId, str]:
    """The role of each entity of a narrative event, the highest ranking one where it holds several."""
    found: dict[EntityId, Role] = {}
    for role, ref in event.roles:
        if ref.entity_id not in found or role.rank < found[ref.entity_id].rank:
            found[ref.entity_id] = role
    return {entity: role.value for entity, role in found.items()}


def _holders(event: Event) -> dict[str, list[str]]:
    """The entity ids holding each role of a narrative event, by role in rank order."""
    found: dict[str, list[str]] = {}
    for role, ref in event.roles:
        held = found.setdefault(role.value, [])
        if str(ref.entity_id) not in held:
            held.append(str(ref.entity_id))
    return found


def _declared_roles(event: Event) -> dict[str, str]:
    """How the kind of a narrative event declares its roles, ``split`` or ``shared``, by role in rank order."""
    kind = kind_for(event.event_type)
    if kind is None:
        raise CalibrationTableError(f"event type {event.event_type} is declared by no kind")
    return {
        role.value: "split" if role in kind.split_roles else "shared"
        for role in ROLE_ORDER
        if role in kind.split_roles | kind.shared_roles
    }


def name_history(reports: Sequence[SituationReport]) -> dict[str, list[dict[str, str]]]:
    """Every name each renamed entity held, in order, with the first and last save date showing it; an entity that
    kept one name is not listed, as a row's own entity names resolve it."""
    held: dict[str, list[dict[str, str]]] = {}
    for report in reports:
        if not isinstance(report.date, str):
            continue
        refs = (
            *(item.nation for item in report.nations),
            *(item.federation for item in report.federations),
            *(item.war for item in report.wars),
            *(item.faction for item in report.factions),
        )
        for ref in refs:
            if not ref.name:
                continue
            names = held.setdefault(str(ref.entity_id), [])
            if names and names[-1]["name"] == ref.name:
                names[-1]["last"] = report.date
            else:
                names.append({"name": ref.name, "first": report.date, "last": report.date})
    return {entity: names for entity, names in sorted(held.items()) if len({item["name"] for item in names}) > 1}


def _own_base(event: Event, narrative: bool) -> int:
    """The base of a row without a basis; a narrative event's level may have been raised by the events it cites."""
    if not narrative:
        return event.significance.base
    kind = kind_for(event.event_type)
    if kind is None:
        raise CalibrationTableError(f"event type {event.event_type} is declared by no kind")
    return decide(kind, event)[0].base


def layers() -> dict[str, int]:
    """The layer of each narrative event type of the default rule set; atomic and reconstructed rows are layer 0."""
    exclusive = frozenset(
        event_type
        for rule in NARRATIVE_RULES
        for event_type in rule.emitted_types
        if (kind := kind_for(event_type)) is not None and kind.exclusive_constituents
    )
    return {
        event_type: number
        for number, layer in enumerate(rule_layers(NARRATIVE_RULES, exclusive), start=1)
        for rule in layer
        for event_type in sorted(rule.emitted_types)
    }


def kind_entry(
    base: str,
    *,
    reason: ReasonEntry | None = None,
    rule: str | None = None,
    scaling: str | None = None,
    novelty: int | None = None,
    place: str | None = None,
    body_adjustment: dict[str, int] | None = None,
) -> KindEntry:
    """The index's entry of a kind at ``base``; every other key is what a kind that leaves it undeclared holds."""
    return {
        "base": base,
        "reason": reason_entry(UNEXAMINED) if reason is None else reason,
        "rule": rule,
        "scaling": scaling,
        "novelty": novelty,
        "place": place,
        "body_adjustment": body_adjustment,
    }


def type_kinds(types: Iterable[str]) -> dict[str, KindEntry]:
    """The ``kinds`` map of the index: each distinct type's code base level, its reason, context rule, scaling, the
    occurrences its novelty lasts (``None`` for none), its place reading and the levels its body adjustment moves each
    tier it names by (each ``None`` for none), sorted by type; ``CalibrationTableError`` for a type no kind
    declares."""
    kinds: dict[str, KindEntry] = {}
    for event_type in sorted(set(types)):
        kind = kind_for(event_type)
        if kind is None:
            raise CalibrationTableError(f"event type {event_type} is declared by no kind")
        kinds[event_type] = kind_entry(
            kind.base.value,
            reason=reason_entry(kind.reason),
            rule=None if kind.rule is None else kind.rule.value,
            scaling=None if kind.scaling is None else kind.scaling.value,
            novelty=None if kind.novelty is None else kind.novelty.lasts,
            place=None if kind.place is None else kind.place.value,
            body_adjustment=None
            if kind.body_adjustment is None
            else {tier.value: levels for tier, levels in kind.body_adjustment.levels},
        )
    return kinds


def reason_entry(reason: Reason | Unexamined) -> ReasonEntry:
    """A reason as the index holds it: its principle's identifier, what applies it, the revision it was judged under
    and its status against the code's principle revisions; all but the status ``None`` when unexamined. A replay
    recomputes the status against the index's ``principles`` (``replay.replayed_reason``)."""
    if not isinstance(reason, Reason):
        return {"principle": None, "because": None, "revision": None, "status": reason_status(reason).value}
    return {
        "principle": reason.principle.identifier,
        "because": reason.because,
        "revision": reason.revision,
        "status": reason_status(reason).value,
    }


def principle_entries() -> dict[str, PrincipleEntry]:
    """The index's ``principles``: each principle's title and current revision, by identifier."""
    return {principle.identifier: {"title": principle.title, "revision": principle.revision} for principle in Principle}


def build_index(
    campaigns: Sequence[str],
    *,
    key: str,
    extracted_at: str,
    kinds: Mapping[str, KindEntry],
    drafts: Sequence[DraftShare] | None = None,
    names: Mapping[str, Mapping[str, Any]] | None = None,
    world: Mapping[str, Mapping[str, Any]] | None = None,
) -> Index:
    """The ``index.js`` document: what the rows cannot say about themselves, from the registry, the rules and the
    draft shares (``drafts``, by default the declared ones).

    ``kinds`` is the ``type_kinds`` map of the types the campaigns' rows hold; ``names`` is each campaign's
    ``name_history``, ``world`` its ``world_quantities``.
    ``scalings`` holds every declared scaling, then each draft's own, in draft order.
    """
    chosen = declared_drafts(drafts)
    scalings = {scaling.value: _scaling(spec) for scaling, spec in SCALINGS.items()}
    for draft in chosen:
        scalings.update((name, _scaling(spec)) for name, spec in draft_scalings(draft).values() if name not in scalings)
    rules = {rule.name: rule for rule in NARRATIVE_RULES}
    return {
        "schema_version": SCHEMA_VERSION,
        "campaigns": list(campaigns),
        "key": key,
        "extracted_at": extracted_at,
        "layers": layers(),
        "member_gates": [
            {
                "rule": name,
                "group_types": sorted(rules[name].emitted_types),
                "member_type": gate.member_type,
                "admitted_levels": [level.value for level in SIGNIFICANCE_ORDER if level in gate.admitted_levels],
                "minimum": gate.minimum,
            }
            for name, gate in sorted(default_member_gates().items())
        ],
        "constants": {
            "level_bands": {level.value: list(SCORE_BANDS[level]) for level in SIGNIFICANCE_ORDER},
            "default_width": DEFAULT_WIDTH,
            "score_min": SCORE_MIN,
            "score_max": SCORE_MAX,
            "neighbours": NEIGHBOURS,
            "package_level": PACKAGE_LEVEL,
        },
        "measures": {
            measure.value: {"label": spec.label, "description": spec.description} for measure, spec in MEASURES.items()
        },
        "principles": principle_entries(),
        "scalings": scalings,
        "kinds": {event_type: kind.copy() for event_type, kind in kinds.items()},
        "names": {campaign: dict(history) for campaign, history in (names or {}).items()},
        "world": {campaign: dict(found) for campaign, found in (world or {}).items()},
        "drafts": [
            {
                "name": draft.name,
                "label": draft.label,
                "issue": draft.issue,
                "base": draft_base(draft).value,
                "measures": list(dict.fromkeys(reading.measure.value for reading in draft.readings)),
                "scalings": {measure.value: name for measure, (name, _) in draft_scalings(draft).items()},
            }
            for draft in chosen
        ],
    }


def _scaling(spec: ScalingSpec) -> ScalingEntry:
    return {"measure": spec.measure.value, "rise": spec.rise, "drop": spec.drop, "reason": reason_entry(spec.reason)}


def write_campaign(directory: Path, name: str, document: Mapping[str, Any]) -> Path:
    """Write ``tables/<name>.js`` under ``directory``: the campaign document (``events``, ``drafts``) as JSON in the
    one-line wrapper."""
    path = directory / "tables" / f"{name}.js"
    path.parent.mkdir(parents=True, exist_ok=True)
    document = {"events": list(document["events"]), "drafts": list(document["drafts"])}
    path.write_text(f'{CAMPAIGN_PREFIX}{name}"] = {_dumps(document)}{SUFFIX}\n', encoding="utf-8")
    return path


def write_nation_fields(directory: Path, name: str, saves: Sequence[Mapping[str, Any]]) -> Path:
    """Write ``tables/<name>.nations.js`` under ``directory``: the per-save nation values the nation-field view reads,
    apart from the rows so the page, which loads ``<name>.js`` only, does not carry them."""
    path = directory / "tables" / f"{name}.nations.js"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'{NATIONS_PREFIX}{name}"] = {_dumps({"saves": list(saves)})}{SUFFIX}\n', encoding="utf-8")
    return path


def read_nation_fields(directory: Path, name: str) -> list[dict[str, Any]]:
    """The per-save nation values of campaign ``name`` under ``directory``; ``CalibrationTableError`` for a missing
    or malformed file."""
    path = directory / "tables" / f"{name}.nations.js"
    try:
        text = path.read_text(encoding="utf-8").rstrip("\n")
    except OSError as error:
        raise CalibrationTableError(f"{path.name}: cannot be read ({error}); run --rebuild") from error
    saves = _unwrap(text, f'{NATIONS_PREFIX}{name}"] = ', path).get("saves")
    if not isinstance(saves, list):
        raise CalibrationTableError(f"{path.name}: the document has no saves")
    return saves


def read_campaign(path: Path) -> dict[str, Any]:
    """The document of a campaign file, by stripping the wrapper; ``CalibrationTableError`` for any other shape."""
    text = path.read_text(encoding="utf-8").rstrip("\n")
    name = path.stem
    prefix = f'{CAMPAIGN_PREFIX}{name}"] = '
    return _unwrap(text, prefix, path)


def write_index(directory: Path, index: Index) -> Path:
    path = directory / "index.js"
    path.write_text(f"{INDEX_PREFIX}{_dumps(index)}{SUFFIX}\n", encoding="utf-8")
    return path


def read_index(path: Path) -> Index:
    """The document of ``index.js``. Only its wrapper is checked: the keys are those ``build_index`` writes at the
    table's ``schema_version``."""
    document = _unwrap(path.read_text(encoding="utf-8").rstrip("\n"), INDEX_PREFIX, path)
    return cast(Index, document)


def write_status(directory: Path, status: dict[str, Any]) -> Path:
    """Write ``status.js`` under ``directory``, in place: the page polls it and tolerates a torn read."""
    path = directory / "status.js"
    path.write_text(f"{STATUS_PREFIX}{_dumps(status)}{SUFFIX}\n", encoding="utf-8")
    return path


def read_status(path: Path) -> dict[str, Any]:
    return _unwrap(path.read_text(encoding="utf-8").rstrip("\n"), STATUS_PREFIX, path)


def extract_all(
    samples: Path,
    directory: Path,
    *,
    key: str,
    now: datetime | None = None,
    jobs: int | None = None,
    on_progress: Callable[[ProgressSnapshot], None] | None = None,
) -> list[str]:
    """Extract every campaign that is not a ``prefix_of`` another into ``directory``, one after another; the
    campaigns extracted.

    ``jobs`` worker processes extract each campaign; None gives ``workers.default_jobs`` for its decompressed saves.
    ``on_progress`` is called with the extraction's progress after every change, one call at a time, from any thread.
    """
    stamp = (now or datetime.now(UTC)).isoformat(timespec="seconds")
    chosen = declared_drafts()
    names: list[str] = []
    types: set[str] = set()
    histories: dict[str, Mapping[str, Any]] = {}
    worlds: dict[str, Mapping[str, Any]] = {}
    campaigns = extractable_campaigns(samples)
    sizes = {name: raw_sizes(samples, name, files) for name, files in campaigns.items()}
    workers_by_campaign = {
        name: default_jobs(list(saves.values())) if jobs is None else jobs for name, saves in sizes.items()
    }
    busy = {name: min(workers, len(sizes[name])) for name, workers in workers_by_campaign.items()}
    progress = ExtractionProgress(sizes, busy, on_change=on_progress)
    for name, files in campaigns.items():
        campaign = progress.campaign(name)
        workers = workers_by_campaign[name]
        with tempfile.TemporaryDirectory(prefix="calibration-") as scratch:
            campaign.phase("decompress")
            decompress_samples(files, Path(scratch))
            document = extract_campaign(sorted(Path(scratch).iterdir()), chosen, campaign, jobs=workers)
        write_campaign(directory, name, document)
        write_nation_fields(directory, name, document["nation_fields"])
        campaign.phase("done")
        names.append(name)
        histories[name] = document["names"]
        worlds[name] = document["world"]
        types.update(row["type"] for row in document["events"])
    write_index(
        directory,
        build_index(
            names, key=key, extracted_at=stamp, kinds=type_kinds(types), drafts=chosen, names=histories, world=worlds
        ),
    )
    return names


def _dumps(document: object) -> str:
    return json.dumps(document, ensure_ascii=True, separators=(",", ":"))


def _unwrap(text: str, prefix: str, path: Path) -> dict[str, Any]:
    if not text.startswith(prefix) or not text.endswith(SUFFIX) or "\n" in text:
        raise CalibrationTableError(f"{path.name}: not a calibration wrapper (expected `{prefix.strip()}{{...}};`)")
    try:
        document = json.loads(text[len(prefix) : -len(SUFFIX)])
    except json.JSONDecodeError as error:
        raise CalibrationTableError(f"{path.name}: the wrapped document is not valid JSON: {error}") from error
    if not isinstance(document, dict):
        raise CalibrationTableError(f"{path.name}: the wrapped document is not an object")
    return document
