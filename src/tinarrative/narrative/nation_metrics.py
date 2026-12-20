"""The nation metric narrative rules: band shifts, population collapse, GDP trajectory, nuclear arcs and strikes,
pollution. No rule names why a value changed: tracked causes are carried as ``causes`` for the narrator.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import partial

from ..analyzers.politics.bands import BANDS, COHESION_EXTREMES, coup_drove_crossing, crossed, crosses, rest_value_delta
from ..analyzers.politics.nation_assets import GDP, STRENGTH
from ..analyzers.politics.nation_economy import MONTHS_PER_QUARTER, TREND_QUARTERS
from ..analyzers.politics.nation_population import DROP
from ..config import GeopoliticsSettings, NarrativeSettings, NationMetricsSettings
from ..kinds import nations as nation_kinds
from ..kinds.campaign import NUCLEAR_STRIKES_CHANGED as NUCLEAR_STRIKES_CHANGED_KIND
from ..kinds.military import NUCLEAR_DETONATIONS_CHANGED
from ..model.entities import EntityId, EntityRef
from ..model.events import Event, Role
from ..model.kinds import EventKind
from ..model.values import FrozenMap, Observed, number
from .aggregation import AsOf, Join, NarrativeBuilder, Summary, interval_reports
from .chronology import interval_of, interval_sort_key
from .geopolitics import (
    BREAKAWAY,
    CESSION,
    EXPANSION,
    MERGED_TERRITORY,
    MERGER,
    RELEASE,
    TAKEOVER,
    WAR_ARC,
    Absorptions,
    is_coup_cause,
)
from .rulekit import (
    bounded_shifts,
    by_subject,
    by_type,
    chained,
    chained_open,
    earliest,
    event_order,
    intervals_of,
    joins,
    latest,
    metric_shifts,
    overlaps,
    reaches,
    ref_attribute,
    refs_attribute,
    shifted,
    sorted_keys,
    subject,
    subject_id,
    unique_refs,
)
from .situation import NationSituation, SituationReport, WarSituation
from .stream import EventStream

BAND_CROSSED = nation_kinds.BAND_CROSSED.event_type
POPULATION_COLLAPSE = nation_kinds.POPULATION_COLLAPSE.event_type
ECONOMIC_TRAJECTORY = nation_kinds.ECONOMIC_TRAJECTORY.event_type
POLLUTION_DECLINE = nation_kinds.POLLUTION_DECLINE.event_type
EMISSIONS_NEUTRAL = nation_kinds.EMISSIONS_NEUTRAL.event_type
POLLUTION_CAP = 10.0
"""The game caps the pollution multiplier here; a fall from above it is the cap applied, not a decline."""
NUCLEAR_STRIKES_CHANGED = NUCLEAR_STRIKES_CHANGED_KIND.event_type
NUCLEAR_ARC = "nation.nuclear_arc"
NUCLEAR_ARMAMENT = nation_kinds.NUCLEAR_ARMAMENT.event_type
NUCLEAR_BUILDUP = nation_kinds.NUCLEAR_BUILDUP.event_type
NUCLEAR_DISARMAMENT = nation_kinds.NUCLEAR_DISARMAMENT.event_type
NUCLEAR_STRIKE = nation_kinds.NUCLEAR_STRIKE.event_type
NUCLEAR_WEAPONS = "numNuclearWeapons"
ARC_MIN_FRACTION = 0.5
"""A buildup gains, and a disarmament loses, at least this share of the arsenal it started from."""
TREND_WINDOW_DAYS = round(TREND_QUARTERS * MONTHS_PER_QUARTER * 365.25 / 12)

BAND_SHIFTS: Mapping[str, EventKind] = nation_kinds.BAND_SHIFTS

SHIFT_EXPLAINERS = frozenset({TAKEOVER, EXPANSION, CESSION, MERGER, RELEASE, BREAKAWAY})
"""Their metric shifts explain the affected nations' band changes."""
REST_VALUE_FILTERED = frozenset({"unrest", "cohesion"})
"""The game converges these towards a rest value; a crossing that drift alone explains is not a story."""


