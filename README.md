# PennyTrack

A local-first personal expense tracker for the command line, written in Python.

> **Status:** Early development. You can add, view, edit, delete, search, filter and sort expenses; view reports and export them to CSV. See the roadmap below.

## Goals

PennyTrack lets you record, search, filter and summarise personal expenses, with
data stored locally on your own machine. It is also a learning project that
aims to demonstrate clean, tested and documented Python.

## Planned features (v1.0)

- Add, view, edit and delete expenses
- Default and custom categories
- Search, filter (date, category, amount) and sort
- Reports: totals, averages, category and monthly summaries
- Local JSON storage and CSV export
- Exact money handling with `Decimal`

Out of scope for v1.0: bank integrations, cloud sync, currency conversion,
graphical or web interfaces. See `docs/requirements.md`.

## Installation and usage

PennyTrack runs in the terminal and shows a numbered menu:

```bash
python -m pennytrack
```

The menu offers: add an expense, view all, view one by ID, search / filter / sort, edit and delete (delete asks for confirmation). Searching matches ID, description or category ignoring case. Filters are optional and combine: date range, category and minimum / maximum amount, with inclusive bounds. The report option shows the number of expenses, the total, average, smallest and largest amount, then totals by category (ignoring case) and by month, optionally for a date range. Averages are rounded half-up to two decimal places. Export writes a CSV file with the columns `id`, `date`, `amount`, `category` and `description`, for all expenses or a date range, oldest first. The default file is `pennytrack-export.csv` in the folder you started PennyTrack from. The file name must end in `.csv`, and PennyTrack asks before overwriting an existing file. If another program such as Excel has the file open, close it and try again. The file is UTF-8 with a byte order mark so Excel reads accented characters correctly. Text that starts with `=`, `+`, `-` or `@` gets a leading apostrophe so spreadsheets do not run it as a formula. Exports are unencrypted and `.gitignore` excludes `*.csv`. Press Enter to skip any question.
Use `--data-file` to keep experimental data away from your real data:

```bash
python -m pennytrack --data-file demo.json
```

By default, data is stored **unencrypted** in `~/.pennytrack/expenses.json`
(on Windows, `C:\Users\<you>\.pennytrack\expenses.json`). If that file is
corrupt, PennyTrack refuses to start and leaves it untouched.

### Development setup

Requires Python 3.11 or newer.

```bash
git clone https://github.com/<your-username>/pennytrack.git
cd pennytrack
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -r requirements-dev.txt
```

### Checks

```bash
pytest
ruff check .
ruff format --check .
```

## Roadmap

1. Repository foundation
2. Tooling and CI
3. Expense model and validation
4. JSON storage
5. Services
6. Command-line interface
7. Search, filter and sort
8. Reports
9. CSV export (current)
10. Hardening
11. Documentation
12. Release v1.0.0

## Licence

No licence has been chosen. All rights are reserved by the author; the code is
published for viewing only.
