# PennyTrack architecture

This document has two parts. Every section before "PennyTrack 2.0 design"
describes the code as it is today (version 1.0, on `main`). If it ever
disagrees with the source, the source is right and this file needs fixing.
The last section, "PennyTrack 2.0 design", is a plan, not working code.
Nothing in it exists until the step named beside it is finished, and that
step updates this file in the same commit.

## Layers

```text
cli.py        prompts, menu, printed tables         (talks to the user)
  |-- services.py    use cases: add, get, update, delete, search, filter, sort
  |      '-- repository.py  ExpenseRepository (a Protocol), StorageError
  |             ^
  |             '-- storage.py  JsonExpenseRepository  --> expenses.json
  |-- reporting.py   pure report calculations
  '-- export.py      CSV writer                       --> .csv file

models.py (Expense) and validation.py (parsers) are used by every layer.
```

The rules that keep the layers apart:

- The CLI never reads or writes files. Storage goes through the service and
  CSV output goes through `export.py`.
- Services depend on the `ExpenseRepository` protocol, not on JSON, so storage
  can be swapped or faked in tests.
- Reporting calculations return plain data. All formatting lives in `cli.py`.

## Modules

| File | Responsibility |
|---|---|
| `__main__.py` | Entry point for `python -m pennytrack`; calls `cli.main()`. |
| `__init__.py` | Package docstring and `__version__`. |
| `cli.py` | The `Cli` class (menu and forms), table formatting, `build_parser()`, `make_output_safe()` and `main()`. |
| `services.py` | `ExpenseService` (add, get, list, find, update, delete, categories), plus `search_expenses`, `filter_expenses`, `sort_expenses` and `DEFAULT_CATEGORIES`. |
| `repository.py` | The `ExpenseRepository` protocol (`list_all`, `get`, `add`, `update`, `delete`), `StorageError`, `ExpenseNotFoundError` and `find_index()`. |
| `storage.py` | `JsonExpenseRepository` (the interface built on its public `load()` and `save()`), record conversion (`expense_to_dict`, `expense_from_dict`) and `default_data_path()`. |
| `sqlite_repository.py` | `SqliteExpenseRepository`: the SQLite implementation of the interface, with parameterised SQL and one transaction per write. Not used by the CLI yet. |
| `migrations.py` | The versioned schema, `open_database()` and the migration runner (backup first, newer databases refused). |
| `money.py` | `to_cents()` and `from_cents()`: the only place `Decimal` amounts become integer cents (ADR 0006). |
| `json_migration.py` | The one-time copy of 1.0 JSON data into SQLite: JSON backup, all-or-nothing write, read-back check and report (ADR 0009). Run with `pennytrack migrate-json`. |
| `import_backup.py` | Database backup made before a CSV import, keeping the newest 5 |
| `csv_import.py` | CSV import: read, validate and plan an import, then save it |
| `budgets.py` | Budget models and alert calculations |
| `budget_service.py` | Budget use cases: set, stop, list and report budgets |
| `category_service.py` | Category use cases: list and add custom categories |
| `reporting.py` | `summarise()`, `totals_by_category()`, `totals_by_month()` and the `Summary` and `GroupTotal` dataclasses. |
| `export.py` | `export_expenses()`, `resolve_export_path()`, `ExportError` and `ExportFileExistsError`. |
| `models.py` | The frozen `Expense` and `NewExpense` dataclasses, `next_expense_id()`, `id_number()`, `format_expense_id()` and `parse_expense_id()`. |
| `validation.py` | `parse_amount`, `parse_date`, `ensure_date`, `require_text`, `validate_expense_id`, `MAX_AMOUNT` and `ValidationError`. |

`export.py` is not part of the original project brief's module list. It was
added so that CSV code is separate from both the CLI and the services.

## Key data structures

`Expense` is a frozen (immutable) dataclass:

| Field | Type | Rules |
|---|---|---|
| `id` | `str` | Looks like `EXP-0001`; at least four digits. |
| `date` | `datetime.date` | A real calendar date (not a `datetime`). |
| `amount` | `Decimal` | Greater than 0, at most 999,999,999.99, exactly two decimal places. |
| `category` | `str` | Not empty after trimming. |
| `description` | `str` | Not empty after trimming. |

An `Expense` validates itself when it is created. Because it is immutable,
"editing" builds a new instance with `dataclasses.replace()`, so every
validation rule runs again.