@dataclass(frozen=True)
class BandShiftRule:
    """``nation.<statistic>_shift``: a nation's ``statistic`` moved into another game band, and held there.

    Cohesion bands are one unit wide, so a cohesion crossing must also move two bands or cross an extreme. A report
    after ``band_hold_days`` cannot refute a crossing: a band held that long is a story even if it reverts.
    """

    statistic: str
    settings: NationMetricsSettings
    geopolitics: GeopoliticsSettings
    reads: frozenset[str] = frozenset()

    @property
    def explains(self) -> frozenset[str]:
        return band_explainers(self.statistic)

    @property
    def name(self) -> str:
        return BAND_SHIFTS[self.statistic].event_type

    @property
    def emitted_types(self) -> frozenset[str]:
        return frozenset({self.name})

    @property
    def window_days(self) -> int:
        return self.settings.band_hold_days

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        crossings = [event for event in by_type(stream, BAND_CROSSED) if event.attribute("statistic") == self.statistic]
        explainers = by_type(stream, *self.explains)
        reports = interval_reports(situations)
        following = {id(report): later for report, later in zip(situations, situations[1:], strict=False)}
        built = []
        for crossing in crossings:
            nation = subject(crossing)
            before, after = number(crossing.attribute("before")), number(crossing.attribute("after"))
            pair = reports.get(interval_of(crossing.id))
            if nation is None or before is None or after is None or pair is None:
                continue
            boundary = _boundary(self.statistic, before, after)
            if not self._standalone(crossing, before, after):
                continue
            later = following.get(id(pair[1]))
            if (
                later is not None
                and reaches(crossing, _date(later), self.settings.band_hold_days, stream)
                and not _holds(later, nation.entity_id, self.statistic, before, boundary)
            ):
                continue
            if explainer_of(crossing, nation.entity_id, explainers) is not None:
                continue
            rank = pair[1].rank(nation.entity_id, GDP)
            roles = [(Role.ACTOR, nation)]
            shifts = metric_shifts(stream, [nation.entity_id], [interval_of(crossing.id)])
            built.append(
                build.event(
                    BAND_SHIFTS[self.statistic],
                    id_parts=[nation.entity_id],
                    constituents=[crossing],
                    roles=roles,
                    join=Join.ENTITY,
                    attributes=(
                        ("statistic", self.statistic),
                        ("before", before),
                        ("after", after),
                        ("from_band", crossing.attribute("from_band")),
                        ("to_band", crossing.attribute("to_band")),
                        ("bands_crossed", crossing.attribute("bands_crossed")),
                        *(item for item in crossing.attributes if item[0] == "causes"),
                        ("gdp_rank", rank),
                        *bounded_shifts(shifts, roles, self.geopolitics.metric_shifts_max),
                    ),
                    open=later is None,
                )
            )
        return built

    def _standalone(self, crossing: Event, before: float, after: float) -> bool:
        if self.statistic not in REST_VALUE_FILTERED:
            return True
        causes = crossing.attribute("causes")
        rest = rest_value_delta(causes) if isinstance(causes, FrozenMap) else 0.0
        filtered = crossed(self.statistic, before, after - rest)
        if filtered is None or (after > before) != (after - rest > before):
            return False
        if self.statistic != "cohesion":
            return True
        move = crossed(self.statistic, before, after)
        extreme = any(
            crosses(boundary, before, after) and crosses(boundary, before, after - rest)
            for boundary in COHESION_EXTREMES
        )
        return extreme or (move is not None and min(move.bands_crossed, filtered.bands_crossed) >= 2)


def _date(report: SituationReport) -> str | None:
    return report.date if isinstance(report.date, str) else None


def _boundary(statistic: str, before: float, after: float) -> float:
    move = crossed(statistic, before, after)
    return move.boundary if move is not None else after


def _holds(report: SituationReport, nation_id: EntityId, statistic: str, before: float, boundary: float) -> bool:
    item = report.nation(nation_id)
    value = number(dict(item.statistics).get(statistic)) if item is not None else None
    return value is not None and crosses(boundary, before, value)


