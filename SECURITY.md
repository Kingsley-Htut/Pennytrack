# Security policy

## Scope

PennyTrack is a local, single-user expense tracker: a terminal menu and a web
app that both run on your own computer. It never connects to the internet and
has no accounts or login. Its security is about two things: protecting the
data files on your computer, and keeping other websites open in your browser
away from the web app.

## Your data

- **One unencrypted database.** Expenses, categories, budgets and settings are
  stored in a SQLite database, by default `~/.pennytrack/pennytrack.db`.
  Anyone who can read that file can read your expenses. PennyTrack does not
  encrypt data and does not set special file permissions.
- **Safety copies, not regular backups.** Before PennyTrack upgrades the
  database's format, and before each CSV import, it copies the database next
  to itself. `pennytrack migrate-json` copies the 1.0 JSON file before reading
  it and never changes the original. These copies are as readable as the
  database. The user guide lists their names. To back up your data, stop
  PennyTrack and copy the database yourself.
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
  `.csv`, and replaces an existing file only after you confirm. The web app
  sends exports to your browser as downloads and never writes to a path the
  browser chooses.
- **Imports stay in memory.** A CSV file uploaded to the web app is at most
  5 MiB and is never written to disk. Its preview is forgotten after one hour
  or when PennyTrack stops (ADR 0017).

## The web app

- `pennytrack serve` listens on 127.0.0.1 only, so other computers cannot
  connect. There is no login: anyone using your computer account can open it
  while it runs.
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
- An unexpected error shows only a general message in the browser. Its
  details are written to the Terminal window that runs `pennytrack serve`.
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

## Repository hygiene

Never commit live expense data, databases, backups, exports, credentials,
`.env` files or tokens. `.gitignore` excludes `*.db`, `*.bak*`, `*.csv`,
`.pennytrack/`, `exports/` and `.env`. The only data in the repository is
synthetic: the sample file in `examples/`, the demo database script in
`scripts/` and the screenshots in `docs/images/`.

## Supported versions

Only the latest release, 2.0.0, is supported. Fixes are made on `main` and
go into the next release. Version 1.0.0 is not updated.

## Reporting a vulnerability

Please do not open a public issue containing exploit details. Use GitHub's
private vulnerability reporting on the repository's **Security** tab if it is
enabled. If it is not, open an issue titled "Security" that says only that you
have a concern, and ask for a private way to share the details.
