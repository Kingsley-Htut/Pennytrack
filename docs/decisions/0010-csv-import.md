# 0010: CSV import: limits, backups and preview by default

## Status

Accepted (2026-12-17)

## Context

CSV import is the first feature that writes many user-supplied rows at once.
Requirements section 7 already fixes the rules: a duplicate is a row whose
date, amount, category and description all match, invalid rows block the whole
import, and imported rows get new IDs. This record covers the choices left
open: how large a file may be, how backups are kept, and how the command line
asks for a write.

## Options considered

File size limit:

- 1 MiB: too tight for a long personal history.
- 5 MiB: about 50,000 rows or more, far beyond personal use.
- No limit: unsafe, especially for the web upload page added later.

Backups before an import:

- Keep every backup forever: the folder grows with every import.
- Copy the database before each applied import and keep the newest 5 import
  backups.
- No backup: breaks the rule to back up before any import.

Command line:

- Preview by default and write only with `--apply`.
- Write by default with a `--dry-run` flag: a forgotten flag changes data.
- Web only: leaves nothing to run from the terminal in this step.

## Decision

- The size limit is 5 MiB. At most 5 MiB plus one byte is ever read, so a huge
  file is never loaded into memory. The check lives in one function that the
  web upload can reuse.
- Before an applied import, an existing database is copied with SQLite's own
  backup to `<db name>.pre-import-NNNN.bak`. The number only goes up and is
  never reused. Only files matching exactly this pattern are pruned, keeping
  the newest 5. Migration backups are never touched. No backup is made when the
  database does not exist yet, or when there is nothing to import.
- `pennytrack import-csv FILE` previews. `--apply` saves. `--include-duplicates`
  also imports duplicates. A preview never creates the database file.
- Rows are saved with a new repository method, `add_many`, in one transaction
  (SQLite) or one write (JSON). Either every row is stored or none is.
- Duplicates compare date and amount exactly, and category and description
  after trimming, collapsing runs of spaces and ignoring case. Rows are
  compared with the stored expenses and with earlier rows of the same file.
- The export protects spreadsheet users by putting an apostrophe before text
  that starts with `=`, `+`, `-` or `@`. Import removes exactly that
  apostrophe, so an exported file imports back unchanged.

## Consequences

- `ExpenseRepository` gains `add_many`, implemented by the in-memory fake, JSON
  and SQLite and covered by the shared contract tests.
- Text that really starts with an apostrophe followed by `=`, `+`, `-` or `@`
  loses that apostrophe on import. This is rare and is listed as a known
  limitation.
- Import backups accumulate up to 5 per database. Older ones are listed and
  removed in the command output.
- Files that are not UTF-8 are refused with a hint to save as "CSV UTF-8".
