"""What a calibration view declares about itself, and the shared object its builder reads. ``views.py`` walks the
declarations in one ordered table. The shared object computes the replays, placed rows, tiers, must-tell match and
placements on first use, so a view pays only for what it reads."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import cached_property
from typing import Any, Generic, TypeVar

from tinarrative.benchmarking.calibration.counting import (
    CampaignPeriods,
    Counted,
    ViewError,
    campaign_periods,
    count_campaign,
    narrative_rows,
    row_tiers,
)
from tinarrative.benchmarking.calibration.crowding import Placement
from tinarrative.benchmarking.calibration.must_tell import MustTellInputs, MustTellReading, must_tell_reading
from tinarrative.benchmarking.calibration.periods import SpanSettings
from tinarrative.benchmarking.calibration.replay import CalibrationTable, Replay
from tinarrative.benchmarking.calibration.state import CalibrationState, default_state, tries_no_lever
from tinarrative.benchmarking.calibration.table import Index, Tables
from tinarrative.benchmarking.calibration.themes import Theme, ThemeFile

NationSaves = Mapping[str, Sequence[Mapping[str, Any]]]
"""Per campaign, its saves' ``nation_fields`` entries (``table.nation_field_saves``)."""

Tiers = tuple[list[tuple[str, str] | None], list[tuple[str, str] | None]]
"""A campaign's row tiers at the replayed state, then at the code's, in table order."""


@dataclass(frozen=True)
class Traits:
    """What a view does with periods, atomic rows and event types; the request checks the flags against these."""

    per_period: bool = False
    """Counts events per period: ``--in-period`` filters it."""
    atomic: bool = False
    """Lists the atomic and reconstructed rows when asked (``--include-atomic``)."""
    untyped: bool = False
    """Reads every event type: a type filter (``--type``, ``--theme``) is refused with it."""


@dataclass(frozen=True)
class Given:
    """The view flags of a request, parsed, from which each chosen view builds its own options."""

    themes: Sequence[Theme] = ()
    names: Sequence[str] = ()
    concerns: Sequence[str] = ()
    entry: str | None = None
    tiers: Sequence[str] = ("top-level",)
    field: str | None = None
    text: Sequence[str] = ()
    group: bool = False
    include_non_standard: bool = False
    one_line: bool = False

    def flags(self) -> tuple[str, ...]:
        """The view flags given a value other than their default, in the order their ownership is checked."""
        given = {
            "--text": bool(self.text),
            "--one-line": self.one_line,
            "--group": self.group,
            "--name": bool(self.names),
            "--field": self.field is not None,
            "--concern": bool(self.concerns),
            "--tier": tuple(self.tiers) != ("top-level",),
            "--entry": self.entry is not None,
            "--include-non-standard": self.include_non_standard,
        }
        return tuple(flag for flag, on in given.items() if on)


class Sources:
    """What views read from outside the calibration table, each loaded on first use: the must-tell lists, the saves'
    nation values (``table.read_nation_fields``), each campaign's non-standard marks and the themes file. A source
    left out is a ``ViewError`` for a view that reads it, but for the marks, which default to none."""

    def __init__(
        self,
        *,
        must_tell: Callable[[], MustTellInputs] | None = None,
        nations: Callable[[], NationSaves] | None = None,
        non_standard: Callable[[], Mapping[str, Sequence[str]]] | None = None,
        themes: Callable[[], ThemeFile] | None = None,
    ) -> None:
        self._must_tell = must_tell
        self._nations = nations
        self._non_standard = non_standard
        self._themes = themes

    @cached_property
    def must_tell(self) -> MustTellInputs:
        """The must-tell lists and what the must-tell match reads besides the table."""
        if self._must_tell is None:
            raise ViewError("no must-tell lists to read")
        return self._must_tell()

    @cached_property
    def nations(self) -> NationSaves:
        """Per campaign, its saves' nation values."""
        if self._nations is None:
            raise ViewError("no saves' nation values to read")
        return self._nations()

    @cached_property
    def non_standard(self) -> Mapping[str, Sequence[str]]:
        """Each campaign's non-standard marks from its profile."""
        return {} if self._non_standard is None else self._non_standard()

    @cached_property
    def themes(self) -> ThemeFile:
        """The themes file."""
        if self._themes is None:
            raise ViewError("no themes file to read")
        return self._themes()


