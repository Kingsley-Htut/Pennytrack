# Security policy

## Scope

PennyTrack is a local, single-user expense tracker: a command-line menu, and a
web app that runs on your own computer. It never connects to the internet and
has no accounts or authentication. Its security properties are about
protecting your local data, and about keeping other websites open in your
browser away from the web app.

## What PennyTrack does and does not do

- **Unencrypted storage.** Expenses are stored as plain JSON, by default in
  `~/.pennytrack/expenses.json`. Anyone who can read that file can read your
  expenses. PennyTrack does not encrypt data and does not set special file
  permissions.
- **No backups.** Copy the data file yourself if you want a backup.
- **Safe writes.** Data is written to a temporary file and swapped in only after
  the write succeeds, so a failed write leaves the existing file intact.
- **Corrupt data is never overwritten.** If the data file cannot be read, nothing
  is saved over it.
- **No file locking.** Do not run two copies against the same data file.
- **Unencrypted exports.** CSV exports are plain text. Treat them like your data
  file.
- **Spreadsheet formula protection.** In CSV exports, text starting with `=`,
  `+`, `-`, `@`, tab or carriage return gets a leading apostrophe so spreadsheets
  treat it as text.
- **Export cannot overwrite your data.** Only files ending in `.csv` are written,
  and an existing file is replaced only after confirmation.

## The web app

- `pennytrack serve` listens on 127.0.0.1 only, so other computers cannot
  connect. There is no login: anyone using your computer account can open it
  while it runs.
- Forms and the JSON API need a CSRF token, so other websites cannot make
  changes.
- The web app only answers requests sent to 127.0.0.1 or localhost. A request
  with any other name is refused, which stops other websites from reading
  your data through DNS rebinding (ADR 0021).
- Every response carries a strict Content Security Policy and other security
  headers (ADR 0022). The browser loads scripts, styles and images only from
  PennyTrack, sends forms only to PennyTrack, and never shows PennyTrack
  inside another website's page.
- Each port has its own session cookie, named `pennytrack_<port>`. It holds
  only the CSRF token and any message for the next page, and it is signed with
  a key that changes every time the web app starts.

## Repository hygiene

Never commit live expense data, exports, credentials, `.env` files or tokens.
`.gitignore` excludes `.pennytrack/`, `exports/`, `*.csv` and `.env`. The only
data shipped in the repository is synthetic sample data in `examples/`.

## Supported versions

PennyTrack has not had a stable release yet. Only the latest commit on `main` is
supported.

## Reporting a vulnerability

Please do not open a public issue containing exploit details. Use GitHub's
private vulnerability reporting on the repository's **Security** tab if it is
enabled. If it is not, open an issue titled "Security" that says only that you
have a concern, and ask for a private way to share the details.
