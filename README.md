# PennyTrack

[![CI](https://github.com/Kingsley-Htut/Pennytrack/actions/workflows/ci.yml/badge.svg)](https://github.com/Kingsley-Htut/Pennytrack/actions/workflows/ci.yml)

A local-first personal expense tracker. Record, search and report on your own
spending in a web app that runs in your browser, or in a menu in the
terminal. Both run on your own computer and keep your data in one SQLite file.

![The PennyTrack dashboard with synthetic data: spending figures for December
2026, budget alerts and charts](docs/images/dashboard.png)

PennyTrack exists to keep track of personal spending without handing it to an
online service: there are no accounts, nothing is synced, and PennyTrack never
connects to the internet. It is also a learning project that aims to show
clean, tested and documented Python, built in small reviewed steps.

> **Status:** version 2.0.0 is released. It adds the web app, SQLite storage,
> budgets with alerts, charts and CSV import to the 1.0 terminal menu. If you
> used 1.0, see [Moving from 1.0](docs/user_guide.md#moving-from-10). The
> [changelog](CHANGELOG.md) lists every change.

## Features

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
  unless you choose to import them.
- **CSV export** of all expenses or a date range, ready for spreadsheets.
- **Moving from 1.0:** `pennytrack migrate-json` copies your 1.0 JSON data into
  the database once, checks the copy and leaves the JSON file unchanged.
- **Safe storage:** exact money (`Decimal` amounts stored as whole cents,
  never `float`), versioned database upgrades, and a copy of the database
  before every upgrade and every import.
- **Accessible pages** in light and dark (following your computer's setting),
  usable by keyboard and screen reader, and working offline. A JSON API offers
  what the pages do ([docs/api.md](docs/api.md)).

## Requirements

- Python 3.11 or newer
- Flask, Flask-WTF and Waitress for the web app. Installing PennyTrack adds
  them.
- A current web browser. The pages were checked by hand in Safari 26.3 and
  Chrome 159 on macOS.

## Installation

```bash
git clone https://github.com/Kingsley-Htut/Pennytrack.git
cd Pennytrack
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -e .
```

To work on the code, install the development tools instead:

```bash
python -m pip install -r requirements-dev.txt
```

To work on the 3.0 Mac app (in progress), use `requirements-desktop.txt`
instead. It adds the window toolkit and Briefcase; see
[CONTRIBUTING.md](CONTRIBUTING.md).

## Quick start

### Try it with sample data first

Make a throwaway database of synthetic expenses and open it in the web app:

```bash
python scripts/make_demo_database.py
pennytrack serve --db-file /tmp/pennytrack-demo.db
```

The demo database has 98 made-up expenses over several months, with budgets
in every state. The script refuses to overwrite an existing file or to write
inside `~/.pennytrack`.

### The web app

```bash
pennytrack serve
```

```text
PennyTrack 2.0.0 web app
Database: /Users/you/.pennytrack/pennytrack.db
Open http://127.0.0.1:8765/ in your browser.
Only this computer can reach it, and there is no login.
Press Ctrl+C to stop.
```

Open the address it prints. Leave the Terminal window open while you use the
web app, and press Ctrl+C in it to stop. `--db-file FILE` chooses another
database and `--port 8766` another port. See
[Using the web app](docs/user_guide.md#using-the-web-app).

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

`--data-file FILE` opens another database. The menu and the web app use the
same database, so they show the same expenses. A full session is in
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

All screenshots use the synthetic demo database, dated as if today were
17 December 2026. [docs/testing.md](docs/testing.md#retaking-the-screenshots)
explains how to retake them.

| | |
|---|---|
| ![The dashboard in dark mode](docs/images/dashboard-dark.png) | ![The expenses list with search, filters and sorting](docs/images/expenses.png) |
| The dashboard in dark mode | The expenses list |
| ![Budgets for December 2026 showing OK, Approaching and Exceeded](docs/images/budgets.png) | ![The Add expense form on a narrow screen](docs/images/add-expense-narrow.png) |
| Budgets with alerts | Adding an expense on a narrow screen |

## Where your data lives

Everything PennyTrack stores is in one SQLite database,
`~/.pennytrack/pennytrack.db` by default (on Windows,
`C:\Users\<you>\.pennytrack\pennytrack.db`). It is created the first time
PennyTrack starts. The Settings page shows which file is in use.

- **Safety copies.** PennyTrack copies the database next to itself before it
  upgrades the database's format and before every CSV import, and
  `migrate-json` copies your 1.0 JSON file before reading it. The names are
  listed in
  [Backup and migration files](docs/user_guide.md#backup-and-migration-files).
  These are not regular backups: to back up your data, stop PennyTrack and
  copy `pennytrack.db` somewhere safe.
- **Not encrypted.** Anyone who can read your user folder can read your
  expenses. CSV exports are plain text too.
- **Kept out of git.** `.gitignore` excludes databases, backups, `*.csv`,
  `.pennytrack/` and `exports/`, so personal data is not committed by
  accident.

## Architecture overview

PennyTrack is a layered application in which each layer only calls the layers
below it:

```text
browser pages and JSON API       terminal menu (cli.py)
            |                              |
web/ (routes, forms, errors)               |
            |                              |
services (expenses, budgets, categories, imports)
            |
repository interface (repository.py)
            |
SQLite repository and migrations
```

Pure modules (`models.py`, `validation.py`, `money.py`, `reporting.py`,
`budgets.py`) do the calculations and touch no files, HTTP or SQL. The web
app uses Flask with pages rendered on the server and charts drawn as SVG by
its templates, so it needs no JavaScript framework and works offline. See
[docs/architecture.md](docs/architecture.md) and the
[architecture decisions](docs/decisions/README.md).

## Testing

```bash
python -m pytest
ruff check .
ruff format --check .
```

GitHub Actions runs the same three checks on Python 3.11 and 3.13 for every
pull request and every push to `main`. The tests use temporary databases and
synthetic data only. What a test cannot see, such as how a page looks or how a
screen reader reads it, is on the
[manual UI checklist](docs/manual-ui-checklist.md). See
[docs/testing.md](docs/testing.md).

## Documentation

- [User guide](docs/user_guide.md), [demo session](docs/demo.md) and
  [importing CSV files](docs/csv-import.md)
- [Building, installing, updating and removing PennyTrack.app](docs/installing.md)
- [JSON API](docs/api.md)
- [Known limitations](docs/known_limitations.md)
- Requirements: [3.0 (in progress)](docs/requirements-v3.md),
  [2.0](docs/requirements-v2.md) and [1.0](docs/requirements.md)
- [Architecture](docs/architecture.md) and the
  [architecture decision records](docs/decisions/README.md) (0001 to 0029)
- [UI design](docs/ui-design.md)
- [Testing](docs/testing.md) and the
  [manual UI checklist](docs/manual-ui-checklist.md)
- [AI-assisted workflow](docs/ai_workflow.md)
- [Contributing](CONTRIBUTING.md), [Security](SECURITY.md) and the
  [changelog](CHANGELOG.md)
- Sample data: [examples/](examples/README.md)

## Known limitations

The full list is in [docs/known_limitations.md](docs/known_limitations.md).

- One person on one computer. The web app has no login: only your computer
  can reach it, but anyone using your computer account can open it while it
  runs.
- One currency with two decimal places, amounts up to 999,999,999.99, and no
  currency conversion. The currency symbol is for display only.
- Budgets are monthly, and unspent money does not roll over.
- The data is not encrypted, and there are no scheduled backups.
- The pages were checked by hand in Safari and Chrome on macOS only.

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, branch names, commit messages
and pull request expectations, and [SECURITY.md](SECURITY.md) for how data is
handled and how to report a vulnerability.

## Licence

No licence has been chosen. All rights are reserved by the author. The code is published for viewing only; you do not have permission to copy, modify or redistribute it without asking.
