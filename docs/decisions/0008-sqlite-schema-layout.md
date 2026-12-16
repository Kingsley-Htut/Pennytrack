# 0008: SQLite schema layout for expenses, categories and settings

## Status

Accepted (2026-12-16)

Related: ADR 0006 (money storage and migrations), requirements FR-13 and
FR-21, issue #35.

## Context

ADR 0006 decided how money is stored and how the schema is versioned. It left
the table layout for categories and settings open. Two requirements shape it:

- FR-13: a user can add a custom category, and give it a budget, before any
  expense uses it. Renaming and deleting categories are not part of 2.0.
- FR-21: a currency symbol setting exists, with the default `$`.

In 1.0 there is no stored category list. The categories are the built-in
defaults plus any category used by an expense.

## Options considered

### A. Settings

- A1. A key/value `settings` table in the same database.
- A2. A separate config file under `~/.pennytrack/`. This adds a second file
  format, its own corruption handling, and two files that can disagree.

### B. Categories

- B1. A text column on each expense only, as in 1.0. A category could not
  exist before use, so FR-13 could not be met.
- B2. A `categories` table that expenses point to by id. This allows renames,
  but it changes 1.0 behaviour, complicates the JSON migration and CSV import,
  and renaming is out of scope for 2.0.
- B3. A `categories` table that holds only custom names, while each expense
  keeps its category as plain text.

## Decision

Option A1 and option B3. Migration 1 creates three tables:

- `expenses`: `id` (INTEGER PRIMARY KEY), `date` (text, `YYYY-MM-DD`),
  `amount_cents` (INTEGER, from 1 to 99,999,999,999), `category` and
  `description` (non-empty text). CHECK constraints repeat the application
  rules, and an index on `date` supports filtering.
- `categories`: `id` and a unique `name` that ignores case.
- `settings`: `key` (primary key) and `value`, seeded with
  `currency_symbol` = `$`.

The category list shown to the user is the built-in defaults, plus the custom
names in `categories`, plus any category used by an expense, sorted ignoring
case. Budgets (Step 17) match a category by name ignoring case, as FR-14
requires, and arrive in a later migration.

## Consequences

- Moving 1.0 data is a straight copy: the category text of each expense carries
  over unchanged.
- A custom category that the user added stays listed when no expense uses it.
  A category that exists only because an expense used it still disappears when
  that expense is gone, as in 1.0.
- SQLite's NOCASE comparison folds only the letters A to Z. The database
  blocks `pets` next to `Pets`, but not `\u00e9` next to `\u00c9`. The category
  service must therefore also compare with Python's `casefold()`. The database
  constraint is a backstop, not the only check.
- INTEGER PRIMARY KEY without AUTOINCREMENT gives a new row the highest
  existing id plus one. This matches the 1.0 rule, including its known
  limitation that the id of the newest expense is reused after it is deleted.
- Adding a rename feature, or foreign keys from expenses to categories, would
  be a later migration that rewrites expense rows. Migrations are forward-only
  and take a backup first, so this stays safe, but it is real work.
- All settings live in one place and are covered by the same versioned
  migrations and backups as the expenses.