def band_explainers(statistic: str) -> frozenset[str]:
    """The narrative types whose events explain a crossing of ``statistic``."""
    return SHIFT_EXPLAINERS | (frozenset({WAR_ARC}) if statistic in REST_VALUE_FILTERED else frozenset())


def explainer_of(crossing: Event, nation_id: EntityId, explainers: Sequence[Event]) -> Event | None:
    """The first of ``explainers`` by ID that covers the crossing's interval with the nation in a role, if any.

    A takeover explains only a crossing its coup drove: it rests on a coup or regime change, and without the
    crossing's coup deltas the crossing would not happen.
    """
    key = interval_of(crossing.id)
    return next(
        (
            explainer
            for explainer in sorted(explainers, key=lambda item: item.id)
            if key in explainer.intervals
            and any(ref.entity_id == nation_id for _, ref in explainer.roles)
            and (explainer.event_type != TAKEOVER or _coup_drove(crossing, explainer))
        ),
        None,
    )


def _coup_drove(crossing: Event, takeover: Event) -> bool:
    """Whether ``takeover`` rests on a coup or regime change and that coup drove ``crossing``."""
    statistic = crossing.attribute("statistic")
    before, after = number(crossing.attribute("before")), number(crossing.attribute("after"))
    return (
        is_coup_cause(takeover.attribute("cause"))
        and isinstance(statistic, str)
        and before is not None
        and after is not None
        and coup_drove_crossing(statistic, before, after, crossing.attribute("causes"))
    )


@dataclass(frozen=True)
class PopulationCollapseRule:
    """``nation.population_collapse``: a nation's population fell beyond what territory explains, in one interval."""

    settings: GeopoliticsSettings
    name: str = POPULATION_COLLAPSE
    emitted_types: frozenset[str] = frozenset({POPULATION_COLLAPSE})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()
    window_days: int | None = 0

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        reports = interval_reports(situations)
        strikes = by_type(stream, NUCLEAR_STRIKES_CHANGED)
        built = []
        for drop in by_type(stream, nation_kinds.POPULATION_CHANGED.event_type):
            nation = subject(drop)
            if nation is None or drop.attribute("direction") != DROP or not stream.citable(drop):
                continue
            key = interval_of(drop.id)
            nuclear = [strike for strike in strikes if interval_of(strike.id) == key]
            nuked = refs_attribute(drop, "nuked_regions")
            pair = reports.get(key)
            roles = [(Role.ACTOR, nation)]
            shifts = metric_shifts(stream, [nation.entity_id], [key])
            built.append(
                build.event(
                    nation_kinds.POPULATION_COLLAPSE,
                    id_parts=[nation.entity_id],
                    constituents=[drop],
                    corroborating=nuclear,
                    roles=roles,
                    join=Join.ENTITY,
                    attributes=(
                        ("before", drop.attribute("before")),
                        ("after", drop.attribute("after")),
                        ("residual", drop.attribute("residual")),
                        ("relative_change", drop.attribute("relative_change")),
                        ("nuked_regions", nuked),
                        ("nuclear_strikes", bool(nuclear)),
                        ("causes", drop.attribute("causes")),
                        (
                            "gdp_rank",
                            pair[1].rank(nation.entity_id, GDP) if pair is not None else None,
                        ),
                        *bounded_shifts(shifts, roles, self.settings.metric_shifts_max),
                    ),
                    open=False,
                )
            )
        return built


@dataclass(frozen=True)
class EconomicTrajectoryRule:
    """``nation.economic_trajectory``: a nation's per-capita GDP boomed or slumped over years.

    The span starts at the quarter the first trend crosses its threshold, where the boom or slump is established;
    the date its window is measured from is ``window_start``. Either can lie before the first save
    (``before_sequence``).
    """

    name: str = ECONOMIC_TRAJECTORY
    emitted_types: frozenset[str] = frozenset({ECONOMIC_TRAJECTORY})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()
    window_days: int | None = TREND_WINDOW_DAYS

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        summarize = partial(_trajectory, interval_reports(situations))
        trends = [event for event in by_type(stream, nation_kinds.PCGDP_TREND.event_type) if stream.citable(event)]
        grouped = by_subject(trends)
        built = []
        for nation_id in sorted_keys(grouped):
            for run in _trend_runs(grouped[nation_id]):
                first, last = run[0], run[-1]
                start, end = number(first.attribute("before")), number(last.attribute("after"))
                if subject(first) is None or start is None or end is None or start == 0:
                    continue
                built.append(
                    build.summarized(
                        nation_kinds.ECONOMIC_TRAJECTORY,
                        summarize,
                        id_parts=[nation_id, first.attribute("quarter")],
                        constituents=run,
                        join=Join.ENTITY,
                    )
                )
        return built