`Summary` holds count, total, average, minimum and maximum. For an empty set
the count is 0, the total is `0.00` and the rest are `None`. `GroupTotal`
holds a label, a count and a total.

## Data flow: adding an expense

1. `Cli._add` asks the service for the category list. If storage is unreadable
   this fails before the user types anything.
2. Each answer is parsed with the helpers in `validation.py`. A bad answer is
   reported and only that question is asked again.
3. `ExpenseService.add_expense` builds a validated `NewExpense` (an expense
   with no ID yet) and calls `repository.add()`.
4. `JsonExpenseRepository.add` loads the file, gives the expense the next ID
   with `next_expense_id()`, then writes a temporary file in the same folder,
   flushes it to disk and swaps it in with `os.replace`.
5. The CLI prints `Added EXP-0001.`

Every service operation goes to the repository. The service keeps no copy of
the data, so the repository is the single source of truth, and a failed write
changes nothing.

## Storage format

```json
{
  "version": 1,
  "expenses": [
    {
      "id": "EXP-0001",
      "date": "2026-10-03",
      "amount": "45.90",
      "category": "Food",
      "description": "Weekly groceries"
    }
  ]
}
```

Amounts are strings so no precision is lost. Loading is strict: invalid JSON,
an unsupported version, invalid records, missing or unknown fields and
duplicate IDs all raise `StorageError`, and nothing is partly loaded. See
[ADR 0002](decisions/0002-json-storage.md).

## Errors

| Exception | Defined in | Meaning |
|---|---|---|
| `ValidationError` (a `ValueError`) | `validation.py` | Bad user input or a bad stored record. |
| `ExpenseNotFoundError` (a `LookupError`) | `services.py` | No expense has that ID. |
| `StorageError` | `storage.py` | The data file cannot be read, parsed or written. |
| `ExportError` | `export.py` | The CSV cannot be written. `ExportFileExistsError` is a subclass. |

Inside a form, a `ValidationError` from one answer prints `Invalid input: ...`
and asks that question again. Any of the four errors raised by a menu action
prints `Error: ...` and returns to the menu. If the data file is corrupt at
startup, `main()` prints the error to stderr and exits with code 1 without
touching the file.

## Testability

`Cli` receives its input function, output function and "today" function as
parameters (defaulting to `input`, `print` and `datetime.date.today`), so tests
script whole sessions without a keyboard, terminal or real clock. See
[ADR 0001](decisions/0001-cli-interface.md).

## Dependencies

- Runtime: none. Only the Python standard library is used.
- Development: `pytest` and `ruff` (see `requirements-dev.txt`).
- Build: `setuptools`, with the package in `src/pennytrack` and the version
  read from `pennytrack.__version__`.

Module imports flow one way: `cli` imports `export`, `reporting`, `services`,
`storage`, `models` and `validation`; `export` imports `services.sort_expenses`;
`services` and `storage` import `models` and `validation`; `reporting` imports
`models`; `models` imports `validation`.

## PennyTrack 2.0 design (planned, not yet built)

PennyTrack 2.0 turns the command-line tracker into a local web app: a Python
backend, a browser UI, local SQLite storage, budgets with alerts, a charts
dashboard, CSV import and a safe migration of 1.0 JSON data. This section is
the target design. It follows [the 2.0 requirements](requirements-v2.md) and
[ADR 0005](decisions/0005-flask-server-rendered-web-app.md),
[ADR 0006](decisions/0006-money-storage-and-sqlite-schema.md) and
[ADR 0007](decisions/0007-charts-and-offline-assets.md). Where those documents
and this section disagree, the ADRs win and this section needs fixing.

### Planned layers

```text
Browser            HTML pages, CSS, small plain JavaScript where needed
  |
  v
Web layer          page routes (Jinja2 templates)    JSON API routes
  |                        |                               |
  |                        '--- both call the same -------'
  |                                    |
cli.py (kept) ---------------------+   |
                                   v   v
Services           expenses, categories, budgets, CSV import, settings
  |                uses pure modules: models, validation, reporting,
  |                budget calculations, SVG chart functions
  v
Repository         interface (the port): services depend only on this
  |
  v
SQLite repository  the adapter       --> database file under ~/.pennytrack/

JSON repository    kept only for the one-time 1.0 migration --> expenses.json
```

The rules that keep the 2.0 layers apart:

