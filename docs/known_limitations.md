# Known limitations

These are the deliberate trade-offs and known gaps in PennyTrack: the Mac
app, its download, and the 2.0 web app and terminal menu it builds on. Most are explained in an architecture decision record (ADR, see
[decisions/README.md](decisions/README.md)) or pinned down by a test.

## Scope

- **One person on one computer.** There are no accounts, no login, no sync
  between computers and no mobile app (requirements-v2, section 2).
- **No login.** PennyTrack listens only on 127.0.0.1, so other computers
  cannot reach it, but anyone using your computer account can open the app,
  or `pennytrack serve` while it runs (ADR 0019).
- **Alerts appear only on PennyTrack's pages.** There are no emails or
  notifications.
- **No recurring expenses, bank imports, receipt scanning or predictions.**
- **Apple silicon only.** The download runs on Macs with Apple silicon (M1
  or newer). Macs with an Intel processor are not supported (ADR 0025,
  ADR 0032). PennyTrack has been tested on macOS 26 only.
- **Not notarised.** PennyTrack is signed ad hoc, without a paid Apple
  developer membership, so macOS cannot check it. The first time it opens,
  macOS stops it, and an administrator of the Mac allows it once in
  System Settings > Privacy & Security (the
  [user guide](user_guide.md#opening-it-the-first-time) shows each step).
  A new version may need allowing again.
- **Updates are by hand.** There is no automatic update and no update
  check: download each new version from the releases page and replace the
  app. Building from the source is updated by updating `main`, then building
  and installing again (docs/installing.md); only one previous copy of the
  built app is kept, in the project's `build/` folder (ADR 0029).
- **The download is large for what it does.** The zip is about 33 MB and the
  app about 115 MB, because it carries its own Python, including code for
  Intel Macs that is never used (ADR 0032).

## The Mac app

- **Checked by hand on one Mac.** The real window, menus, dialogs, Dock and
  VoiceOver are checked with the manual app checklist
  ([manual-app-checklist.md](manual-app-checklist.md)) on macOS 26.3.1. CI
  runs on Linux without the window toolkit, so the tests that need it run
  only on the Mac (ADR 0027).
- **Some pages are app only.** Backups and the 1.0 import exist only in the
  app; browser mode keeps the 2.0 way (copy the database yourself, and
  `pennytrack migrate-json`).
- **No undo for a delete or a restore,** except by restoring a backup. A
  restore makes a safety backup first, so it can itself be undone that way.
- **A restore replaces everything.** There is no way to bring back only some
  expenses from a backup.
- **A force quit leaves the lock behind.** The next launch takes it over and
  notes it in the log; nothing needs to be done.
- **One copy at a time, through macOS.** In development
  (`python -m pennytrack.desktop`), deleting the data folder while one copy
  runs lets a second copy start on a new, empty database. The installed app
  does not have this problem, because macOS opens only one copy of it.

## Data and storage

- **Not encrypted.** The database, its backup copies and CSV exports are
  ordinary files. Anyone who can read your user folder can read them.
  PennyTrack does not set special file permissions.
- **Backups stay on the same disk.** The Mac app backs up the database once
  a day when it opens (the newest 10 automatic backups are kept), when you
  press "Back up now" (never deleted) and before every restore (the newest
  10). They are in `~/.pennytrack/backups`, on the same disk as the data, so
  copy one elsewhere now and then. The automatic backup is made only when
  the app opens, so an app left open for days makes one only on the day it
  opened. The terminal menu and `pennytrack serve` make no regular backups;
  they copy the database only before an upgrade and before each import (the
  newest 5 import copies are kept). The user guide lists every backup file.
- **Manual backups are never deleted.** "Back up now" backups add up until
  you delete old ones yourself in Finder.
- **One PennyTrack per database.** The menu, `pennytrack serve`,
  `migrate-json` and `import-csv --apply` take a lock on the database, so
  only one of them uses it at a time; a second one stops and says which one
  is running (ADR 0026). Two databases can still be used side by side. The
  lock needs macOS or Linux: on Windows the commands run without it, as in
  2.0, and can use one database at the same time.
- **The same file sent twice at the same moment.** If a script sends one file to
  `POST /api/import` twice at once, both may be imported, because neither sees
  the other's expenses yet. Sent one after the other, the second finds only
  duplicates. The Import page is safe: each preview can be imported once.
- **Waiting for the database.** If another program, such as a database
  browser, is writing to the database, PennyTrack waits up to 5 seconds,
  then says the database is busy and changes nothing (ADR 0023).
- **The lock file stays.** `pennytrack.db.lock` stays next to the database
  after PennyTrack stops. It is empty then, and it is reused next time.
  Deleting it while no PennyTrack runs is harmless.
- **A damaged database is not repaired.** PennyTrack checks the database
  when it starts and stops with a plain message if it is damaged. It never
  overwrites it. Put a backup copy in its place.
- **A database from a newer PennyTrack is refused** and left unchanged.
- **Designed for thousands of expenses, not millions.** There are no
  performance tests.

## Money and dates

- **One currency, two decimal places.** No currency conversion, and no
  currencies with a different number of decimal places (ADR 0003). The
  currency symbol, at most 5 characters, is for display on the pages only;
  CSV files, the JSON API and the menu show plain numbers (ADR 0018).
- **Amounts range from 0.01 to 999,999,999.99.** Averages are rounded half-up
  to two decimal places; totals are exact.
- **No limit on dates** beyond being a real calendar date. "Today" and "this
  month" come from your computer's clock.

## Budgets

- **Monthly only.** There are no weekly or yearly budgets.
- **No rollover.** Money left in one month is not added to the next, and
  overspending is not carried over either.
- **A change applies from its month onward.** Earlier months keep the amount
  they had. The overall budget is separate from the category budgets: it is
  not their sum.
- **Fixed alert levels.** Approaching starts at 80% and Exceeded is above
  100%. The levels cannot be changed.

## Identifiers and categories

- **The newest ID can be reused.** A new ID is "highest existing number + 1",
  so deleting the most recent expense frees its ID. Deleting an older one does
  not.
- **Custom categories cannot be renamed or removed.** Add them on the
  Categories page. A new name typed in the menu is saved only with that
  expense, and the web app's expense form offers only listed categories.
- **Categories match ignoring capital letters.** "food" and "Food" are
  counted together in reports and budgets, but data written by other tools
  can store both spellings.
- **Searching and filtering differ on purpose.** Search matches part of the ID,
  description or category. The category filter needs the whole name, ignoring
  case.

## The web app

- **Tested by hand in Safari 26.3 and Chrome 159 on macOS** (the manual UI
  checklist, run on 2026-12-19). Other browsers and Windows are not tested.
  The automated tests do not drive a browser (ADR 0020).
- **Light and dark follow your computer's setting.** There is no switch on
  the pages.
- **Restarting PennyTrack expires open forms.** A form opened before a
  restart asks you to reload the page. Previews of CSV imports are forgotten
  too (ADR 0013, ADR 0017).
- **Limits on import previews.** An uploaded file may be at most 5 MiB. A
  preview is kept for one hour, and only the newest 5 are kept. Previews are
  kept in memory, never on disk (ADR 0017).
- **Charts show a limited amount.** Spending over time covers at most 24
  months. The category chart shows the largest categories and adds the rest
  together as "other categories". The table under each chart has every
  figure.
- **No undo.** Deleting asks for confirmation, but a confirmed delete cannot
  be reversed.
- **Browser mode keeps the 2.0 protection only.** `pennytrack serve` refuses
  other websites, but another program on your Mac can still read and change
  your data through it while it runs. Only the Mac app adds the launch
  secret that refuses other programs (ADR 0026).

## The terminal menu

- **Interactive only.** There are no command-line options for adding, listing
  or exporting expenses. Scripts can use the JSON API instead
  ([api.md](api.md)). Besides the menu, the commands are `migrate-json`,
  `import-csv` and `serve`.
- **No cancel inside a form.** Ctrl+C in the middle of a form discards it and
  quits, because nothing is saved until the form is complete.
- **Plain text output.** Characters the console cannot show are printed as
  `?` on screen only; stored data is not changed.

## CSV import and export

- **All or nothing.** If any row of an import is invalid, nothing is
  imported. Fix the file and try again ([csv-import.md](csv-import.md)).
- **Text can change on export.** Category or description text starting with
  `=`, `+`, `-` or `@` gets a leading apostrophe so spreadsheets do not run it
  as a formula. On import, such an apostrophe is removed again, so text that
  really started with an apostrophe followed by one of those characters loses
  it (ADR 0004).
- **Open files on Windows.** If Excel has the target file open, a menu export
  fails with an error and the old file is kept.
- **Small race.** Another program could create the export file between the
  "already exists?" check and the final swap. This is acceptable for a
  single-user tool.

## Moving from 1.0

- **`migrate-json` runs once, into a new or empty database.** It copies the
  JSON file first and never changes it. Expenses added to the JSON file
  afterwards are not copied (ADR 0009).
- **The Mac app's 1.0 import follows the same rule.** It only imports into
  a database with no expenses. Add expenses first, and a 1.0 file can no
  longer be imported into that database; the page says so and offers no
  button. In browser mode there is no 1.0 import page: use
  `pennytrack migrate-json`.
