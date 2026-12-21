# Changelog

All notable user-visible changes to PennyTrack are listed here. The format is
based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions
follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [3.1.0] - 2026-12-22

### Added

- A download for Macs with Apple silicon: a zip file on GitHub's releases
  page holding PennyTrack.app, with a `.sha256` checksum file next to it.
  Unzip it, move PennyTrack to Applications and open it; no Terminal,
  Python or Xcode is needed. The user guide's new "Getting PennyTrack" part
  covers downloading, checking the download, the first open (with pictures
  of each message macOS shows), updating and removing PennyTrack and its
  data (ADR 0032).
- `scripts/package_release.zsh` makes the release download from a built
  app and checks it first (ADR 0032).
- The app carries the licences of Python, Briefcase and every package
  inside it, in `THIRD-PARTY-NOTICES.md`.
- `LICENSE`: PennyTrack is under the MIT licence (ADR 0030).
- Issue forms for bug reports and ideas, a contributing guide for the
  public repository (ADR 0031), and private reporting of security problems
  (SECURITY.md).

### Changed

- The README now starts with downloading and using the app; building from
  the source is under "For developers".
- The app no longer contains pip's command scripts, which held the path of
  the Mac that built it.
- Settings' "Report a problem" no longer calls the log safe to attach: it
  never holds expenses, but its folder paths show your Mac account name, so
  it says to replace the name before sharing the log in public.

## [3.0.0] - 2026-12-21

### Added

- PennyTrack.app, a real Mac app: PennyTrack in its own window, opened from
  the Dock or Applications, with the Harbour coin icon and a Mac menu bar
  (About, Settings with Cmd+,, Edit, Reload, full screen, Minimize, Zoom,
  Close, and Help with Reporting a Problem and Show Log File in Finder). The
  window remembers its size and position, follows the Mac's light or dark
  appearance, and opens links to websites in your browser. Closing the window
  or Cmd+Q quits cleanly. Opening it again while it runs brings its window to
  the front (ADR 0024, ADR 0026).
- The app carries its own Python 3.12 and every package it needs at exact
  versions, so it does not need the project's `.venv`. It is built on your
  own Mac with Briefcase, for Apple silicon, signed ad hoc (ADR 0025,
  ADR 0028). `scripts/build_app.zsh` builds and checks it, and
  `scripts/install_app.zsh` installs it in `/Applications`, asking before it
  replaces an installed copy and keeping that copy until the new one is in
  place; neither touches your data, log or window position.
  `docs/installing.md` covers updating and removing the app (ADR 0029).
- A welcome page on first use that says where your data lives, and a Your
  data page with "Show in Finder" for the data folder, the database and the
  log file. Settings in the app also shows the backup rules, the version and
  how to report a problem.
- CSV export saves where you choose with the Mac's save dialog, and CSV
  import uses the Mac's open dialog.
- Importing PennyTrack 1.0 data (`expenses.json`) from inside the app, with a
  preview, a backup first and a check that every expense arrived, using the
  same migration as `pennytrack migrate-json`.
- Backups: an automatic backup once a day when the app opens (the newest 10
  kept), "Back up now" (never deleted), a list of every backup, and restore
  with checks, a confirmation page and a safety backup first, which can be
  restored to undo it. A failed automatic backup is shown on the dashboard.
- A log file, `~/Library/Logs/PennyTrack/pennytrack.log`, with events and
  errors only, never expense data. In the app, the "Something went wrong"
  page points to it, and the log records the kind of error and where it
  happened, without its message.
- Clear alerts when the app cannot start, is already running or stops
  because of an error, saying whether your data was changed, with a button
  to show the log file.

### Changed

- Only one PennyTrack can use a database at a time. The app, the menu,
  `pennytrack serve`, `pennytrack migrate-json` and
  `pennytrack import-csv --apply` take a lock on the database
  (`pennytrack.db.lock` beside it); a second one stops with "PennyTrack is
  already using ... Quit it first, then try again." and changes nothing. In
  2.0 the menu and the web app could run on one database at the same time.
  An import preview takes no lock. On Windows there is no lock (ADR 0026).
