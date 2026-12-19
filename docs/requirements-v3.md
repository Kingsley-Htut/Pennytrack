# PennyTrack 3.0 Requirements

**Status:** Accepted
**Confirmed with the project owner:** 2026-12-19
**Release:** v3.0.0 (GitHub milestone v3.0.0, issue #69)
**Builds on:** [requirements-v2.md](requirements-v2.md). That document remains
the record of 2.0 and still applies, except where this document says otherwise.
[requirements.md](requirements.md) remains the record of 1.0.

This document describes what 3.0 will do. Until the v3.0.0 release, parts of it
are not built yet; the [changelog](../CHANGELOG.md) says what is.

## 1. Purpose

PennyTrack 3.0 turns the 2.0 local web app into a real Mac app for the owner's
own Mac. PennyTrack.app lives in the Applications folder and the Dock. Opening
it shows PennyTrack in its own native window, with a Dock icon and a Mac menu
bar. Closing or quitting it shuts everything down cleanly. Everyday use needs
no Terminal, no browser address and no commands.

The 2.0 Flask app, services, SQLite repository, templates and tests are kept and
reused. 3.0 adds a desktop layer on top of them, plus in-app versions of the
tasks that needed the terminal in 2.0.

## 2. Users and context

One person tracking their own spending on their own Mac (Apple silicon, macOS
26). The app is built on that Mac and installed there. It is not distributed to
anyone else, not notarised and not sold in the App Store. There are no accounts,
no sign-in and no sync, as in 2.0.

## 3. Terms

- **The app:** PennyTrack.app, the Mac app.
- **Window:** the app's native window, which shows the 2.0 pages.
- **Local server:** the 2.0 web app, started by the app on 127.0.0.1 for the
  window to talk to (how is decided in ADR 0026).
- **Data folder:** `~/.pennytrack/`, holding the database `pennytrack.db` and the
  `backups/` folder.
- **Lock:** the marker that says a PennyTrack is using a database, so a second
  one does not open it at the same time (FR-26).
- **Backup kinds:** *automatic* (made at launch, FR-34), *manual* ("Back up
  now"), *safety* (made before a restore) and *import* (made before a CSV
  import, as in 2.0).
- **Bundle identifier:** the unique reverse-domain name macOS uses to tell apps
  apart and to file their preferences.

## 4. Functional requirements

### 4.1 Kept from 2.0

All 2.0 requirements (FR-01 to FR-23) stay. FR-01 to FR-22 are now delivered in
the app window, through the same pages and services. Changes:

| ID | 3.0 change |
|----|------------|
| FR-10 | CSV export uses a save dialog in the window (FR-33). The format is unchanged. |
| FR-12 | The 1.0 migration can also be run inside the app (FR-32). `pennytrack migrate-json` stays. |
| FR-20 | CSV import uses a file picker in the window (FR-33). The rules are unchanged. |
| FR-21 | Settings also shows desktop information (FR-37). |
| FR-23 | The 1.0 menu and `pennytrack serve` stay as terminal commands, but now share the app's lock (FR-39). |

### 4.2 New in 3.0

#### FR-24 The Mac app

*Story:* As a user, I open PennyTrack like any other Mac app.

- The app is called **PennyTrack** (`PennyTrack.app`). The first menu in the
  menu bar is "PennyTrack".
- The bundle identifier is `io.github.kingsley-htut.pennytrack`. It never
  changes, because macOS files the app's preferences under it.
- It is installed in `/Applications` and can be kept in the Dock. It has its
  own app icon (design agreed in docs/ui-design.md).
- It shows PennyTrack in a native window, not a browser tab. No Terminal window
  opens and no browser address is shown.
- It contains its own Python, so it does not depend on `.venv` or Anaconda
  (NFR-16).

#### FR-25 Starting the app

- Opening the app takes the lock (FR-26), checks the data folder (FR-31),
  makes the automatic backup if one is due (FR-34), starts the local server on
  127.0.0.1 and then shows the window on the app's own address.
- While starting, the app shows that it is loading. It never shows an empty or
  broken page.
- If starting fails (for example, a damaged database or a data folder that
  cannot be created), the app shows an error window that says what went wrong
  and what to do, writes the details to the log (FR-36), releases anything it
  took and quits.

#### FR-26 One running copy

*Story:* As a user, I can never end up with two PennyTracks changing the same
data.

- Only one PennyTrack uses a database at a time. The lock is shared by the app,
  the 1.0 menu and `pennytrack serve` (FR-39).
- Opening the app while it is already running brings the open window to the
  front. Nothing new is started.
- If the running copy cannot be reached (for example, it has stopped
  responding), the second launch shows "PennyTrack is already running" with
  what to do, and quits. It never starts a second server on the same database.
- A lock left behind by a crash or a force quit is recognised as stale and
  taken over safely, so the app still opens.

#### FR-27 Window size and position

- On first launch the window is 1200 by 800 points and centred on the main
  display.
- The minimum size is 800 by 600 points.
- Size, position and zoomed state are remembered between launches.
- If the remembered position is no longer on any display (for example, an
  external display was unplugged), the window is centred on the main display.

#### FR-28 Closing and quitting

- Closing the window (Cmd+W or the close button) quits the app, the same as
  Cmd+Q or "Quit PennyTrack".
- Quitting stops the local server and releases the database and the lock. This
  also happens after an error.
- There is no "Are you sure?" question, because every change is saved as soon
  as it is made. A form that is filled in but not yet saved is lost (listed in
  known limitations).

#### FR-29 Menu bar

The app has a standard Mac menu bar:

- **PennyTrack:** About PennyTrack, Settings... (Cmd+,), Quit PennyTrack
  (Cmd+Q).
- **Edit:** Undo, Redo, Cut, Copy, Paste and Select All with their usual
  shortcuts, so they work in every text field.
- **View:** Reload (Cmd+R).
- **Window:** Close (Cmd+W) and Minimize (Cmd+M).
- **Help:** opens the in-app help for reporting a problem (FR-37).

#### FR-30 Links to other sites

- Links to websites outside PennyTrack open in the default browser, never
  inside the app window.

#### FR-31 First run and the data folder

*Story:* As a new user, I learn where my data lives without reading any docs.

- If `~/.pennytrack/` does not exist, the app creates it.
- On first run the app shows a welcome screen that explains where data lives
  and that it stays on this Mac.
- If the folder holds 1.0 data (`expenses.json`) and no database, the app does
  not stop with a terminal message as 2.0 does. It explains the situation and
  offers the in-app 1.0 import (FR-32).
- A data folder page shows the data folder, the database and the log file, each
  with "Show in Finder".

#### FR-32 Importing 1.0 data in the app

- I choose an `expenses.json` file with a file picker.
- A preview shows the number of expenses and the total before anything is
  saved.
- A backup is made before importing. The JSON file is never changed.
- The import uses the existing migration service (FR-12), so the rules are the
  same as `pennytrack migrate-json`.
- Afterwards a verification report shows what was imported.

#### FR-33 CSV files in the window

- CSV import opens a file picker, then follows the 2.0 preview and import flow
  (FR-20) unchanged.
- CSV export opens a save dialog and writes the file where I choose (FR-10).

#### FR-34 Backups

*Story:* As a user, I always have a recent copy of my data, without having to
remember to make one.

- **Automatic:** at launch, if the last automatic backup was made on an earlier
  day (the Mac's local date), or there is none, one is made. None is made when
  there is no database yet. The newest 10 automatic backups are kept.
- **Manual:** "Back up now" makes a backup at any time. Manual backups are never
  deleted automatically.
- **Safety:** a restore always makes one first (FR-35). The newest 10 are kept.
- **Import:** unchanged from 2.0: made before a CSV import, next to the
  database, newest 5 kept.
- Automatic, manual and safety backups are stored in `~/.pennytrack/backups/`.
- Every backup is made with SQLite's backup API, never as a plain file copy of a
  database in use, and is checked after it is written.
- If the automatic backup fails, the app still opens, logs the problem and
  shows a warning that says so.
- The backups page lists every backup, of all four kinds, with its kind, date
  and size, newest first.

#### FR-35 Restore

- I can restore from the backups list, or from a backup file I choose (for
  example, one copied from Time Machine). Both get the same checks.
- Before anything changes, the backup is checked: `PRAGMA integrity_check`
  passes, its schema version is not newer than this app supports, and the
  expected tables are present. A backup that fails a check is refused with the
  reason, and nothing changes.
- A confirmation window shows the backup's date, number of expenses and total,
  and says that a safety backup of the current data is made first.
- The current database is backed up first (a safety backup). Then it is
  replaced in a way that never leaves a half-written database.
- A backup with an older schema is upgraded by the existing migrations after it
  is restored (FR-11), with their usual backup first.
- Afterwards the app shows the new number of expenses and total. To undo a
  restore, restore the safety backup.

#### FR-36 Logs and error windows

- The app writes a log to `~/Library/Logs/PennyTrack/pennytrack.log`. It rotates
  at 1 MB and keeps 5 files.
- The log records events and errors only. It never contains expense amounts,
  descriptions or categories.
- No message depends on a terminal being present. Every error the user needs to
  know about is shown in the app, in plain words, with what to do next.
- "Show log file in Finder" is available from the app (FR-31, FR-37).

#### FR-37 Settings and About

- About PennyTrack shows the version.
- Settings shows, as well as the 2.0 settings: the version, the data folder,
  the database, the log file and the backup rules (FR-34).
- The app explains how to report a problem: what to include and where the log
  file is.

#### FR-38 Installing, updating and removing the app

- A block builds the app and installs it into `/Applications`. When replacing
  an installed copy, the old copy is kept until the new one is in place.
- Adding the app to the Dock is offered, not forced.
- The documentation explains updating and removing the app. Neither touches
  the data folder.

#### FR-39 Terminal commands in 3.0

- `pennytrack` (the 1.0 menu), `pennytrack serve`, `pennytrack migrate-json` and
  `pennytrack import-csv` stay, run from `.venv`, for development and as a
  fallback. They behave as in 2.0, except for the lock below.
- The app does not contain these commands.
- The menu and `serve` take the same lock as the app (FR-26), and so do
  `migrate-json` and `import-csv --apply`, because they change the database
  too (added in Step 10). An import preview only reads and takes no lock.
  While one of them is using a database, the others refuse to open it and
  say why. This changes 2.0, where the menu and `serve` could run at the
  same time on one database. It prevents a restore from replacing a database
  that another PennyTrack has open.

## 5. Backup and restore rules

| Kind | Made when | Where | Kept |
|------|-----------|-------|------|
| Automatic | At launch, if none was made on the current local date | `~/.pennytrack/backups/` | Newest 10 |
| Manual | "Back up now" | `~/.pennytrack/backups/` | All, until I delete them in Finder |
| Safety | Before every restore | `~/.pennytrack/backups/` | Newest 10 |
| Import | Before a CSV import is saved (2.0) | Next to the database | Newest 5 |

- Pruning only ever removes backups of the same kind, and only after a new
  backup of that kind has been written and checked.
- A backup that cannot be written or checked is removed and reported. It never
  counts towards the number kept.
- A restore never starts without a checked safety backup.
- File names (set in Step 11): `pennytrack-<kind>-<YYYYMMDD-HHMMSS±HHMM>.db`,
  in local time with its offset from UTC, for example
  `pennytrack-automatic-20261220-093000+1100.db`.

## 6. Non-functional requirements

### 6.1 Kept from 2.0

NFR-01 to NFR-14 still apply. Notes for 3.0:

| ID | 3.0 note |
|----|----------|
| NFR-02 | The local server still binds to 127.0.0.1 only. Which port it uses is decided in ADR 0026. |
| NFR-06 | The layout also works at the window's minimum size (FR-27). |
| NFR-08 | Also covers a stale lock, a port already in use, a full disk, and sleep and wake. |
| NFR-09 | The desktop shell sits above the local server, which sits above the web layer (section 6.2, NFR-19). |
| NFR-12 | Library code still supports Python 3.11 or newer, tested in CI on 3.11 and 3.13. The app is built for the owner's Mac; the Python inside it is decided in ADR 0025. |

### 6.2 New in 3.0

| ID | Area | Requirement |
|----|------|-------------|
| NFR-15 | Local server protection | Other programs on the Mac, and web pages open in a browser, can reach localhost ports. The local server refuses requests that do not come from the app's own window (method in ADR 0026). The 2.0 Host check, CSRF protection and security headers stay on. |
| NFR-16 | Self-contained app | The app runs without `.venv`, Anaconda or a Terminal. It needs nothing installed with Homebrew, to build or to run. |
| NFR-17 | Signing | The app is signed only as macOS needs to run it on the owner's Mac (ad-hoc), as decided in ADR 0025. No paid Apple Developer membership, no notarisation. |
| NFR-18 | Clean shutdown | Closing, quitting and startup failures all stop the local server and release the database and the lock. |
| NFR-19 | Architecture | Layers only talk downward: desktop shell, local server, web layer, services, repository. The desktop shell holds no business rules. GUI libraries are imported only inside the desktop package, so all other code and its tests run without them. |
| NFR-20 | Mac conventions | Standard shortcuts (FR-29), a standard About item, a minimum window size, remembered size and position, and confirmation before every destructive action (delete, restore). |
| NFR-21 | Log privacy | The log never contains expense data (FR-36). |
| NFR-22 | Testability | The desktop shell takes its window, server, clock and paths as parameters, so it can be tested with fakes. What cannot be automated is on a manual checklist run on the owner's Mac. |

## 7. Out of scope for 3.0

Distribution to other people, notarisation, the App Store, automatic updates,
Windows or Linux apps, iOS, iCloud or any sync, accounts or passwords,
encryption, a menu bar-only (status item) mode, a manual theme switch, currency
conversion, recurring expenses, bank imports, receipt OCR, notifications outside
the app, and a rewrite of the UI in a JavaScript framework.

Also not in 3.0 (these can be added later by an explicit scope decision):
changing the backup rules from the app, deleting backups from the app (they can
be deleted in Finder), keeping the app running with its window closed, and
warning about unsaved forms when quitting.

## 8. Design decisions

| Decision | Where it is recorded | Status |
|----------|----------------------|--------|
| Native window toolkit | ADR 0024 | Decided (2026-12-20): pywebview |
| Packaging, the Python inside the app, ad-hoc signing, where the built app goes and how it is updated | ADR 0025 | Decided (2026-12-20): Briefcase, signed ad hoc |
| How the window talks to the app, the port, protection of the local server, the lock method, shutdown | ADR 0026 | Decided (2026-12-20): free port, launch secret, `flock` lock, one process |
| Testing and CI for desktop code | ADR 0027 | Decided (2026-12-20): fake window, Linux CI only, manual app checklist |
| Architecture diagram, menu bar map, screens and the app icon | docs/architecture.md and docs/ui-design.md (section 13) | Written (2026-12-20): Harbour coin icon |

## 9. Rules confirmed with the project owner (2026-12-19)

| Question | Decision |
|----------|----------|
| App name and bundle identifier | PennyTrack; `io.github.kingsley-htut.pennytrack`. |
| Second launch | Brings the open window to the front. If the running copy cannot be reached, says it is already running and quits. Never a second server. |
| Window | 1200 by 800, centred, on first launch; minimum 800 by 600; size, position and zoomed state remembered; re-centred if off-screen. |
| Closing and quitting | Closing the window quits the app. No confirmation, because changes are saved at once. |
| Automatic backups | At launch, at most once a day, newest 10 kept. Manual backups never deleted automatically. Safety backups newest 10. Import backups unchanged (newest 5). |
| Restore | From the list or a chosen file; integrity, schema version and table checks; confirmation with date, count and total; safety backup first; no half-written database. |
| Logs | `~/Library/Logs/PennyTrack/pennytrack.log`, 1 MB, 5 files, no expense data. |
| 1.0 menu and `pennytrack serve` | Kept as terminal commands from `.venv`, not in the app. They share the app's lock with `migrate-json` and `import-csv --apply`, so only one PennyTrack uses a database at a time. |