def _trajectory(reports: Mapping[str, tuple[SituationReport, SituationReport]], as_of: AsOf) -> Summary:
    """The run's first value to its latest, ranked at its latest trend's save."""
    run = as_of.constituents
    first, last = run[0], run[-1]
    nation = _actor(first)
    start, end = number(first.attribute("before")), number(last.attribute("after"))
    pair = reports.get(interval_of(last.id))
    return Summary(
        roles=((Role.ACTOR, nation),),
        attributes=(
            ("direction", first.attribute("direction")),
            ("start_quarter", _quarter(first) - TREND_QUARTERS),
            ("window_start", first.attribute("window_start")),
            ("end_quarter", _quarter(last)),
            ("first_value", start),
            ("last_value", end),
            ("ratio", end / start if start and end is not None else None),
            ("before_sequence", any(event.attribute("before_sequence") is True for event in run)),
            ("gdp_rank", pair[1].rank(nation.entity_id, GDP) if pair is not None else None),
        ),
        open=interval_of(last.id) == as_of.interval,
    )


def _actor(event: Event) -> EntityRef:
    """The subject of a constituent the rule has already found one in."""
    nation = subject(event)
    assert nation is not None
    return nation


def _quarter(event: Event) -> int:
    value = event.attribute("quarter")
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _trend_runs(events: Sequence[Event]) -> list[list[Event]]:
    runs: list[list[Event]] = []
    for event in sorted(events, key=_quarter):
        previous = runs[-1][-1] if runs else None
        if (
            previous is not None
            and previous.attribute("direction") == event.attribute("direction")
            and _quarter(event) - _quarter(previous) <= TREND_QUARTERS
        ):
            runs[-1].append(event)
        else:
            runs.append([event])
    return runs


