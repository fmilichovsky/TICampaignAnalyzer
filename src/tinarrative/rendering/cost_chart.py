"""Cost charts: a self-contained HTML page of where a campaign's request tokens go (ADR-0026).

Python lays out every mark. The page's script only shows the tooltip of the column under the pointer or the
keyboard focus; the legend highlight is CSS, and every mark carries a native title for viewers without scripts.
"""

from __future__ import annotations

import html
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Final

PART_LABELS: Final = {
    "prompt": "prompt",
    "recalled_digest": "recalled digest",
    "situation_reports": "situation reports",
    "told_here_self_contained": "told here, self-contained",
    "told_here_ends_later": "told here, ends later",
    "told_here_began_before": "told here, began before",
    "told_earlier": "told earlier",
    "atomic_stream": "atomic stream",
}
"""The name each part of a request cost is shown under."""

PART_COLOURS: Final = {
    "prompt": ("#6b7785", "#a3adb8"),
    "recalled_digest": ("#a4adb7", "#5d6876"),
    "situation_reports": ("#1baf7a", "#199e70"),
    "told_here_self_contained": ("#86b6ef", "#184f95"),
    "told_here_ends_later": ("#2a78d6", "#3987e5"),
    "told_here_began_before": ("#104281", "#9ec5f4"),
    "told_earlier": ("#eb6834", "#d95926"),
    "atomic_stream": ("#6250d6", "#9085e9"),
}
"""Light and dark fill of each part. Fixed overhead is neutral, the three parts told here are one blue in three
steps, and the cost re-sent for earlier developments is the one warm accent."""

WIDTH: Final = 960
"""The width a full-width chart is laid out for; the page scales it as a whole."""
PAIR_WIDTH: Final = 480
"""The width each of two charts side by side is laid out for."""
REACH: Final = 1.5
"""How far above the largest bar the axis may reach to show the next budget."""
_PLOT_HEIGHT = 300
_TOP = 22
_LEFT = 52
_RIGHT = 84
_AXIS_BAND = 34
_BAR_MAX = 24
_GAP = 2
_RADIUS = 4
_LANE = 64
"""The height of the difference lane under a chart that has a base."""
_LANE_GAP = 26
LABEL_WIDTH: Final = 56
"""The room an x-axis label needs; labels are skipped so that each has it."""


@dataclass(frozen=True)
class Column:
    """One bar: an interval or a planned chapter."""

    label: str
    """Under the bar on the x-axis."""
    heading: str
    """The tooltip's first line and the start of every native title."""
    notes: tuple[str, ...]
    parts: Mapping[str, int]
    base_total: int | None = None
    headroom: int | None = None
    """The budget a chapter is planned within, for the tooltip's headroom line."""

    @property
    def total(self) -> int:
        return sum(self.parts.values())


@dataclass(frozen=True)
class Budget:
    tokens: int
    label: str


@dataclass(frozen=True)
class Chart:
    title: str
    description: str
    """The chart's accessible name: what it shows, in one sentence."""
    parts: tuple[str, ...]
    """Bottom of a bar upward."""
    columns: tuple[Column, ...]
    budgets: tuple[Budget, ...] = ()


@dataclass(frozen=True)
class Section:
    heading: str | None
    charts: tuple[Chart, ...]
    missing: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    side_by_side: bool = False


@dataclass(frozen=True)
class Page:
    title: str
    subtitle: str
    sections: tuple[Section, ...]
    keys: tuple[str, ...] = field(default=())
    """Short facts for the header bar, such as the budget."""
    links: tuple[tuple[str, str], ...] = field(default=())
    """``(text, address)`` links for the header bar, such as the CI run."""


def kilo(tokens: int) -> str:
    return f"{tokens / 1000:.1f}k"


def tick(tokens: float) -> str:
    """A budget or an axis value in thousands of tokens, such as ``200k``."""
    return "0" if tokens == 0 else f"{tokens / 1000:g}k"


