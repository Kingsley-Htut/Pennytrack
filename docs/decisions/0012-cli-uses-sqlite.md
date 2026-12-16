# 0012: The 1.0 menu uses SQLite

## Status

Accepted (2026-12-17)

Related: ADR 0005 (Flask web app, CLI kept), ADR 0009 (JSON to SQLite
migration), requirements FR-23, issue #58.

## Context

ADR 0009 left `--data-file` meaning "the JSON file" until the menu moves to
SQLite. The migration command, the SQLite repository and the budget storage now
exist, and the web app will use the same database. FR-23 says the menu uses the
same SQLite repository as the web app and that, when it finds 1.0 JSON data and
no database, it says so and points to the migration.

## Options considered

- A. Switch the menu to SQLite now. `--data-file` names the database.
- B. Keep JSON in the menu until `pennytrack serve` arrives (Step 26). For
  several steps the menu and the web app would use different storage, and an
  expense added in one would never appear in the other.
- C. Switch and migrate automatically on first start. ADR 0009 rejected
  automatic migration, because copying someone's data should be a deliberate
  act.

## Decision

Option A.

- `--data-file` is the SQLite database. The default is
  `~/.pennytrack/pennytrack.db`.
- With no `--data-file`, if there is no database but
  `~/.pennytrack/expenses.json` exists, the menu stops with exit code 1 and
  points to `pennytrack migrate-json`. Nothing is created or changed.
- With `--data-file`, a missing path or an empty file is a new database. A
  folder, or a file that does not start with the SQLite header, is refused and
  left untouched. The error for a non-SQLite file shows the `migrate-json`
  command for it.
- The menu prints `Database: <path>` where it used to print `Data file: <path>`.
- The menu itself, its options and the expense rules do not change. Budgets,
  CSV import and charts stay web-only in 2.0.

## Consequences

- Anyone with 1.0 data runs `pennytrack migrate-json` once. The message says
  how, and the JSON file is never changed.
- `--data-file demo.json`, as shown in the 1.0 docs, no longer works. A
  database file name such as `demo.db` does.
- Starting the menu creates an empty database at once if none exists. With JSON
  the file appeared on the first save.
- `JsonExpenseRepository` stays, because the migration reads 1.0 files with it.
  The menu no longer imports it.
- The change is recorded in the CHANGELOG, as ADR 0005 requires.