@dataclass(frozen=True)
class NuclearArcRule:
    """``nation.nuclear_armament`` / ``nuclear_buildup`` / ``nuclear_disarmament``: a nation's arsenal shifts, chained.

    The size of the move is the run's first ``before`` to its last ``after``; a smaller net move stays context. The
    warheads of nations it absorbed whole in the run are ``transferred``, never its own: the kind is judged on the rest,
    and a decline is told only where the arsenal fell. The warheads its own ``nation.nuclear_strike`` events detonated
    in the run are ``spent``, never dismantled. A nation's fall in the interval it was absorbed is not told.
    """

    settings: NationMetricsSettings
    name: str = NUCLEAR_ARC
    emitted_types: frozenset[str] = frozenset({NUCLEAR_ARMAMENT, NUCLEAR_BUILDUP, NUCLEAR_DISARMAMENT})
    reads: frozenset[str] = frozenset({NUCLEAR_STRIKE})
    explains: frozenset[str] = frozenset()

    @property
    def window_days(self) -> int:
        return self.settings.nuclear_window_days

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        days = self.settings.nuclear_window_days
        reports = interval_reports(situations)
        absorptions = Absorptions.of(stream, reports)
        shifts = [
            event
            for event in by_type(stream, nation_kinds.STATISTIC_SHIFTED.event_type)
            if event.attribute("statistic") == NUCLEAR_WEAPONS
            and stream.citable(event)
            and not absorptions.absorbed(subject_id(event), interval_of(event.id))
        ]
        programs = by_subject(
            event
            for event in by_type(stream, nation_kinds.NUCLEAR_PROGRAM_CHANGED.event_type)
            if event.attribute("after") is True
        )
        grouped = by_subject(shifts)
        spent = _spent(stream)
        summarize = partial(self._arsenal, stream, reports, absorptions, spent)
        built = []
        for nation_id in sorted_keys(grouped):
            for run in chained(grouped[nation_id], days, stream):
                first, last = run[0], run[-1]
                start, end = number(first.attribute("before")), number(last.attribute("after"))
                if subject(first) is None or start is None or end is None or intervals_of(run)[-1] not in reports:
                    continue
                own = end - absorptions.transferred(reports, nation_id, intervals_of(run), _warheads)
                own += _spent_by(spent, nation_id, run)
                corroborating: list[Event] = []
                if start == 0 < own:
                    kind = nation_kinds.NUCLEAR_ARMAMENT
                    low = shifted(earliest(first), -days)
                    corroborating = [
                        event for event in programs.get(nation_id, []) if overlaps(event, low, latest(last))
                    ]
                elif 0 < start < own and (
                    own - start >= self.settings.nuclear_buildup_min or own - start >= ARC_MIN_FRACTION * start
                ):
                    kind = nation_kinds.NUCLEAR_BUILDUP
                elif end < start and start - own >= ARC_MIN_FRACTION * start:
                    kind = nation_kinds.NUCLEAR_DISARMAMENT
                else:
                    continue
                built.append(
                    build.summarized(
                        kind,
                        summarize,
                        id_parts=[nation_id, *run.discriminator],
                        constituents=run,
                        corroborating=corroborating,
                        join=Join.ENTITY,
                    )
                )
        return built

    def _arsenal(
        self,
        stream: EventStream,
        reports: Mapping[str, tuple[SituationReport, SituationReport]],
        absorptions: Absorptions,
        spent: Mapping[tuple[EntityId, str], float],
        as_of: AsOf,
    ) -> Summary:
        """The run's first ``before`` to its latest ``after``, ranked at its latest shift's save."""
        run = as_of.constituents
        nation = _actor(run[0])
        transferred = absorptions.transferred(reports, nation.entity_id, intervals_of(run), _warheads)
        used = _spent_by(spent, nation.entity_id, run)
        pair = reports.get(intervals_of(run)[-1])
        report = pair[1] if pair is not None else None
        ranks: tuple[tuple[str, Observed], ...] = (
            ("gdp_rank", report.rank(nation.entity_id, GDP) if report is not None else None),
            ("strength_rank", report.rank(nation.entity_id, STRENGTH) if report is not None else None),
        )
        return Summary(
            roles=((Role.ACTOR, nation),),
            attributes=(
                ("before", number(run[0].attribute("before"))),
                ("after", number(run[-1].attribute("after"))),
                *ranks,
                *((("transferred", transferred),) if transferred else ()),
                *((("spent", used),) if used else ()),
            ),
            open=chained_open(run, self.settings.nuclear_window_days, stream, as_of.situations),
        )


def _warheads(row: NationSituation) -> Observed:
    return row.nuclear_weapons


def _spent(stream: EventStream) -> dict[tuple[EntityId, str], float]:
    """The detonations each nation launched or, where the strike names no launcher, may have launched, by nation and
    interval."""
    spent: dict[tuple[EntityId, str], float] = {}
    for strike in by_type(stream, NUCLEAR_STRIKE):
        launcher = next((ref for role, ref in strike.roles if role is Role.ACTOR), None)
        nations = (launcher,) if launcher is not None else refs_attribute(strike, "candidates")
        detonations = number(strike.attribute("detonations"))
        if detonations is None:
            continue
        for nation in nations:
            key = (nation.entity_id, strike.intervals[0])
            spent[key] = spent.get(key, 0.0) + detonations
    return spent


def _spent_by(spent: Mapping[tuple[EntityId, str], float], nation: EntityId, shifts: Sequence[Event]) -> float:
    """What ``nation``'s strikes detonated, or may have, in the intervals of its arsenal ``shifts``, at most each
    shift's fall."""
    total = 0.0
    for shift in shifts:
        values = _values(shift)
        if values is not None and values[1] < values[0]:
            total += min(spent.get((nation, interval_of(shift.id)), 0.0), values[0] - values[1])
    return total