def _day(value: str) -> str:
    return value[:10]


def interval_columns(
    costs: Sequence[Mapping[str, Any]], base: Sequence[Mapping[str, Any]] | None = None
) -> tuple[Column, ...]:
    """One column per entry of ``costs.json``'s ``intervals``; ``base`` adds the base's total by interval key."""
    base_totals = {entry["key"]: int(entry["total"]) for entry in base or ()}
    columns = []
    for entry in costs:
        days = (datetime.fromisoformat(entry["date"]) - datetime.fromisoformat(entry["not_before"])).days
        columns.append(
            Column(
                label=entry["date"][:7],
                heading=f"Closes {_day(entry['date'])}",
                notes=(f"{days} days since the previous save",),
                parts={part: int(tokens) for part, tokens in entry["parts"].items()},
                base_total=base_totals.get(entry["key"]),
            )
        )
    return tuple(columns)


def chapter_columns(chapters: Sequence[Mapping[str, Any]], budget: int | None) -> tuple[Column, ...]:
    """One column per planned chapter: ``index``, ``covers`` (``from``, ``to``), ``intervals`` and ``parts``."""
    return tuple(
        Column(
            label=str(chapter["index"]),
            heading=f"Chapter {chapter['index']}",
            notes=(
                f"{_day(chapter['covers']['from'])} to {_day(chapter['covers']['to'])}",
                f"{chapter['intervals']} interval{'' if chapter['intervals'] == 1 else 's'}",
            ),
            parts={part: int(tokens) for part, tokens in chapter["parts"].items()},
            headroom=budget,
        )
        for chapter in chapters
    )


def run_page(
    subtitle: str,
    costs: Sequence[Mapping[str, Any]],
    interval_parts: Sequence[str],
    chapters: Sequence[Mapping[str, Any]] | None,
    chapter_parts: Sequence[str],
    budget: int,
    note: str | None = None,
) -> str:
    """The cost chart of one narration: its interval costs and, when it has a plan, its planned chapters, both
    against the run's input budget. ``note`` says why there are no chapters."""
    line = (Budget(budget, f"{tick(budget)} budget"),)
    charts = [
        Section(
            None,
            (
                Chart(
                    "Minimum interval costs",
                    "Each interval's smallest possible request, in estimated tokens, split into its parts.",
                    tuple(interval_parts),
                    interval_columns(costs),
                    line,
                ),
            ),
            notes=() if note is None else (note,),
        )
    ]
    if chapters:
        charts.append(
            Section(
                None,
                (
                    Chart(
                        "Planned chapters",
                        "Each planned chapter's request, in estimated tokens, split into its parts.",
                        tuple(chapter_parts),
                        chapter_columns(chapters, budget),
                        line,
                    ),
                ),
            )
        )
    return render(Page("Request costs", subtitle, tuple(charts), keys=(f"Budget {tick(budget)}",)))


# Layout


def _nice_step(span: float) -> float:
    raw = span / 5
    magnitude = 10.0 ** math.floor(math.log10(raw))
    return next(m * magnitude for m in (1.0, 2.0, 2.5, 5.0, 10.0) if m * magnitude >= raw)


@dataclass(frozen=True)
class _Scale:
    top: float
    ticks: tuple[float, ...]
    shown: tuple[Budget, ...]
    off_scale: tuple[Budget, ...]

    def y(self, tokens: float) -> float:
        return _TOP + _PLOT_HEIGHT * (1 - tokens / self.top)


def _largest(chart: Chart) -> int:
    return max(column.total for column in chart.columns)


def _based(chart: Chart) -> bool:
    return any(column.base_total is not None for column in chart.columns)


