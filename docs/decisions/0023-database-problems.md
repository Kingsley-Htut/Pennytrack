# 0023: Damaged, busy, read-only and missing databases

## Status

Accepted (2026-12-19)

Related: ADR 0006 (money storage and schema), ADR 0012 (menu uses SQLite),
ADR 0019 (`pennytrack serve`), issue #44.

## Context

Issue #44 asks for the corrupted database, locked file and missing directory
cases to be handled and tested. The Step 28 inspect (2026-12-19) tried each one
with real files, in the menu, at the start of `pennytrack serve` and in the
web app. Nothing crashed, but three problems showed up:

- A database that disappeared while PennyTrack ran was replaced without a
  word. The file was deleted under the running web app, and the next page
  created a new, empty database: 98 expenses became 0. The same would happen
  if the file was moved or renamed, or its folder was deleted. In the menu,
  deleting the file between two choices did the same.
- Damage in the middle of a file got past the start. The menu and `serve`
  only read the expenses, so damage elsewhere, such as in an index, was
  found later, by whichever page needed that part.
- The messages were SQLite's own: "database disk image is malformed",
  "database is locked", "attempt to write a readonly database". They say
  neither what happened nor what to do.

## Options considered

A database that disappears:

- A. Create a missing database only when PennyTrack starts. After that, the
  menu and the web app open the file with SQLite's `mode=rw`, which never
  creates one, and report the missing file.
- B. Keep creating it on every use, as before.

Damage:

- A. Run SQLite's `PRAGMA quick_check` when the menu and `serve` start. It
  reads every page. On the demo data it takes about 0.2 ms.
- B. `PRAGMA integrity_check`, which also compares every index with its table.
  It is slower, and a broken index already fails `quick_check`.
- C. No check: report damage when a page meets it.

Messages:

- A. One plain message for each kind of problem: busy, damaged, read-only,
  disk full, cannot open and disk error. Each keeps SQLite's words in brackets.
- B. SQLite's words alone, as before.

## Decision

Option A in every case.

- `open_database()` takes `create`. With `create=False` a missing file raises
  `DatabaseMissingError`, and the file is opened as
  `file:<path>?mode=rw`, so it cannot be created even if it vanishes during
  the call.
- `SqliteExpenseRepository(path, create=False)` passes that on.
- The menu checks and opens the database once, which may create it, then uses
  a `create=False` repository for the rest of the session.
- `pennytrack serve` checks the database, then builds the app with
  `CREATE_MISSING_DATABASE` set to False. `create_app()` keeps True as its
  default, so the tests and the health check still create a database on
  first use.
- `SqliteExpenseRepository.check()` runs `PRAGMA quick_check`. The menu and
  `serve` call it before they start and stop with exit code 1 if it fails.
- `src/pennytrack/database_errors.py` turns each `sqlite3` error into a
  plain message by its SQLite result code. The errors are all `StorageError`,
  so the menu prints them, and the pages and the API answer 503 "Database
  unavailable" as before. The file is never changed.
- The wait for another program's lock stays at five seconds
  (`migrations.BUSY_TIMEOUT_SECONDS`), so a short lock clears by itself.

## Consequences

- A database that is deleted, moved or renamed, or whose folder goes, while
  PennyTrack runs is reported as missing. Nothing is written in its place.
  To start again with a new database, stop PennyTrack and start it again.
- A damaged database is refused at the start, with a message that it has not
  been changed and that a backup copy can be put in its place.
- While another program holds a lock, a page waits up to five seconds, then
  says the database is busy.
- `tests/test_database_problems.py` covers each case with a real file: cut
  short, overwritten pages, a damaged index that reading expenses misses, a
  lock held by a second connection, a read-only file, and a file and a
  folder deleted after the start.