@dataclass(frozen=True)
class _War:
    """One war as the two reports of an interval list it: its sides at each end where it is listed."""

    ref: EntityRef
    sides: tuple[tuple[frozenset[EntityId], frozenset[EntityId]], ...]
    throughout: bool

    @property
    def participants(self) -> frozenset[EntityId]:
        return frozenset().union(*(attackers | defenders for attackers, defenders in self.sides))

    def allied_throughout(self, first: EntityId, second: EntityId) -> bool:
        """Listed at both ends with ``first`` and ``second`` on one side at each."""
        return self.throughout and all(
            {first, second} <= attackers or {first, second} <= defenders for attackers, defenders in self.sides
        )


def _wars(pair: tuple[SituationReport, SituationReport]) -> list[_War]:
    """The wars listed at either end of the interval, in ID order."""
    listed: dict[EntityId, list[WarSituation]] = {}
    for report in pair:
        for war in report.wars:
            listed.setdefault(war.war.entity_id, []).append(war)
    return [
        _War(
            rows[0].war,
            tuple(
                (frozenset(_entity_ids(row.attacking_alliance)), frozenset(_entity_ids(row.defending_alliance)))
                for row in rows
            ),
            len(rows) == len(pair),
        )
        for war_id, rows in sorted(listed.items(), key=lambda item: item[0].sort_key)
    ]


def _entity_ids(value: Observed) -> set[EntityId]:
    return {item.entity_id for item in value if isinstance(item, EntityRef)} if isinstance(value, tuple) else set()


@dataclass(frozen=True)
class NuclearStrikeRule:
    """``nation.nuclear_strike``: a region's detonation count rose, one event per region and interval.

    The launcher is the one nation whose arsenal fell in the interval and that shares a war, listed at either end, with
    a nation that held the region at either end (``docs/game-data-notes/nation-metrics.md``, "Nuclear strikes"); the
    strike names every war that fits them. With several such nations it names none of them, lists them as
    ``candidates`` and names the wars of all; with none, no launcher and no war. ``defensive`` only where the
    launcher, or a nation on its side of a war listed at both ends, held the region at both ends. A nation absorbed
    in the interval lost its warheads to the absorption, not to a launch.
    """

    name: str = NUCLEAR_STRIKE
    emitted_types: frozenset[str] = frozenset({NUCLEAR_STRIKE})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()
    window_days: int | None = 0

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        reports = interval_reports(situations)
        absorptions = Absorptions.of(stream, reports)
        drops: dict[str, dict[EntityId, Event]] = {}
        for shift in by_type(stream, nation_kinds.STATISTIC_SHIFTED.event_type):
            values, nation, key = _values(shift), subject_id(shift), interval_of(shift.id)
            if (
                shift.attribute("statistic") == NUCLEAR_WEAPONS
                and values is not None
                and values[1] < values[0]
                and nation is not None
                and not absorptions.absorbed(nation, key)
            ):
                drops.setdefault(key, {})[nation] = shift
        counters: dict[str, list[Event]] = {}
        for counter in by_type(stream, NUCLEAR_STRIKES_CHANGED):
            counters.setdefault(interval_of(counter.id), []).append(counter)
        built = []
        for detonation in sorted(by_type(stream, NUCLEAR_DETONATIONS_CHANGED.event_type), key=event_order):
            values, key = _values(detonation), interval_of(detonation.id)
            pair = reports.get(key)
            region = subject(detonation)
            if values is None or values[1] <= values[0] or pair is None or region is None:
                continue
            built.append(
                self._strike(
                    stream,
                    build,
                    detonation,
                    region,
                    round(values[1] - values[0]),
                    _wars(pair),
                    drops.get(key, {}),
                    counters.get(key, []),
                )
            )
        return built

    @staticmethod
    def _strike(
        stream: EventStream,
        build: NarrativeBuilder,
        detonation: Event,
        region: EntityRef,
        detonations: int,
        wars: Sequence[_War],
        drops: Mapping[EntityId, Event],
        counters: Sequence[Event],
    ) -> Event:
        earlier, later = ref_attribute(detonation, "nation_before"), ref_attribute(detonation, "nation_after")
        holders = {ref.entity_id for ref in (earlier, later) if ref is not None}
        fitting = {
            nation: [war for war in wars if nation in war.participants and holders & war.participants]
            for nation in sorted(drops, key=lambda nation: nation.sort_key)
        }
        candidates = {nation: found for nation, found in fitting.items() if found}
        launcher = next(iter(candidates)) if len(candidates) == 1 else None
        named = unique_refs(war.ref for found in candidates.values() for war in found)
        held = earlier if earlier is not None and later is not None and earlier.entity_id == later.entity_id else None
        defensive = (
            launcher is not None
            and held is not None
            and (held.entity_id == launcher or any(war.allied_throughout(launcher, held.entity_id) for war in wars))
        )
        shift = drops[launcher] if launcher is not None else None
        actor = subject(shift) if shift is not None else None
        target = later if later is not None else earlier
        return build.event(
            nation_kinds.NUCLEAR_STRIKE,
            id_parts=[region.entity_id],
            constituents=[detonation, *((shift,) if shift is not None and stream.citable(shift) else ())],
            roles=[
                *(((Role.ACTOR, actor),) if actor is not None else ()),
                *(((Role.TARGET, target),) if target is not None else ()),
                (Role.LOCATION, region),
            ],
            join=Join.HEURISTIC if named else Join.ENTITY,
            attributes=(
                ("detonations", detonations),
                ("wars", named),
                *(
                    (("candidates", tuple(drops[nation].entities[0] for nation in candidates)),)
                    if len(candidates) > 1
                    else ()
                ),
                *((("defensive", True),) if defensive else ()),
            ),
            open=False,
            corroborating=counters,
        )


