# 0016: Chart measurements in Python, bars drawn by templates

## Status

Accepted (2026-12-17)

Related: ADR 0007 (hand-built SVG charts), requirements FR-18 and FR-19,
docs/ui-design.md sections 6.6 and 7, issue #41.

## Context

ADR 0007 chose hand-built inline SVG charts made by small pure Python
functions, and said those functions "return SVG markup". Building the budget
bar in Step 23 showed two problems with returning markup:

- Markup built in Python must escape every category name by hand. Jinja2
  templates already escape everything, and a test proves it.
- Text inside an SVG that stretches to the width of the page is distorted, and
  on a phone it becomes too small to read. A chart with 12 or 24 labelled
  columns does not fit a 320-pixel screen.

The dashboard also needed rules that ADR 0007 left to this step: what to do
with more than six categories, months with no spending, and how long a date
range may be.

## Options considered

- A. Python returns complete SVG markup for each chart, as ADR 0007 first said.
- B. Python returns only measurements (a label, the exact total and a bar width
  from 0 to 100). Templates draw each bar as a small SVG next to HTML text, and
  every chart is drawn as horizontal bars.
- C. Keep column charts, with text drawn inside one SVG per chart.

## Decision

Option B.

- `pennytrack/web/charts.py` holds pure functions. They take totals from
  `reporting.py` and return measurements and one-sentence findings. They do
  no money calculation of their own beyond adding up the smallest categories.
- The `chart_bar` and `budget_bar` macros in `templates/components.html` draw
  the SVG. Labels and values are HTML text, so they wrap, stay readable on a
  phone and are escaped by the template engine.
- All four charts use horizontal bars, including spending over time, which
  docs/ui-design.md first planned as columns. Each month is one row.
- Each chart is a `figure` whose `figcaption` states the main finding. The
  bars are `aria-hidden`, and a table with the same numbers follows the
  chart. This replaces the SVG `title` and `desc` of ADR 0007: one SVG per bar
  has no single place for them, and the caption is visible to everyone.
  Budget progress uses the budget cards from Step 23, which already show every
  figure and the status word as text, so it has no separate table.
- Two series differ by shape as well as colour: the chosen month is a solid
  bar and the month it is compared with is an outlined bar.
- A chart shows at most six bars. With more categories, it shows the five
  largest and adds up the rest in one bar named by its size, such as
  "3 other categories", so it is never confused with a category called
  Other. The table under the chart always lists every category.
- Spending over time shows every month in the range, with 0.00 for a month
  with no spending. The range is at most 24 months; a longer one is refused
  with a clear message.

## Consequences

- ADR 0007 still applies, except that chart functions return measurements, not
  markup, and charts are horizontal bars.
- Chart functions are tested without HTML (`tests/test_charts.py`), and the
  page tests check the tables, the findings and the escaping
  (`tests/test_web_dashboard.py`).
- Horizontal bars take more height than columns. A 24-month range makes a long
  chart, which is acceptable for an occasional view.
- Templates contain no calculation: every width, total, difference and
  sentence arrives ready to show.
