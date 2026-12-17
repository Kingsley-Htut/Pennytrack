# Known limitations (v1.0)

These are deliberate trade-offs or gaps in PennyTrack v1.0. Each is either
documented in an architecture decision record (ADR) or covered by a test.

## Data and storage

- **Unencrypted.** Expenses are stored as readable JSON in
  `~/.pennytrack/expenses.json`. Anyone with access to your account can read
  them. There is no encryption and no automatic backup; copy the file yourself.
- **No file locking.** Running two PennyTrack processes on the same file at
  once can lose updates (see ADR 0002).
- **Whole-file rewrite.** Every change rewrites the entire file. This is fine
  for thousands of records but not for very large data sets.
- **Strict loading.** One bad record makes the whole file unreadable until it
  is repaired by hand. PennyTrack refuses to start rather than risk
  overwriting data it could not read.
- **Interruptions are safe, not resumable.** Ctrl+C during a save or export
  leaves the previous file intact. Ctrl+C in the middle of a form discards
  that form.

## Money and dates

- **One currency, two decimal places.** No conversion, and no currencies with
  other minor units (see ADR 0003). The 2.0 web pages show one currency symbol
  for display only (ADR 0018).
- **Amounts range from 0.01 to 999,999,999.99.** Averages are rounded half-up
  to two decimal places; totals are exact.
- **No future-date or past-date limit** beyond being a valid calendar date.

## Identifiers and categories

- **The newest ID can be reused.** IDs are "highest existing number + 1", so
  deleting the most recent expense frees its ID. Deleting an older one does
  not.
- **Categories are free text.** A category exists while an expense uses it.
  The CLI maps typed names to an existing spelling ignoring case, but data
  written by other tools can hold "food" and "Food" separately. Reports group
  them together.
- **Searching and filtering differ on purpose.** Search matches part of the ID,
  description or category. The category filter needs the whole name, ignoring
  case.

## Interface

- **The menu is interactive only.** There are no command-line flags for
  adding, listing or exporting expenses. Scripts can use the web app's JSON
  API instead (see `docs/api.md`). Besides the menu, the commands are
  `migrate-json`, `import-csv` and `serve`.
- **The web app has no login.** It listens only on 127.0.0.1, so other
  computers cannot reach it, but anyone using your computer account can open
  it while it runs (ADR 0019).
- **No undo.** Deleting asks for confirmation, but a confirmed delete cannot
  be reversed.
- **Plain text output.** The console is not assumed to display non-ASCII text;
  characters it cannot show are replaced rather than crashing the program.

## CSV export

- **Text can change on export.** Category or description text starting with
  `=`, `+`, `-` or `@` gets a leading apostrophe so spreadsheets do not run it
  as a formula. Such files do not round-trip exactly (see ADR 0004).
- **No CSV import.**
- **Open files on Windows.** If Excel has the target file open, the export
  fails with an error and the old file is kept.
- **Small race.** Another process could create the target file between the
  "already exists?" check and the final swap. This is acceptable for a
  single-user tool.
- **Exports are unencrypted** and contain your real data. `.gitignore`
  excludes `*.csv`, but looking after the files is up to you.
