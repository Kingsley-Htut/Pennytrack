# PennyTrack

[![CI](https://github.com/Kingsley-Htut/Pennytrack/actions/workflows/ci.yml/badge.svg)](https://github.com/Kingsley-Htut/Pennytrack/actions/workflows/ci.yml)

A local-first personal expense tracker for the Mac. Record, search and report
on your own spending in PennyTrack.app: its own window, a Dock icon and a Mac
menu bar, with your data in one SQLite file on your Mac. For development, the
same pages also run in a web browser, and a menu runs in the terminal.

![PennyTrack's window on the Mac, showing the dashboard with synthetic data:
spending figures for December 2026, budget alerts and
charts](docs/images/app-dashboard.png)

PennyTrack exists to keep track of personal spending without handing it to an
online service: there are no accounts, nothing is synced, and PennyTrack never
connects to the internet. It is also a learning project that aims to show
clean, tested and documented Python, built in small reviewed steps.

> **Status:** version 3.0.0 is released. It turns PennyTrack into a Mac app,
> with backups and restore, the 1.0 import and your data in plain sight, all
> without the terminal. 2.0 added the web app, SQLite storage, budgets with
> alerts, charts and CSV import to the 1.0 terminal menu. The
> [changelog](CHANGELOG.md) lists every change.

## Features

- **A real Mac app:** PennyTrack opens in its own window from the Dock or
  Applications, with the standard menus and shortcuts (Cmd+, for Settings,
  Cmd+W and Cmd+Q to quit), a remembered window size and position, and light
  and dark following your Mac. Only one copy runs at a time, and quitting
  always stops everything cleanly. Everyday use needs no Terminal.
- **Expenses:** add, view, edit and delete (delete asks first). Search by ID,
  description or category; filter by date range, category and amount; sort by
  date or amount.
- **Categories:** eight defaults plus your own.
- **Budgets with alerts:** a monthly budget per category and an optional
  overall budget. Each budget shows **OK**, **Approaching** (80% to 100%) or
  **Exceeded** (over 100%), always as a word and a shape, never by colour
  alone.
- **Dashboard:** a month's figures, budgets that need attention, and charts of
  spending by category, budget progress, spending over time and one month
  against another. Every chart has a table with the same figures.
- **Reports:** count, total, average, smallest and largest amount, totals by
  category and by month, for any date range.
- **CSV import** with a preview first: every bad row is listed, and nothing is
  saved unless the whole file is valid. Duplicates are found and skipped
  unless you choose to import them. **CSV export** of all expenses or a date
  range, saved where you choose with the Mac's save dialog.
- **Backups and restore:** an automatic backup once a day, "Back up now", and
  restore with a confirmation page and a safety backup first, so a restore
  can be undone.
- **Moving from 1.0:** import a 1.0 `expenses.json` from inside the app, with
  a preview, a backup first and a check that every expense arrived. The file
  itself is never changed.
- **Your data in plain sight:** the Your data page and Settings show where
  every file is, with "Show in Finder". The app writes a log file of events
  and errors, never expense data.
- **Safe storage:** exact money (`Decimal` amounts stored as whole cents,
  never `float`), versioned database upgrades, and a backup before every
  upgrade, import and restore.
- **Accessible pages,** usable by keyboard and VoiceOver, working offline.
  A JSON API offers what the pages do ([docs/api.md](docs/api.md)).

## Requirements

- **The Mac app** is built on the Mac that uses it: a Mac with Apple silicon
  (it was built and checked on macOS 26.3), the Xcode Command Line Tools,
  Python 3.11 or newer for the build tools, and an internet connection while
  building. The app carries its own Python, so it does not need the
  project's `.venv` once it is installed. Homebrew is not needed.
- **The terminal menu and browser mode** need Python 3.11 or newer and a
  current web browser, on macOS, Linux or Windows. Installing PennyTrack adds
  Flask, Flask-WTF and Waitress.

## Building and installing the Mac app

```bash
git clone https://github.com/Kingsley-Htut/Pennytrack.git
cd Pennytrack
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-desktop.txt
zsh scripts/build_app.zsh
zsh scripts/install_app.zsh
```

The build takes a few minutes and makes `PennyTrack.app` in the ignored
`build/` folder, signed ad hoc for this Mac only. The install puts it in
`/Applications`, asks before replacing an installed copy and keeps that copy
until the new one is in place. Neither script touches your data.
[docs/installing.md](docs/installing.md) explains every step, keeping the
app in the Dock, updating it and removing it.

Then open PennyTrack from Applications or the Dock. The
[user guide](docs/user_guide.md) explains everyday use, with no Terminal
commands.

## For development: the terminal menu and browser mode

To work on the code without building the app, install the development tools
(`requirements-dev.txt`, or `requirements-desktop.txt` on a Mac, which
includes it). These commands use the same database as the app, so quit the
app first; only one PennyTrack can use a database at a time.

### Try it with sample data first

Make a throwaway database of synthetic expenses and open it in the browser:

```bash
python scripts/make_demo_database.py
pennytrack serve --db-file /tmp/pennytrack-demo.db
```

The demo database has 98 made-up expenses over several months, with budgets
in every state. The script refuses to overwrite an existing file or to write
inside `~/.pennytrack`. To open the Mac app's window on throwaway data
instead, see
[Trying the app without your data](docs/user_guide.md#trying-the-app-without-your-data).

### Browser mode

```bash
pennytrack serve
```

```text
PennyTrack 3.0.0 web app
Database: /Users/you/.pennytrack/pennytrack.db
Open http://127.0.0.1:8765/ in your browser.
Only this computer can reach it, and there is no login.
Press Ctrl+C to stop.
```

Open the address it prints. Leave the Terminal window open while you use it,
and press Ctrl+C in it to stop. `--db-file FILE` chooses another database and
`--port 8766` another port. Browser mode has every page except the app's
Backups page and 1.0 import. See
[Browser mode](docs/user_guide.md#browser-mode-pennytrack-serve).

### The terminal menu

```bash
pennytrack
```

```text
Database: /Users/you/.pennytrack/pennytrack.db
PennyTrack - personal expense tracker

Menu
  1. Add expense
  2. View all expenses
  3. View expense by ID
  4. Search, filter and sort
  5. Edit expense
  6. Delete expense
  7. Reports
  8. Export to CSV
  9. Quit (or q)
Choose an option:
```

`--data-file FILE` opens another database. A full session is in
[docs/demo.md](docs/demo.md).

### Other commands

```bash
pennytrack migrate-json                      # copy your 1.0 data into the database, once
pennytrack import-csv expenses.csv           # preview a CSV import; saves nothing
pennytrack import-csv expenses.csv --apply   # save the import
pennytrack --help                            # every command and option
```

`python -m pennytrack` works in place of `pennytrack` everywhere.

## Screenshots

All screenshots use synthetic demo data, dated as if today were
17 December 2026. [docs/testing.md](docs/testing.md#retaking-the-screenshots)
explains how to retake them.

The Mac app:

| | |
|---|---|
| ![The Backups page with one automatic backup, Back up now and Restore from a file](docs/images/app-backups.png) | ![The page that asks before restoring a backup, comparing it with the data now](docs/images/app-restore.png) |
| Backups | Restoring a backup asks first |

The pages, in a browser:

| | |
|---|---|
| ![The dashboard in dark mode](docs/images/dashboard-dark.png) | ![The expenses list with search, filters and sorting](docs/images/expenses.png) |
| The dashboard in dark mode | The expenses list |
| ![Budgets for December 2026 showing OK, Approaching and Exceeded](docs/images/budgets.png) | ![The Add expense form on a narrow screen](docs/images/add-expense-narrow.png) |
| Budgets with alerts | Adding an expense on a narrow screen |

## Where your data lives

Everything PennyTrack stores is in one SQLite database,
`~/.pennytrack/pennytrack.db` by default (on Windows, for the menu and
browser mode, `C:\Users\<you>\.pennytrack\pennytrack.db`). It is created the
first time PennyTrack starts. In the app, the Your data page shows every
file, with "Show in Finder".

- **Backups.** The app backs up the database once a day when it opens (the
  newest 10 are kept), whenever you press "Back up now" (never deleted) and
  before every restore (the newest 10). These are in `~/.pennytrack/backups`.
  PennyTrack also copies the database before every import (the newest 5) and
  before it upgrades the database's format. The
  [user guide](docs/user_guide.md#your-data-and-where-it-lives) lists every
  file. All of them are on the same disk as your data: copy one to another
  drive now and then.
- **The log.** The app writes events and errors to
  `~/Library/Logs/PennyTrack/pennytrack.log`, never amounts, descriptions or
  categories.
- **Not encrypted.** Anyone who can read your user folder can read your
  expenses. CSV exports are plain text too.
- **Kept out of git.** `.gitignore` excludes databases, backups, `*.csv`,
  `.pennytrack/`, `exports/` and build output, so personal data is not
  committed by accident.

## Architecture overview

PennyTrack is a layered application in which each layer only calls the layers
below it:

```text
PennyTrack.app: desktop/ (window, menu bar, start and quit)
            |
local server on 127.0.0.1 (web/server.py)
            |
browser pages and JSON API       terminal menu (cli.py)
            |                              |
web/ (routes, forms, errors)               |
            |                              |
services (expenses, budgets, categories, imports, backups)
            |
repository interface (repository.py)
            |
SQLite repository and migrations
```

The Mac app wraps the 2.0 web app: `desktop/` starts the local server on a
free port, shows the pages in a native window (pywebview) and stops
everything when the window closes. Only `desktop/` imports the window
toolkit, so everything else, and its tests, run without it. A secret made at
each launch means only the app's own window can use its server. Pure modules
(`models.py`, `validation.py`, `money.py`, `reporting.py`, `budgets.py`) do
the calculations and touch no files, HTTP or SQL. The pages are rendered on
the server with charts drawn as SVG, so there is no JavaScript framework and
everything works offline. See [docs/architecture.md](docs/architecture.md) and
the [architecture decisions](docs/decisions/README.md).

## Testing

```bash
python -m pytest
ruff check .
ruff format --check .
```

GitHub Actions runs the same three checks on Python 3.11 and 3.13 for every
pull request and every push to `main`. CI runs on Linux without the Mac
tools, so the tests that need the window toolkit are skipped there and run on
the Mac. The tests use temporary folders and synthetic data only, and the
Mac app's tests use a fake window with a real local server. What a test
cannot see, such as the real window, menus and dialogs, or how VoiceOver
reads a page, is on the [manual app checklist](docs/manual-app-checklist.md)
and the [manual UI checklist](docs/manual-ui-checklist.md). See
[docs/testing.md](docs/testing.md).

## Documentation

- [User guide](docs/user_guide.md), [demo session](docs/demo.md) and
  [importing CSV files](docs/csv-import.md)
- [Building, installing, updating and removing PennyTrack.app](docs/installing.md)
- [JSON API](docs/api.md)
- [Known limitations](docs/known_limitations.md)
- Requirements: [3.1](docs/requirements-v3.1.md), [3.0](docs/requirements-v3.md),
  [2.0](docs/requirements-v2.md) and [1.0](docs/requirements.md)
- [Architecture](docs/architecture.md) and the
  [architecture decision records](docs/decisions/README.md) (0001 to 0032)
- [UI design](docs/ui-design.md)
- [Testing](docs/testing.md), the
  [manual app checklist](docs/manual-app-checklist.md) and the
  [manual UI checklist](docs/manual-ui-checklist.md)
- [AI-assisted workflow](docs/ai_workflow.md)
- [Contributing](CONTRIBUTING.md), [Security](SECURITY.md) and the
  [changelog](CHANGELOG.md)
- Sample data: [examples/](examples/README.md)

## Known limitations

The full list is in [docs/known_limitations.md](docs/known_limitations.md).

- One person on one Mac. The app is built on the Mac that uses it, for Apple
  silicon only, signed ad hoc and not notarised, and it is not made to be
  copied to another Mac. There are no automatic updates: you rebuild and
  reinstall it.
- No login. Only your Mac can reach PennyTrack, and only the app's own window
  can use the app, but anyone using your Mac account can open it.
- One currency with two decimal places, amounts up to 999,999,999.99, and no
  currency conversion. The currency symbol is for display only.
- Budgets are monthly, and unspent money does not roll over.
- The data and its backups are not encrypted, and backups stay on the same
  disk unless you copy them elsewhere.

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, branch names, commit messages
and pull request expectations, and [SECURITY.md](SECURITY.md) for how data is
handled and how to report a vulnerability.

## Licence

No licence has been chosen. All rights are reserved by the author. The code is published for viewing only; you do not have permission to copy, modify or redistribute it without asking.
