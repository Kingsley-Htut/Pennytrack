# 0037: Postgres migrations with Alembic

## Status

Accepted (2026-12-29)

Related: ADR 0006 and ADR 0008 (the SQLite schema), ADR 0034 (Postgres),
ADR 0035 (database roles), requirements-v4 NFR-30, issue #123.

## Context

The hosted database will change while it holds people's data, and a change must
be possible to undo. The SQLite migrations in `migrations.py` run when the
database is opened, make a file backup and cannot go back. None of that suits a
shared database on another computer.

## Options considered

- A. **Alembic, with the SQL written by hand.**
- B. **Our own small tool.** Fewer packages, but we would have to write and
  test locking, ordering and going back ourselves.
- C. **yoyo-migrations.** Also plain SQL, but its latest release is from
  August 2024 (checked on PyPI, 2026-12-29).

## Decision

Option A.

- Each migration has a forward and a backward part in plain SQL, so the
  row-level security rules can be read exactly as Postgres gets them.
- The operator runs migrations on purpose, after a backup. The website never
  runs them, and its image does not contain Alembic.
- The website checks at start that the database has the version it needs, and
  refuses to start if it does not.
- Tests run every migration forward, backward and forward again on made-up
  data, and compare the rows before and after.
- A migration keeps the previous version of the website working wherever it
  can, so that version can be brought back if an update fails.
- The Mac edition keeps its own SQLite migrations.

## Consequences

- Alembic brings SQLAlchemy with it, as a tool for the operator and the tests
  only.
- Going back can lose data that only the newer version stores. Each migration
  says so where it applies, and a backup comes first.
- There are two migration systems, one for each edition.