- Layers only talk downward. Pure modules depend on nothing above them.
- Route handlers are thin. They parse and validate input, call a service and
  shape the response. There is no SQL and no business rule in a route or a
  template.
- Page routes call the services directly. The JSON API is a thin second layer
  over the same services, not a separate code path.
- The 1.0 CLI stays. It uses the same services and the same SQLite repository
  as the web app, with no duplicated logic. If it finds JSON data and no
  database, it warns the user. Running `pennytrack` with no arguments still
  opens the menu; `pennytrack serve` starts the web app (Step 26, ADR 0019).
- Services receive their repository as a parameter, so tests use fakes or a
  temporary SQLite database and never touch real data.

### What stays and what changes

| Part | In 2.0 |
|---|---|
| `models.py`, `validation.py`, `reporting.py` | Kept. Pure logic is reused as it is, and charts and budgets are built on `reporting.py`. |
| `services.py` | Same use cases. It depends on the repository interface in `repository.py` (`list_all`, `get`, `add`, `update`, `delete`), added in Step 11. |
| `storage.py` | The JSON repository is kept only as the source for the migration (Step 14). |
| `cli.py` | Kept, on the same services and the SQLite repository. |
| Expense IDs | Stored as an integer primary key. `EXP-0001` becomes a display format. 1.0 IDs carry over exactly. |

### Money and the database (ADR 0006)

- Money is stored as INTEGER cents, so 12.10 is stored as 1210. Budgets use
  the same representation.
- The conversion between `Decimal` and cents happens in one place, the
  repository boundary, using `Decimal` and integer arithmetic only. A value
  with more than two decimal places is rejected, not rounded.
- The 1.0 limits carry over: amount greater than 0 and at most 999,999,999.99,
  which is 99,999,999,999 cents. A CHECK constraint enforces this in the
  database as well.
- The app uses Python's built-in `sqlite3` module with hand-written,
  parameterised SQL. There is no ORM and no migration library.
- Multi-statement changes run inside explicit transactions.

### Schema versioning (ADR 0006)

- `PRAGMA user_version` holds the schema version.
- Migrations are ordered, numbered steps. Each runs in one transaction that
  also raises `user_version`.
- An existing database is copied to a backup before it is upgraded.
- A database that is newer than the app is refused.
- Migrations only go forward. There are no downgrades.
- A failed migration leaves both the data and `user_version` unchanged, and a
  test proves it (Step 12).

### Planned data flows

Adding an expense in the browser:

1. The browser submits the form to a page route.
2. The route checks the request, parses the fields with the helpers in
   `validation.py` and calls the expense service.
3. The service builds a validated `NewExpense` and asks the repository to
   store it. The repository assigns the ID.
4. The SQLite repository converts the `Decimal` amount to integer cents and
   runs a parameterised `INSERT` in a transaction.
5. The route shows the result, or a clear error with the correct HTTP status.

Budget status for a month:

1. The budget service asks the repository for that month's expenses and the
   budget amounts in effect for that month.
2. `reporting.py` totals the spending. Pure budget code compares each total
   with its budget.
3. The level is OK below 80% of the budget, Approaching from 80% up to and
   including 100%, and Exceeded above 100%. The 80% value is one fixed
   constant, and there is no rollover between months.
4. Pages show the level as text, never by colour alone.

CSV import:

1. The user uploads a file. The service parses and validates every row.
2. Any invalid row blocks the whole import, and the report lists each bad row
   with its number and the reason. There is never a partial silent import.
3. Duplicates are found by date, amount, category and description (text
   compared ignoring spaces and case, amounts as exact `Decimal` values),
   including duplicates inside the file.
4. The dry-run preview lists and counts the duplicates. They are skipped by
   default, with one choice to import them all anyway.
5. When the user confirms, the rows are written in one transaction with new
   IDs. An `id` column in the file is ignored.

Migrating 1.0 JSON data:

1. The user runs an explicit command. It never runs automatically.
2. The JSON repository reads `expenses.json`. The JSON file is never changed
   or deleted.
3. A backup is made, then everything is written in one all-or-nothing
   transaction.
4. The command ends with a verification report comparing the two stores.

### Charts and static files (ADR 0007)

- Charts are hand-built inline SVG, made by small pure Python functions that
  take data from the existing reporting and budget code. There is no chart
  library and no matplotlib.
- Every chart has an SVG title and description, plus an HTML table holding the
  same data. Meaning never depends on colour alone.
