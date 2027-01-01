# PennyTrack UI design

Sections 1 to 12 describe the pages, built for 2.0. Section 13 is the 3.0 Mac
app, decided on 2026-12-20 (Step 6, issue #71), built in Steps 12 to 21 and
released in 3.0.0.

Status of sections 1 to 12: decided on 2026-12-16 (Step 9, issue #32) and
built in 2.0 Steps 21 to 25, which updated this file in the same commit
wherever the build differed from the plan. They follow
[the 2.0 requirements](requirements-v2.md) and ADRs [0005](decisions/0005-flask-server-rendered-web-app.md) and
[0007](decisions/0007-charts-and-offline-assets.md). Where they disagree, the
ADRs win.

Built so far:

- Step 21 (2026-12-17): the shared layout, navigation, design tokens,
  static files and shared components (sections 4 to 6).
- Step 22 (2026-12-17): the expense pages, which are the list with search,
  filters, sort and paging, the add and edit form, and the delete
  confirmation page (sections 6.2 to 6.5). The code is in
  `src/pennytrack/web/pages.py` and `templates/expenses/`.
- Step 23 (2026-12-17): the Budgets page with status badges and budget
  bars, the set and stop forms and the budget history (sections 6.6 and
  8.4). The code is in `src/pennytrack/web/pages.py`,
  `src/pennytrack/web/budget_bar.py` and `templates/budgets/`.
- Step 24 (2026-12-17): the dashboard at `/` with its summary figures,
  budget alerts and four charts (sections 7 and 8.1). The code is in
  `src/pennytrack/web/pages.py`, `src/pennytrack/web/charts.py`,
  `src/pennytrack/web/formatting.py` and `templates/dashboard.html`. The
  charts are drawn as horizontal bars, not columns (ADR 0016).
- Step 24b (2026-12-17): the Reports page at `/reports` (FR-08). With no
  dates it covers all expenses, as the 1.0 menu report does. Three links set
  common ranges ("This month", "This year", "All expenses") and a GET form
  takes any start and end date. It shows five figures with the 1.0 labels
  (Expenses, Total, Average, Smallest, Largest), then category totals and
  monthly totals as tables; months with no expenses are not listed, as in
  the API. A link downloads the same range as CSV from `/api/export`, and
  another leads to the dashboard's charts. Printing leaves out the range
  links, the form and the download links. A date that cannot be read shows
  an error banner and returns status 400; an empty range says "No expenses
  in this date range." The code is in `src/pennytrack/web/pages.py` and
  `templates/reports.html`.
- Step 25 (2026-12-17): the Import / Export page at `/import-export`
  (FR-10, FR-20; sections 8.5 and 9). Export is a From and To form that
  downloads the same file as `/api/export`; a date that cannot be read shows
  an error and returns status 400. Import previews the chosen file first and
  saves nothing until one of the Import buttons is pressed. The previewed file
  is kept in memory for one import within an hour (ADR 0017). The code is in
  `src/pennytrack/web/pages.py`, `src/pennytrack/web/import_drafts.py`,
  `src/pennytrack/web/import_view.py`, `src/pennytrack/web/downloads.py` and
  `templates/import_export.html`.
- Step 25b (2026-12-17): the Categories page at `/categories` (FR-13). A
  table lists every category with where it comes from (Default, Custom or
  From expenses), how many expenses use it (names matched ignoring case, as
  for budgets) and a link to those expenses. A form under the table adds a
  custom category; an empty name, or one already listed ignoring case, gets a
  message under the field and status 400. The page says that categories
  cannot be renamed or deleted in 2.0. The code is in
  `src/pennytrack/web/pages.py`, `src/pennytrack/category_service.py`
  (`category_usage()`) and `templates/categories.html`.
- Step 25c (2026-12-17): the Settings page at `/settings` (FR-21). It
  changes the currency symbol shown before every amount on the web pages
  (`$1,234.50`, `AUD 1,234.50`, `-$12.50`; ADR 0018) and shows the data
  folder, the database file and the PennyTrack version. A symbol must be 1
  to 5 characters with no digits or spaces; anything else gets a message
  under the field and status 400. Typed amounts, CSV files and the API keep
  plain numbers. The code is in `src/pennytrack/web/pages.py`,
  `src/pennytrack/settings_service.py`, `src/pennytrack/web/formatting.py`
  and `templates/settings.html`.

## 1. Design direction

The project owner asked for the direction to be chosen from current design
practice and checked against accessibility rules, so this section records
what was chosen and why.

- **Mood:** calm, trustworthy and numbers-first. Quiet surfaces, one accent
  colour, and loud colour only when a budget needs attention.
- **Theme:** light and dark, following the operating system setting. There is
  no theme switch in 2.0.
- **Palette:** "Harbour", a deep teal accent on soft neutral surfaces. Two
  alternatives, "Ink" and "Graphite", are in section 5.3.
- **Density:** comfortable. Generous spacing, with tables compact enough to
  scan about 25 rows on a laptop screen.
- **Type:** the system font stack from ADR 0007. Amounts use tabular
  (equal-width) digits so columns of money line up.
- **Look:** flat. Borders separate areas instead of shadows. No gradients and
  no decorative images.

Why this direction:

- Finance interfaces that earn trust are described as calm and uncluttered,
  with clear hierarchy and short text. Dense data should become clear, not
  impressive.
- A dashboard should make plain which question it answers. Charts are there to
  answer questions, not to fill space.
- A teal accent cannot be mistaken for a status colour. Green, amber and red
  are reserved for budget levels, so an accent never looks like an alert.

## 2. Principles

1. Each page answers one question (the "question" column in section 3).
2. Numbers are the main content: large, right-aligned and tabular.
3. Calm by default. Status colour appears only for budget levels and errors.
4. Meaning never depends on colour alone. Status always shows text and a
   shape; charts always have labels, patterns and a table.
5. Pages work without JavaScript. JavaScript only improves things.
6. Everything loads from the app itself. No external fonts, scripts, styles or
   images, so the app works offline.
7. Colours, sizes and spacing come from tokens only. No raw colour values
   outside the token file.

## 3. Page map

| Page | Address | Question it answers | Main parts |
|---|---|---|---|
| Dashboard | `/` | How is this month going? | Month picker, four summary figures, a summary of Approaching and Exceeded budgets, four charts with their date and month controls (FR-19) |
| Expenses | `/expenses` | What did I spend, and where is that one expense? | Search, filters, sortable table, paging |
| Add expense | `/expenses/new` | (a form) | Date, amount, category, description |
| Edit expense | `/expenses/<id>/edit` | (a form) | Same form, filled in |
| Delete expense | `/expenses/<id>/delete` | Am I sure? | The expense's details, Delete and Cancel |
| Categories | `/categories` | Which categories exist? | Default, custom and in-use categories, sorted ignoring case; add a custom category (FR-13) |
| Budgets | `/budgets` | Am I within my limits? | Month picker (default: this month); for each budget: category, amount, spent, remaining, percentage used, status; edit |
| Reports | `/reports` | What are my totals? | Date range, summary, category totals, monthly summaries |
| Import / Export | `/import-export` | How do I move data in and out? | CSV export, CSV import with preview and error report |
| Settings | `/settings` | How do I set up the app? | Currency symbol (display only, default `$`); read-only data folder, database location and version (FR-21) |
| Error pages | (any address) | What went wrong? | 404 and 500 pages in the same layout |

The addresses were confirmed in Step 21. The pages live in a Flask
blueprint called `pages` with the endpoints `dashboard`, `expenses`,
`new_expense`, `edit_expense`, `delete_expense`, `categories`, `budgets`,
`reports`, `import_export` and `settings`. The JSON API (FR-22) lives
under `/api/` and is separate from these pages.

Navigation order: Dashboard, Expenses, Budgets, Reports, Categories,
Import / Export, Settings. "Add expense" is a primary button in the header on
every page, because it is the most frequent action.

The navigation, the home link and the "Add expense" button only show
pages that have been built, so no link leads to a missing page while
Steps 22 to 25 add them (`src/pennytrack/web/navigation.py`). The current
page is marked with `aria-current="page"` and shown bold and underlined,
not by colour alone.

## 4. Layout and responsive behaviour

- **Width:** content has a maximum width of 72rem and is centred.
- **Breakpoints:** narrow is below 40rem, medium is 40rem up to 64rem, wide is
  64rem and above. Layout is written mobile-first.
- **Navigation:** the header has two rows: the PennyTrack name and the
  "Add expense" button, then the links, so the visual order matches the
  keyboard order. From 64rem the links form a bar. Below 64rem they sit
  inside a `<details>` "Menu" disclosure, which works with the keyboard
  and without JavaScript. The list is in the page twice and CSS shows only
  one copy, so the hidden copy is not read out.
- **Skip link:** the first focusable element on every page is "Skip to main
  content".
- **Grid:** the dashboard shows one column on narrow screens and two columns
  from medium width.
- **Tables:** data tables sit in a horizontally scrolling wrapper that is
  keyboard focusable and labelled. Tables are the only parts allowed to scroll
  sideways. Everything else reflows down to 320 CSS pixels wide and at 200%
  zoom.
- **Touch targets:** buttons, links in lists and form controls are at least
  2.75rem (44px) tall.
- **Print:** a small print stylesheet hides navigation and forms so Reports
  print cleanly. The page's own text and tables print as they are.
- **Motion:** none required. Any transition is turned off under
  `prefers-reduced-motion`.

## 5. Design tokens

All tokens are CSS custom properties defined in
`src/pennytrack/static/css/tokens.css` (built in Step 21). Components use
tokens only. Dark values replace light values under
`prefers-color-scheme: dark`.

### 5.1 Colour tokens (Harbour)

```css
:root {
  color-scheme: light dark;
  --color-bg: #f6f8f8;
  --color-surface: #ffffff;
  --color-text: #16282a;
  --color-text-muted: #46585a;
  --color-border: #d5dede;
  --color-border-ui: #6f8284;
  --color-accent: #0b6b6f;
  --color-on-accent: #ffffff;
  --color-link: #0b6b6f;
  --color-focus: #0b3fa8;
  --color-ok: #1b6a3c;
  --color-ok-bg: #e4f3ea;
  --color-warn: #8a5300;
  --color-warn-bg: #fbefd9;
  --color-bad: #b3261e;
  --color-bad-bg: #fbe4e2;
  --chart-1: #0072b2;
  --chart-2: #c04a00;
  --chart-3: #00785a;
  --chart-4: #8a4a9e;
  --chart-5: #9a6200;
  --chart-6: #5c6b73;
}

@media (prefers-color-scheme: dark) {
  :root {
    --color-bg: #0e1a1c;
    --color-surface: #162427;
    --color-text: #e8f0f0;
    --color-text-muted: #a8babb;
    --color-border: #2c4044;
    --color-border-ui: #6f8a8c;
    --color-accent: #4dc1c6;
    --color-on-accent: #08181a;
    --color-link: #4dc1c6;
    --color-focus: #8fb4ff;
    --color-ok: #6fd39a;
    --color-ok-bg: #14301f;
    --color-warn: #f0b04a;
    --color-warn-bg: #33270e;
    --color-bad: #ff8a80;
    --color-bad-bg: #3a1816;
    --chart-1: #5db8f0;
    --chart-2: #ff8a4c;
    --chart-3: #3fd0a0;
    --chart-4: #d69ae6;
    --chart-5: #f0b04a;
    --chart-6: #a9b7be;
  }
}
```

`--color-border` is decorative (card edges, row dividers) and is not required
to meet 3:1. `--color-border-ui` is for input borders and other controls, and
it does meet 3:1. Hover and pressed colours were added in Step 21 (section 5.1.1) and are
checked the same way.

#### 5.1.1 Hover and pressed colours (Step 21)

| Token | Light | Dark | Used for |
|---|---|---|---|
| `--color-accent-hover` | `#085659` | `#7fd4d8` | Primary button, hover |
| `--color-accent-active` | `#064245` | `#a8e3e6` | Primary button, pressed |
| `--color-accent-tint` | `#e2f0f0` | `#1f3b3e` | Secondary button, hover and pressed |
| `--color-link-hover` | `#085659` | `#8fdade` | Links, hover |
| `--color-on-bad` | `#ffffff` | `#1f0a08` | Text on the danger button |
| `--color-bad-hover` | `#931f18` | `#ffa89f` | Danger button, hover |
| `--color-bad-active` | `#741812` | `#ffc4bd` | Danger button, pressed |

Every state also changes something other than colour: links get a thicker
underline on hover, and buttons get an underlined label on hover and a 2px
inner border when pressed.

### 5.2 Measured contrast (Harbour)

Ratios were computed with the WCAG relative-luminance formula, not estimated.
Since Step 21, `tests/test_design_tokens.py` reads `static/css/tokens.css`
and checks every pair in this table, plus the hover, pressed and
status-on-surface pairs, in both themes. The lowest new pair is accent text
on `--color-accent-tint` (5.37 light, 5.57 dark).

| Pair | Needed | Light | Dark |
|---|---|---|---|
| Text on page background | 4.5 | 14.37 | 15.34 |
| Muted text on surface | 4.5 | 7.49 | 7.91 |
| Link and accent text on surface | 4.5 | 6.27 | 7.42 |
| Text on accent buttons | 4.5 | 6.27 | 8.44 |
| Input border on page background | 3.0 | 3.79 | 4.81 |
| Focus ring on page background | 3.0 | 8.60 | 8.57 |
| OK text on OK tint | 4.5 | 5.77 | 7.78 |
| Approaching text on its tint | 4.5 | 5.56 | 7.66 |
| Exceeded text on its tint | 4.5 | 5.38 | 6.96 |
| Lowest chart colour on its background | 3.0 | 4.67 | 6.83 |

Rules that come out of the measurements:

- The focus ring is drawn with a 2px gap (`outline-offset`), so it sits
  against the page background and not against a filled button. Drawn directly
  on a button, it measured below 3:1 in every palette.
- The chart colours are darker versions of the Okabe-Ito colour-blind-safe set.
  The original yellow and light blue fail 3:1 on white, so they were adjusted.
- Status text always sits on its tint or on the surface, never on the page
  background, and always comes with a shape and a word.

### 5.3 Alternative palettes

Only the values below differ. Status and chart colours stay the same, except
Graphite's light Approaching text. Switching palettes is a change to
`tokens.css` alone. All pairs in 5.2 were also checked for both
alternatives and pass.

**Ink (blue)** is cool and corporate. Its accent is close to a default link
blue.

| Token | Light | Dark |
|---|---|---|
| `--color-bg` | `#f7f8fb` | `#0f1220` |
| `--color-surface` | `#ffffff` | `#181c30` |
| `--color-text` | `#171c2b` | `#e9ecf8` |
| `--color-text-muted` | `#4a5168` | `#aeb4ce` |
| `--color-border-ui` | `#707890` | `#7983a8` |
| `--color-accent` and `--color-link` | `#2447b5` | `#8ea6ff` |
| `--color-on-accent` | `#ffffff` | `#0a0e24` |
| `--color-focus` | `#7a1fa2` | `#ffd166` |

**Graphite (warm)** is earthy. Its rust accent can read like a warning, which
is why it is not the default.

| Token | Light | Dark |
|---|---|---|
| `--color-bg` | `#f8f6f2` | `#171512` |
| `--color-surface` | `#ffffff` | `#211f1a` |
| `--color-text` | `#222018` | `#f0ede6` |
| `--color-text-muted` | `#57534a` | `#b8b2a4` |
| `--color-border-ui` | `#807a6c` | `#8a8474` |
| `--color-accent` and `--color-link` | `#8f3b12` | `#f0a070` |
| `--color-on-accent` | `#ffffff` | `#1e1105` |
| `--color-warn` | `#7a4b00` | `#f0b04a` |
| `--color-focus` | `#0b3fa8` | `#8fb4ff` |

### 5.4 Type

```css
:root {
  --font-sans: system-ui, -apple-system, "Segoe UI", Roboto,
    "Helvetica Neue", Arial, sans-serif;
  --text-sm: 0.875rem;
  --text-base: 1rem;
  --text-lg: 1.25rem;
  --text-xl: 1.5625rem;
  --text-2xl: 1.953rem;
  --leading-body: 1.5;
  --leading-heading: 1.25;
}
```

- Body text is 1rem. Nothing is smaller than 0.875rem.
- The scale grows by a ratio of 1.25.
- Amounts use `font-variant-numeric: tabular-nums` and are right-aligned in
  tables.
- Sizes are in `rem`, so the browser's text-size setting is respected.

### 5.5 Spacing, shape and size

```css
:root {
  --space-1: 0.25rem;
  --space-2: 0.5rem;
  --space-3: 0.75rem;
  --space-4: 1rem;
  --space-5: 1.5rem;
  --space-6: 2rem;
  --space-7: 3rem;
  --radius-sm: 0.375rem;
  --radius-md: 0.625rem;
  --radius-pill: 999px;
  --size-touch: 2.75rem;
  --size-content: 72rem;
  --size-form: 36rem;
}
```

### 5.6 Static files and templates

| File | Holds |
|---|---|
| `static/css/tokens.css` | Every token above and nothing else |
| `static/css/base.css` | Reset, typography, layout, skip link, focus styles, print rules |
| `static/css/components.css` | Buttons, forms, tables, banners, status badges, charts |
| `static/js/app.js` | Small enhancements only (section 6.9) |

No inline `style` attributes and no inline scripts anywhere, so the Step 28
Content-Security-Policy limited to `'self'` can be strict (ADR 0022). SVG
charts use CSS classes (for example `series-1`), not style attributes, so they
follow the theme automatically.

The tab icon, `static/favicon.ico`, is a white coin on an accent-coloured
rounded square, at 16, 32 and 48 pixels. It reads on light and dark tab bars.

Built in Step 21: the four files above, plus the templates `base.html`
(the shared layout), `components.html` (macros for icons, banners, the
navigation list, empty states, the error summary and scrolling tables)
and `error.html`. Status badges and chart styles are added with the pages
that use them: the status badge and the budget bar in Step 23, the
`chart_bar` and shared `budget_card` macros in Step 24. `tests/test_design_tokens.py` checks that every template, including
those in subfolders, has no `style` attributes or inline scripts, that stylesheets
have no raw colours outside `tokens.css`, and that nothing is loaded from
another site.

## 6. Components

### 6.1 Buttons and links

- Primary (accent fill), secondary (outlined) and danger (used only on the
  delete confirmation page).
- A link inside text is always underlined.
- Every button has visible text. Icon-only buttons are not used.

### 6.2 Forms

- A visible `<label>` above every field. Placeholder text is never a label.
- Hint text sits under the label and is linked with `aria-describedby`.
- The amount field is `type="text"` with `inputmode="decimal"`, not
  `type="number"`. This keeps the typed text exactly as entered, so the server
  parses it into a `Decimal` and never a float. The server is the only
  authority on validity.
- The date field is `type="date"`.
- Category is a `<select>` of the existing categories. The server accepts
  only a listed category (ignoring case), so the form cannot create a new
  category by mistake.
- After a failed submit the page returns status 400 and every field is
  checked at once, so all problems are listed together.
- Errors appear in two places: a summary at the top of the form that links to
  each field, and a message under each field with the problem and how to fix
  it. The summary uses `role="alert"`. The submitted values are kept in the
  form.

### 6.3 Tables

- Real `<table>` markup with a `<caption>`, header cells with `scope`, and
  `aria-sort` on the sorted column.
- Sorting uses links in the Date and Amount column headers; a second click
  reverses the order. The filter form also has "Sort by" and "Order"
  choices. The default order is date descending. Equal dates or amounts
  are ordered by ID ascending, the 1.0 tie-break (FR-07), so the order is
  always the same.
- Amounts are right-aligned with tabular digits. The row actions "Edit" and
  "Delete" are text links that include the expense in their accessible name,
  for example "Edit EXP-0007".
- IDs, dates and amounts never break across two lines, so "EXP-0092" and
  "2026-12-17" stay whole (Step 29). On a narrow screen the table scrolls
  inside its own box instead.

### 6.4 Paging and filters (decided here)

- Server-side paging with 25 rows per page and `?page=N` in the address.
- Search, filters and sort are a GET form, so every view has its own address
  that can be bookmarked and the Back button works.
- Under the table: "Showing 26 to 50 of 132" and Previous and Next links. A
  link that cannot be followed is not shown as a dead link.
- Filters follow the 1.0 set: text search, date range, category, minimum and
  maximum amount.
- A filter value that cannot be read, such as a minimum amount of `abc`,
  shows an error banner above the form, keeps what was typed and returns
  status 400.
- A page number past the end shows "There is no page N for this list."
  with a link to the first page.

### 6.5 Delete confirmation (decided here)

Delete opens its own page (`/expenses/<id>/delete`) that shows the expense and
two buttons, "Delete expense" and "Cancel". This needs no JavaScript and no
modal, so there is no focus trap to get wrong. Nothing is deleted by a GET
request.

### 6.6 Budget status

Each budget shows a bar, the budget amount, spent, remaining, the percentage and a status word with a
shape. All levels follow section 5 of the requirements: OK below 80%,
Approaching from 80% up to and including 100%, Exceeded above 100%.

| Level | Word | Shape | Colour tokens |
|---|---|---|---|
| OK | OK | circle with a tick | `--color-ok` on `--color-ok-bg` |
| Approaching | Approaching | triangle with an exclamation mark | `--color-warn` on `--color-warn-bg` |
| Exceeded | Exceeded | square with a cross | `--color-bad` on `--color-bad-bg` |

The bar is a small SVG made by a pure Python function (ADR 0007), with marks
at 80% and 100% and a direct label such as "412.50 of 500.00 (82%), 87.50 left". An
exceeded bar fills the track and shows a hatched end section, so the overspend
is visible without colour. The shapes are drawn with `aria-hidden`, because
the word carries the meaning.

As built in Step 23:

- `pennytrack.web.budget_bar.budget_bar()` returns only the measurements, on
  a 0 to 100 scale. The `budget_bar` macro in `components.html` draws the SVG,
  so all text stays escaped by the template engine. Up to the budget, the
  track stands for the budget amount. Once it is exceeded, the track stands
  for the amount spent: the 100% mark moves left and the rest is hatched.
- The `status_badge` macro shows the shape, the word and, for screen readers,
  "Status:" before the word. The bar itself is `aria-hidden`, because the
  label next to it carries the same figures. An overspend says "over"
  instead of "left", for example "210.00 of 150.00 (140%), 60.00 over".
- Colours come from CSS classes such as `budget-bar-approaching`; there are no
  `style` attributes.

### 6.7 Banners

- Success: a short message after a change, such as "Expense EXP-0007 added",
  with `role="status"`. It uses the OK colours, a tick shape and text.
- Error: the same pattern with `role="alert"`, the Exceeded colours and a
  cross shape.
- Success messages are shown after a redirect, so a refresh never repeats the
  action. How they are carried (a signed cookie) is tied to the CSRF decision
  in Step 10.

### 6.8 Cards

Summary figures on the dashboard are cards with a small label, a large
tabular figure and, where useful, one line of context. A card is a plain
`<section>` with a heading. It is not clickable as a whole.

### 6.9 JavaScript (enhancement only)

Plain JavaScript, and only for these:

- Move focus to the error summary after a failed submit.
- Change a submit button to "Importing..." and disable it after a click, so a
  large import is not sent twice.

Everything else works without it.

As built in Step 25: a form marked `data-busy-label` changes its button to
that label ("Checking file..." or "Importing...") and disables it after one
click. Other forms with the same label, such as the second Import button, are
disabled too, so only one choice is ever sent. Everything such a form sends is
in a field, not on the button, so disabling a button loses nothing. If the
Back button brings the page back, the buttons work again.

## 7. Charts

Charts follow ADR 0007: hand-built SVG from pure Python functions, with an
HTML table holding the same data. The exact data for each chart is settled
against FR-19 in Step 24.

| Chart | Form | Why |
|---|---|---|
| Spending over time | Column chart of monthly totals over a chosen date range | Few points, easy to read exact values |
| Category breakdown | Horizontal bars, largest first | Long category names fit; easier than a pie chart |
| Budget progress | Budget bars (section 6.6) | Same component as the Budgets page |
| Month comparison | Grouped columns: two chosen months, by total and by category (default: this month against last) | Direct comparison of two months |

Rules for every chart:

- An SVG `<title>` and `<desc>` that state what it shows and the main finding.
- A table with the same numbers, directly after the chart.
- Direct labels on bars or columns. No legend that needs matching colours.
- Series use `--chart-1` to `--chart-6` and also a pattern: solid, diagonal
  stripes, dots, cross-hatch, horizontal lines, then solid with a dark outline.
  Categories beyond six are grouped into "Other".
- Every mark has at least 3:1 contrast against its background in both themes.
- All text inside the SVG is escaped, including category names.
- A chart with no data is replaced by a sentence (section 9), not an empty
  frame.
- No tooltips, zoom or animation.

As built in Step 24 (ADR 0016), which changes this section in two ways:

- Every chart is drawn as horizontal bars, one row per category or month,
  including spending over time and the month comparison. Text inside a
  stretched SVG is distorted, and 12 or more labelled columns do not fit a
  phone screen. Labels and values are HTML text next to each bar, so they wrap
  and stay readable at 320 pixels.
- Instead of an SVG `<title>` and `<desc>`, each chart is a `<figure>` whose
  caption states the main finding, for example "Food was the largest category
  in December 2026: 412.50 of 852.50 spent." The bars are `aria-hidden`, and
  the table with the same numbers follows directly.

The rest is as planned:

- `pennytrack.web.charts` turns totals from `reporting.py` into bar widths and
  findings, and the `chart_bar` macro draws each bar. A faint track sits
  behind every bar, so a month with nothing spent still shows its row.
- The chosen month is a solid bar in `--chart-1`. The month it is compared with
  is an outlined bar in `--chart-2`, so the two differ by shape too, and every
  pair is labelled with both month names.
- A chart shows at most six bars: the five largest categories and the rest
  added up, named by their number ("3 other categories") so the bar is never
  mistaken for a category called Other. The table lists every category.
- Spending over time shows every month in the range, with 0.00 for months with
  no spending, for up to 24 months.
- Budget progress reuses the budget cards from the Budgets page, without the
  Edit and Stop links. Their text already gives every figure and the status.

## 8. Wireframes

Plain-text sketches. They fix structure and order, not exact styling.

### 8.1 Dashboard (wide)

```text
+------------------------------------------------------------------------+
| PennyTrack   Dashboard Expenses Budgets Reports Categories ...  [+ Add]|
+------------------------------------------------------------------------+
| Dashboard                              Month [ December 2026 v ] [Show]|
|                                                                        |
| +-------------+ +-------------+ +-------------+ +--------------------+ |
| | Spent       | | Expenses    | | Average     | | Overall budget     | |
| |  1,284.50   | |  37         | |  34.72      | |  (!) Approaching   | |
| |             | |             | |             | |  86% of 1,500.00   | |
| +-------------+ +-------------+ +-------------+ +--------------------+ |
|                                                                        |
| +-----------------------------+ +------------------------------------+ |
| | Spending by category        | | Budget progress                    | |
| | Food      ########  412.50  | | Food      [#######|--] (!) Approach | |
| | Transport ####      230.00  | | Transport [####---|--] (o) OK      | |
| | Rent      ######### 640.00  | | Fun       [##########]# [x] Exceed | |
| | [table of the same data]    | | [table of the same data]           | |
| +-----------------------------+ +------------------------------------+ |
| +-----------------------------+ +------------------------------------+ |
| | Spending over time          | | Compare months                     | |
| | [columns + data table]      | | [columns + data table]             | |
| +-----------------------------+ +------------------------------------+ |
+------------------------------------------------------------------------+
```

As built in Step 24: one GET form at the top has four optional month fields,
Month, Compare with, and Spending over time from and to. The defaults are this
month, the month before, and the 12 months ending with the chosen month, so
every view has its own address. A month that cannot be read, a range that runs
backwards or one longer than 24 months shows an error banner and returns status
400. Under the form come four cards (Spent, Expenses, Average and Overall
budget), then "Budgets that need attention", which lists only Approaching and
Exceeded budgets and links to the Budgets page. The four charts sit in a grid,
one column on narrow screens and two from 40rem. Each chart that has nothing to
show is replaced by a sentence, such as "Nothing recorded for December 2026."
with an Add expense button. "PennyTrack" in the header now links to the
dashboard.

### 8.2 Expenses (wide)

```text
| Expenses                                              [+ Add expense]  |
|                                                                        |
| Search [__________]  From [____] To [____]  Category [All v]           |
| Min [____] Max [____]  Sort [Date, newest v]      [Apply] [Clear]      |
|                                                                        |
| Expenses, newest first                                                 |
| +--------+------------+-----------------------+----------+-----------+ |
| | ID     | Date    v  | Description           | Category |    Amount | |
| +--------+------------+-----------------------+----------+-----------+ |
| |EXP-0132| 2026-12-14 | Weekly groceries      | Food     |     45.90 | |
| |        |            |      Edit EXP-0132  Delete EXP-0132          | |
| +--------+------------+-----------------------+----------+-----------+ |
|                                                                        |
| Showing 1 to 25 of 132                       [Previous]  [Next]        |
```

### 8.3 Add or edit expense (narrow)

```text
| [Menu v]  PennyTrack        |
| Add expense                 |
|                             |
| (error summary, if any)     |
|                             |
| Date                        |
| [ 2026-12-16            ]   |
| Amount                      |
| [ 0.00                  ]   |
| Up to 2 decimal places.     |
| Category                    |
| [ Food                v ]   |
| Description                 |
| [                       ]   |
|                             |
| [ Save expense ]  [Cancel]  |
```

### 8.4 Budgets (wide)

```text
| Budgets                                    Month [ December 2026 v ]   |
|                                                                        |
| Overall monthly budget           (!) Approaching  1,284.50 of 1,500.00 |
|                                  [###########|-]  86%     [Edit]      |
|                                                                        |
| Category budgets                                   [+ Add budget]      |
| Food        (!) Approaching  412.50 of 500.00   82%     [Edit]         |
| Transport   (o) OK           230.00 of 400.00   58%     [Edit]         |
| Fun         [x] Exceeded     210.00 of 150.00  140%     [Edit]         |
|                                                                        |
| Editing a budget sets an amount from a chosen month. Earlier months    |
| keep their old amount.                                                 |
```

As built in Step 23: the month is chosen with a GET form
(`/budgets?month=2026-11`) and "Previous month", "This month" and "Next month"
links. The month field is `type="month"`; browsers without a month picker show
a text box, and the server checks the value either way. A month that cannot be
read shows an error banner and returns status 400. Each budget is a card, with
the overall budget first and then the categories by name, and each card links
to "Edit" and "Stop". "Add budget" and "Edit" open the form at `/budgets/set`
(Budget, Amount, From month). "Stop" opens `/budgets/stop`, which asks for the
month to stop from; a GET request never changes anything. The form's From
month starts at the month being viewed. Under the cards, a "Budget changes"
table lists every stored change, oldest month first. With no budgets at all,
the page shows the empty state from section 9; a month where none applies
says "No budgets apply in November 2026."

### 8.5 Import preview (wide)

```text
| Import / Export                                                        |
| Export        [From ____] [To ____]  [Download CSV]                    |
|                                                                        |
| Import        File [Choose file]   [Preview import]                    |
|                                                                        |
| Preview (nothing has been imported yet)                                |
|  120 rows read | 112 new | 8 duplicates | 0 errors                     |
|  [ ] Import the duplicates as well                                     |
|  (table of the first rows and the duplicates)                          |
|                                                                        |
|  [Import 112 expenses]   [Cancel]                                      |
|                                                                        |
| If any row has an error, nothing can be imported. Each bad row is      |
| listed with its row number and the reason.                             |
```

As built in Step 25 (ADR 0017):

- The page has two sections, Export and Import. Step 24 of 4.0 adds a third above
  them, Everything, with one button for the complete export (ADR 0043). The Export
  form's dates are optional; empty dates download every expense. Online, Step 25 adds
  Import everything at the end: a file, a preview with the counts, the total and what
  changes, and one button (ADR 0044).
- A preview appears under the Import form. It gives the counts (rows read,
  new, duplicates, errors), then every row with an error, every duplicate with
  the reason ("already stored as EXP-0003" or "same as row 4"), and the first
  50 new rows, with a line such as "10 more new expenses are not listed
  here."
- Any row with an error blocks the import: the preview says so and shows no
  Import button. A file that cannot be read at all (empty, not UTF-8, with
  wrong columns, too large, or a header with no rows) gets a message under the
  file field and the page returns status 400.
- Instead of the checkbox, each choice is its own button that names what it
  imports, such as "Import 112 new expenses" and "Import all 120, including 8
  duplicates". Each button sits in a small form of its own, so it works
  without JavaScript.
- After an import, the Expenses list opens with a banner that gives the number
  of expenses, their IDs, the duplicates skipped or included and the backup's
  file name.
- If the preview is gone (already used, older than an hour or lost in a
  restart), or the stored expenses changed so that the duplicates differ,
  nothing is imported and the page says why. The hosted edition keeps only the
  newest preview of each account, also through a restart (ADR 0042).

## 9. Empty, loading, error and success states

Empty states say what is missing and offer the next action in a sentence and
one button.

| Where | Message | Action |
|---|---|---|
| Expenses, no data | "No expenses yet. Add your first expense to get started." | Add expense, and Import CSV once the Import / Export page exists (Step 25) |
| Expenses, no match | "No expenses match these filters." | Clear filters |
| Dashboard, no data this month | "Nothing recorded for December 2026." Charts are replaced by this sentence. | Add expense |
| Budgets, none set | "No budgets yet. A budget shows how much of a limit you have used." | Add budget |
| Reports, empty range | "No expenses in this date range." | Change dates |
| Import, before upload | "Choose a CSV file to preview it. Nothing is imported until you confirm." | None |

**Loading:** pages are rendered by the server, so there is no client-side
loading state. For a large import, the button changes to "Importing..." and
is disabled (section 6.9). Without JavaScript, the browser's own loading
indicator shows.

**Errors** name the problem and the fix, and say whether anything changed:

| Situation | Behaviour |
|---|---|
| Invalid field | Field message plus the error summary (section 6.2); the form keeps the values |
| Import with bad rows | Import is blocked; every bad row is listed with its number and reason |
| Unknown address or expense | Error page in the shared layout with the title, the message and links to the pages that exist (built in Step 21). "Page not found: There is no page at this address. Check the address, or choose a page below." An unknown expense says "Expense not found" and names the ID (Step 28) |
| Server error | 500 page: "Something went wrong: PennyTrack ran into an unexpected problem. The details are in the Terminal window where PennyTrack is running. Go back and try again." No stack trace is shown. It does not promise that nothing changed, because an unexpected fault cannot know that (Step 28) |
| Database problems | Damaged, busy, read-only, missing or newer-than-the-app databases get a plain-language message that says what to do (ADR 0023) |

**Success:** a status banner after the change (section 6.7).

## 10. Accessibility checklist

This list is used when building each UI step and again in the Step 28 pass.

- [ ] One `<h1>` per page, with headings in order and no skipped levels.
- [ ] Landmarks: `<header>`, `<nav>` with a label, `<main>` and `<footer>`.
- [ ] A skip link as the first focusable element.
- [ ] The page `lang` attribute is set and each page has a unique `<title>`.
- [ ] Everything works with the keyboard alone, in a logical order.
- [ ] A visible focus ring on every interactive element: 2px, gap of 2px,
      using `--color-focus`.
- [ ] Text contrast of at least 4.5:1, and at least 3:1 for large text, input
      borders, chart marks and focus rings, in both themes.
- [ ] Meaning is never carried by colour alone (status words and shapes,
      chart labels and patterns).
- [ ] Every form field has a visible label; errors are linked to their field.
- [ ] Links in text are underlined.
- [ ] Touch targets are at least 2.75rem.
- [ ] No content lost at 200% zoom or at 320 CSS pixels wide, apart from
      scrolling data tables.
- [ ] `prefers-reduced-motion` and forced-colors mode are respected; borders
      and focus rings stay visible in forced-colors mode.
- [ ] Charts have a title, a description and a data table.
- [ ] Changes after an action are announced with `role="status"` or
      `role="alert"`.
- [ ] Destructive actions need a separate confirmation.
- [ ] Checked with a screen reader on at least the Expenses and Budgets pages
      (recorded in the run log of `docs/manual-ui-checklist.md`).

## 11. Decisions made here and what is still open

Decided here:

- The Harbour palette, with light and dark following the system setting.
- Section 4's layout, breakpoints and navigation.
- Server-side paging at 25 rows with GET filters (6.4).
- A delete confirmation page, not a modal (6.5).
- Charts as listed in section 7, subject to FR-19 in Step 24.
- Hover and pressed colours (section 5.1.1): Step 21.
- Page addresses and endpoint names (section 3): Step 21.
- CSRF with Flask-WTF (Step 10) and success messages with `flash()`
  (ADR 0013, Step 18).

Still open:

- Whether a manual theme switch is wanted. It is out of scope for 2.0 unless
  the project owner decides otherwise.

## 12. Sources consulted

- W3C, Web Content Accessibility Guidelines 2.2: success criteria 1.4.1,
  1.4.3, 1.4.11, 2.4.13 and the Understanding documents for them.
- Okabe and Ito, the colour-blind-safe qualitative palette (also known as the
  Wong palette), used as the starting point for the chart colours.
- Published reviews of current finance dashboards and fintech UX practice
  (2026), used for the calm, clear-hierarchy direction.

## 13. The 3.0 desktop app

Status: decided on 2026-12-20 (Step 6, issue #71), from the
[3.0 requirements](requirements-v3.md) (FR-24 to FR-39) and ADRs 0024 to 0027,
and built in Steps 12 to 21, which updated it wherever the build differed.
Sections 1 to 12 still apply inside the window: the same Harbour palette,
components, accessibility checklist and rules (no inline styles or scripts,
status always a word and a shape, light and dark following the system).

### 13.1 Principles

- **A Mac app first.** Standard menus and shortcuts, a normal title bar with
  the close, minimise and zoom buttons, and no address bar, toolbar or
  browser controls.
- **The same pages.** The window shows the 2.0 pages. New screens are new
  pages in the same layout, so they work with the keyboard, VoiceOver and
  zoom like the rest.
- **No terminal.** Every everyday task, every message and every error is in
  the app. A message never says "see the Terminal".
- **Safe by default.** Destructive actions (delete, restore) have their own
  confirmation page, as delete does in 2.0 (section 6.5).
- **Other websites open in the browser.** A link to another website has
  `target="_blank" rel="noopener noreferrer"`, so the window hands it to the
  default browser (FR-30). A test checks every template.

### 13.2 The window

| What | Behaviour |
|---|---|
| Title | "PennyTrack" |
| First launch | 1200 by 800 points, centred on the main display (FR-27) |
| Minimum size | 800 by 600 points. The medium layout (section 4) fits at this size. |
| Remembered | Size and position, between launches. macOS saves them in the app's preferences (the standard frame autosave), outside the data folder. A zoomed window comes back at its zoomed size. |
| Off-screen | If the remembered position is on no display, the window is centred on the main display. |
| Closing | Closes the app, the same as Cmd+Q, with no question (FR-28) |
| Appearance | Follows the system's light or dark setting, as the pages do |
| Full screen | The standard green button, and View > Enter Full Screen (Control+Cmd+F) |

### 13.3 Menu bar map

| Menu | Items (shortcut) | What they do |
|---|---|---|
| PennyTrack | About PennyTrack | The standard macOS About panel with the name PennyTrack and the version (FR-37) |
| | Settings... (Cmd+,) | Opens the Settings page in the window |
| | Hide PennyTrack (Cmd+H), Hide Others (Option+Cmd+H), Show All | Standard |
| | Quit PennyTrack (Cmd+Q) | Quits (FR-28) |
| Edit | Undo (Cmd+Z), Redo (Shift+Cmd+Z), Cut (Cmd+X), Copy (Cmd+C), Paste (Cmd+V), Select All (Cmd+A) | Work in every text field (FR-29) |
| View | Reload (Cmd+R) | Reloads the current page |
| | Enter Full Screen (Control+Cmd+F) | Standard |
| Window | Minimize (Cmd+M), Zoom, Close (Cmd+W) | Close quits the app |
| Help | Reporting a Problem | Opens the "Report a problem" section of Settings (FR-37) |
| | Show Log File in Finder | Selects the log file in Finder (FR-36). Left out when the log file cannot be written. |

There is no File menu: PennyTrack has no documents, and import, export and
backups are pages. pywebview 6.2.1's own menus cannot have shortcuts and have
no Undo, Redo, Window or Help menu, so the desktop package builds this whole
menu bar itself with AppKit (Step 13).

### 13.4 Pages and navigation

New and changed pages (addresses are confirmed when built; Welcome, Your data
and Settings were built in Step 15):

| Page | Address | Question it answers | Main parts | Step |
|---|---|---|---|---|
| Welcome | `/welcome` | What is this, and where is my data? | See 13.5 | 15 |
| Your data | `/data` | Where are my files? | The data folder, the database and the log file, each with its path, then a "Show the ... in Finder" button for each (FR-31). The log file is left out when it could not be written. | 15 |
| Backups | `/backups` | Is my data backed up, and can I go back? | See 13.7 | 17 |
| Restore | `/backups/restore` | Am I sure? | See 13.7 | 17 |
| Import / Export | `/import-export` | (2.0, plus) | In the app, a third part, "Import from PennyTrack 1.0" (13.6) | 16 |
| Import from PennyTrack 1.0 | `/import-1.0` | What is in this file, and did it all arrive? | The preview, then the report (13.6) | 16 |
| Settings | `/settings` | (2.0, plus) | In the app: Your data (data folder, database, log file, and a link to Your data), Backups (the rules and the backups folder), About PennyTrack (the version) and Report a problem (`#report-a-problem`: what to write down, where the log file is, and a link to the GitHub Issues page that opens in the browser) (FR-37). Browser mode keeps the 2.0 page. | 15 |

Navigation order: Dashboard, Expenses, Budgets, Reports, Categories,
Import / Export, Backups, Settings. Welcome and Your data are reached from
Settings and the welcome flow, not the navigation.

"Show in Finder" buttons only appear in the app. In browser mode
(`pennytrack serve`) the same pages show the paths without the buttons.

CSV files in the app (FR-33, Step 14): "Choose file" on Import / Export opens
the Mac's open panel, which only offers CSV files; the preview and import
flow is unchanged. Export opens the Mac's save dialog, starting in Downloads
with the name `pennytrack-export.csv` (the dialog asks before replacing a
file). After saving, the page shows a success banner: "Exported 12 expenses
to /Users/.../pennytrack-export.csv." Cancel goes back to the page and saves
nothing. If the file cannot be written, an error banner says why and
"Nothing was saved.", and the date range is kept. In browser mode Export is
a download, as in 2.0.

### 13.5 First run: the welcome page

Shown instead of the dashboard in the app (never in browser mode) until
"Start using PennyTrack" is pressed or an expense exists. Pressing it is
remembered in the database (setting `welcome_finished`), so a restart opens
the dashboard. The 1.0 notice is shown when the data folder holds
`expenses.json` (Step 16); "Import it now" then becomes the main button and
"Start using PennyTrack" a secondary one.

```text
+--------------------------------------------------------------+
| PennyTrack                                   [Add expense]   |
| Dashboard  Expenses  Budgets  ...                            |
+--------------------------------------------------------------+
| Welcome to PennyTrack                                  (h1)  |
|                                                              |
| Your expenses are stored on this Mac only, in:               |
|   ~/.pennytrack/pennytrack.db                                |
|   [Show the database in Finder]                              |
| There is no account and nothing is sent anywhere.            |
| PennyTrack backs up your data once a day when it opens and   |
| keeps the newest 10 automatic backups.                       |
|                                                              |
| (only if 1.0 data was found)                                 |
| [i] Data from PennyTrack 1.0 was found: expenses.json.       |
|     [Import it now]  - shows a preview first                 |
|                                                              |
| [Start using PennyTrack]                                     |
+--------------------------------------------------------------+
```

### 13.6 Importing 1.0 data

In the app only (browser mode keeps `pennytrack migrate-json`). As built in
Step 16, it follows the CSV import pattern (section 8.5) on a page of its
own, `/import-1.0`, so it feels the same:

1. **Choose:** the Import / Export page's part "Import from PennyTrack 1.0"
   has "Choose expenses.json", which opens the Mac's open dialog for JSON
   files, and, when the data folder holds `expenses.json`, "Preview the data
   found" (the welcome page's "Import it now" does the same). If the
   database already has expenses, the part explains that a 1.0 import only
   goes into a database with no expenses and offers no button.
2. **Preview:** the file, the number of expenses, the total, the date range
   and the ID range, and "Nothing has been imported yet." Buttons
   "Import N expenses" and "Cancel". A file with no expenses says there is
   nothing to import.
3. **Import:** the database is backed up as for a CSV import
   (`pennytrack.db.pre-import-N`), then the existing migration service copies
   the data (FR-12), keeping a copy of the JSON file beside it. The button
   changes to "Importing..." (section 6.9). If the file changed after the
   preview, nothing is imported and a new preview is shown.
4. **Report:** a success banner and a check table: expenses, total and IDs
   in the file and in the database, each with "Matches" and a tick shape (or
   "Does not match" and a cross), then where the JSON file, its copy, the
   database and the database backup are. The JSON file is never changed.

A file that cannot be read gets an error banner that names the problem and
says that nothing was changed, with "Choose another file".

### 13.7 Backups and restore

The Backups page:

```text
| Backups                                                  (h1) |
| Automatic backups are made once a day when PennyTrack opens; |
| the newest 10 are kept. Manual backups are never deleted.    |
| [Back up now]                                                |
|                                                              |
| Kind       Created               Size     Action             |
| Manual     20 Dec 2026, 14:05    84 KB    [Restore...]       |
| Automatic  20 Dec 2026, 09:12    84 KB    [Restore...]       |
| Safety     19 Dec 2026, 18:40    80 KB    [Restore...]       |
| Import     19 Dec 2026, 18:39    80 KB    [Restore...]       |
|                                                              |
| Restore from a file                                          |
| [Choose file]  [Check this file]                             |
```

- The table is newest first, with the kind as a word. "Back up now" shows a
  success banner with the new backup's name.
- "Restore..." and "Check this file" never change anything. They open the
  restore confirmation page after the backup passes the checks of FR-35
  (integrity, schema version, expected tables). A backup that fails is
  refused with an error banner naming the reason, and nothing changes.
- The confirmation page shows the backup's kind, date, number of expenses
  and total next to the current data's, the sentence "Your current data will
  be replaced. A safety backup of it is made first.", and two buttons:
  "Restore this backup" (danger style) and "Cancel".
- After a restore, a success banner gives the new number of expenses and
  total, and the name of the safety backup, which can be restored to undo it.
- If the automatic backup at launch failed, the dashboard shows a warning
  banner (Approaching colours, triangle shape, `.banner-warning`) with the
  reason and a "Go to Backups" link, until a backup is made with "Back up
  now".
- As built in Step 17: Backups is in the navigation only in the app. The
  table's "Restore" link names its backup for screen readers ("Restore the
  manual backup from 20 Dec 2026, 14:05"). "Restore from a file" opens the
  Mac's open dialog for `.db` files and leads to the same confirmation page,
  where the kind is "Chosen file". If a backup changed between the
  confirmation page and the button, nothing is restored and it is checked
  and shown again.

### 13.8 Loading and error windows

| Situation | What appears |
|---|---|
| Starting | The window stays hidden until its first page has loaded, then appears with the page already drawn, so it never shows an empty or half-drawn page. After 5 seconds it appears anyway. Until then macOS shows the app as opening, as for any app. (Changed in Step 12 from a separate "Starting PennyTrack..." page, which would have been shown for well under a second and needed its own styles.) |
| Already running, and macOS did not bring it forward | A native alert: "PennyTrack is already running." with "Switch to it in the Dock, or quit it and open PennyTrack again." and a Quit button. If the menu or `pennytrack serve` has the data open, the alert names it and says to quit it first. |
| Startup failed (for example, a damaged database or a data folder that cannot be created) | A native alert: "PennyTrack could not start." with the reason in plain words and what to do, and the buttons "Quit" (the default, Return) and "Show Log File" (only when there is a log file). "Your data was not changed." is added when that is true. |
| The log file cannot be written | A warning alert with an OK button before the window opens; the app then opens as usual. |
| Today's automatic backup failed | No alert: the dashboard shows a warning banner with a link to Backups (13.7, Step 17). |
| An error after the window has opened that no page can show | A native alert: "PennyTrack stopped because of an error." saying that every change saved before it is kept and where the details are, with "Quit" and "Show Log File" |
| A page fails while in use | The 2.0 error pages and banners (section 9), inside the window |
| Unexpected error page | In the app (built in Step 21): "PennyTrack ran into an unexpected problem. The details are in the log file, which Help > Show Log File in Finder shows. Go back and try again." The log gets the kind of error, the route and where in the code it happened, never the error's message, which could hold what was typed. `pennytrack serve` keeps the 2.0 wording and Flask's full traceback in its Terminal. |

Native alerts are used only when no page can be shown. They are AppKit's
standard alerts (`NSAlert`, through PyObjC), so they look and read like any
Mac alert (Step 12).

### 13.9 App icon: the Harbour coin

Chosen by the project owner on 2026-12-20, from three directions (a coin, a
stack of coins, a light tile). It matches the tab icon (section 5.6).

- **Shape:** a rounded-square tile in the accent colour `#0b6b6f`, with a
  white coin in the middle. The coin has a thin accent-coloured ring just
  inside its edge, so it reads as a coin and not a dot.
- **Proportions (on the 1024 by 1024 master, set in Step 18):** the tile
  follows Apple's standard macOS icon grid: 824 by 824, 100 in from each
  edge, corner radius 185, with transparent space around it. The coin is 412
  across (half the tile), and its ring is 24 thick, 36 inside the coin's
  edge. Flat colours, no shadow or gradient. At 16 and 32 pixels the ring
  blurs into the coin, which still reads as a coin.
- **Contrast:** white on `#0b6b6f` is above 4.5:1, so the coin stands out in
  light and dark Docks.
- **Sizes:** `scripts/make_app_icon.py` (standard library only) draws an
  `.iconset` of 16, 32, 128, 256 and 512 points at 1x and 2x, and
  `iconutil`, which comes with macOS, makes it into
  `packaging/icons/PennyTrack.icns` (Step 18). The 1024 by 1024 master is
  `packaging/icons/PennyTrack.png`. No Homebrew, and no drawing program.
- **macOS 26 Dock (checked in Step 19):** macOS 26 can place icons that are
  not made with Apple's newest icon tools on a plain background tile. On the
  built app the icon looks right in the Dock and needed no change.

### 13.10 Accessibility of the new screens

Every item of the section 10 checklist applies to the new pages. Also:

- The welcome, backups, restore and 1.0 import pages are checked with the
  keyboard alone and with VoiceOver (Step 21).
- The menu bar items have their standard names, so VoiceOver reads them.
- Native alerts use plain text and standard buttons, so VoiceOver and the
  keyboard (Return and Escape) work.
- Backup kinds and check results are words, never colour alone.

### 13.11 Decisions made here and what is still open

Decided here: the window behaviour (13.2), the menu bar (13.3), the new pages
and navigation order (13.4), the welcome, 1.0 import, backups and restore
flows (13.5 to 13.7), the loading and error windows (13.8) and the icon
direction (13.9).

Decided in Step 13: where the window's size and position are stored (13.2)
and the About panel (13.3).

Decided in Step 15: the addresses `/welcome` and `/data` (13.4).

Decided in Step 16: the 1.0 import's own page, `/import-1.0` (13.6).

Decided in Step 18: the icon's exact numbers (13.9).

Decided in Step 17: the backups pages' addresses, `/backups` and
`/backups/restore` (13.4).

Checked in Step 19: how macOS 26 shows the icon in the Dock (13.9). Nothing
in this section is still open.

## 14. The hosted edition's screens

**Being built for 4.0, not released.** The hosted edition uses the same pages,
components and tokens. This section lists the screens that only it has. They are
in the shared templates, and the Mac edition never shows them.

### 14.1 An outdated edit

Shown when an expense changed after its edit page was opened (ADR 0039). A banner
says that nothing was saved. A table shows "Saved now" next to "What you typed",
and the words "(different)" mark each difference, so colour is never the only
signal. "Save what I typed" is the primary button, and "Keep the saved version" is
a link back to the list.

- **Deleted in the meantime:** the form keeps what was typed and offers "Add it as
  a new expense".
- **Changed before a delete:** the confirmation page shows the expense as it is
  now, says that it was not deleted and asks again.

### 14.2 The screens for accounts

**Approved by the project owner on 2026-12-29 (Step 15).** They were drawn first
with the real styles and made-up data. Built so far (Step 17): the front page, no
invitation, the first sign-in, and the messages for cancelling, for a problem at
Google and for a database that does not answer. Step 18 added the messages for a
session that ended, for signing out and for a blocked account. Step 19 added the time
zone, the account menu, Settings and the page for a new account. The step that builds a screen
updates this section if it differs. Existing pages and the Mac app keep their look.

| Screen | What it shows |
|---|---|
| Front page | The one page for people who are not signed in: an opening section with the headline, the sign-in button and a real picture of the app, then budgets, the month comparison and "Your data, in plain words". People without an invitation are pointed to the Mac app. |
| No invitation | Which Google address was used, that no account was made, and a way to use another one |
| First sign-in | What is stored, who can read it, where, for how long and what a beta means, then the time zone. The browser suggests it. An account is made only after "Create account". |
| Signed out | That nobody can open their PennyTrack in this browser now, and that Google is a separate sign-out |
| Access stopped | That the account is blocked, that nothing was deleted, and whom to ask. No sign-in button, because it would not help. |
| Session ended | Why, that saved data is still there unless the account was deleted, and that an unsent form was not saved. The same page has its own words for signing out, for cancelling at Google and for a problem at Google. |
| New account | Three ways to start: add an expense, import a file, or add made-up expenses. Shown instead of the dashboard until there is an expense or a budget. |
| Made-up data | The dashboard says that some of it is made up. Settings adds or removes it. Before removing, a page says how much will be deleted, and that own and changed items stay. |
| Account menu | A button at the top right of every page, with the address, Settings and "Sign out". On a phone the coin and the arrow make room for it. |
| Settings | Groups on cards: display (the currency symbol and the time zone, saved together), account, recent activity (the newest 20 security events), your data, and deleting the account in a red frame at the bottom. "Your data" has the complete export, and leads to Import / Export. |
| Delete the account | What is removed, in numbers, and what happens to backups. The person types their email address. The button says "Delete this account". Afterwards a card says once that it is done. If a step fails, a card says that nothing was deleted, or that PennyTrack is not sure. |
| Limit reached | Which limit, that nothing was saved, and what to do. For a file it is the error at the file, and for a long text the error at its field. Settings says how many expenses there are. |
| Not ready | The database does not answer: wait a minute. A form that was sent was not saved, because PennyTrack asks who is signed in before it does anything. |

### 14.3 How they look

- **One task, one card:** signing in and the messages around it are a single
  card in the middle, at most 30rem wide, with the coin and the name above it.
- **The front page's opening section** is `#064245`, the accent's darkest shade,
  in light and dark mode. White on it is 11.2:1 and the lighter text 8.8:1.
- **The coin** from the app icon (13.9) stands next to the name.
- **Pictures of the app are real screenshots** with made-up data, and have a
  text description.
- **The Google button** follows Google's rules: its colours, its words and its own
  logo. It is Google's finished picture, unchanged, shown 44 pixels high, and it is
  a link, because the security policy lets forms go to PennyTrack only.
- On a phone everything is one column. Menus work without JavaScript, as the
  existing Menu does.

### 14.4 Why these choices

Checked against published guidelines and public pages of similar apps on
2026-12-29. Only public pages were seen, not the inside of those apps.

| Choice | Reason | Source |
|---|---|---|
| Show the app before asking to sign in | People leave when a sign-in is the first thing they meet. Monarch, YNAB and Copilot Money lead with their product. | [NN/g on login walls](https://www.nngroup.com/videos/login-walls/) |
| Sign out in an account menu | That is where people look, and it shows which account is in use. It costs one more click. | [SAP Fiori, user menu](https://www.sap.com/design-system/fiori-design-web/v1-145/ui-elements/user-menu/usage) |
| Type the email address, not "delete" | It names what is about to go. The button names the action. | [Vercel](https://vercel.com/geist/destructive-action-modal), [GitHub](https://primer.style/product/scenario-patterns/delete) |
| Made-up expenses for a new account | Starter content is an alternative to an empty screen | [Material Design](https://m1.material.io/patterns/empty-states.html) |
| The look of the Google button | Google requires it | [Google](https://developers.google.com/identity/branding-guidelines) |
| Read first, then create the account | Our own rule (FR-48). No outside evidence for or against it was found. | |

Still open: what visitors see while the host itself
is waking up (Step 38).
