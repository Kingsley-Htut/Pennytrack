# 0011: Budget storage and services

## Status

Accepted (2026-12-17)

Related: ADR 0006 (money storage and migrations), ADR 0008 (schema layout),
requirements FR-13 to FR-17, issue #38.

## Context

FR-16 says a budget is changed by giving an amount and an effective-from month,
and that earlier months keep their old amounts. A budget can also be stopped
from a month onward. The overall budget is independent of the category budgets.
ADR 0008 left budget storage to a later migration.

## Options considered

- A. One row per budget holding its current amount. This loses history, so
  changing a budget would rewrite earlier months. It breaks FR-16.
- B. A `budget_changes` table with one row per change: category (NULL for the
  overall budget), effective-from month, and amount in cents (NULL for a stop).
  The budget in effect for a month is worked out by the pure code in
  `budgets.py`.
- C. One row per budget per month, filled in ahead of time. This creates many
  rows and still needs rules for months that nobody has set.

## Decision

Option B, as migration 2. Two unique indexes allow one change per budget per
month: one for the overall budget (NULL categories need their own index, since
SQLite treats NULLs as distinct) and one for categories, ignoring case.

Setting a budget again for the same month replaces that month's change, so a
mistake can be corrected without a second row. Earlier and later months are not
touched. The repository matches budgets with Python's `casefold()`, because the
database's NOCASE rule only folds A to Z (ADR 0008). The index is the backstop.

A budget service sets, stops, lists and reports budgets. It refuses to stop a
budget that is not running in that month. A category service lists and adds
custom categories and refuses a name that matches an existing category ignoring
case. Neither service contains SQL or budget arithmetic.

## Consequences

- Opening an existing version 1 database upgrades it to version 2 and takes a
  backup first (`<db name>.v1.bak`), as ADR 0006 requires.
- A budget history is kept as the user entered it. There is no rollover and no
  deletion of past changes in 2.0.
- A category budget does not need a category row, so FR-13 (a budget before any
  expense uses the category) holds.
- The SQLite repository class now stores budgets and custom categories as well
  as expenses. They sit behind separate interfaces, so services depend only on
  what they use.
- Nothing in the CLI or web layer uses these services yet.