- All user text that goes into an SVG, such as a category name, is escaped.
- There are no hover tooltips and no zoom. Values appear as labels and in the
  table.
- All assets live in `src/pennytrack/static/` and Flask serves them. The app
  uses the system font stack. Nothing loads from an external CDN, so the app
  works offline.

### Local-only and security

- The server binds to 127.0.0.1 by default. Binding to 0.0.0.0 would need an
  explicit decision and a documented warning.
- There is no authentication in 2.0. It is a single-user local app, and the
  documentation says so plainly.
- All user text is escaped in HTML. State-changing requests will be protected
  against cross-site request forgery. The mechanism is still open (see below).
- Step 28 adds a Content-Security-Policy header limited to `'self'`, so the
  browser enforces the offline rule.

### Planned parts and the step that builds each

| Part | Step |
|---|---|
| Repository interface and shared contract tests | 11 |
| Versioned SQLite schema and migration runner | 12 |
| SQLite expense repository | 13 |
| 1.0 JSON to SQLite migration | 14 |
| CSV import with dry run | 15 |
| Budget models and pure alert calculations | 16 |
| Budget persistence and budget services | 17 |
| Web app skeleton: app factory, configuration, error handling, health check | 18 |
| Expenses and categories API | 19 |
| Budgets, reports and import/export API | 20 |
| Base UI: layout, navigation, design tokens, static files | 21 |
| Expenses pages | 22 |
| Budgets page with alerts | 23 |
| Dashboard and charts | 24 |
| Import/export pages and settings | 25 |
| `pennytrack serve` entry point | 26 |

### Decisions still open

| Question | Decided in |
|---|---|
| CSRF mechanism, and which server runs the app | Step 10 |
| Visual design, paging approach, empty and error states | Step 9 |
| Where categories and settings are stored (table layout) | Decided in ADR 0008 (Step 12) |
| Meaning of `--data-file` in 2.0, and what a second run of the JSON migration does | Step 14 |
| Maximum import file size, and backup retention | Step 15 |

### Dependencies in 2.0

- Runtime: Flask (which brings Jinja2), plus whatever Step 10 shows is needed
  to serve the app. Every new dependency needs a one-line reason and must work
  on Python 3.11 and 3.13.
- Development: unchanged, `pytest` and `ruff`.
- No Node.js and no build step for the frontend.

## Web app skeleton (built in Step 18)

The web app lives in `src/pennytrack/web/` (ADR 0005, ADR 0013).

| Module | Job |
| --- | --- |
| `web/app.py` | `create_app(database_path, config=None)` builds a configured Flask app. It does not open the database. |
| `web/context.py` | Gives each request its own `SqliteExpenseRepository`, kept in `flask.g`, and builds `ExpenseService`, `CategoryService` and `BudgetService` on it. |
| `web/api.py` | The JSON API blueprint under `/api/`. So far it has `GET /api/health`. |
| `web/errors.py` | Turns errors into responses: JSON under `/api/`, a small HTML page elsewhere. |
| `templates/error.html` | The HTML error page. Step 21 gives it the shared layout. |

How errors become responses:

| Error | Status |
| --- | --- |
| `ValidationError` | 400 |
| Missing or expired CSRF token | 400, asking the user to reload the page |
| `ExpenseNotFoundError` | 404 |
| Unknown address | 404 |
| Wrong method | 405, with an `Allow` header |
| `StorageError` | 503 |
| Anything unexpected | 500, with a general message and no internal details |

API errors have this shape:

    {"error": {"status": 404, "title": "Not found", "message": "..."}}

`GET /api/health` answers `{"status": "ok"}` when the app can read its
database, and a 503 error otherwise. Like the menu, it creates a missing
database on first use.

## JSON API (built in Step 19)

The API is documented for its users in `docs/api.md` (ADR 0014). Inside the
web layer:

| Module | Job |
| --- | --- |
| `web/api.py` | Thin routes for health, the CSRF token, expenses and categories. |
| `web/schemas.py` | Turns JSON into PennyTrack types and back, using `validation.py` for every check. |
| `web/paging.py` | Splits a list into pages of 25. Also used by the expenses page in Step 22. |

## Budgets, reports and files in the API (built in Step 20)

See `docs/api.md` and ADR 0015.

- `import_service.run_import()` is the one place that applies an import: it
  refuses a plan with invalid rows, backs up the database, then saves every row
  in one change. The menu's `import-csv` command and `POST /api/import` both
  call it.
