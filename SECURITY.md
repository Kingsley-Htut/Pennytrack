# Security policy

## Scope

PennyTrack is a local, single-user expense tracker: a Mac app,
PennyTrack.app, and, for development, the same pages in a web browser
(`pennytrack serve`) and a terminal menu, all running on your own computer.
It never connects to the internet and has no accounts or login. Its security
is about three things: protecting the data files on your computer, keeping
other websites open in your browser away from PennyTrack, and, in the Mac
app, keeping other programs on your Mac away from its local server.

## Your data

- **One unencrypted database.** Expenses, categories, budgets and settings are
  stored in a SQLite database, by default `~/.pennytrack/pennytrack.db`.
  Anyone who can read that file can read your expenses. PennyTrack does not
  encrypt data and does not set special file permissions.
- **Backups, on the same disk.** The Mac app backs up the database once a
  day when it opens, when you press "Back up now", and before every restore,
  into `~/.pennytrack/backups`. Before PennyTrack upgrades the database's
  format, and before each import, it copies the database next to itself. A
  1.0 import, in the app or with `pennytrack migrate-json`, copies the JSON
  file before reading it and never changes the original. Backups use
  SQLite's backup API and are checked before they count, so a backup is
  never half written. They are as readable as the database, and they are on
  the same disk: copy one elsewhere to survive losing the disk. The user
  guide lists their names.
- **Restores check first.** A restore in the app refuses a backup that fails
  SQLite's integrity check, comes from a newer PennyTrack or lacks
  PennyTrack's tables, asks for confirmation, and makes a safety backup of the
  current data before it replaces anything.
- **Changes are all or nothing.** Every change that touches several rows is
  one SQLite transaction, so a failure leaves the database as it was. A CSV
  import with any invalid row imports nothing.
- **Safe queries.** Every value you enter reaches the database as a query
  parameter. No text you type is ever pasted into SQL.
- **Problems are reported, not hidden.** PennyTrack checks the database for
  damage when it starts. A damaged, read-only, busy or missing database gives
  a plain message and is never overwritten or replaced by an empty one
  (ADR 0023).
- **Unencrypted exports.** CSV exports are plain text. Treat them like the
  database.
- **Spreadsheet formula protection.** In CSV exports, text starting with `=`,
  `+`, `-`, `@`, tab or carriage return gets a leading apostrophe so
  spreadsheets treat it as text.
- **Exports cannot overwrite your data.** The menu writes only files ending in
  `.csv`, and replaces an existing file only after you confirm. In the Mac
  app, you choose where an export goes in the Mac's save dialog, which asks
  before replacing a file. In browser mode exports are downloads, and the web
  app never writes to a path the browser chooses.
- **Pages never name paths.** In the Mac app, files to import or restore are
  chosen in the Mac's open dialog and kept by the app; "Show in Finder"
  buttons send only a key that names one of PennyTrack's own files. A page cannot
  make PennyTrack read, write or show any other path.
- **The log holds no expense data.** The Mac app's log,
  `~/Library/Logs/PennyTrack/pennytrack.log`, records events and errors:
  for an unexpected error, its kind and where in the code it happened, never
  its message, which could hold what you typed. It never records amounts,
  descriptions or categories.
- **Imports stay in memory.** A CSV file uploaded to the web app is at most
  5 MiB and is never written to disk. Its preview is forgotten after one hour
  or when PennyTrack stops (ADR 0017).

## The local server

The Mac app shows PennyTrack's pages from a local server inside the app;
`pennytrack serve` runs the same server for a browser.

- The server listens on 127.0.0.1 only, so other computers cannot connect.
  The app picks a free port at each launch; `pennytrack serve` uses 8765
  unless told otherwise. There is no login: anyone using your computer
  account can open PennyTrack.
- Forms and the JSON API need a CSRF token, so other websites cannot make
  changes through your browser.
- The web app only answers requests sent to 127.0.0.1 or localhost. A request
  with any other name is refused before it reaches any page or the database,
  which stops other websites from reading your data through DNS rebinding
  (ADR 0021).
- Every response carries a strict Content Security Policy and other security
  headers (ADR 0022). The browser loads scripts, styles and images only from
  PennyTrack, sends forms only to PennyTrack, and never shows PennyTrack
  inside another website's page. The pages load nothing from other websites.
- Everything you type is escaped before it is shown on a page, so text such
  as `<script>` is displayed, never run.
- Each port has its own session cookie, named `pennytrack_<port>`. It holds
  only the CSRF token and any message for the next page, and it is signed with
  a key that changes every time the web app starts.
- An unexpected error shows only a general message on the page. In the Mac
  app its kind and place go to the log file; with `pennytrack serve` the
  details are written to its Terminal window.
- Other programs on your Mac can reach the port too, and send the right
  address. In browser mode (`pennytrack serve`) nothing stops them from
  reading or changing your data, as in 2.0.
- The 3.0 Mac app adds a secret made at each launch and kept only in memory
  (ADR 0026). Its window opens a one-time start address with the secret and
  gets a cookie that page scripts cannot read and other websites cannot
  send. Every request without that cookie, from another program or a web
  page, is refused with "Not this window" before it reaches any page or the
  database. A program that can read the app's memory, or that runs with your
  full rights, can still do anything you can.

## The download

- **Signed ad hoc, not notarised.** The app on the releases page is signed
  without an Apple developer identity, so macOS cannot tell who made it, and
  Apple has not scanned it. macOS asks an administrator to allow it the
  first time (ADR 0025, ADR 0032).
- **A checksum for every download.** Each release has a `.sha256` file next
  to the zip file. The user guide's "Checking the download" shows how to
  check it. It shows that the download is complete and matches what was
  published on the releases page, not who made it.
- **Made from a tagged commit.** `scripts/package_release.zsh` makes the zip
  file only from an app built from the release's tag with no uncommitted
  changes, and checks the app first: its signature, that every program in
  it is for Apple silicon, that it uses only macOS's own libraries and its
  own, and that it contains no paths from the builder's folders. Anyone can build the same version from
  the source instead (docs/installing.md).
- **No updates from the internet.** PennyTrack never checks for or downloads
  updates.

## Repository hygiene

Never commit live expense data, databases, backups, exports, credentials,
`.env` files, tokens, logs or build output. `.gitignore` excludes `*.db`,
`*.bak*`, `*.csv`, `.pennytrack/`, `exports/`, `.env`, `build/`, `dist/`,
`logs/` and `.briefcase/`. The only data in the repository is synthetic: the
sample file in `examples/`, the demo database script in `scripts/` and the
screenshots in `docs/images/`.

## Supported versions

Only the latest release, 3.1.0, is supported. Releases are listed on the
[releases page](https://github.com/Kingsley-Htut/Pennytrack/releases). Fixes
are made on `main` and go into the next release. Older versions are not
updated.

## Reporting a vulnerability

Please do not report a security problem in a public issue. Report it
privately instead, with GitHub's private vulnerability reporting:
[report a vulnerability](https://github.com/Kingsley-Htut/Pennytrack/security/advisories/new)
(you need a GitHub account). Only you and the owner can see the report.

Please include what PennyTrack version and macOS version you used, what you
did, and what happened. Do not include your own expense data.

PennyTrack is kept by one person in their spare time, so there is no promise
of a reply time, but every report is read. A confirmed problem is fixed in a
new release, and the report is published as an advisory once the release is
out.
