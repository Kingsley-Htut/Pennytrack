# 0034: Postgres 18, with one transaction for each request

## Status

Accepted (2026-12-29)

Related: ADR 0006 (money and the SQLite schema), ADR 0012 (the menu uses
SQLite), requirements-v4 FR-52, NFR-27, NFR-31, NFR-32, issue #123.

## Context

The hosted edition needs a database that many people can use at once and that
can keep their data apart. The services already talk to storage through the
interfaces in `repository.py`.

Today each call to the SQLite repository opens its own connection and
transaction. A page makes several such calls. Two things follow from that:

- `update_expense()` reads and saves in separate transactions. In a trial, two
  overlapping edits silently undid each other.
- With a database on another computer, every extra call costs a round trip.

Neon creates new projects with Postgres 18 (checked 2026-12-29). Moving a Neon
project to another major version means a new project and copying the data.

## Options considered

For the database library:

- A. **psycopg 3 with hand-written SQL**, as the SQLite repository does.
- B. **SQLAlchemy.** It could hide some differences between databases, but the
  project's SQL is small and already written by hand.

For transactions:

- C. **One transaction for each request**, saved before the reply is sent.
- D. **One for each repository call**, as now.

## Decision

Options A and C, on Postgres 18 locally, in CI and on Neon.

- A request opens its connection and transaction when it first needs the
  database. The account is set at the start of that transaction (ADR 0035).
- The transaction is saved before the reply is sent. If saving fails, the
  person sees an error and nothing has changed. Any error undoes everything
  the request did.
- A small pool keeps a few connections ready and checks each one before use,
  because Neon closes them when it goes to sleep.
- An expense has a version number. Saving with an old number changes no row
  and is reported as a conflict.
- Money is whole cents in `BIGINT`. The largest amount, 99,999,999,999 cents,
  does not fit in `INTEGER`.
- The Mac edition keeps SQLite and its present behaviour.

The tables, text rules and expense numbers are decided in issue #127.

## Consequences

- A request either succeeds completely or changes nothing.
- A slow request holds its connection for longer, so slow work must stay out
  of transactions. The load test shows whether the pool is large enough.
- psycopg is licensed under LGPL-3.0. It is used unchanged as a separate
  package, and only by the hosted edition.
- Two storage implementations must behave alike, so they share one set of
  tests.
