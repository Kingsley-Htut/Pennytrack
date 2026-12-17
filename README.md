# PennyTrack

[![CI](https://github.com/Kingsley-Htut/Pennytrack/actions/workflows/ci.yml/badge.svg)](https://github.com/Kingsley-Htut/Pennytrack/actions/workflows/ci.yml)

A local-first personal expense tracker for the command line, written in Python.

PennyTrack lets you record, search, filter and summarise your own spending.
Your data stays in a JSON file on your computer: there are no accounts, no
network access and no third-party runtime dependencies. It is also a learning
project that aims to show clean, tested and documented Python.

> **Status:** version 1.0.0 is released. See the [changelog](CHANGELOG.md) and
> the [roadmap](#roadmap).

## Features

- Add, view, edit and delete expenses (delete asks for confirmation)
- Default categories plus your own custom categories
- Search by ID, description or category
- Filter by date range, category and minimum / maximum amount
- Sort by date or amount, ascending or descending
- Reports: count, total, average, smallest and largest amount, totals by
  category and totals by month
- Local JSON storage that survives restarts, with safe writes
- CSV export of all expenses or a date range, ready for spreadsheets
- Exact money handling with `Decimal` (never `float`)

## Requirements

- Python 3.11 or newer
- Flask, Flask-WTF and Waitress for the web app. `pip install` adds them.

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

## Usage

Start the interactive menu:

```bash
python -m pennytrack
```

```text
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
```

Press Enter to skip any optional question. Other options:

```bash
python -m pennytrack --data-file demo.db     # use a different database file
python -m pennytrack --version
```

Using `--data-file` is a good way to try the program without touching your
real data. A worked example is in [docs/demo.md](docs/demo.md), and every menu
option is explained in the [user guide](docs/user_guide.md).

### The web app

Start the local web app and open the address it prints:

```bash
pennytrack serve
```

```text
PennyTrack 1.0.0 web app
Database: /Users/you/.pennytrack/pennytrack.db
Open http://127.0.0.1:8765/ in your browser.
Only this computer can reach it, and there is no login.
Press Ctrl+C to stop.
```

It offers a dashboard with charts, expenses, budgets with alerts, reports, CSV
import and export, categories and settings, and a JSON API
([docs/api.md](docs/api.md)). `--db-file demo.db` and `--port 8766` change the
database and the port. The menu and the web app share one database. See
[Using the web app](docs/user_guide.md#using-the-web-app) in the user guide.

## Where your data lives

By default expenses are stored in a SQLite database,
`~/.pennytrack/pennytrack.db` (on Windows,
`C:\Users\<you>\.pennytrack\pennytrack.db`). It is created the first time
PennyTrack starts. If you have data from 1.0, run `pennytrack migrate-json`
once to copy it into the database.

**The file is not encrypted and PennyTrack makes no backups.** Anyone who can
read your user folder can read your expenses. Copy the file to back it up. If
the database is damaged, PennyTrack stops with an error.

CSV exports are also unencrypted plain text. `.gitignore` excludes `*.csv`,
`.pennytrack/` and `exports/` so personal data is not committed by accident.

## Architecture overview

PennyTrack is a small layered application: the CLI talks to the user, services
implement the use cases, a repository handles persistence, and reporting and
export are separate modules.

| Module | Responsibility |
|---|---|
| `cli.py` | Menus, prompts and printed output |
| `web/` | The local web app and JSON API, started by `pennytrack serve` |
| `services.py` | Add, get, update, delete, search, filter and sort |
| `repository.py` | The repository interface and storage errors |
| `storage.py` | JSON repository behind that interface: safe writes |
| `sqlite_repository.py` | SQLite repository behind that interface, used by the menu and the web app |
| `migrations.py` | Versioned SQLite schema and migration runner |
| `money.py` | Exact conversion between `Decimal` amounts and cents |
| `json_migration.py` | One-time copy of 1.0 JSON data into SQLite (`pennytrack migrate-json`) |
| `import_backup.py` | Database backup made before a CSV import, keeping the newest 5 |
| `csv_import.py` | CSV import: read, validate and plan an import, then save it |
| `budgets.py` | Budget models and alert calculations |
| `budget_service.py` | Budget use cases: set, stop, list and report budgets |
| `category_service.py` | Category use cases: list and add custom categories |
| `reporting.py` | Pure report calculations |
| `export.py` | CSV export |
| `models.py` | The `Expense` model and ID generation |
| `validation.py` | Parsing and validation helpers |

See [docs/architecture.md](docs/architecture.md) for details.

## Testing

```bash
python -m pytest
ruff check .
ruff format --check .
```

GitHub Actions runs the same three checks on Python 3.11 and 3.13 for every
push to `main` and every pull request. See [docs/testing.md](docs/testing.md).

## Documentation

- [User guide](docs/user_guide.md) and [demo](docs/demo.md)
- [Requirements](docs/requirements.md)
- [Architecture](docs/architecture.md)
- [Testing](docs/testing.md)
- [AI-assisted workflow](docs/ai_workflow.md)
- Architecture decisions: [0001 CLI](docs/decisions/0001-cli-interface.md),
  [0002 JSON storage](docs/decisions/0002-json-storage.md),
  [0003 Decimal for money](docs/decisions/0003-decimal-for-money.md),
  [0004 CSV export](docs/decisions/0004-csv-export.md)
- [Contributing](CONTRIBUTING.md) and [Security](SECURITY.md)
- [Changelog](CHANGELOG.md)
- Sample data: [examples/sample_expenses.json](examples/sample_expenses.json)

## Known limitations

The full list is in [docs/known_limitations.md](docs/known_limitations.md).

- Interactive only: there are no command-line flags for adding or listing
  expenses, so it cannot be scripted in v1.0.
- One currency, two decimal places, amounts up to 999,999,999.99. No currency
  conversion. The 2.0 web pages show one currency symbol, for display only.
- Data and exports are unencrypted, and there are no automatic backups.
- There is no file locking. Do not run two copies against the same data file.
- A custom category exists only while at least one expense uses it.
- IDs are one higher than the largest existing number, so deleting the newest
  expense frees its ID for the next one.
- There is no way to cancel a form part-way. Quitting during a form discards
  it, because nothing is saved until the form is complete.

## Roadmap

| Step | Status |
|---|---|
| 1-10: foundation, model, storage, services, CLI, transaction tools, reports, CSV export, hardening | Done |
| 11: documentation | Done |
| 12: release v1.0.0 | Done |

Ideas for a possible version 2.0, not part of v1.0: budget limits and alerts,
SQLite storage, chart-based analytics, and a web interface that reuses the
service layer.

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, branch names, commit messages
and pull request expectations, and [SECURITY.md](SECURITY.md) for how data is
handled and how to report a vulnerability.

## Licence

No licence has been chosen. All rights are reserved by the author. The code is published for viewing only; you do not have permission to copy, modify or redistribute it without asking.
