# Cost charts are drawn in Python

A cost chart has to be read where a narration or a comparison leaves it: in a run directory on the user's machine,
or as a file attached to a workflow run. It must open from disk, request nothing from the network, and come out the
same bytes for the same input, like every other run-directory file.

- **Python draws the chart.** Python decides the scales, the ticks, which labels are skipped and the budget lines.
  It writes the chart as one self-contained HTML page with inline SVG. The page loads no library and asks no
  server anything.
- **The page script only points at what is drawn.** It shows a tooltip for the interval or chapter under the
  pointer, highlights a part when its legend entry is hovered, and moves a keyboard focus across the bars. It lays
  nothing out and computes nothing. Zooming, panning, brushing or laying the chart out again on resize lie outside
  this boundary. Needing one of them is the point at which to reconsider a charting library.
- **The page reads without its script.** Every drawn part carries a native title, and the legend is static. A
  viewer that runs no inline script still shows the whole chart.
- **Each chart is drawn for the width of its place on the page and scales as a whole.** A full-width chart and two
  charts side by side are laid out apart. On a narrow window the text shrinks with the chart, because no layout is
  redone. That is accepted for a tool read on a desktop.

## Considered options

- **Chart.js, as the prototype used.** Loading it from a CDN was rejected because the tool is an offline CLI over
  private saves, and the page must not phone home. Vendoring it was rejected for three reasons. It adds a library
  to keep up to date in a project with no runtime dependencies. It puts about 200 KB into every page. And a canvas
  chart cannot be tested beyond the data handed to it.
- **JavaScript that draws SVG from embedded data, as the calibration page does.** It was rejected because the
  drawing would then sit outside the Python test suite, and growing that script toward hover, labels and scales is
  writing a charting library in-house. The calibration page draws in JavaScript because it redraws as its controls
  move ([ADR-0022](0022-the-calibration-table-is-replayed-once-in-python.md)). A cost chart never changes once it
  is written.
- **Mermaid charts only.** They were rejected as the only rendering because they have no legend, no hover and no
  true stacking. They stay in the comparison comment as a total-only trend.

Tracked in #733.
