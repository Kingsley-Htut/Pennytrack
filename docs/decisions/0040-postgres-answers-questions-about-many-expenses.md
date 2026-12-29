# 0040: Postgres answers questions about many expenses

## Status

Accepted (2026-12-29)

Related: ADR 0034 (Postgres), ADR 0039 (text and numbers), requirements-v4
NFR-31, issue #131.

## Context

The pages loaded every expense of an account and searched, sorted and added
them up in Python. The dashboard did so four times. On one Mac that is quick.
Online, the server has about a tenth of a processor, and the free database
allows 5 GB of traffic a month. With 10,000 made-up expenses, the dashboard took
324 ms on the development computer and read an estimated 3 MB.

## Options considered

- A. **Postgres answers for the hosted edition, and Python for the Mac app.**
- B. Both editions answer in SQL. That rewrites calculations in the Mac app that
  work, and SQLite and Postgres would still need separate SQL.
- C. Leave it. Simple, but slow with many expenses and wasteful with traffic.

## Decision

Option A.

- `ExpenseQueries` (`pennytrack/queries.py`) is what the pages ask: one page of
  a list, the figures for a range of dates, the count for each category, and how
  many expenses there are.
- `LoadedQueries` answers for any storage with the Python calculations the Mac
  app has always used. `PostgresQueries` answers in SQL.
- Python decides what is right. A test asks both the same 400 random questions
  and 102 ranges about awkward made-up expenses, on every pull request.
- Each question is checked by the same Python functions in both editions, so
  the messages are the same.
- Imports and exports still read every expense, because they need them all.
- There is no special index for searching yet. The load test decides.

## Consequences

- The dashboard above now takes 13 ms on the same computer. The real host has
  not been measured.
- A rule for searching, sorting or adding up now lives in two places. Changing
  one without the other fails the test.
- Letters added to Unicode after Python's or Postgres's tables could still be
  compared differently (ADR 0039).
- A category's spelling in a report comes from its lowest-numbered expense, as
  before.