- `export.write_csv()` writes the export format once. `export_expenses()` uses
  it for a file and `csv_bytes()` for the web download, so they cannot differ.
- The web layer reads today's date from the app setting `TODAY`, which tests
  replace with a fixed date (NFR-10). Budget logic still receives the month as
  an argument.

## Web pages (built in Steps 21 to 25c)

The pages are server-rendered from Jinja2 templates in
`src/pennytrack/templates/` (ADR 0005). Page routes call the services
directly, like the API.

| Module | Job |
| --- | --- |
| `web/navigation.py` | The navigation, which only lists pages that exist, and the home and Add expense links. |
| `web/pages.py` | The page routes: the dashboard at `/`, the expense pages, the Categories page, the budget pages, the Reports page, the Import / Export page and the Settings page. Routes read the form or query string, call the services and render a template. |
| `web/formatting.py` | How amounts ("$1,234.50", with the currency symbol from the settings), months ("December 2026") and dates ("1 December 2026") are written (ADR 0018). |
| `web/budget_bar.py` | Measurements for the budget bar (Step 23). |
| `web/charts.py` | Chart measurements and one-sentence findings for the dashboard, from the totals in `reporting.py` (ADR 0016). |
| `web/import_drafts.py` | Keeps a previewed import file in memory under a one-time code, for at most an hour (ADR 0017). |
| `web/import_view.py` | What the Import / Export page says about a preview and an import: the counts, the rows to list, the button labels and the result message. |
| `web/downloads.py` | The CSV download, shared by the Import / Export page and `GET /api/export`. |
| `settings_service.py` | Checks and stores the currency symbol in the `settings` table; the pages read it once per request (ADR 0018). |
| `templates/components.html` | Shared macros, including the status badge, the budget card and the chart bars. |

## Starting the web app (built in Step 26)

`pennytrack serve` runs the web app with Waitress on 127.0.0.1 (ADR 0019).

| Module | Job |
| --- | --- |
| `cli.py` | The `serve` command: its options, the database checks it shares with the menu, and the messages it prints. It imports the web app only when `serve` runs. |
| `web/server.py` | Takes the port on 127.0.0.1, reports a busy port, and runs Waitress until Ctrl+C. |

Starting goes in this order: check the database path, open the database once
(creating and upgrading it if needed), build the app with `create_app()`,
take the port, print the address, then serve. A step that fails stops with a
message and exit code 1, before anything is served.

## Protection against other websites (built in Step 28)

Only this computer can connect to the web app, but a website open in the
browser runs on this computer too. CSRF tokens already stop it from changing
data (ADR 0013, ADR 0014). `web/security.py` adds two more protections
(ADR 0021).

| Protection | How |
| --- | --- |
| Host check | Runs before every other check. A request whose Host header is not `127.0.0.1` or `localhost`, with any port, gets a 400 "Wrong address" error and never reaches the CSRF check, a route or the database. This stops DNS rebinding, where a website makes its own name point at 127.0.0.1. |
| One cookie name per port | `pennytrack serve` names the session cookie `pennytrack_<port>`. Browsers share cookies between ports, so two PennyTracks on different ports would otherwise reject each other's forms. |
| Security headers | Every response, errors and static files included, carries a strict Content Security Policy and five more headers (ADR 0022). The browser then loads scripts, styles and images only from PennyTrack, sends forms only to PennyTrack, and never shows PennyTrack inside another website's frame. |

The tab icon, `static/favicon.ico`, is linked from every page and also served
at `/favicon.ico`, the address browsers try by default.

## Database problems (built in Step 28)

`database_errors.py` turns SQLite's errors into plain messages: busy, damaged,
read-only, disk full, cannot open and disk error (ADR 0023). They are all
`StorageError`, so the menu prints them and the web app answers 503.

| Case | What happens |
| --- | --- |
| Damaged file | The menu and `pennytrack serve` run `SqliteExpenseRepository.check()` (`PRAGMA quick_check`) before they start, and stop with a message if it fails. The file is not changed. |
| Locked by another program | Each open waits up to `migrations.BUSY_TIMEOUT_SECONDS` (5 seconds), then reports that the database is busy. |
| Read-only file or folder | Reading works. A change is refused with a message, and nothing is saved. |
| Missing after the start | The menu and `serve` may create the database when they start. After that they open it with `create=False` (`mode=rw`), so a file or folder that disappears is reported, never replaced by an empty database. |