- The user guide is now written for everyday use of the app, with no
  Terminal commands; building the app, the terminal menu, browser mode and
  the commands are in its "For developers" part.

### Fixed

- A backup no longer waits for ever while another program, such as a
  database browser, holds a lock on the database: after 5 seconds it stops,
  says the database is busy and leaves nothing behind. This covers the
  backups before a CSV import and before a database upgrade too. A restore
  in the app is refused, with nothing changed, instead of treating the busy
  database as damaged and replacing the file.
- `pennytrack serve` stops cleanly on Ctrl+C: a request that is still
  running gets its answer first, and pressing Ctrl+C again while it stops no
  longer ends it with a traceback.

### Security

- Only the Mac app's own window can use its local server: a secret made at
  each launch, kept only in memory, is needed for every request, so other
  programs on the Mac and web pages get "Not this window". The server uses a
  new free port at each launch. `pennytrack serve` is unchanged (ADR 0026).

## [2.0.0] - 2026-12-19

### Added

- `pennytrack migrate-json` copies 1.0 JSON data into the SQLite database,
  keeping a backup and leaving the JSON file unchanged.
- A local web app, started with `pennytrack serve`, at
  http://127.0.0.1:8765/. Only your computer can reach it, and there is no
  login. It only answers requests sent to 127.0.0.1 or localhost, so other
  websites cannot read it through DNS rebinding, and its pages carry a strict
  Content Security Policy. Forms and the API need a CSRF token, so other
  websites cannot make changes through your browser. `--db-file` chooses the
  database and `--port` the port. Two web apps can run side by side on
  different ports. The pages are a dashboard with charts, expenses (search,
  filter, sort, add, edit and delete), budgets with alerts, reports, CSV
  import with a preview, CSV export, categories, and settings with a currency
  symbol for display.
- Plain messages when the database is damaged, busy, read-only or missing.
  The menu and `pennytrack serve` check the database for damage when they
  start, and a database that disappears while PennyTrack runs is reported,
  never replaced by an empty one.
- A JSON API under `/api/` that offers what the pages do. See
  [docs/api.md](docs/api.md).
- `pennytrack import-csv FILE` previews a CSV import. `--apply` saves it,
  making a backup of the database first if it already exists. The newest 5
  import backups are kept, and an import that fails leaves no backup behind.
  Like the menu, it stops if 1.0 data has not been migrated yet.
- The `pennytrack` command. After `python -m pip install -e .`, `pennytrack`,
  `pennytrack serve`, `pennytrack migrate-json` and `pennytrack import-csv`
  all work. `python -m pennytrack` still works too. The commands name their
  database with `--db-file`, and they refuse `--data-file`, which is for the
  menu only, instead of using the default database.

### Changed

- The menu now stores data in a SQLite database
  (`~/.pennytrack/pennytrack.db`). `--data-file` names a database, not a JSON
  file. If you have 1.0 data, run `pennytrack migrate-json` once.
- The menu's category list also shows the custom categories added on the web
  app's Categories page, the same list the web app uses.
- Categories and descriptions that you type or import can no longer contain
  control characters such as tabs, line breaks or NUL. Existing data and 1.0
  data being migrated are read as before.

### Known limitations

See [docs/known_limitations.md](docs/known_limitations.md). In particular, the
web app has no login, so anyone using your computer account can open it while
it runs; the database, its backup copies and CSV exports are not encrypted;
and PennyTrack makes no scheduled backups.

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

[Unreleased]: https://github.com/Kingsley-Htut/Pennytrack/compare/v3.1.0...HEAD
[3.1.0]: https://github.com/Kingsley-Htut/Pennytrack/compare/v3.0.0...v3.1.0
[3.0.0]: https://github.com/Kingsley-Htut/Pennytrack/compare/v2.0.0...v3.0.0
[2.0.0]: https://github.com/Kingsley-Htut/Pennytrack/compare/v1.0.0...v2.0.0
[1.0.0]: https://github.com/Kingsley-Htut/Pennytrack/releases/tag/v1.0.0
