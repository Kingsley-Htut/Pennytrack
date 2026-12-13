# PennyTrack Requirements

## Purpose

Build a clean, tested, documented Python command-line expense tracker that
demonstrates sound programming fundamentals and professional development
practice.

## Users

A single person tracking their own spending on their own computer.

## Functional requirements (v1.0)

| ID    | Requirement |
|-------|-------------|
| FR-01 | Create an expense with a unique ID, date, amount, category and description. |
| FR-02 | List all expenses and retrieve one by ID. |
| FR-03 | Edit an expense; delete one only after confirmation. |
| FR-04 | Provide default categories and allow user-defined categories. |
| FR-05 | Search by ID, description or category. |
| FR-06 | Filter by date range, category and optional minimum/maximum amount. |
| FR-07 | Sort by date or amount, ascending or descending. |
| FR-08 | Report total, count, average, min, max, category totals and monthly summaries. |
| FR-09 | Persist expenses between runs using local JSON storage. |
| FR-10 | Export all or date-filtered expenses to CSV with stable column names. |

## Data rules

- `id`: unique string, e.g. `EXP-0001`
- `date`: valid calendar date, stored as ISO 8601 (`2026-12-10`)
- `amount`: `Decimal`, greater than zero, stored as a decimal string
- `category`, `description`: non-empty after trimming
- Money never uses `float`.
- Totals are exact; averages are rounded half-up to two decimal places.
- Reports group categories ignoring case.
- CSV export is UTF-8 with a byte order mark, uses the columns id, date, amount, category and description, and lists expenses by date then ID.
- CSV text starting with =, +, - or @ is prefixed with an apostrophe so spreadsheets do not run it as a formula.
- Export only writes files ending in .csv and never overwrites a file without confirmation.
- One configurable currency; no conversion.
- Categories: a built-in default list plus any category already used by an expense. There is no separate category store in v1.0.

## Non-functional requirements

- **Correctness:** exact decimal arithmetic; malformed data is rejected, never silently accepted.
- **Maintainability:** separate interface, business logic and storage.
- **Testability:** deterministic report and export ordering.
- **Privacy:** local-only data; JSON storage is unencrypted and this is documented.
- **Quality gates:** pytest, Ruff lint and format checks, CI green before merge.

## Out of scope for v1.0

Bank integrations or imports, receipt OCR, online accounts, authentication,
cloud sync, predictive analytics, graphical dashboards, currency conversion.

## Acceptance criteria

Detailed per-feature acceptance criteria are written in each feature's issue
before implementation starts.

## User stories

- As a person tracking my spending, I can add an expense with a date, amount,
  category and description so that I have a record of it. (FR-01)
- I can list all my expenses and look one up by ID. (FR-02)
- I can fix a mistake by editing an expense, and delete one only after
  confirming. (FR-03)
- I can pick from sensible categories or create my own. (FR-04)
- I can search for an expense by ID, description or category. (FR-05)
- I can narrow the list by date range, category and amount range. (FR-06)
- I can sort by date or amount, either way round. (FR-07)
- I can see totals, averages and breakdowns by category and month. (FR-08)
- I can close the program and find my expenses there next time. (FR-09)
- I can export my expenses, or a date range, to open in a spreadsheet. (FR-10)
