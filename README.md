# PennyTrack

A local-first personal expense tracker for the command line, written in Python.

> **Status:** Early development. Nothing is implemented yet. See the roadmap below.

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

PennyTrack has no user-facing features yet.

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
4. JSON storage (current)
5. Services
6. Command-line interface
7. Search, filter and sort
8. Reports
9. CSV export
10. Hardening
11. Documentation
12. Release v1.0.0

## Licence

No licence has been chosen. All rights are reserved by the author; the code is
published for viewing only.
