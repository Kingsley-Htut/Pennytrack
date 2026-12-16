# Changelog

All notable user-visible changes to PennyTrack are listed here. The format is
based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions
follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- `pennytrack migrate-json` copies 1.0 JSON data into the SQLite database,
  keeping a backup and leaving the JSON file unchanged.

### Changed

- The menu now stores data in a SQLite database
  (`~/.pennytrack/pennytrack.db`). `--data-file` names a database, not a JSON
  file. If you have 1.0 data, run `pennytrack migrate-json` once.

## [1.0.0] - 2026-12-14

First release.

### Added

- Add, view (all or by ID), edit and delete expenses. Deleting asks for
  confirmation.
- Default categories plus your own. A typed category name is matched to an
  existing one ignoring case.
- Search by ID, description or category, filter by date range, category and
  minimum or maximum amount, and sort by date or amount in either direction.
- Reports: count, total, average, smallest and largest amount, with totals by
  category and by month, optionally for a date range.
- CSV export of all expenses or a date range, with stable columns, a byte
  order mark so Excel reads accented text, protection against spreadsheet
  formulas, and confirmation before overwriting a file.
- Local JSON storage in `~/.pennytrack/expenses.json`, with `--data-file` to
  choose another file and `--version` to show the version.
- Exact money handling with `Decimal`. Amounts run from 0.01 to 999,999,999.99.
- Safe saving: data is written to a temporary file and swapped in, so a failure
  or Ctrl+C never leaves a half-written file. A corrupt data file is reported
  and never overwritten.

### Known limitations

See [docs/known_limitations.md](docs/known_limitations.md). In particular,
data and exports are unencrypted, there is no file locking, and the interface
cannot be scripted.

[Unreleased]: https://github.com/Kingsley-Htut/Pennytrack/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/Kingsley-Htut/Pennytrack/releases/tag/v1.0.0
