from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from typing import Any

from tinarrative.narrator.chapters import ATOMIC_PART, COST_PARTS
from tinarrative.rendering.cost_chart import (
    LABEL_WIDTH,
    PART_COLOURS,
    PART_LABELS,
    REACH,
    Budget,
    Chart,
    Column,
    Page,
    Section,
    chapter_columns,
    interval_columns,
    render,
    run_page,
)

PARTS = (*COST_PARTS, ATOMIC_PART)


def _interval(day: int, **parts: int) -> dict[str, Any]:
    return {
        "key": f"2030-01-{day:02d}T00:00:00",
        "not_before": f"2029-12-{day:02d}T00:00:00",
        "date": f"2030-01-{day:02d}T00:00:00",
        "total": sum(parts.values()),
        "parts": {part: parts.get(part, 0) for part in COST_PARTS},
    }


COSTS = [
    _interval(1, prompt=9_000, situation_reports=20_000, told_here_self_contained=5_000),
    _interval(2, prompt=9_000, recalled_digest=3_000, situation_reports=22_000, told_earlier=40_000),
    _interval(3, prompt=9_000, situation_reports=25_000, told_here_began_before=110_000, told_earlier=60_000),
]


def _chart(columns: tuple[Column, ...], budgets: tuple[Budget, ...] = ()) -> Chart:
    return Chart("Costs", "Each interval's cost.", COST_PARTS, columns, budgets)


def _page(*charts: Chart) -> str:
    return render(Page("Request costs", "subtitle", (Section(None, charts),)))


def _svgs(page: str) -> list[ET.Element]:
    return [ET.fromstring(svg) for svg in re.findall(r"<svg\b.*?</svg>", page, re.S)]


def _tips(page: str) -> list[list[dict[str, Any]]]:
    return [
        json.loads(text) for text in re.findall(r'<script type="application/json" class="tips">(.*?)</script>', page)
    ]


def _tokens(label: str) -> float:
    return 0.0 if label == "0" else float(label.removesuffix("k")) * 1000


def _y_of(svg: ET.Element) -> tuple[float, float]:
    """The baseline's y and the pixels per token, read off the axis ticks."""
    ticks = {
        _tokens(text.text or ""): float(text.get("y", "0"))
        for text in svg.iter("text")
        if text.get("class") == "axis" and text.get("text-anchor") == "end"
    }
    top = max(ticks)
    return ticks[0.0], (ticks[0.0] - ticks[top]) / top


def _top(mark: ET.Element) -> float:
    if mark.tag == "rect":
        return float(mark.get("y", "0"))
    return float(re.findall(r"Q[\d.]+ ([\d.]+)", mark.get("d", ""))[0])


def _columns(svg: ET.Element) -> list[ET.Element]:
    return [group for group in svg.iter("g") if group.get("class") == "column"]


def _segments(column: ET.Element) -> list[ET.Element]:
    return [mark for mark in column if mark.get("class") == "seg"]


def test_every_part_of_a_request_has_a_colour_for_each_theme_and_a_label() -> None:
    assert set(PART_COLOURS) == set(PART_LABELS) == set(PARTS)
    assert all(len(colours) == 2 for colours in PART_COLOURS.values())


def test_a_bar_stacks_its_parts_bottom_up_to_its_total() -> None:
    columns = interval_columns(COSTS)
    svg = _svgs(_page(_chart(columns)))[0]
    baseline, per_token = _y_of(svg)

    for column, drawn in zip(columns, _columns(svg), strict=True):
        segments = _segments(drawn)
        assert [segment.get("data-part") for segment in segments] == [
            part for part in COST_PARTS if column.parts[part] > 0
        ]
        assert abs(_top(segments[-1]) - (baseline - column.total * per_token)) < 0.2


def test_the_axis_reaches_a_budget_near_the_largest_bar_and_notes_one_beyond_it() -> None:
    largest = max(entry["total"] for entry in COSTS)
    near, far = Budget(int(largest * 1.1), "near budget"), Budget(int(largest * REACH * 2), "far budget")
    page = _page(_chart(interval_columns(COSTS), (near, far)))
    svg = _svgs(page)[0]
    baseline, per_token = _y_of(svg)

    labels = [text.text for text in svg.iter("text") if text.get("class") == "budget-label"]
    assert labels == ["near budget"]
    assert baseline - near.tokens * per_token >= 0
    assert "Off scale: far budget." in page


def test_a_budget_far_above_every_bar_leaves_the_axis_to_the_data() -> None:
    largest = max(entry["total"] for entry in COSTS)
    svg = _svgs(_page(_chart(interval_columns(COSTS), (Budget(int(largest * REACH * 2), "far"),))))[0]
    _, per_token = _y_of(svg)

    top = max(_tokens(text.text or "") for text in svg.iter("text") if text.get("text-anchor") == "end")
    assert top < largest * REACH


def test_dated_labels_are_skipped_so_each_has_room() -> None:
    many = [_interval(day, prompt=1_000 * day) for day in range(1, 29)]
    svg = _svgs(_page(_chart(interval_columns(many))))[0]

    positions = [float(text.get("x", "0")) for text in svg.iter("text") if text.get("text-anchor") == "middle"]
    assert 1 < len(positions) < len(many)
    assert all(right - left >= LABEL_WIDTH for left, right in zip(positions, positions[1:], strict=False))