def _territory_intervals(stream: EventStream) -> dict[EntityId, set[str]]:
    """The intervals in which each nation gained or lost regions."""
    changed: dict[EntityId, set[str]] = {}
    for event in by_type(stream, *MERGED_TERRITORY):
        nation = subject_id(event)
        if nation is not None:
            changed.setdefault(nation, set()).add(interval_of(event.id))
    return changed


def _moves(stream: EventStream) -> dict[EntityId, list[Event]]:
    """Each nation's sustainability moves, in date order."""
    moves = [event for event in by_type(stream, nation_kinds.SUSTAINABILITY_MOVED.event_type) if stream.citable(event)]
    return {nation: sorted(events, key=event_order) for nation, events in by_subject(moves).items()}


def _values(event: Event) -> tuple[float, float] | None:
    before, after = number(event.attribute("before")), number(event.attribute("after"))
    return None if before is None or after is None else (before, after)


@dataclass(frozen=True)
class PollutionDeclineRule:
    """``nation.pollution_decline``: a nation's pollution multiplier fell over consecutive intervals.

    Each fall continues from where the previous one ended; an interval in which the nation gained or lost regions
    neither counts nor is crossed.
    """

    settings: NationMetricsSettings
    name: str = POLLUTION_DECLINE
    emitted_types: frozenset[str] = frozenset({POLLUTION_DECLINE})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()

    @property
    def window_days(self) -> int:
        return self.settings.pollution_window_days

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        changed = _territory_intervals(stream)
        summarize = partial(self._decline, stream, interval_reports(situations))
        built = []
        grouped = _moves(stream)
        for nation_id in sorted_keys(grouped):
            moves, territory = grouped[nation_id], changed.get(nation_id, set())
            for run in self._runs(moves, territory, stream):
                first, last = _values(run[0]), _values(run[-1])
                if first is None or last is None or first[0] - last[1] < self.settings.pollution_decline_min:
                    continue
                built.append(
                    build.summarized(
                        nation_kinds.POLLUTION_DECLINE,
                        summarize,
                        id_parts=[nation_id],
                        constituents=run,
                        join=Join.ENTITY,
                    )
                )
        return built

    def _runs(self, moves: Sequence[Event], territory: set[str], stream: EventStream) -> list[list[Event]]:
        runs: list[list[Event]] = []
        for event in moves:
            values = _values(event)
            if values is None or not values[1] < values[0] <= POLLUTION_CAP or interval_of(event.id) in territory:
                continue
            previous = runs[-1][-1] if runs else None
            if previous is not None and self._continues(previous, event, values[0], territory, stream):
                runs[-1].append(event)
            else:
                runs.append([event])
        return runs

    def _continues(
        self, previous: Event, event: Event, before: float, territory: set[str], stream: EventStream
    ) -> bool:
        """Whether the value held from ``previous`` to ``event``, soon enough and with the regions unchanged."""
        held = _values(previous)
        low, high = interval_sort_key(interval_of(previous.id)), interval_sort_key(interval_of(event.id))
        return (
            held is not None
            and held[1] == before
            and joins(previous, event, self.settings.pollution_window_days, stream)
            and not any(low < interval_sort_key(key) < high for key in territory)
        )

    def _decline(
        self, stream: EventStream, reports: Mapping[str, tuple[SituationReport, SituationReport]], as_of: AsOf
    ) -> Summary:
        """The run's first ``before`` to its latest ``after``, ranked at its latest fall's save."""
        run = as_of.constituents
        nation = _actor(run[0])
        pair = reports.get(interval_of(run[-1].id))
        return Summary(
            roles=((Role.ACTOR, nation),),
            attributes=(
                ("first_value", number(run[0].attribute("before"))),
                ("last_value", number(run[-1].attribute("after"))),
                ("gdp_rank", pair[1].rank(nation.entity_id, GDP) if pair is not None else None),
            ),
            open=chained_open(run, self.settings.pollution_window_days, stream, as_of.situations),
        )