def _scale(chart: Chart, largest: int | None = None) -> _Scale:
    """The y-scale of ``chart``; ``largest`` lays it out for a larger value, so that charts can share a scale."""
    largest = max(_largest(chart), largest or 0)
    above = sorted(budget.tokens for budget in chart.budgets if largest <= budget.tokens <= largest * REACH)
    reach = max(above[0] if above else largest, 1)
    step = _nice_step(reach * 1.04)
    top = math.ceil(reach * 1.04 / step) * step
    shown = tuple(budget for budget in chart.budgets if budget.tokens <= top)
    off = tuple(budget for budget in chart.budgets if budget.tokens > top)
    return _Scale(top, tuple(step * i for i in range(int(round(top / step)) + 1)), shown, off)


def _attr(value: object) -> str:
    return html.escape(str(value), quote=True)


def _number(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".")


def _top_path(x: float, y: float, width: float, height: float) -> str:
    r = min(_RADIUS, height, width / 2)
    return (
        f"M{_number(x)} {_number(y + height)}V{_number(y + r)}"
        f"Q{_number(x)} {_number(y)} {_number(x + r)} {_number(y)}"
        f"H{_number(x + width - r)}Q{_number(x + width)} {_number(y)} {_number(x + width)} {_number(y + r)}"
        f"V{_number(y + height)}Z"
    )


def _tooltip(chart: Chart, column: Column) -> dict[str, Any]:
    rows = [
        {"part": part, "label": PART_LABELS[part], "value": kilo(column.parts[part])}
        for part in reversed(chart.parts)
        if column.parts.get(part, 0) > 0
    ]
    footer = [{"label": "total", "value": kilo(column.total)}]
    if column.base_total is not None:
        difference = column.total - column.base_total
        footer.append({"label": "base total", "value": kilo(column.base_total)})
        footer.append({"label": "difference", "value": ("+" if difference > 0 else "") + kilo(difference)})
    if column.headroom is not None:
        spare = column.headroom - column.total
        footer.append(
            {
                "label": f"{'under' if spare >= 0 else 'over'} {tick(column.headroom)}",
                "value": kilo(abs(spare)),
            }
        )
    return {"heading": column.heading, "notes": list(column.notes), "rows": rows, "footer": footer}


