# PennyTrack 2.0 Requirements

**Status:** Accepted
**Confirmed with the project owner:** 2026-12-15
**Release:** v2.0.0 (GitHub milestone v2.0.0, issue #29)
**Builds on:** [requirements.md](requirements.md). That document remains the
record of 1.0 and still applies, except where this document says otherwise.

## 1. Purpose

PennyTrack 2.0 turns the finished 1.0 command-line expense tracker into a local
web application. It runs on the user's own computer with a Python backend and a
browser interface, stores data in a local SQLite database and keeps every 1.0
expense feature. It adds budgets with in-app alerts, a dashboard with charts,
CSV import and a safe, one-time migration of existing 1.0 JSON data.

## 2. Users and context

One person tracking their own spending on their own computer. There are no
accounts, no sign-in and no sync. The web server is reachable only from the
same computer.

## 3. Terms

- **Month:** a calendar month such as `2027-03`, taken from the expense date.
  Dates are plain calendar dates, so time zones do not matter.
- **Spent:** the exact sum of the amounts of the expenses in a month, for one
  category or for all categories, as stated.
- **Budget:** a monthly spending limit, for one category or overall.
- **Status:** the alert level of a budget in a month: OK, Approaching or
  Exceeded (section 5).
- **Dry run:** checking an import file and showing the result without changing
  any data.

## 4. Functional requirements

### 4.1 Kept from 1.0

All 1.0 requirements (FR-01 to FR-10) stay, and are now delivered through the
web interface and the JSON API. The 1.0 data rules in section 6 still apply.

| ID    | Requirement | 2.0 notes |
|-------|-------------|-----------|
| FR-01 | Create an expense with a unique ID, date, amount, category and description. | IDs keep the form `EXP-0001`; a new ID is one higher than the largest existing number. |
| FR-02 | List all expenses and retrieve one by ID. | The list never loads an unbounded amount of data into one page (paging approach decided in the UI design and API steps). |
| FR-03 | Edit an expense; delete one only after confirmation. | The web interface asks for confirmation before every delete. |
| FR-04 | Provide default categories and allow user-defined categories. | See FR-13. |
| FR-05 | Search by ID, description or category. | Same matching behaviour as 1.0. |
| FR-06 | Filter by date range, category and optional minimum and maximum amount. | Same behaviour as 1.0. |
| FR-07 | Sort by date or amount, ascending or descending. | Ties are broken deterministically. |
| FR-08 | Report total, count, average, minimum, maximum, category totals and monthly summaries. | Same calculations as 1.0, reused unchanged. |
| FR-09 | Persist expenses between runs. | Now SQLite (FR-11). |
| FR-10 | Export all or date-filtered expenses to CSV with stable column names. | The format is unchanged (ADR 0004). In the web interface the file is delivered as a download; the server never writes to a path chosen by the browser. |

### 4.2 New in 2.0

#### FR-11 Local SQLite persistence

*Story:* As a user, my data lives in one reliable local database that upgrades
safely when PennyTrack does.

- Expenses, categories, budgets and settings are stored in one local SQLite
  database under `~/.pennytrack/` by default. Tests use temporary directories
  only.
- The schema is versioned. Opening an older database upgrades it through tested
  migrations that run in explicit transactions and never lose data silently.
- A database written by a newer version of PennyTrack is refused with a clear
  message and is not modified.
- Money is stored so that values round-trip exactly, with no float conversion
  (the method is decided in ADR 0006).
- A corrupt, locked or unreadable database, or a missing data folder, produces
  a clear error and changes nothing.

#### FR-12 One-time migration of 1.0 JSON data

*Story:* As an existing 1.0 user, I can move my expenses into 2.0 without
losing or altering anything.

- The migration starts only when the user asks for it. It is never silent.
- The source is the 1.0 JSON file (default `~/.pennytrack/expenses.json`). The
  migration never modifies or deletes it.
- A backup copy of the JSON file is made before anything is written to the
  database.
- Every record is validated with the same rules as 1.0. If any record is
  invalid, nothing is migrated and the report names each bad record.
- Expense IDs are preserved exactly (for example `EXP-0042` stays `EXP-0042`).
- A verification report compares the JSON data with the database: record count,
  total amount, totals per category and totals per month. The migration counts
  as successful only if all of them match exactly.
- Running the migration a second time must never create duplicate expenses.
- Tests use synthetic data only.

#### FR-13 Categories

*Story:* As a user, I can see my categories and add my own, including before I
have spent anything in them.

- The categories page lists the default categories, custom categories and any
  category used by an expense, sorted ignoring case.
- A custom category can be added. Names are trimmed, must not be empty and must
  be unique ignoring case (adding `food` when `Food` exists is rejected with a
  clear message).
- A category can have a budget before any expense uses it.
- Renaming and deleting categories are not part of 2.0.

#### FR-14 Monthly category budgets

*Story:* As a user, I can set how much I want to spend in a category each
month.

- A budget amount follows the same rules as an expense amount: greater than
  zero, at most 999,999,999.99 and at most 2 decimal places.
- In any month, a category has at most one budget amount (see FR-16).
- Expenses count toward a category budget when their category matches the
  budget's category ignoring case.

#### FR-15 Overall monthly budget

*Story:* As a user, I can also set one limit for all my spending in a month.

- The overall budget is optional and independent of the category budgets. It is
  not required to equal their sum.
- Every expense counts toward the overall budget, including expenses in
  categories that have no budget.
- It follows the same amount rules and the same change rules (FR-16) as a
  category budget.

#### FR-16 Changing budgets over time

*Story:* As a user, I can change a budget without rewriting my history.

- Each budget change has an amount and an effective-from month. The default
  effective-from month is the current month.
- For a given month, the budget that applies is the latest change whose
  effective-from month is that month or earlier. Earlier months keep their old
  amount. A month before the first change has no budget.
- Setting a change for a month that already has a change replaces it.
- A budget can be stopped from a chosen month onward. Months before that month
  are unaffected, and months from then on have no budget until a new amount is
  set.

#### FR-17 Budget status and alert levels

*Story:* As a user, I am warned when I am close to a limit and when I pass it.

- The status of a budget in a month is computed from exact Decimal amounts as
  defined in section 5.
- There are three statuses: OK, Approaching and Exceeded.
- A month or category with no budget has no status and raises no alert.

#### FR-18 Alert display

*Story:* As a user, I can see alerts without hunting for them.

- Alerts appear in the web interface only. There is no email, push or other
  notification.
- The budgets page shows, for each budget in the selected month (default: the
  current month): category, budget amount, spent, remaining, percentage used
  and status.
- The dashboard shows a summary of budgets that are Approaching or Exceeded.
- Status is shown as text and an icon as well as colour, so it never depends on
  colour alone.
- Alerts are calculated when a page is viewed. Nothing is stored or sent.

#### FR-19 Dashboard and charts

*Story:* As a user, I can see where my money goes at a glance.

- The dashboard has four views: spending over time (monthly totals over a
  chosen date range), category breakdown (category totals for a chosen month or
  range), budget progress (spent against budget for a chosen month) and a
  month-by-month comparison (two chosen months, by total and by category; the
  default is the current month against the previous one).
- Every chart has a text alternative: a table or a summary with the same data.
- No chart relies on colour alone to carry meaning.
- Charts are built only from tested reporting and budget logic. Any new
  calculation is a pure function with its own tests.
- An empty period shows a designed empty state, not a blank or broken chart.

#### FR-20 CSV import

*Story:* As a user, I can bring expenses in from a CSV file and see exactly what
will happen before anything changes.

Details are in section 7. In summary:

- A dry run shows what would be imported and reports every problem row.
- Import is all or nothing for invalid rows. A single invalid row blocks the
  whole import and nothing is changed.
- Duplicates are detected, listed and skipped by default. The user may choose
  to import them anyway.
- Existing expenses are never changed or deleted by an import.

#### FR-21 Settings

*Story:* As a user, I can set how amounts are shown and see where my data is.

- A currency symbol (a short text such as `$`, `€`, `£` or `AUD`) can be set.
  It is for display only: stored amounts are unaffected and there is no
  currency conversion. The default value is `$`.
- The page shows, read-only, the data folder, the database location and the
  PennyTrack version.

#### FR-22 JSON API

*Story:* As a user or a script, I can use everything the web pages offer
through a JSON API.

- The web pages call the services directly. The JSON API is a second thin layer
  over the same services, so both follow the same rules. Neither contains
  business rules (ADR 0005).
- The API covers expenses (including search, filter and sort), categories,
  budgets, reports, CSV import (dry run and apply) and CSV export.
- Amounts are exchanged as strings, never as JSON numbers.
- Invalid input gets a specific, readable error message and an appropriate HTTP
  status code (for example 400 for invalid input and 404 for an unknown ID).

#### FR-23 The 1.0 command-line interface

- The 1.0 command-line interface is kept (ADR 0005). It offers the 1.0 expense
  features only. Budgets, CSV import and charts are web-only in 2.0.
- It uses the same services and the same SQLite repository as the web
  application, with no duplicated logic.
- It switches from the JSON file to SQLite only after the migration exists
  (FR-12). If it finds 1.0 JSON data and no database, it says so and points to
  the migration instead of showing an empty list.
- Running `pennytrack` with no subcommand still opens the interactive menu. The
  web application is started with a new `pennytrack serve` command.

## 5. Budget and alert rules

Let B be the budget amount and S the amount spent, both exact Decimals.

| Status | Condition |
|--------|-----------|
| OK | S is less than 80% of B (S < 0.80 x B) |
| Approaching | S is at least 80% of B and no more than B (0.80 x B <= S <= B) |
| Exceeded | S is greater than B (S > B) |

- Spending exactly equal to the budget is **Approaching**, not Exceeded.
- The 80% threshold is one fixed constant in 2.0. It is not configurable.
- The comparison uses exact amounts. It never uses a rounded percentage.
- Remaining is B minus S. A negative value means the budget is exceeded by that
  amount.
- The percentage used is for display only and is rounded down to a whole number.
- A budget with no spending is OK.
- There is no rollover. Unspent budget in one month never increases another
  month.
- Changing a budget never changes the status of a month before its
  effective-from month (FR-16).

Worked examples (synthetic numbers):

| Budget | Spent | Status | Why |
|--------|-------|--------|-----|
| 200.00 | 159.99 | OK | 80% of 200.00 is 160.00, and 159.99 is below it |
| 200.00 | 160.00 | Approaching | exactly 80% |
| 200.00 | 200.00 | Approaching | exactly the budget is not over it |
| 200.00 | 200.01 | Exceeded | over the budget |
| 33.33 | 26.66 | OK | 80% of 33.33 is 26.664, and 26.66 is below it |
| 33.33 | 26.67 | Approaching | 26.67 is at least 26.664 |

A change over time (synthetic): a Groceries budget of 300.00 effective from
2027-01 and changed to 350.00 effective from 2027-03 applies 300.00 in January
and February and 350.00 from March onward. Months before 2027-01 have no
Groceries budget.

## 6. Data rules

The 1.0 data rules still apply, and the following are added.

- `id`: unique string such as `EXP-0001`.
- `date`: a valid calendar date, stored and exchanged as ISO 8601 (`2026-12-10`).
- `amount`: Decimal, greater than zero, at most 999,999,999.99 and at most 2
  decimal places. It is parsed from a string, never from a float.
- `category` and `description`: non-empty after trimming.
- Money never uses `float`, and never a Decimal built from a float.
- Totals are exact. Averages are rounded half-up to two decimal places.
- Category names are compared ignoring case, in reports, budgets and import.
- One configurable currency symbol, with no conversion (FR-21).
- A budget month is written `YYYY-MM`.
- Reports, lists and exports have a deterministic order.
- CSV export keeps the ADR 0004 format: columns `id,date,amount,category,description`,
  UTF-8 with a byte order mark, CRLF line endings, rows ordered by date then ID
  number, and an apostrophe prefix on text starting with `=`, `+`, `-`, `@`,
  tab or carriage return.

## 7. CSV import rules

### 7.1 File format

- The file is UTF-8, with or without a byte order mark. Line endings may be CRLF
  or LF.
- The first row is a header. Header names are matched ignoring case and
  surrounding spaces.
- Required columns: `date`, `amount`, `category`, `description`.
- Optional column: `id`. It is ignored. Imported expenses always get new IDs,
  assigned in file order.
- Any other column is an error that names the column. Repeated column names are
  an error. Column order does not matter.
- Completely blank lines are ignored. A row with too many or too few fields is
  an error.
- A file with a header and no data rows is an error ("no rows to import").
- A maximum file size is set when import is built (Step 15) and documented. A
  larger file is rejected with a clear message.
- Text that starts with an apostrophe followed by `=`, `+`, `-` or `@` has that
  one apostrophe removed, which reverses the protection that the export adds
  (ADR 0004). Files exported by PennyTrack therefore import back unchanged.

### 7.2 Row validation

Each row is validated with the same rules as an expense entered by hand.

- `date` must be a real calendar date written `YYYY-MM-DD`.
- `amount` must be plain decimal text, greater than zero, at most 999,999,999.99
  and with at most 2 decimal places. Currency symbols and thousands separators
  (such as `$4.50` or `1,234.50`) are rejected with a clear message.
- `category` and `description` must not be empty after trimming.

### 7.3 Dry run and applying

- The dry run changes no data. It reports the number of rows read, the number
  valid, the duplicates found and each invalid row, with a preview of the
  expenses that would be added.
- Every problem is reported with its row number (the header is row 1), the
  column, the value (shortened if long) and the reason.
- If any row is invalid, the import cannot be applied. Nothing is imported.
- Applying an import requires an explicit confirmation after the dry run. The
  data applied is the same file content that was previewed, and it is checked
  again when applied.
- An import runs in a single transaction. It either adds every row it should or
  none.
- A copy of the database is made before an import is applied.
- After a successful import, the report states how many expenses were added,
  how many duplicates were skipped or imported, and the IDs that were assigned.
- An import never changes or deletes existing expenses.

### 7.4 Duplicates

- A row is a duplicate when its date, amount, category and description all match
  an existing expense. Text is compared after trimming and ignoring letter case.
  Amounts are compared as exact Decimals.
- Rows repeated inside the same file are also detected. The first occurrence is
  kept, and later identical rows are duplicates.
- The dry run lists and counts every duplicate.
- By default, duplicates are skipped. Before applying, the user may choose to
  import duplicates anyway. The choice covers all duplicates in the file.
- Every duplicate appears in the report, whichever way the user chose. Nothing
  is skipped or imported without being shown.

## 8. Non-functional requirements

| ID | Area | Requirement |
|----|------|-------------|
| NFR-01 | Correctness | Exact Decimal arithmetic everywhere. Malformed data is rejected with a clear error, never silently accepted or changed. |
| NFR-02 | Local-only security | The server binds to 127.0.0.1 by default. There is no authentication, and the documentation says so plainly. Binding to any other address needs an explicit decision and a documented warning. |
| NFR-03 | Web security | All user-provided text is escaped in HTML. State-changing requests are protected against cross-site request forgery. The protection chosen is explained in the design. |
| NFR-04 | Offline | No scripts, fonts or styles are loaded from the internet. All assets are bundled with the app. |
| NFR-05 | Accessibility | Keyboard accessible, visible focus, labelled form fields and sufficient colour contrast (aim for WCAG AA). Charts have text alternatives and never rely on colour alone. |
| NFR-06 | Responsive | The layout works at desktop and mobile widths. Empty, loading, error and success states are designed. |
| NFR-07 | Data safety | Multi-step writes use explicit transactions. Data is backed up before a migration or an import is applied. Parameterised queries only. |
| NFR-08 | Reliability | A corrupt database, a locked file and a missing data folder each give a clear error and no data loss. |
| NFR-09 | Architecture | Layers only talk downward: UI, web layer, services, repository interface, SQLite repository. Pure logic (models, validation, reporting, budgets) depends on nothing above it. There is no SQL in routes and no business rules in templates. |
| NFR-10 | Testability | Dependencies are injected. The current date is supplied to budget logic rather than read inside it. Every repository passes one shared contract test suite. Tests are deterministic, use synthetic data and temporary directories, and never touch real data. |
| NFR-11 | Privacy | Data stays on the user's computer. The database is unencrypted and this is documented. There is no telemetry. |
| NFR-12 | Compatibility | Python 3.11 or newer, tested in CI on 3.11 and 3.13. macOS is the primary platform. |
| NFR-13 | Quality gates | pytest, Ruff lint and Ruff format checks pass, and CI is green before every merge. |
| NFR-14 | Documentation | Documentation is updated in the same change as any behaviour change and never describes something that is not true. |

## 9. Out of scope for 2.0

Authentication and user accounts, cloud sync, bank integrations or imports,
receipt OCR, currency conversion or multiple currencies, recurring expenses,
predictive analytics, email or push notifications, mobile apps.

Also not in 2.0 (these can be added later by an explicit scope decision):
budget rollover, a configurable alert threshold, renaming or deleting
categories, and choosing duplicates row by row on import.

## 10. Decisions still to be made

| Decision | Where it is recorded |
|----------|----------------------|
| Web framework, frontend approach and how the CLI is treated: DECIDED (Flask with server-rendered templates; CLI kept) | ADR 0005 (accepted) |
| How money is stored in SQLite, the schema approach and the migration strategy: DECIDED (integer cents; built-in sqlite3 with PRAGMA user_version; forward-only migrations with a backup first; explicit JSON copy command) | ADR 0006 (accepted) |
| Where categories and settings are stored (table layout): DECIDED (same database; a `categories` table for custom names, a `settings` table of key/value pairs; an expense keeps its category as plain text) | ADR 0008 (accepted) |
| Chart approach and offline asset handling: DECIDED (hand-built inline SVG charts; local static files and system fonts) | ADR 0007 (accepted) |
| Visual design, paging approach and empty and error states | docs/ui-design.md (Step 9) |
| What a second run of the 1.0 migration does | Step 14 |
| Maximum import file size and backup retention | Step 15 |

ADR 0004 already exists (CSV export), so the 2.0 ADRs are numbered from 0005.

## 11. Rules confirmed with the project owner (2026-12-15)

| Question | Decision |
|----------|----------|
| Alert levels | OK below 80%, Approaching from 80% up to and including 100%, Exceeded above 100%. One fixed 80% constant. |
| Rollover | None. Each month stands alone. |
| Editing a budget | An amount plus an effective-from month. Earlier months keep their old amount. |
| Overall and category budgets | Independent. All expenses count toward the overall budget. |
| What is a duplicate | Date, amount, category and description all match, ignoring surrounding spaces and letter case in text. Duplicates inside the file are also detected. |
| Handling duplicates | Listed and counted in the preview, skipped by default, with an option to import anyway. |
| Invalid rows | All or nothing. Any invalid row blocks the whole import and the report lists each bad row with its number and reason. |