@dataclass(frozen=True)
class EmissionsNeutralRule:
    """``nation.emissions_neutral``: a nation's pollution multiplier reached 0, so it can now clean the atmosphere.

    Reaching 0 while gaining or losing regions does not count, nor does a return to 0 after the nation last left it
    while gaining or losing regions.
    """

    name: str = EMISSIONS_NEUTRAL
    emitted_types: frozenset[str] = frozenset({EMISSIONS_NEUTRAL})
    reads: frozenset[str] = frozenset()
    explains: frozenset[str] = frozenset()
    window_days: int | None = 0

    def apply(self, stream: EventStream, situations: Sequence[SituationReport], build: NarrativeBuilder) -> list[Event]:
        changed = _territory_intervals(stream)
        reports = interval_reports(situations)
        built = []
        grouped = _moves(stream)
        for nation_id in sorted_keys(grouped):
            moves, territory = grouped[nation_id], changed.get(nation_id, set())
            left_with_regions = False
            for move in moves:
                values, nation, key = _values(move), subject(move), interval_of(move.id)
                if values is None or nation is None:
                    continue
                before, after = values
                if before == 0 < after:
                    left_with_regions = key in territory
                    continue
                if not after == 0 < before:
                    continue
                if key not in territory and not left_with_regions:
                    pair = reports.get(key)
                    built.append(
                        build.event(
                            nation_kinds.EMISSIONS_NEUTRAL,
                            id_parts=[nation_id],
                            constituents=[move],
                            roles=[(Role.ACTOR, nation)],
                            join=Join.ENTITY,
                            attributes=(
                                ("before", before),
                                ("gdp_rank", pair[1].rank(nation_id, GDP) if pair is not None else None),
                            ),
                            open=False,
                        )
                    )
                left_with_regions = False
        return built


NationMetricRule = (
    BandShiftRule
    | PopulationCollapseRule
    | EconomicTrajectoryRule
    | NuclearArcRule
    | NuclearStrikeRule
    | PollutionDeclineRule
    | EmissionsNeutralRule
)


def nation_metric_rules(settings: NarrativeSettings) -> tuple[NationMetricRule, ...]:
    return (
        *(BandShiftRule(statistic, settings.nation_metrics, settings.geopolitics) for statistic in BANDS),
        PopulationCollapseRule(settings.geopolitics),
        EconomicTrajectoryRule(),
        NuclearArcRule(settings.nation_metrics),
        NuclearStrikeRule(),
        PollutionDeclineRule(settings.nation_metrics),
        EmissionsNeutralRule(),
    )
