# ADR 0006: Money storage, schema approach and migration strategy for SQLite

- Status: Accepted
- Date: 2026-12-16
- Related: ADR 0002 (JSON storage), ADR 0003 (Decimal money), ADR 0005 (web framework and CLI), issue #30

## Context

PennyTrack 2.0 moves expense data from a JSON file to a local SQLite database.
SQLite has no exact decimal type, yet ADR 0003 requires that money is always
exact: never a float, never a Decimal built from a float. We also need a way
to create and upgrade the database safely over time, and a safe way to carry
existing 1.0 JSON data across without any risk of losing it.

Three questions had to be settled:

1. How is a money amount stored in SQLite?
2. How is the schema created and versioned?
3. How are schema upgrades and the 1.0 JSON data migrated?

## Options considered

### A. Money storage

- A1. INTEGER minor units (cents). 12.10 is stored as 1210.
- A2. TEXT decimal string. 12.10 is stored as "12.10".
- A3. REAL (floating point). Rejected immediately: it breaks ADR 0003.

### B. Schema approach

- B1. Python's built-in `sqlite3` module, hand-written SQL, and
  `PRAGMA user_version` as the schema version.
- B2. SQLAlchemy with Alembic. More powerful, but two extra dependencies and
  many extra concepts for a handful of tables and one local user.

### C. Migration strategy

- C1. Forward-only schema migrations with a backup first, and an explicit
  command that copies 1.0 JSON data into SQLite.
- C2. The same schema migrations, but the JSON data is migrated automatically
  on first launch.

## Decision

### A. Money is stored as INTEGER cents (A1)

- Amount columns hold whole minor units, for example `amount_cents`.
- The conversion happens in one place only: the repository boundary. It uses
  exact Decimal and integer arithmetic. It never uses float, and it rejects any
  value with more than 2 decimal places instead of rounding it.
- The 1.0 limits carry over unchanged: amount greater than 0 and at most
  999,999,999.99, which is 99,999,999,999 cents. That fits comfortably in
  SQLite's 64-bit integers. A CHECK constraint enforces the range in the
  database as well as in the application.
- Budgets use the same representation.
- Choosing integers means sorting, range filters and SUM work correctly in SQL.

### B. Built-in sqlite3 with PRAGMA user_version (B1)

- No new dependency. All SQL is hand-written and uses parameterised queries
  only. Multi-statement changes use explicit transactions.
- The schema version lives in `PRAGMA user_version`.
- Expense IDs are stored as an INTEGER primary key. The `EXP-0001` form is a
  display format applied outside the database, so 1.0 IDs carry over exactly
  (`EXP-0001` becomes 1) and imported rows receive new IDs.

### C. Forward-only migrations, backup first, explicit JSON copy (C1)

Schema migrations:

- Migrations are an ordered list of numbered steps. Each step runs inside one
  transaction and raises `user_version` to its own number.
- A backup copy of an existing database is made before any upgrade.
- A database whose version is newer than the application understands is
  refused with a clear message. Nothing is modified.
- There are no downgrades. Going back means restoring a backup.

1.0 JSON to SQLite:

- It is an explicit command, never automatic.
- It copies. The original JSON file is never modified or deleted.
- It makes a backup first, then writes everything in one all-or-nothing
  transaction.
- It finishes with a verification report (row counts, total amount and a
  per-row comparison).
- What happens on a second run is decided in Step 14.

## Consequences

- Money is exact end to end, and SQL aggregates on money are safe.
- The storage assumes 2 decimal places. This matches the 1.0 rules, but it means
  a currency with a different number of minor units (for example 0 or 3) is not
  supported. The currency setting is for display only, and this limitation is
  recorded in the known limitations.
- A bug in the cents conversion would affect every amount, so the conversion is
  one small, heavily tested unit with boundary tests (0.01, 999,999,999.99,
  rejected 3-decimal values).
- With no ORM, the repository contains hand-written SQL. The shared repository
  contract tests (Step 11) and the migration tests (Step 12) are what keep it
  correct.
- Step 12 must include a test that a failed migration leaves both the data and
  `user_version` unchanged.
- Forward-only migrations are simpler but irreversible without a backup, which
  is why the backup step is mandatory.
- The user must run the JSON migration deliberately. This is slightly less
  convenient than automatic migration, and it keeps the only copy of real data
  safe.