def _svg(chart: Chart, scale: _Scale, width: int) -> list[str]:
    count = len(chart.columns)
    plot_width = width - _LEFT - _RIGHT
    band = plot_width / count
    bar = max(2.0, min(_BAR_MAX, band * 0.72))
    lane = _Lane.of(chart) if _based(chart) else None
    height = _TOP + _PLOT_HEIGHT + _AXIS_BAND + (_LANE_GAP + _LANE if lane else 0)
    baseline = scale.y(0)
    hit_height = height - _TOP - (_AXIS_BAND if lane is None else 0)
    lines = [
        f'<svg class="plot" viewBox="0 0 {width} {height}" role="img" aria-label="{_attr(chart.description)}">',
        f"<title>{html.escape(chart.title)}</title>",
        '<g class="grid">',
    ]
    for value in scale.ticks:
        y = _number(scale.y(value))
        lines.append(f'<line x1="{_LEFT}" x2="{width - _RIGHT}" y1="{y}" y2="{y}"/>')
        lines.append(f'<text class="axis" x="{_LEFT - 8}" y="{y}" dy="0.32em" text-anchor="end">{tick(value)}</text>')
    lines.append("</g>")
    every = max(1, math.ceil(LABEL_WIDTH / band))
    lines.append('<g class="columns">')
    for index, column in enumerate(chart.columns):
        left = _LEFT + band * index
        x = left + (band - bar) / 2
        lines.append(f'<g class="column" data-index="{index}">')
        lines.append(
            f'<rect class="hit" x="{_number(left)}" y="{_TOP}" width="{_number(band)}" height="{_number(hit_height)}">'
            f"<title>{html.escape(column.heading)} · total {kilo(column.total)}</title></rect>"
        )
        if lane is not None and column.base_total is not None and column.total != column.base_total:
            difference = column.total - column.base_total
            y_top, y_bottom = sorted((lane.y(difference), lane.y(0)))
            lines.append(
                f'<rect class="delta" x="{_number(x)}" y="{_number(y_top)}" width="{_number(bar)}"'
                f' height="{_number(max(y_bottom - y_top, 1))}" rx="1">'
                f"<title>{html.escape(column.heading)} · head − base {_signed(difference)}</title></rect>"
            )
        present = [part for part in chart.parts if column.parts.get(part, 0) > 0]
        bottom = 0
        for position, part in enumerate(present):
            tokens = column.parts[part]
            y_top = scale.y(bottom + tokens)
            y_bottom = scale.y(bottom)
            bottom += tokens
            last = position == len(present) - 1
            segment = y_bottom - y_top - (0 if last else _GAP)
            if segment <= 0:
                continue
            title = f"<title>{html.escape(column.heading)} · {PART_LABELS[part]} · {kilo(tokens)}</title>"
            if last:
                lines.append(
                    f'<path class="seg" data-part="{part}" d="{_top_path(x, y_top, bar, segment)}">{title}</path>'
                )
            else:
                lines.append(
                    f'<rect class="seg" data-part="{part}" x="{_number(x)}" y="{_number(y_top + _GAP)}"'
                    f' width="{_number(bar)}" height="{_number(segment)}">{title}</rect>'
                )
        if index % every == 0:
            lines.append(
                f'<text class="axis" x="{_number(left + band / 2)}" y="{_number(baseline + 18)}"'
                f' text-anchor="middle">{html.escape(column.label)}</text>'
            )
        lines.append("</g>")
    lines.append("</g>")
    lines.append(
        f'<line class="baseline" x1="{_LEFT}" x2="{width - _RIGHT}" y1="{_number(baseline)}" y2="{_number(baseline)}"/>'
    )
    for budget in scale.shown:
        y = _number(scale.y(budget.tokens))
        lines.append(f'<line class="budget" x1="{_LEFT}" x2="{width - _RIGHT + 4}" y1="{y}" y2="{y}"/>')
        lines.append(
            f'<text class="budget-label" x="{width - _RIGHT + 8}" y="{y}" dy="0.32em">'
            f"{html.escape(budget.label)}</text>"
        )
    if lane is not None:
        lines += lane.frame(width)
    lines.append("</svg>")
    return lines


def _signed(tokens: int) -> str:
    return ("+" if tokens > 0 else "") + kilo(tokens)


@dataclass(frozen=True)
class _Lane:
    """The difference lane under a chart with a base: each column's head total minus its base total, above or below
    a zero line, on its own scale reaching ``reach`` either way."""

    reach: float
    """Zero when no column differs from its base."""

    @staticmethod
    def of(chart: Chart) -> _Lane:
        largest = max(
            (abs(column.total - column.base_total) for column in chart.columns if column.base_total is not None),
            default=0,
        )
        return _Lane(_nice_step(largest * 5) if largest else 0.0)

    @property
    def zero(self) -> float:
        return _TOP + _PLOT_HEIGHT + _AXIS_BAND + _LANE_GAP + _LANE / 2

    def y(self, tokens: float) -> float:
        return self.zero - (tokens / self.reach * _LANE / 2 if self.reach else 0)

    def frame(self, width: int) -> list[str]:
        """The lane's title, scale and zero line; a lane without differences says so."""
        right = width - _RIGHT
        zero = _number(self.zero)
        lines = [
            f'<text class="lane-title" x="{_LEFT}" y="{_number(self.zero - _LANE / 2 - 10)}">Head − base</text>',
            f'<text class="axis" x="{_LEFT - 8}" y="{zero}" dy="0.32em" text-anchor="end">0</text>',
        ]
        if self.reach:
            for value in (self.reach, -self.reach):
                y = _number(self.y(value))
                label = ("+" if value > 0 else "−") + tick(abs(value))
                lines.append(f'<line class="lane-grid" x1="{_LEFT}" x2="{right}" y1="{y}" y2="{y}"/>')
                lines.append(f'<text class="axis" x="{_LEFT - 8}" y="{y}" dy="0.32em" text-anchor="end">{label}</text>')
        else:
            lines.append(
                f'<text class="lane-note" x="{_number((_LEFT + right) / 2)}" y="{_number(self.zero - 8)}"'
                ' text-anchor="middle">No change in any interval</text>'
            )
        lines.append(f'<line class="lane-zero" x1="{_LEFT}" x2="{right}" y1="{zero}" y2="{zero}"/>')
        return lines