def test_every_drawn_part_carries_a_native_title_with_its_part_and_value() -> None:
    svg = _svgs(_page(_chart(interval_columns(COSTS))))[0]

    for drawn in _columns(svg):
        for segment in _segments(drawn):
            title = segment.find("title")
            assert title is not None and PART_LABELS[segment.get("data-part", "")] in (title.text or "")


def test_an_interval_tooltip_lists_its_parts_top_first_and_compares_with_the_base() -> None:
    base = [dict(entry, total=entry["total"] - 1_000) for entry in COSTS]
    tips = _tips(_page(_chart(interval_columns(COSTS, base))))[0]

    last = tips[-1]
    assert [row["part"] for row in last["rows"]] == [
        part for part in reversed(COST_PARTS) if COSTS[-1]["parts"][part] > 0
    ]
    assert [row["label"] for row in last["footer"]] == ["total", "base total", "difference"]
    assert last["footer"][-1]["value"].startswith("+")
    assert last["notes"] == ["31 days since the previous save"]


def test_a_chapter_tooltip_gives_its_span_and_headroom() -> None:
    chapter = {
        "index": 2,
        "covers": {"from": "2030-01-01T00:00:00", "to": "2030-06-01T00:00:00"},
        "intervals": 5,
        "parts": dict.fromkeys(PARTS, 10_000),
    }
    columns = chapter_columns([chapter], 200_000)
    tip = _tips(_page(Chart("Chapters", "Each chapter.", PARTS, columns)))[0][0]

    assert tip["heading"] == "Chapter 2"
    assert tip["notes"] == ["2030-01-01 to 2030-06-01", "5 intervals"]
    assert tip["footer"][-1]["label"].startswith("under")


def test_the_page_is_the_same_bytes_and_asks_nothing_of_the_network() -> None:
    page = run_page("subtitle", COSTS, COST_PARTS, None, PARTS, 200_000, note="No chapters were planned.")

    assert page == run_page("subtitle", COSTS, COST_PARTS, None, PARTS, 200_000, note="No chapters were planned.")
    assert not re.search(r"(?:https?:)?//[\w.-]+\.\w", page)
    assert "No chapters were planned." in page


def test_labels_reach_the_page_escaped() -> None:
    column = Column("<b>", "<script>x</script>", (), {"prompt": 1_000})
    page = _page(_chart((column,)))

    assert "<script>x" not in page
    assert "<b>" not in page


def _deltas(column: ET.Element) -> list[ET.Element]:
    return [mark for mark in column if mark.get("class") == "delta"]


def _lane_zero(svg: ET.Element) -> float:
    return next(float(line.get("y1", "0")) for line in svg.iter("line") if line.get("class") == "lane-zero")


def test_the_lane_draws_each_head_total_minus_its_base_above_or_below_zero() -> None:
    changes = [12_000, -6_000, 0]
    base = [dict(entry, total=entry["total"] - change) for entry, change in zip(COSTS, changes, strict=True)]
    svg = _svgs(_page(_chart(interval_columns(COSTS, base))))[0]
    zero = _lane_zero(svg)

    grew, shrank, same = (_deltas(drawn) for drawn in _columns(svg))
    assert not same
    (up,), (down,) = grew, shrank
    assert float(up.get("y", "0")) + float(up.get("height", "0")) == zero
    assert float(down.get("y", "0")) == zero
    assert float(up.get("height", "0")) == 2 * float(down.get("height", "0"))
    title = up.find("title")
    assert title is not None and "head − base +12.0k" in (title.text or "")
    labels = {text.text for text in svg.iter("text") if text.get("class") == "axis"}
    assert {"+20k", "−20k"} <= labels


def test_a_lane_without_differences_says_so_and_draws_no_scale() -> None:
    svg = _svgs(_page(_chart(interval_columns(COSTS, COSTS))))[0]

    assert not any(_deltas(drawn) for drawn in _columns(svg))
    assert not any(line.get("class") == "lane-grid" for line in svg.iter("line"))
    assert any(text.text == "No change in any interval" for text in svg.iter("text"))


def test_a_chart_without_a_base_has_no_lane() -> None:
    svg = _svgs(_page(_chart(interval_columns(COSTS))))[0]

    assert not any(line.get("class", "").startswith("lane") for line in svg.iter("line"))


def test_the_columns_take_the_pointer_across_the_lane() -> None:
    svg = _svgs(_page(_chart(interval_columns(COSTS, COSTS))))[0]

    hit = next(mark for mark in _columns(svg)[0] if mark.get("class") == "hit")
    assert float(hit.get("y", "0")) + float(hit.get("height", "0")) > _lane_zero(svg)


def test_charts_side_by_side_share_one_scale() -> None:
    small = _chart(interval_columns(COSTS[:1]))
    large = _chart(interval_columns(COSTS))
    page = render(Page("Request costs", "subtitle", (Section(None, (small, large), side_by_side=True),)))

    first, second = (_y_of(svg) for svg in _svgs(page))
    assert first == second


def test_header_links_reach_the_page_escaped() -> None:
    page = render(Page("Request costs", "subtitle", (), links=(("Run", 'https://x.test/?a="1"'),)))

    assert '<a class="bar-key" href="https://x.test/?a=&quot;1&quot;">Run</a>' in page