@dataclass(frozen=True)
class Printing:
    """What a view's text renderer reads besides its own part of the document."""

    code_state: bool
    periods: Sequence[str]
    one_line: bool = False


class Shared:
    """What several views read at one replayed state, each part computed on first use. ``chosen`` are the period keys
    the per-period views keep; ``sources`` is what views read besides the table."""

    def __init__(
        self,
        index: Index,
        tables: Tables,
        drafts: Tables | None,
        state: CalibrationState,
        *,
        period: str | None,
        settings: SpanSettings | None,
        chosen: frozenset[str],
        sources: Sources,
    ) -> None:
        self.index = index
        self.tables = tables
        self.drafts = drafts
        self.state = state
        self.period = period
        self.settings = settings
        self.chosen = chosen
        self.sources = sources
        self._table = CalibrationTable(index, tables, drafts or {})

    @cached_property
    def tried(self) -> CalibrationState:
        """The replayed state over every type, its focus dropped."""
        return replace(self.state, types=(), focus=None)

    @cached_property
    def code(self) -> CalibrationState:
        """The code's state on the same campaigns, listing atomic rows as the tried state does."""
        return replace(default_state(self.index), campaigns=self.state.campaigns, atomic=self.state.atomic)

    @cached_property
    def code_state(self) -> bool:
        """Whether the tried state is the code's."""
        return tries_no_lever(self.tried, self.index)

    @cached_property
    def result(self) -> Replay:
        """The replay at the tried state."""
        return self._table.replay(self.tried)

    @cached_property
    def baseline(self) -> Replay:
        """The replay at the code's state; the tried replay itself when the two states are one."""
        return self.result if self.code_state else self._table.replay(self.code)

    @cached_property
    def types(self) -> frozenset[str]:
        """The event types the state filters to; empty for every type."""
        return frozenset(self.state.types)

    @cached_property
    def counted(self) -> dict[str, tuple[Counted, CampaignPeriods]]:
        """Each enabled campaign's rows placed in its periods, every tier."""
        return {
            name: count_campaign(
                self.index,
                self.tables[name],
                self.result,
                self.baseline,
                name,
                campaign_periods(self.tables[name], self.period, self.settings),
            )
            for name in self.state.campaigns
        }

    @cached_property
    def listing(self) -> dict[str, tuple[Counted, CampaignPeriods]]:
        """``counted`` with the narrative rows only, unless the state asks for the atomic rows."""
        if self.state.atomic:
            return self.counted
        return {name: (narrative_rows(rows), found) for name, (rows, found) in self.counted.items()}

    @cached_property
    def tiers(self) -> dict[str, Tiers]:
        """Each enabled campaign's row tiers at the replayed state and at the code's."""
        return {
            name: (
                row_tiers(self.index, self.tables[name], self.result["campaigns"][name]),
                row_tiers(self.index, self.tables[name], self.baseline["campaigns"][name]),
            )
            for name in self.state.campaigns
        }

    @property
    def must_tell(self) -> MustTellInputs:
        """The must-tell lists and what the must-tell match reads besides the table."""
        return self.sources.must_tell

    @cached_property
    def reading(self) -> MustTellReading:
        """The must-tell match at the replayed state against the code's, and the blind spots."""
        return must_tell_reading(
            self.index, self.tables, self.result, self.baseline, self.state.campaigns, self.must_tell, self.tiers
        )

    @cached_property
    def placements(self) -> dict[str, Placement]:
        """Each enabled campaign's events by period, for the crowding and narrative views."""
        return {
            name: Placement(
                periods={item.id: item.period for item in rows},
                keys=found.keys,
                replayed={item.id: item.replayed for item in rows},
            )
            for name, (rows, found) in self.counted.items()
        }


Options = TypeVar("Options")


def no_options(given: Given) -> None:
    """The options of a view that owns none."""


@dataclass(frozen=True)
class Declaration(Generic[Options]):
    """A view: its ``--view`` name, the flags it owns, its traits, how it builds its options from what was given and
    checks what it requires, how it is built at a shared state, and how its part of the document prints as text."""

    name: str
    traits: Traits
    options: Callable[[Given], Options]
    build: Callable[[Shared, Options], dict[str, Any]]
    render: Callable[[Mapping[str, Any], Printing], list[str]]
    owns: tuple[str, ...] = ()
