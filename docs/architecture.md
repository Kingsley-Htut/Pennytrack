# PennyTrack architecture

This document describes PennyTrack as it is built on `main`: the 2.0 web app
and terminal menu, and the 3.0 Mac app around them. If it ever disagrees with
the source, the source is right and this file needs fixing.
The reasons behind each design choice are in the
[architecture decision records](decisions/README.md) (ADRs), which this file
links to by number.

The section [The 3.0 desktop app](#the-30-desktop-app), shows how the
Mac app fits around the rest: its layers, how it is built and installed, and
what happens at launch, during use and at quit.

Two parts are about 4.0, which is not released:
[The hosted edition so far](#the-hosted-edition-so-far) and
[The planned hosted edition](#the-planned-hosted-edition).

PennyTrack is a local, single-user expense tracker with front ends on one
core: the Mac app (PennyTrack.app), which shows the web app's pages in its
own window, the web app in a browser (`pennytrack serve`) and the terminal
menu (`pennytrack`). All of them use the same services and the same SQLite
database (ADR 0005, ADR 0012, ADR 0024).

## Layers

```text
Browser                 HTML pages, CSS, a little plain JavaScript (optional)
   |  HTTP on 127.0.0.1 only
   v
web/  (Flask)           security.py   Host check, launch secret, headers (runs first)
                        pages.py      page routes -> Jinja2 templates
                        api.py        JSON API routes under /api/
                        schemas.py    JSON <-> PennyTrack types
   |                                                cli.py   the menu and the
   |                                                  |      commands (migrate-json,
   v                                                  v      import-csv, serve)
Services                services.py (expenses), category_service.py,
                        budget_service.py, settings_service.py, import_service.py
   |    uses the pure modules: models, validation, money, reporting, budgets,
   |    csv_import (planning), web/charts.py and web/budget_bar.py (measurements)
   v
Repository interface    repository.py: ExpenseRepository, CategoryRepository,
   |                    BudgetRepository, SettingsRepository (Protocols)
   v
SQLite repository       sqlite_repository.py + migrations.py  -->  pennytrack.db

JSON repository         storage.py, read only by json_migration.py  -->  expenses.json
```

The rules that keep the layers apart:

- Layers only call downward. The pure modules depend on nothing above them,
  and do no file, HTTP or SQL work.
- Routes and menu actions are thin: they read input, check it with the
  helpers in `validation.py`, call a service and show the result. There is no
  SQL and no business rule in a route, a template or the menu.
- Page routes and API routes call the same services. The API is not a
  separate code path (ADR 0005, ADR 0014).
- Services receive their repository as a parameter, so tests use in-memory
  fakes or a temporary database and never touch real data.
- All SQL lives in `sqlite_repository.py`, `migrations.py`,
  `json_migration.py`, `database_copy.py` and `backup_service.py`. Every value
  is passed as a query parameter.

## Modules

### Core (pure)

| File | Responsibility |
|---|---|
| `models.py` | The frozen `Expense` and `NewExpense` dataclasses, which check themselves, and the `EXP-0001` ID helpers. |
| `validation.py` | `parse_amount`, `parse_date`, `require_text`, `require_plain_text` (also refuses control characters in typed and imported text), `validate_expense_id`, `MAX_AMOUNT` and `ValidationError`. |
| `money.py` | `to_cents()` and `from_cents()`: the only place `Decimal` amounts become whole cents and back (ADR 0006). |
| `reporting.py` | `summarise()`, `totals_by_category()` and `totals_by_month()`, with the `Summary` and `GroupTotal` dataclasses. |
| `budgets.py` | `Month`, `BudgetChange`, `BudgetStatus`, `AlertLevel`, and the budget calculations (`budgets_in_effect()`, `budget_statuses()`). |
| `csv_import.py` | Reads and checks a CSV file and plans an import (`plan_import()`), finding errors and duplicates, without saving anything (ADR 0010). |

### Services (use cases)

| File | Responsibility |
|---|---|
| `queries.py` | `ExpenseQueries`: what the pages ask about many expenses at once, such as one page of a list or the totals of a month. `LoadedQueries` answers for any storage by reading everything (ADR 0040). |
| `services.py` | `ExpenseService`: add, get, list, find (search, filter, sort), update and delete expenses. Also `DEFAULT_CATEGORIES`. |
| `category_service.py` | `CategoryService`: the category list (defaults, custom and in use, once each ignoring case), where each comes from and how many expenses use it, and adding custom categories. The menu and the web app both use it. |
| `budget_service.py` | `BudgetService`: set and stop budgets from a month onward, list the changes and report each budget's status (ADR 0011). |
| `settings_service.py` | `SettingsService`: the currency symbol, which is for display only (ADR 0018), and whether the Mac app's welcome page has been finished (FR-31). |
| `import_service.py` | `run_import()`: the one place an import is saved. It backs up the database first. The `import-csv` command, the Import / Export page and the API all call it. |
| `export.py` | Writes the CSV export once (`write_csv()`), as a file for the menu (`export_expenses()`) or as bytes for a download (`csv_bytes()`) (ADR 0004). `write_export_file()` writes a whole file or nothing, for both exports. |
| `complete_export.py` | Turns everything about a person into one JSON file with a version (ADR 0043). The editions say what they add. |

### Storage

| File | Responsibility |
|---|---|
| `repository.py` | The repository interfaces (Protocols), `StorageError` and `ExpenseNotFoundError`. |
| `sqlite_repository.py` | `SqliteExpenseRepository`: every interface, on one SQLite file, with one transaction per change. `check()` runs SQLite's quick integrity check. |
| `migrations.py` | The versioned schema and `open_database()`, which upgrades an older database after backing it up and refuses a newer one (ADR 0006). |
| `database_errors.py` | Turns SQLite's errors into plain messages: busy, damaged, read-only, missing, disk full (ADR 0023). |
| `import_backup.py` | The database copy made before an import; keeps the newest 5. |
| `database_copy.py` | The shared SQLite copy helpers: `copy_database()` (SQLite's backup API, then a schema version check), `open_read_only()` for files that must never change, `is_sqlite_file()`, and `give_up_when_busy()`, which stops a copy that another program's lock would keep waiting for ever. Used by `import_backup.py`, `backup_service.py` and `migrations.py`. |
| `backup_service.py` | `BackupService` (Step 11, FR-34, FR-35): automatic, manual and safety backups in `~/.pennytrack/backups/`, listing all four kinds newest first, pruning, and restore. See [Backups and restore](#backups-and-restore). |
| `json_migration.py` | `pennytrack migrate-json`: the one-time copy of 1.0 JSON data into SQLite, with a JSON backup, an all-or-nothing write and a read-back check (ADR 0009). `preview_json()` reads a file the same way without writing anything, for the Mac app's 1.0 import, which uses the same migration (FR-32). |
| `storage.py` | The 1.0 `JsonExpenseRepository`, now only read by the migration. |

### Startup services

Built in Step 10 for the Mac app; the lock is also used by the commands.
None of them imports Flask, Waitress or pywebview.

| File | Responsibility |
|---|---|
| `lock.py` | `acquire_lock(database, holder)`: the `flock` lock in `pennytrack.db.lock` next to the database (ADR 0026). The file holds one line naming the holder, such as `pennytrack serve, process 1234`, which a refused start shows (`AlreadyRunningError`). A clean release empties it, so a line found by the next start means the last run crashed or was force-quit (`stale`). The system frees the flock with the process, so a lock is never stuck. Without `fcntl` (Windows) nothing is locked. |
| `data_folder.py` | `prepare_data_folder()`: creates `~/.pennytrack/` if it is missing and reports, by name only, whether it holds a database, 1.0 data and a `backups/` folder (`first_run`, `needs_1_0_import`). It never opens the data (FR-31). |
| `app_log.py` | `start_app_log()`: the app's log, `~/Library/Logs/PennyTrack/pennytrack.log`, rotating at 1 MB and keeping five files, written only to the file (FR-36). Only the app starts it; the menu and `serve` print to their Terminal as in 2.0. |

### The Mac app (`desktop/`)

Built in Step 12 (ADR 0024, ADR 0026, ADR 0027). The rest of PennyTrack never
imports this package.

| File | Responsibility |
|---|---|
| `desktop/shell.py` | `run_app(window, ...)`: starts everything in the order under [Launch](#launch), hands the window the start address, and stops the server and releases the lock in a `finally` block, also after an error. It holds no business rules. It is given its window, data and log folders and clock, so tests run it with a fake window. It never imports pywebview. |
| `desktop/window.py` | `PyWebviewWindow`: the real window (pywebview, WKWebView), the menu bar and the native alerts (PyObjC's AppKit). The only module that imports them, and only inside its functions. The menu bar is described as plain data (`menu_bar()`) and built with AppKit once the window exists, replacing pywebview's own menus, which cannot have shortcuts. Standard items (Quit, Close, Undo, Copy, Reload and the like) send macOS's own actions to whatever has the focus; PennyTrack's own (About, Settings, Reporting a Problem, Show Log File in Finder) go to `MenuActions`. macOS saves the window's size and position in the app's preferences (`FRAME_NAME`), and a saved position that is no longer on a screen is replaced by a centred window (`visible_enough()`). |
| `desktop/__main__.py` | `python -m pennytrack.desktop [--data-folder FOLDER]`: runs the app from `.venv`. `--data-folder` lets it be tried without touching `~/.pennytrack`. Arguments it does not know, which macOS or a launcher can add, are ignored and named in the log (Step 21). The built app runs the same `main()`. |
| `desktop/bundle.py` | `running_in_app_bundle(package_file)`: whether a file of the package lies in a Mac app's own code folder (`<Name>.app/Contents/Resources/app/pennytrack/`). It reads the path only. `__main__.py` uses it (ADR 0028). |

### Commands and the menu

| File | Responsibility |
|---|---|
| `__main__.py` | `python -m pennytrack`; calls `cli.main()`. The `pennytrack` command does the same. Inside the built PennyTrack.app, which Briefcase starts with `python -m pennytrack`, it opens the app's window instead (`desktop/bundle.py`, ADR 0028). |
| `cli.py` | The argument parser and the commands; the `Cli` menu; the database checks that every command shares before it opens a database; `run_serve()`, which imports the web app only when `serve` runs. |

### Web app (`web/`)

| File | Responsibility |
|---|---|
| `web/shared_app.py` | `build_shared_app(edition, config, guards)`: the part of the app that every edition shares: the pages, the JSON API, the error handlers, the form protection and the security headers. The guards are checks that run before everything else (ADR 0033). |
| `web/edition.py` | `Edition`: what the shared pages ask about where PennyTrack runs, such as its storage, its wording and extra page sections. `edition()` returns the current one (ADR 0033). |
| `web/local_edition.py` | `LocalEdition`: the Mac app and `pennytrack serve`, with SQLite, file paths and the Mac-only sections. |
| `web/app.py` | `create_app(database_path, config)`: builds the local Flask app and adds the Mac-only pages. A new secret key at every start (ADR 0013). `LAUNCH_SECRET` in `config` turns on the launch-secret check; without it the app works as in 2.0. |
| `web/server.py` | `LocalServer`: takes a given or free port on 127.0.0.1 and runs Waitress on a background thread. `pennytrack serve` waits until Ctrl+C (ADR 0019), which only asks the server to stop; the Mac app waits until `/api/health` answers (ADR 0026). Both stop it with `stop()`, so running requests finish first (Step 21). |
| `web/security.py` | The Host check, the per-port cookie name and the security headers (ADR 0021, ADR 0022), and the launch-secret check for the Mac app: the start address, the launch cookie and `LaunchGate` (ADR 0026). |
| `web/context.py` | One repository per request, opened by the edition, kept in `flask.g`, and the services built on it. Also today's date, which tests can fix. |
| `web/errors.py` | Turns errors into a JSON error under `/api/` or a small HTML page elsewhere. |
| `web/pages.py` | Every page route: dashboard, expenses, categories, budgets, reports, Import / Export and settings. |
| `web/api.py` | The JSON API, documented in [api.md](api.md) (ADR 0014, ADR 0015). |
| `web/schemas.py` | Checks JSON and query parameters and turns results into JSON. |
| `web/navigation.py` | The navigation links shared by every page. Backups is listed only in the Mac app (`APP_ONLY`). |
| `web/charts.py`, `web/budget_bar.py` | Pure chart and budget-bar measurements, and the one-sentence chart findings (ADR 0016). |
| `web/formatting.py` | How amounts, months and dates are written on the pages. |
| `web/paging.py` | Pages of 25: `find_page()` asks for one page of the expenses that match, and `paginate()` splits a list. |
| `web/import_drafts.py`, `web/import_view.py` | Previewed imports kept in memory for an hour in the Mac app, and what the Import / Export page says about them (ADR 0017). |
| `web/downloads.py` | The CSV download, shared by the page and the API, and the download of the complete export. |
| `web/desktop.py` | `DesktopActions`: the few Mac things a page can ask of the Mac app (the save dialog and "Show in Finder"), given to `create_app()` as `DESKTOP_ACTIONS` by the app's shell, with the app's `LOG_FILE` and `BACKUPS_FOLDER`. `data_files()` lists the data folder, the database and the log file, each with a key that a "Show in Finder" button sends instead of a path. The web layer never imports the desktop package; in browser mode all three are None and the pages work as in 2.0. |
| `web/backups_pages.py` | The Backups page (Step 17, FR-34, FR-35), app only: "Back up now" (a manual backup), every backup newest first with its kind, time and size, and restore with a confirmation page that shows the backup next to the current data. A listed backup is named by its file name, which must be in the list; a file chosen with the open dialog is kept by the app; the confirmation sends the SHA-256 it showed, so a backup that changed is checked again. `BackupService.restore()` does the work, with its safety backup first. "Back up now" also clears the dashboard's warning about a failed automatic backup. |
| `web/import_1_0.py` | The Mac app's 1.0 import (Step 16, FR-32): choose an `expenses.json` with the open dialog (or the one found in the data folder), preview it (`preview_json()`), then back up the database as a CSV import does and run the same migration as `pennytrack migrate-json`, and show a check of the file against the database. The app keeps the chosen file; the page sends only the SHA-256 the preview showed, so a file that changed is previewed again. App only. |
| `web/desktop_pages.py` | The pages that come with the Mac app (Step 15, FR-31, FR-37): Welcome (`/welcome`), shown instead of the dashboard in the app until "Start using PennyTrack" is pressed (remembered in the database) or an expense exists; Your data (`/data`); "Show in Finder" (`POST /data/show`, app only, one of the known keys only); and what Settings shows only in the app. |
| `templates/`, `static/` | Jinja2 templates, CSS, `app.js` and the tab icon. Nothing is loaded from other websites (ADR 0007). |

## Key data structures

`Expense` is a frozen dataclass that checks itself when it is created:

| Field | Type | Rules |
|---|---|---|
| `id` | `str` | `EXP-` and at least four digits. Stored as the integer row ID. |
| `date` | `datetime.date` | A real calendar date. |
| `amount` | `Decimal` | Greater than 0, at most 999,999,999.99, two decimal places. |
| `category` | `str` | Not empty after trimming. |
| `description` | `str` | Not empty after trimming. |

`NewExpense` is the same without an ID; the repository assigns the ID when it
stores it. "Editing" builds a new `Expense` with `dataclasses.replace()`, so
every rule runs again.

`BudgetChange` says that a budget (a category, or `None` for the overall
budget) has an amount from a `Month` onward; an amount of `None` stops it.
`BudgetStatus` is one budget in one month, with what was spent and its
`AlertLevel`: OK below 80%, Approaching from 80% up to and including 100%,
and Exceeded above 100%.

## Storage

### The SQLite database

One file, by default `~/.pennytrack/pennytrack.db` (ADR 0006, ADR 0008):

| Table | Holds |
|---|---|
| `expenses` | One row per expense. `id` is an `INTEGER PRIMARY KEY`, so a new expense gets the highest ID plus one, as in 1.0. Amounts are whole cents. |
| `categories` | Custom category names only. The defaults live in code, and a category used only by expenses needs no row. |
| `settings` | Key and value pairs: `currency_symbol`, and `welcome_finished` once the Mac app's welcome page is done. |
| `budget_changes` | One row per budget per month in which it was set or stopped (ADR 0011). |

- **Money** is stored as INTEGER cents (12.10 is 1210). `money.py` converts
  with exact `Decimal` and integer arithmetic and refuses more than two
  decimal places instead of rounding. CHECK constraints repeat the limits.
- **Schema versions** are kept in `PRAGMA user_version`. Each migration runs
  in one transaction that also raises the version, so a failed one changes
  nothing. Before an existing database is upgraded, it is copied to
  `pennytrack.db.v<N>.bak`. A database newer than the app is refused. There
  are no downgrades.
- **Changes** run in explicit `BEGIN IMMEDIATE` transactions. Each operation
  opens its own connection, which waits up to 5 seconds for another program's
  lock (`migrations.BUSY_TIMEOUT_SECONDS`).
- **A database that disappears** is never replaced by an empty one. The menu
  and `serve` may create it when they start; after that they open it with
  `create=False` (ADR 0023).

The backup files are listed in the user guide's
[Your data and where it lives](user_guide.md#your-data-and-where-it-lives).

### The 1.0 JSON file

1.0 stored expenses in `~/.pennytrack/expenses.json`:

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

Amounts are strings, so no precision is lost. Loading is strict (ADR 0002).
In 2.0 only `pennytrack migrate-json` reads this file, and nothing ever
writes to it.

## Data flows

### Adding an expense in the browser

1. The browser sends the form to `POST /expenses/new`.
2. `web/security.py` refuses any Host other than 127.0.0.1 or localhost. In
   the Mac app it then refuses a request without the launch cookie. Then
   Flask-WTF checks the CSRF token.
3. `pages.new_expense` checks each field with the helpers in `validation.py`
   and the category against the category service's list. If anything is
   wrong, the form comes back with every problem listed and status 400.
4. `ExpenseService.add_expense` builds a `NewExpense` and calls
   `repository.add()`.
5. `SqliteExpenseRepository.add` converts the amount to cents and runs a
   parameterised `INSERT` in a transaction. SQLite assigns the ID.
6. The page redirects to the expense list with "Expense EXP-0099 added.", so
   reloading never adds it twice.

The menu follows the same path from step 4, after asking each question and
checking each answer in `cli.py`.

### Budget status for a month

1. `BudgetService.statuses(month)` reads every budget change and asks
   `queries.py` for the month's totals.
2. `budgets_in_effect()` picks, for each budget, the latest change made in or
   before that month, and leaves out stopped budgets.
3. `statuses_from_totals()` compares each total with its budget, matching
   categories ignoring case.
4. The pages show each level as a word and a shape, never by colour alone.

### CSV import

1. `plan_import()` reads the whole file, checks every row and finds the
   duplicates, comparing with the stored expenses and with earlier rows.
2. If any row is invalid, nothing can be imported, and every bad row is
   listed with its number.
3. The menu's `import-csv` shows the plan and saves only with `--apply`. The
   web page keeps the previewed file in memory and saves only when a button is
   pressed, after checking that the file still gives the same result.
4. `run_import()` backs up the database, then saves every row in one
   transaction with new IDs. Only after the save does it remove backups older
   than the newest 5. If the save fails, it removes the copy it just made, so
   the backups are as they were.

### Migrating 1.0 data

1. The user runs `pennytrack migrate-json`. It never runs by itself, and the
   database must be new or empty.
2. The JSON file is read strictly, then copied to
   `expenses.json.pre-sqlite.bak`. If the migration fails, that copy is
   removed again and the database is left as it was.
3. Every expense is written in one transaction, read back and compared with
   the JSON data before the transaction is committed. IDs carry over exactly.
4. A report shows the count, the total and the ID range.

### Starting the web app

`pennytrack serve` checks the database path (a folder, a non-SQLite file, or
1.0 data waiting to be migrated), takes the database's lock (`lock.py`),
opens the database once (creating or upgrading it), runs the integrity
check, builds the app with `create_app()`,
takes the port on 127.0.0.1, prints the address, and serves with Waitress
until Ctrl+C. A step that fails stops with a message and exit code 1 before
anything is served. The lock is held until the server stops. The menu makes
the same checks and takes the same lock, and `import-csv` the same path
checks. `migrate-json` and `import-csv --apply` take the lock too, so only
one PennyTrack changes a database at a time; a second one stops with
"PennyTrack is already using ... (who). Quit it first, then try again."


## Errors

| Error | Defined in | Menu or command | Web app |
|---|---|---|---|
| `ValidationError` | `validation.py` | `Invalid input: ...`, and the question is asked again | 400, or the form shown again with the problems |
| `ExpenseNotFoundError` | `repository.py` | `Error: ...`, back to the menu | 404 |
| `StorageError` and its kinds in `database_errors.py` and `migrations.py` | `repository.py` | `Error: ...`; at start, exit code 1 | 503 |
| `CsvImportError` | `csv_import.py` | `Error: ...`, exit code 1 | 400 |
| `ExportError` | `export.py` | `Error: ...`, back to the menu | Downloads write no file. In the Mac app, where the export is written to the chosen place: 500, the Import / Export page with the error and "Nothing was saved." |
| Missing or expired CSRF token | Flask-WTF | | 400, asking to reload the page |
| Request to another host name | `web/security.py` | | 400 "Wrong address" |
| Request without the launch cookie (Mac app only) | `web/security.py` | | 403 "Not this window" |
| Anything unexpected | | Python's traceback | 500 with a general message; details in the Terminal, or in the Mac app in its log file: the kind of error and where it happened, never its message (Step 21) |

Under `/api/`, errors are JSON:
`{"error": {"status": 404, "title": "Not found", "message": "..."}}`.

## Security

The web app listens on 127.0.0.1 only and has no login (ADR 0019). Its
protection against other websites in the same browser is CSRF tokens
(ADR 0013, ADR 0014), the Host check against DNS rebinding and a cookie name
per port (ADR 0021), and a strict Content Security Policy with other security
headers (ADR 0022). Jinja2 escapes all user text. In the Mac app, a secret
made at each launch also keeps out other programs on the Mac (ADR 0026, see
[The launch secret](#the-launch-secret)). [SECURITY.md](../SECURITY.md)
describes this for users.

## Testability

- The menu receives its input, output, clock and category list as
  parameters, so tests script whole sessions.
- `create_app()` takes a configuration, so tests switch on Flask's testing
  mode and fix "today" (`TODAY`).
- The repository contract tests run one suite against the in-memory fake, the
  JSON repository and the SQLite repository.
- The Mac app's shell is given its window, folders and clock, so tests run it
  with a fake window and a real local server (ADR 0027).
- Every test uses pytest's temporary folders. See [testing.md](testing.md).

## Dependencies

- Runtime: Flask (with Jinja2 and Werkzeug) for the web app, Flask-WTF for
  CSRF protection, and Waitress to serve it. The reason for each is beside it
  in `pyproject.toml`. Everything else is the standard library, including
  `sqlite3`.
- Development: pytest, and Ruff pinned to one version
  (`requirements-dev.txt`).
- Desktop (3.0, on a Mac only): pywebview, with PyObjC, for the app's window
  (ADR 0024), as the `desktop` extra in `pyproject.toml`; and Briefcase to
  build the app (ADR 0025), a development tool that is never part of the app.
  The built app holds exact versions of the runtime and window packages
  (`[tool.briefcase]`, see [The built app](#the-built-app)).
  `requirements-desktop.txt` installs both on top of `requirements-dev.txt`,
  with exact versions. CI does not install it (ADR 0027).
- Hosted edition (4.0, being built): psycopg, which connects to Postgres, and
  psycopg-pool, which keeps a few connections ready (ADR 0034), as the `hosted`
  extra with exact versions. The tests use it, so
  `requirements-dev.txt` installs them. The Mac app never contains them.
- Operator (4.0, being built): Alembic, which runs the Postgres migrations (ADR
  0037), as the `operator` extra. The tests use it. Neither the Mac app nor the
  website's image contains it.
- No Node.js, no build step for the web app and no files from other websites.

## Known follow-up work

- `web/pages.py` holds every page route in one file of about 1,100 lines. It
  is tested and readable, but splitting it into one module per page would make
  it easier to work on. This was left for after 2.0 to avoid a large move just
  before the release (issue #46).

## The 3.0 desktop app

Designed on 2026-12-20 (Step 6, issue #71), from the
[3.0 requirements](requirements-v3.md) and ADRs 0024 to 0027, and built in
Steps 8 to 21. Each module is described in the main sections above;
"Where each part is built" says where.

3.0 wraps the 2.0 web app in a Mac app, PennyTrack.app. The web layer,
services, repository and database stay as they are, and the 1.0 menu and
`pennytrack serve` keep working from `.venv` (FR-39).

### Layers in 3.0

```text
PennyTrack.app          built by Briefcase, with its own Python 3.12, signed ad hoc (ADR 0025)
   |
desktop/                the only package that imports pywebview or PyObjC (ADR 0024)
   shell.py             startup order, shutdown in a finally block, error windows;
   |                    given its window, server, clock and paths (NFR-22)
   window.py            the real pywebview window and menu bar; the only module
   |                    that imports pywebview (ADR 0027)
   |  starts and stops
   v
Local server            Waitress on 127.0.0.1, on a free port, on a background
   |                    thread in the app's process (ADR 0026)
   |  HTTP from the window only: Host check, then the launch secret's cookie
   v
web/  (Flask)           the 2.0 pages and API, plus the launch-secret check and
   |                    the new pages: welcome, your data, backups, 1.0 import
   v
Services                2.0 services, plus backup and restore (FR-34, FR-35)
   |
Startup services        the lock, the data folder and first run, the app log
   |                    (used by the app, the menu and `serve`)
   v
Repository interface -> SQLite repository -> ~/.pennytrack/pennytrack.db
```

The 2.0 layer rules still hold, and 3.0 adds three:

- The desktop shell holds no business rules. It starts things, shows the
  window and shuts things down (NFR-19).
- Only `desktop/window.py` imports pywebview, and only when it is called. A
  test checks that importing `pennytrack`, `pennytrack.web` and the shell does
  not load it (ADR 0027).
- The web layer never calls the desktop layer directly. Where a page needs
  the Mac, such as "Show in Finder" or the save dialog, the shell gives
  `create_app()` a small `DesktopActions` object (`web/desktop.py`). In
  browser mode there is none, and those buttons are not shown.

### Where each part is built

| Where | Responsibility | Step |
|---|---|---|
| `web/server.py` | Built in Step 8: see [Web app](#web-app-web) and [Stopping the local server](#stopping-the-local-server). | 8 |
| `web/security.py` | Built in Step 9: see [Web app](#web-app-web) and [The launch secret](#the-launch-secret). | 9 |
| `lock.py`, `data_folder.py`, `app_log.py` | Built in Step 10: see [Startup services](#startup-services). | 10 |
| `backup_service.py`, `database_copy.py` | Built in Step 11: see [Storage](#storage) and [Backups and restore](#backups-and-restore). | 11 |
| `desktop/shell.py`, `desktop/window.py`, `desktop/__main__.py` | Built in Steps 12 and 13: see [The Mac app](#the-mac-app-desktop). | 12, 13 |
| `web/desktop_pages.py`, `web/import_1_0.py`, `web/backups_pages.py` and templates | Built in Step 15 (Welcome, Your data, the app's parts of Settings), Step 16 (the 1.0 import) and Step 17 (Backups): see [Web app](#web-app-web). | 15 to 17 |
| `[tool.briefcase]` in `pyproject.toml`, `desktop/bundle.py` | Added in Step 19: see [The built app](#the-built-app). | 19 |
| `scripts/build_app.zsh`, `scripts/install_app.zsh` | Added in Step 20: see [Building and installing](#building-and-installing). | 20 |

### The app icon

Built in Step 18 (docs/ui-design.md 13.9). `scripts/make_app_icon.py` draws
the Harbour coin from a few numbers with the standard library only, working
out how much of each pixel every shape covers, so the result is the same on
every computer and the tests check it anywhere. It writes the ten PNG images
of an `.iconset`; `iconutil -c icns`, which comes with macOS, makes them into
`packaging/icons/PennyTrack.icns`. That file and the 1024 pixel master,
`packaging/icons/PennyTrack.png`, are committed as source files of the app.
Briefcase's settings point at it (`icon = "packaging/icons/PennyTrack"`,
to which Briefcase adds `.icns`), so it becomes the built app's icon
(Step 19).

### The built app

Added in Step 19 (ADR 0025, ADR 0028). Briefcase's settings are in
`pyproject.toml` under `[tool.briefcase]`:

- One app, `pennytrack`, with the bundle `io.github.kingsley-htut`, so the
  bundle identifier is `io.github.kingsley-htut.pennytrack`. Its formal name,
  PennyTrack, names `PennyTrack.app` and the Dock and menu bar. The
  description and the version come from `[project]`, the version from
  `pennytrack.__version__`.
- `sources = ["src/pennytrack"]`: Briefcase copies the package, with its
  templates and static files, into the app. It starts the app with
  `python -m pennytrack`, which `__main__.py` turns into the window there.
- `requires`: exact versions of every package the app runs, the same as
  `.venv`. `tests/test_app_packaging.py` checks them against the `[project]`
  ranges and `requirements-desktop.txt`, and on the Mac against what is
  installed. Briefcase installs wheels only, so the build first makes a
  wheel of `proxy_tools`, which is published as source only, in
  `build/wheels`, and `requirement_installer_args` points there.
- `universal_build = false`: Apple silicon only.
- `license = "MIT"` and `license-files = ["LICENSE"]`: Briefcase needs a
  licence setting, the same as `[project]`'s (ADR 0030).

`briefcase create macOS app` makes the app in
`build/pennytrack/macos/app/PennyTrack.app` with BeeWare's Python 3.12 and
the requirements; `briefcase build macOS app` signs it ad hoc. Git ignores
`build/`, `logs/` and `.briefcase/`, where Briefcase keeps the environment it
installs the app's packages with.

### Building and installing

Added in Step 20 (ADR 0029, [installing.md](installing.md)). Two scripts,
run from Terminal, sit outside the app's layers: they build and place the
app and never read or change PennyTrack's data.

```text
scripts/build_app.zsh
  checks: Apple silicon Mac, pinned Briefcase, no built copy running
  -> proxy_tools wheel (build/wheels)
  -> briefcase create + build (build/pennytrack/macos/app/PennyTrack.app)
  -> checks: signature (ad hoc), bundle id, version, arm64
  -> build/pennytrack/built-from.txt (commit, state, version, time)

scripts/install_app.zsh
  checks: no PennyTrack running, build from the current commit, signature
  -> asks before replacing an installed PennyTrack
  -> ditto to /Applications/.PennyTrack.app.installing, checked
  -> installed copy -> build/installed-previous/PennyTrack.app
  -> new copy -> /Applications/PennyTrack.app (old one put back on failure)
  -> open

scripts/package_release.zsh [--test]        (ADR 0032, Step 6 of 3.1)
  checks: clean project, build from the current commit, tag v<version>
  -> checks the app: signature, id, version, arm64, nothing outside it,
     no build paths of this Mac, third-party notices
  -> ditto zip, unpacked and checked again (signature, diff -rq)
  -> dist/PennyTrack-<version>-macOS-arm64.zip and .sha256
```

The versions the build needs come from `requirements-desktop.txt`,
`pyproject.toml` and the package, so the scripts repeat none. The data
folder, the log, the window position and the Dock are never touched; the
Dock keeps pointing at `/Applications/PennyTrack.app` across updates.

### Stopping the local server

Built in Step 8 (`LocalServer.stop()`, `web/server.py`). Since Step 21
`pennytrack serve` stops the same way: Ctrl+C no longer raises
KeyboardInterrupt inside Waitress, where it could land while one of
Waitress's locks was held and leave the server hanging, and a second Ctrl+C
during the stop no longer breaks out with a traceback. Instead, while it
runs, Ctrl+C only sets a flag that the main thread is waiting for. Waitress runs one
loop that watches its sockets until none are left, and its sockets may only
be closed inside that loop. `stop()` therefore asks the loop, through
Waitress's trigger, to stop accepting connections and close idle ones, and
asks again every 0.05 seconds until every running request has sent its
answer. Then the loop closes the server and ends. Idle connections, which
browsers keep open, are closed at once instead of after Waitress's two-minute
timeout. A request still running after the timeout (10 seconds by default) is
cut off. `stop()` is safe to call twice and on a server that never started.

### The launch secret

Built in Step 9 (`web/security.py`, ADR 0026). The Host check, CSRF tokens
and the security headers keep web pages out, but another program on the Mac
can send the right Host header and read every page. So the app gives
`create_app()` a new secret at each launch (`new_launch_secret()`, 43
address-safe characters from Python's `secrets` module), kept in memory only:

- Every request without the launch cookie gets 403 "Not this window", right
  after the Host check and before the CSRF check, a page, a static file or
  the database. `/api/health` included.
- The window first opens the start address, `/launch/<secret>`. The first
  `GET` with the right secret sets the cookie `pennytrack_launch_<port>`
  (`HttpOnly`, `SameSite=Strict`, `Path=/`, no expiry) and redirects to `/`
  with 303 and `Cache-Control: no-store`. After that the start address is
  refused, except from the window that already holds the cookie, which is
  sent on to `/`. A wrong secret does not use up the start address.
- Secrets are compared in constant time. `LaunchGate` uses a lock, so of
  several requests racing to the start address only one gets the cookie.
- The cookie name comes from the port Waitress holds (`SERVER_PORT`), not
  from anything the client sends.
- The shell's own health check sends the cookie with
  `wait_until_ready(headers=launch_cookie_header(port, secret))`.
- `pennytrack serve` passes no secret. Then nothing is registered, and
  `/launch/...` is an unknown address (404), as in 2.0.

### Backups and restore

Built in Step 11 (`backup_service.py`). The caller holds the database's lock
throughout (ADR 0026), so no other PennyTrack has the database open.

Another program, such as a database browser, can still hold a lock on the
file. Python's backup API would wait for ever then, so every copy (backups,
the import backup and the backup before an upgrade) passes
`give_up_when_busy` (`database_copy.py`): after the connection's 5 second
timeout it stops with the plain "is busy: another program is using it"
message and removes what it wrote. A restore checks for such a lock first
and refuses with nothing changed, instead of treating the busy database as
damaged and renaming a copy over it (Step 21).

- Names: `pennytrack-<kind>-<YYYYMMDD-HHMMSS±HHMM>.db` in local time with
  its UTC offset, so the order is right when daylight saving time ends. Two
  in one second get `-2`, `-3`. Import backups keep their 2.0 names next to
  the database and are listed by the file's modified time.
- Making one: SQLite's backup API writes `<name>.partial`, which is checked
  (integrity check, same schema version, same number of expenses) and only
  then renamed. A failure removes it. Then older backups of the same kind
  are pruned: automatic and safety keep 10, manual are never pruned.
- Automatic: due when a database exists and no automatic backup has today's
  local date (from the clock passed in).
- Checking a backup (`check_backup()`): opened read-only, never changed. It
  must be SQLite, pass `PRAGMA integrity_check`, have a schema version from
  1 to the newest known, and the tables of that version
  (`TABLES_BY_VERSION`, which a test ties to every migration). It reports
  the number of expenses and the exact total.
- Restore: check the backup, make a checked safety backup, then copy the
  backup into the database with SQLite's backup API in one transaction, so
  SQLite's journal rolls back a copy that is cut off. Opening it afterwards
  upgrades an older schema, with the migration's usual backup. The result is
  checked against the backup. A database SQLite cannot read is kept as an
  exact copy (checked by SHA-256); a checked copy of the backup is then
  renamed over it, and any journal left by a crash moves next to that copy.
  Every error message says where the data from before the restore is.

### Launch

1. macOS starts PennyTrack.app. If it is already running, macOS brings it to
   the front instead (checked on the built app in Step 19). In
   development (`python -m pennytrack.desktop`) each start is a new process,
   so a second one gets step 4's "already running" alert.
2. The shell sets up the log, so every later problem is recorded. If the
   log cannot be written, the app still opens and shows a warning.
3. It checks the data folder and creates `~/.pennytrack/` if it is missing,
   noting a first run or 1.0 data waiting to be imported. This comes before
   the lock because the lock file lives in that folder (a change from the
   order in ADR 0026, made in Step 10).
4. It takes the lock. If the lock is taken, it shows "PennyTrack is already
   running" and quits, having changed nothing. A stale lock from a crash is
   taken over and logged.
5. It checks the database as `serve` does (it opens it, creating it on the
   first run and upgrading an older schema, runs the integrity check and
   reads every expense). 1.0 data with no database is not an error in the
   app: the empty database made here is what a 1.0 import goes into, and the
   welcome page says the 1.0 data was found and offers "Import it now"
   (FR-31, FR-32, Step 16).
6. It makes the automatic backup if one is due. A database made by this
   launch (the first run) is not backed up. If the backup fails, the app
   still opens, and the dashboard shows a warning banner with the reason and
   a link to Backups (FR-34).
7. It makes the launch secret, builds the app with `create_app()`, starts the
   server on a free port and waits until it answers.
8. It opens the window on the start address, which swaps the secret for a
   cookie and redirects to the dashboard, which sends a new user on to the
   welcome page (Step 15). The window stays hidden until that first page has
   loaded, so it never shows an empty or half-drawn page; after 5 seconds it
   is shown anyway.

If any step fails, the shell logs the details, undoes the steps already done
in reverse order, then shows an error alert that says what went wrong and
what to do, with "Show Log File" when there is a log, and quits (FR-25).

### During use

- Every page, form and API call goes from the window to the local server and
  through the same path as in 2.0, after two checks: the Host check, then the
  launch-secret cookie. Forms still need their CSRF token.
- CSV import: the file field opens the Mac's open panel (WKWebView through
  pywebview, ADR 0024), limited to CSV files, and the server sees an ordinary
  upload, as in a browser.
- CSV export: the window cannot download files. pywebview's downloads are
  off by default, and when on they fetch the file again without the window's
  cookie, which the launch secret refuses. So in the app the export page asks
  the shell's `DesktopActions` for a place with the Mac's save dialog
  (starting in Downloads, named `pennytrack-export.csv`), writes the file
  there with the 2.0 export writer (written in full, then swapped in), and
  shows where it went. Cancelling saves nothing. Browser mode still
  downloads.
- Links to other websites open in the default browser (FR-30). pywebview
  does that only for links with `target="_blank"`, so every such link in the
  templates has `target="_blank" rel="noopener noreferrer"`, which
  `tests/test_outside_links.py` checks.
- The menu bar's About, Settings, Reporting a Problem and Show Log File in
  Finder are run by the window module. Settings loads the Settings page in
  the window; Reporting a Problem opens its "Report a problem" section.
- macOS saves the window's size and position whenever they change. In
  development (`python -m pennytrack.desktop`) they are saved in Python's
  preferences, so the built app starts centred once.
- "Show in Finder" on the Welcome and Your data pages posts the file's key
  (never its path) to `/data/show`, which calls `DesktopActions`. The window
  module runs it on the main thread, as AppKit needs, and opens a folder
  (so the hidden `~/.pennytrack` works) or selects a file.

### Quit

1. Closing the window, Cmd+W, Cmd+Q and "Quit PennyTrack" all end
   pywebview's main loop (FR-28). The Quit menu item would otherwise end the
   process from inside macOS, skipping step 2, so the window cancels that
   and closes itself instead, which ends the loop normally.
2. In a `finally` block, so also after an error, the shell stops the server
   and releases the lock, then logs that PennyTrack stopped. The repository
   closes its database connection after every operation, so none is left
   open.
3. After a crash or a force quit, macOS frees the lock and the port with the
   process, so the next launch works (ADR 0026).

### New dependencies

Added in Step 7; see [Dependencies](#dependencies).

## The hosted edition so far

**Not released.** It keeps its data in Postgres. Invited people sign in with Google
and use the same pages and JSON API as the Mac app, each with their own data and
their own day. It is the package `src/pennytrack_hosted` (ADR 0033, issue #124),
built on the shared part of the web app.

| File | Responsibility |
|---|---|
| `settings.py` | Reads the address, the secret key, the addresses of both databases and Google's client ID and secret from the host's environment. Refuses to start if one is missing or weak, and never shows its value. |
| `security.py` | Refuses every address except its own, and closes every page that is not on a short public list. Visitors see the front page. Adds the headers a website needs. |
| `sign_in.py` | The front page and the steps of signing in and out, with their screens in `templates/hosted/` (ADR 0036). Someone who is still reading what is stored is kept in their own browser only. |
| `google.py` | Sends people to Google through Authlib and reads the signed answer: state, nonce, PKCE, the exact return address and a checked email address. Never stores Google's tokens. |
| `sessions.py` | Remembers who is signed in: a random code in a signed cookie of its own, and only its fingerprint in Postgres, which decides when a session ends (migration 0004). |
| `member_pages.py` | What only a member has: their day, which follows the time zone in their settings (FR-51), the Settings page and the page for a new account. |
| `time_zones.py` | The list of time zones and the day in each. Names and rules come from the pinned `tzdata` package, so an incomplete list on a computer does not matter, and older names that browsers send are understood. |
| `accounts.py` | Asks three functions in Postgres who has an account or an invitation. The website cannot read those tables itself (ADR 0035). |
| `edition.py` | `HostedEdition`: its wording, the coin and the account menu in every page's header, where a previewed import is kept, and imports and exports without files on the server. |
| `app.py` | `create_hosted_app()`: builds the website from the shared part, with protected cookies and a fixed secret key. Also `/health/live`, which says that the website is running and never uses the database. |
| `database.py` | Looks at the database's version before the website starts and before it is first used (ADR 0037). Refuses a login that could go around the rules that keep accounts apart (ADR 0035). Makes sure that a database on another computer is always reached encrypted. |
| `postgres_repository.py` | `PostgresExpenses`: one account's expenses, behind the same interface as the SQLite storage. Locks the account while it chooses a number, and an expense while it is changed (ADR 0039). |
| `postgres_queries.py` | `PostgresQueries`: searches, sorts and adds up inside Postgres, with the same answers as Python (ADR 0040). |
| `postgres_storage.py` | `PostgresStorage`: adds the account's budgets, custom categories and settings, so one request needs one storage. When two requests save the same budget or setting at once, the last one is kept. |
| `limits.py`, `daily_limits.py` | How much one account may keep, and how often it may check files and export (ADR 0043, ADR 0046). |
| `complete_import.py` | Reads a complete export that somebody uploads, and trusts nothing in it (ADR 0044). |
| `activity.py` | The newest security events of an account, for Settings (ADR 0047). |
| `account_deletion.py`, `delete_pages.py` | Deletes an account after its member typed the address, and notes the random ID in a list in another database, so that a restored backup cannot bring it back (ADR 0048). |
| `everything_pages.py` | The preview and the import of a complete export. |
| `made_up_data.py`, `made_up_pages.py` | Made-up expenses and budgets to look around, and the pages that add and remove them (ADR 0045). |
| `postgres_drafts.py` | `PostgresDrafts`: the previewed import of an account, a CSV file or a complete export. Only the newest is kept, for an hour, and importing uses it up (ADR 0042, migration 0005). |
| `request_database.py` | `RequestDatabase`: one transaction for each request. It first names its account, so that Postgres shows only those rows (ADR 0035), and is saved only after a success or with a new preview of an import, and a few connections kept ready (ADR 0034). Signing in borrows one without an account. |
| `__main__.py` | `python -m pennytrack_hosted`: starts the server on the port the host names, and finishes running requests when the host asks it to stop. |
| `health.py` | `/health/database`: whether both databases answer, and how fast, for whoever has the key (ADR 0049). |
| `logs.py` | One line for each request, without who it was or what was asked for, and nothing that other packages say (ADR 0049). |
| `healthcheck.py` | Asks `/health/live` from inside the container. |

Its tables are made by `migrations/`, which the operator runs with
`scripts/migrate_database.py`. The operator invites and
blocks people with `scripts/invitations.py`, and keeps the list of deleted accounts with
`scripts/deleted_accounts.py`.

`Dockerfile` packs the website into one `linux/amd64` image that runs as an ordinary
user (ADR 0038). `requirements-hosted.txt` names every package in it with a
fingerprint. [Running the hosted edition](hosted-development.md) says how to
start it on a Mac.

Problems found on the way are in the [migration log](migration-log.md).

## The planned hosted edition

**This part is a plan. None of it is built or released yet.** It comes from the
[4.0 requirements](requirements-v4.md), the
[security threats](security-threats.md) and ADRs 0033 to 0038. Each step of 4.0
moves what it builds into the section above.

```text
Browser --HTTPS--> Render: the website --encrypted SQL--> Neon: Postgres 18
   |                                                      (row-level security)
   +--sign-in--> Google         |
                                +--only when an account is deleted--> Neon, another
                                                 project: the list of deleted accounts
The owner's Mac --migrations and encrypted backups, separate logins--> Neon
```

```text
src/pennytrack          shared pages, services and rules, and the Mac edition
   ^
   |  imports (never the other way)
src/pennytrack_hosted   builds the website: sign-in, sessions, Postgres storage
```

### A member adds an expense

1. The browser sends the form with its session cookie and form token.
2. The website checks the address and the form token, then opens a transaction.
3. A sign-in function in Postgres turns the hashed session ID into an account.
   Without a valid session, the member is sent to sign in.
4. The account is set for this transaction, and the service checks the fields.
5. Postgres locks the account's row, picks the next expense number and saves
   the amount as whole cents. Its rules check that the row belongs to the
   account.
6. The transaction is saved, and only then is the reply sent. If anything
   fails, nothing is saved.

### If it grew

Always-on hosting and managed backups would come first. Sessions and previewed
imports are kept in Postgres, not in the website's memory, so a second copy of
the website could be added later. Caching and queues are not needed at this
size.
