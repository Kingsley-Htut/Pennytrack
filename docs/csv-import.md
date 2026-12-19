# Importing a CSV file

PennyTrack can add many expenses at once from a CSV file. The import checks
the whole file first and shows you what it would do. It saves nothing unless
you add `--apply`.

The web app's Import / Export page does the same with the same rules: choose
the file, press **Preview import**, then press the button for the import you
want. This page describes the command and the file format.

## Commands

Preview (changes nothing, creates no files):

    python3 -m pennytrack import-csv my-expenses.csv

Save the import:

    python3 -m pennytrack import-csv my-expenses.csv --apply

Also import rows that are duplicates:

    python3 -m pennytrack import-csv my-expenses.csv --apply --include-duplicates

By default the database is `~/.pennytrack/pennytrack.db`. Use `--db-file PATH`
after `import-csv` to choose another one. (`--data-file` is for the menu only;
the command refuses it.) If you still have 1.0 data and no database yet, the
command asks you to run `pennytrack migrate-json` first, so a new database
never hides your 1.0 expenses.

## File format

The first row must name the columns `date`, `amount`, `category` and
`description`. Order and letter case do not matter. An `id` column, as written
by the export, is allowed and ignored: imported expenses always get new IDs.
Any other column is an error.

- `date`: `YYYY-MM-DD`, a real calendar date.
- `amount`: a plain number greater than zero with at most 2 decimal places, for
  example `12.10`. No currency symbols or thousands separators.
- `category` and `description`: not empty, and on one line: no tabs, line
  breaks or other control characters.

Example:

    date,amount,category,description
    2026-12-01,12.10,Food,Lunch
    2026-12-02,5.00,Transport,Bus

The file must be UTF-8 text. In Excel, save it as "CSV UTF-8". Files over
5 MiB are refused.

## Errors

If any row is invalid, nothing is imported. The preview lists each bad row by
number, with every problem found in it. Row 1 is the header, so the first
expense is row 2. Fix the file and run the preview again.

## Duplicates

A row is a duplicate when its date and amount match and its category and
description match after trimming, collapsing spaces and ignoring case. Rows are
compared with the expenses already stored and with earlier rows of the same
file. Duplicates are listed in the preview and skipped unless you add
`--include-duplicates`.

## Backups

Before a saved import, an existing database is copied to
`pennytrack.db.pre-import-0001.bak` (the number goes up each time). The newest
5 import backups are kept: older ones are removed only after the import has
been saved. If the import fails, for example because the database is locked,
its copy is removed again and the older backups stay as they were. If the
database does not exist yet, there is nothing to back up. Backup files are
never committed to git.

## Known limitations

- Only 2-decimal amounts are supported.
- Text that starts with an apostrophe followed by `=`, `+`, `-` or `@` loses
  that apostrophe on import, because the export adds one in front of such text.
- An uploaded file is kept in memory for the preview, for at most one hour,
  and is forgotten when the web app stops (ADR 0017).