def _legend(chart: Chart) -> list[str]:
    items = [
        f'<li class="key" data-part="{part}" tabindex="0"><span class="swatch"></span>{PART_LABELS[part]}</li>'
        for part in reversed(chart.parts)
    ]
    if chart.budgets:
        items.append('<li class="key key-line"><span class="line-key budget-key"></span>budget</li>')
    return ['<ul class="legend" aria-label="Parts, top of a bar first">', *items, "</ul>"]


def _table(chart: Chart) -> list[str]:
    base = any(column.base_total is not None for column in chart.columns)
    head = "".join(f"<th>{PART_LABELS[part]}</th>" for part in chart.parts)
    rows = []
    for column in chart.columns:
        cells = "".join(f"<td>{column.parts.get(part, 0):,}</td>" for part in chart.parts)
        base_cell = f"<td>{'' if column.base_total is None else f'{column.base_total:,}'}</td>" if base else ""
        rows.append(f"<tr><th>{html.escape(column.heading)}</th>{cells}<td>{column.total:,}</td>{base_cell}</tr>")
    return [
        '<details class="values"><summary>Values in tokens</summary><div class="table-wrap"><table>',
        f"<thead><tr><th></th>{head}<th>total</th>{'<th>base total</th>' if base else ''}</tr></thead>",
        "<tbody>",
        *rows,
        "</tbody></table></div></details>",
    ]


def _chart(chart: Chart, ident: str, width: int, largest: int | None = None) -> list[str]:
    scale = _scale(chart, largest)
    tips = [_tooltip(chart, column) for column in chart.columns]
    notes = (
        [f'<p class="note">Off scale: {", ".join(html.escape(budget.label) for budget in scale.off_scale)}.</p>']
        if scale.off_scale
        else []
    )
    return [
        f'<figure class="chart" id="{ident}">',
        f"<figcaption>{html.escape(chart.title)}</figcaption>",
        *_legend(chart),
        '<div class="frame" tabindex="0" aria-describedby="' + ident + '-help">',
        *_svg(chart, scale, width),
        '<div class="tip" hidden></div>',
        "</div>",
        f'<p class="visually-hidden" id="{ident}-help">Arrow keys move between bars.</p>',
        *notes,
        *_table(chart),
        f'<script type="application/json" class="tips">{_json(tips)}</script>',
        "</figure>",
    ]


