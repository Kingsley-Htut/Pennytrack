# 0009: Migrating 1.0 JSON data to SQLite

## Status

Accepted (2026-12-16)

## Context

PennyTrack 1.0 keeps expenses in a JSON file (default
`~/.pennytrack/expenses.json`). PennyTrack 2.0 stores them in SQLite (ADR 0006).
Existing data must move across without loss, and a mistake must never damage the
1.0 file. ADR 0006 already requires the migration to be an explicit command that
copies, backs up first, is all-or-nothing and ends with a verification report.
Three details were left open: what happens on a second run, what `--data-file`
means, and where the database lives.

## Options considered

1. Refuse when the database already holds expenses (chosen).
2. Skip expenses that already exist and add the rest.
3. Merge by ID or by content.
4. Migrate automatically the first time 2.0 starts.

Options 2 and 3 can silently double or mangle data, because 1.0 IDs and 2.0 IDs
are not guaranteed to refer to the same expense. Option 4 changes data without
being asked.

## Decision

- The migration is the command `pennytrack migrate-json`, with `--json-file`
  (default `~/.pennytrack/expenses.json`) and `--db-file` (default
  `~/.pennytrack/pennytrack.db`).
- The JSON file is only read. A copy named `<file>.pre-sqlite.bak` is made first
  and an earlier copy is never overwritten (`.bak2`, `.bak3`, and so on).
- All expenses are inserted in one transaction with their original IDs, so gaps
  left by deleted expenses stay and the next new expense is still highest + 1.
- Before the transaction is committed, every row is read back and compared with
  the original (ID, date, amount, category, description). Any difference rolls
  everything back.
- A database that already holds expenses is refused and not touched. A new file
  or an empty database is accepted, so a failed attempt can be retried.
- On failure a database file created by the attempt is removed, and so is the
  JSON copy.
- The top-level `--data-file` option keeps meaning "the JSON file" while the CLI
  still uses JSON storage. It will mean the SQLite database from the step that
  switches the CLI to SQLite.

## Consequences

- Running the command twice is safe: the second run changes nothing.
- Migrating again into a database that has expenses means choosing another
  `--db-file`. This is deliberate; there is no merge.
- Amounts with more than 2 decimal places, or above the schema limit, stop the
  whole migration with the expense ID in the message. Nothing is rounded.
- Backups of the JSON file accumulate until the user deletes them. Retention is
  decided in step 15.
