# 0002: Use a local JSON file for storage

## Status

Accepted

## Context

PennyTrack v1.0 is a single-user, local-first command-line tool. It needs
expenses to survive restarts, and the data should be easy to inspect and back
up by hand. Expected data volume is small (thousands of records at most).

## Alternatives considered

- **SQLite**: robust and queryable, but adds schema and SQL concepts that are
  out of proportion for v1.0. It is a candidate for v2.0.
- **CSV**: simple, but weak for typed fields and for evolving the format.
  Kept for export only.
- **pickle**: Python-specific, unreadable, and unsafe to load from untrusted
  files. Rejected.

## Decision

Store all expenses in one JSON file, by default `~/.pennytrack/expenses.json`.

- The file is an object: `{"version": 1, "expenses": [...]}`. The version lets
  us change the format later.
- Amounts are stored as decimal strings, never JSON numbers (see ADR 0003).
- Loading is strict. Invalid JSON, invalid records, unknown fields and
  duplicate IDs raise `StorageError`. Nothing is partly loaded, so a later
  save cannot overwrite data that failed to read.
- Saving writes a temporary file in the same folder, flushes it to disk, then
  replaces the target with `os.replace`. A failed write leaves the original
  file intact.
- A missing file is treated as an empty data set.

## Consequences

- Data is human-readable, but **unencrypted**. This must be documented.
- The whole file is rewritten on every save. This is fine at this scale.
- No file locking: running two PennyTrack processes at once can lose updates.
  This is a known v1.0 limitation.
- No automatic backups.
- User-defined categories are not stored yet; this will be decided when
  services need them, using the version field to evolve the format.