def _json(value: Any) -> str:
    """Escapes ``<`` so no label can close or open an element inside the script that holds it."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def render(page: Page) -> str:
    """The whole page: same input, same bytes."""
    body = []
    for number, section in enumerate(page.sections, start=1):
        body.append('<section class="section">')
        if section.heading:
            body.append(f'<h2 class="section-title">{html.escape(section.heading)}</h2>')
        if section.charts:
            body.append(f'<div class="charts{" pair" if section.side_by_side else ""}">')
            # Charts side by side are compared, so they share one y-scale.
            shared = max(_largest(chart) for chart in section.charts) if section.side_by_side else None
            for position, chart in enumerate(section.charts, start=1):
                ident = f"chart-{number}-{position}"
                body.extend(_chart(chart, ident, PAIR_WIDTH if section.side_by_side else WIDTH, shared))
            body.append("</div>")
        body.extend(f'<p class="note">{html.escape(note)}</p>' for note in section.notes)
        if section.missing:
            body.append(f'<p class="note">Missing: {html.escape(", ".join(section.missing))}.</p>')
        body.append("</section>")
    keys = "".join(f'<span class="bar-key">{html.escape(key)}</span>' for key in page.keys)
    keys += "".join(f'<a class="bar-key" href="{_attr(href)}">{html.escape(text)}</a>' for text, href in page.links)
    return "\n".join(
        [
            "<!doctype html>",
            '<html lang="en">',
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            '<meta name="color-scheme" content="light dark">',
            f"<title>{html.escape(page.title)}</title>",
            f"<style>{_STYLE}{_part_style()}</style>",
            "</head>",
            "<body>",
            f'<header class="bar"><h1 class="bar-title">{html.escape(page.title)}</h1>'
            f'<span class="bar-sub">{html.escape(page.subtitle)}</span><span class="bar-spacer"></span>{keys}</header>',
            "<main>",
            *body,
            "</main>",
            f"<script>{_SCRIPT}</script>",
            "</body>",
            "</html>",
            "",
        ]
    )


def _part_style() -> str:
    light = "".join(f"--p-{part}:{colours[0]};" for part, colours in PART_COLOURS.items())
    dark = "".join(f"--p-{part}:{colours[1]};" for part, colours in PART_COLOURS.items())
    fills = "".join(
        f'.seg[data-part="{part}"],.key[data-part="{part}"] .swatch,.row[data-part="{part}"] .line-key'
        f"{{--fill:var(--p-{part})}}"
        for part in PART_COLOURS
    )
    focus = ",".join(
        f'.chart:has(.key[data-part="{part}"]:is(:hover,:focus-visible)) .seg:not([data-part="{part}"])'
        for part in PART_COLOURS
    )
    return (
        f":root{{{light}}}"
        f"@media (prefers-color-scheme: dark){{:root:not([data-theme=light]){{{dark}}}}}"
        f":root[data-theme=dark]{{{dark}}}"
        f"{fills}{focus}{{opacity:.18}}"
    )


_STYLE: Final = """
:root{--ground:#f6f7f4;--surface:#fdfdfb;--ink:#16202c;--ink-2:#4b5766;--ink-3:#66717e;--rule:#d6dcda;
--rule-strong:#aeb8bc;--grid:#e6eae8;--bar:#172a40;--bar-ink:#e8eef3;--bar-ink-2:#a9b8c6;--hover:rgba(22,32,44,.06);
--focus:#1f5f99;--shadow:0 8px 28px rgba(16,24,36,.16),0 1px 3px rgba(16,24,36,.1);color-scheme:light}
@media (prefers-color-scheme: dark){:root:not([data-theme=light]){--ground:#0d141c;--surface:#131c26;--ink:#e2e8ee;
--ink-2:#a8b4c0;--ink-3:#8794a2;--rule:#233040;--rule-strong:#3b4b5e;--grid:#1c2733;--bar:#070c12;--bar-ink:#e2e8ee;
--bar-ink-2:#8fa0b1;--hover:rgba(226,232,238,.06);--focus:#7db7e8;
--shadow:0 10px 30px rgba(0,0,0,.5),0 1px 3px rgba(0,0,0,.4);color-scheme:dark}}
:root[data-theme=dark]{--ground:#0d141c;--surface:#131c26;--ink:#e2e8ee;--ink-2:#a8b4c0;--ink-3:#8794a2;--rule:#233040;
--rule-strong:#3b4b5e;--grid:#1c2733;--bar:#070c12;--bar-ink:#e2e8ee;--bar-ink-2:#8fa0b1;--hover:rgba(226,232,238,.06);
--focus:#7db7e8;--shadow:0 10px 30px rgba(0,0,0,.5),0 1px 3px rgba(0,0,0,.4);color-scheme:dark}
*{box-sizing:border-box}
html{background:var(--ground)}
body{margin:0;background:var(--ground);color:var(--ink);
font:13px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,Roboto,"Helvetica Neue",Arial,sans-serif;
-webkit-font-smoothing:antialiased}
:focus-visible{outline:2px solid var(--focus);outline-offset:1px}
.bar{position:sticky;top:0;z-index:10;display:flex;align-items:center;gap:18px;min-height:48px;padding:0 20px;
background:var(--bar);color:var(--bar-ink)}
.bar-title{margin:0;font-size:15px;font-weight:600;letter-spacing:-.005em}
.bar-sub,.bar-key{color:var(--bar-ink-2);font-size:12px;white-space:nowrap}
.bar-spacer{flex:1}
a.bar-key{color:var(--bar-ink);text-underline-offset:2px}
main{max-width:1040px;margin:0 auto;padding:20px 16px 48px}
.section{margin-bottom:28px}
.section-title{margin:0 0 10px;font-size:14px;font-weight:600;letter-spacing:-.005em}
.charts.pair{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media (max-width:820px){.charts.pair{grid-template-columns:1fr}}
.chart{margin:0 0 16px;padding:14px 16px 10px;background:var(--surface);border:1px solid var(--rule);border-radius:6px}
figcaption{font-size:13px;font-weight:600;margin-bottom:6px}
.legend{display:flex;flex-wrap:wrap;gap:4px 14px;margin:0 0 6px;padding:0;list-style:none;color:var(--ink-2);
font-size:12px}
.key{display:inline-flex;align-items:center;gap:6px;cursor:default;border-radius:3px}
.swatch{width:10px;height:10px;border-radius:2px;background:var(--fill)}
.line-key{width:14px;height:0;border-top:2px solid var(--ink)}
.budget-key{border-top:1px dashed var(--ink-3)}
.frame{position:relative}
.frame:focus-visible{outline-offset:4px}
.plot{display:block;width:100%;height:auto;overflow:visible}
.grid line{stroke:var(--grid);stroke-width:1}
.axis{fill:var(--ink-3);font-size:11px;font-variant-numeric:tabular-nums}
.baseline{stroke:var(--rule-strong);stroke-width:1}
.hit{fill:transparent}
.column:hover .hit,.column.current .hit{fill:var(--hover)}
.seg{fill:var(--fill);transition:opacity 120ms ease-out}
.delta{fill:var(--ink-2)}
.lane-title{fill:var(--ink-2);font-size:11px;font-weight:600}
.lane-grid{stroke:var(--grid);stroke-width:1}
.lane-zero{stroke:var(--rule-strong);stroke-width:1}
.lane-note{fill:var(--ink-3);font-size:11px}
.budget{stroke:var(--ink-3);stroke-width:1;stroke-dasharray:4 3;pointer-events:none}
.budget-label{fill:var(--ink-2);font-size:11px;pointer-events:none}
.note{margin:4px 0 0;color:var(--ink-3);font-size:12px}
.values{margin-top:6px;font-size:12px;color:var(--ink-2)}
.values summary{cursor:pointer;color:var(--ink-3)}
.table-wrap{overflow-x:auto;margin-top:6px}
table{border-collapse:collapse;font-variant-numeric:tabular-nums;white-space:nowrap}
th,td{padding:3px 8px;border-bottom:1px solid var(--rule);text-align:right;font-weight:400}
thead th{color:var(--ink-3);vertical-align:bottom}
tbody th{text-align:left;color:var(--ink)}
.tip{position:absolute;z-index:5;width:232px;padding:6px 10px 4px;background:var(--surface);color:var(--ink);
border:1px solid var(--rule-strong);border-radius:6px;box-shadow:var(--shadow);font-size:12px;line-height:1.35;
pointer-events:none}
.tip-heading{font-weight:600}
.tip-note{color:var(--ink-3)}
.tip-rows{margin-top:4px;border-top:1px solid var(--rule)}
.row{display:grid;grid-template-columns:14px 1fr auto;align-items:center;gap:6px;padding:2px 0;
border-bottom:1px solid var(--rule);color:var(--ink-2)}
.row .line-key{width:10px;border-top:3px solid var(--fill);border-radius:2px}
.row b{color:var(--ink);font-weight:600;font-variant-numeric:tabular-nums}
.row.hot{color:var(--ink)}
.row.hot b{text-decoration:underline;text-underline-offset:2px}
.foot{display:flex;justify-content:space-between;padding:2px 0;border-bottom:1px solid var(--rule);color:var(--ink-2)}
.foot:last-child{border-bottom:0}
.foot b{color:var(--ink);font-variant-numeric:tabular-nums}
.foot:first-child{border-top:1px solid var(--rule-strong)}
.visually-hidden{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
"""

_SCRIPT: Final = """
(() => {
  for (const chart of document.querySelectorAll(".chart")) {
    const tips = JSON.parse(chart.querySelector(".tips").textContent);
    const frame = chart.querySelector(".frame");
    const tip = chart.querySelector(".tip");
    const columns = [...chart.querySelectorAll(".column")];
    for (const title of chart.querySelectorAll(".plot .column title")) title.remove();
    let current = -1;
    const element = (tag, className, text) => {
      const node = document.createElement(tag);
      if (className) node.className = className;
      if (text !== undefined) node.textContent = text;
      return node;
    };
    const fill = (index, part) => {
      const data = tips[index];
      tip.replaceChildren(element("div", "tip-heading", data.heading));
      for (const note of data.notes) tip.append(element("div", "tip-note", note));
      const rows = element("div", "tip-rows");
      for (const row of data.rows) {
        const line = element("div", "row" + (row.part === part ? " hot" : ""));
        line.dataset.part = row.part;
        line.append(element("span", "line-key"), element("span", "", row.label), element("b", "", row.value));
        rows.append(line);
      }
      for (const row of data.footer) {
        const line = element("div", "foot");
        line.append(element("span", "", row.label), element("b", "", row.value));
        rows.append(line);
      }
      tip.append(rows);
    };
    const show = (index, part, anchorY) => {
      columns.forEach((column, i) => column.classList.toggle("current", i === index));
      fill(index, part);
      tip.hidden = false;
      const box = frame.getBoundingClientRect();
      const hit = columns[index].querySelector(".hit").getBoundingClientRect();
      const width = tip.offsetWidth, height = tip.offsetHeight;
      let left = hit.right - box.left + 8;
      if (left + width > box.width) left = hit.left - box.left - 8 - width;
      const top = Math.min(Math.max(anchorY - height / 2, 0), Math.max(box.height - height, 0));
      tip.style.left = Math.max(left, 0) + "px";
      tip.style.top = top + "px";
    };
    const hide = () => {
      tip.hidden = true;
      columns.forEach((column) => column.classList.remove("current"));
    };
    columns.forEach((column, index) => {
      column.addEventListener("pointermove", (event) => {
        const part = event.target.dataset ? event.target.dataset.part : undefined;
        show(index, part, event.clientY - frame.getBoundingClientRect().top);
      });
    });
    frame.addEventListener("pointerleave", hide);
    const focusAt = (index) => {
      current = Math.max(0, Math.min(columns.length - 1, index));
      const segments = columns[current].querySelectorAll(".seg");
      const topmost = segments.length ? segments[segments.length - 1] : columns[current].querySelector(".hit");
      show(current, undefined, topmost.getBoundingClientRect().top - frame.getBoundingClientRect().top);
    };
    frame.addEventListener("keydown", (event) => {
      const moves = { ArrowRight: 1, ArrowLeft: -1, Home: -Infinity, End: Infinity };
      if (event.key === "Escape") { hide(); return; }
      if (!(event.key in moves)) return;
      event.preventDefault();
      const step = moves[event.key];
      focusAt(Number.isFinite(step) ? (current < 0 ? 0 : current + step) : (step < 0 ? 0 : columns.length - 1));
    });
    frame.addEventListener("focus", () => { if (frame.matches(":focus-visible")) focusAt(current < 0 ? 0 : current); });
    frame.addEventListener("blur", hide);
  }
})();
"""
