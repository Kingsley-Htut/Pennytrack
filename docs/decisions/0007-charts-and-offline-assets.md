# 0007: Hand-built SVG charts and locally served assets

## Status

Accepted (2026-12-16)

Related: ADR 0003 (Decimal money), ADR 0005 (web framework and CLI),
requirement FR-19, NFR-04 and NFR-05, issue #30.

## Context

The dashboard needs four charts: spending over time, category breakdown,
budget progress and a month-by-month comparison. The project rules say the app
must work offline, every chart needs a text alternative, no chart may rely on
colour alone, and charts must be built only from tested reporting and budget
logic. The app is maintained by one person who is a web beginner, so the
fewest moving parts wins, and ADR 0005 already chose server-rendered pages
with no build step.

## Options considered

### A. How charts are drawn

- A1. Server-generated inline SVG, built by small pure Python functions.
- A2. A JavaScript chart library (for example Chart.js) copied into the
  repository and drawing charts in the browser.
- A3. Server-side image rendering (for example matplotlib). Rejected early:
  heavy dependency, images blur when zoomed and are poor for accessibility and
  responsive layouts.

### B. How offline assets are handled

- B1. All CSS, JavaScript and images live under `src/pennytrack/static/` and
  are served by the app itself, with a system font stack.
- B2. The same, plus a font file copied into the repository.

## Decision

### A. Hand-built inline SVG (A1)

- Chart functions take data already produced by the reporting and budget
  modules and return SVG markup. They do no business calculation. They only
  scale values to drawing coordinates.
- Templates place the SVG in the page. No JavaScript is needed for charts.
- Every chart has an SVG title and description, and is shown together with an
  HTML table holding the same data. That table is the text alternative.
- Meaning never depends on colour alone. Charts use direct value labels and
  distinct patterns, line styles or markers, and budget alert levels always
  show their text label (OK, Approaching, Exceeded).
- Charts scale with the page through the SVG viewBox. Colours come from the
  design tokens defined in Step 9.
- All user-provided text that appears in an SVG, such as category names, is
  escaped before it is placed in the markup.
- Chart designs are limited to what bars and lines can show. The exact
  designs are settled in Steps 9 and 24.

### B. Local static files and system fonts (B1)

- All assets live in `src/pennytrack/static/` and are served by Flask. Nothing
  is loaded from the internet.
- The font is a system font stack, so there is no font file to keep or
  license-check. If the visual design in Step 9 needs a specific typeface, this
  ADR will be amended to vendor a font file after checking its licence.
- Step 10 must make sure the static files are included when the package is
  installed.
- Step 28 will add a Content-Security-Policy header that only allows resources
  from the app itself, so the browser enforces the offline rule.

## Consequences

- There are no new dependencies for charts and nothing third-party to update.
- Chart functions are pure, so pytest can check their output: title and
  description present, the right number of bars, values scaled in proportion,
  and text such as `<` and `&` in category names escaped.
- There are no hover tooltips or zooming. Values are shown as labels and in
  the table instead.
- The project owns its chart code, which is more code to maintain than a
  library, but the four planned charts are simple.
- An empty period must show a designed empty state, not an empty chart. That
  is handled by the caller, as FR-19 requires.
- If a later version needs interactive charts, a new ADR can add a locally
  copied library. This decision does not block that.
- A custom web font is not available unless this ADR is amended.
