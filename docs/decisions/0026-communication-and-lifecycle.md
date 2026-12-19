# 0026: A protected local server, one lock per database, one process

## Status

Accepted (2026-12-20)

Related: ADR 0019 (`pennytrack serve`), ADR 0021 (Host check and session
cookie), ADR 0023 (database problems), ADR 0024 (pywebview), requirements-v3
FR-25, FR-26, FR-28, FR-39, NFR-02, NFR-15 and NFR-18, issue #70.

## Context

The window shows the 2.0 pages (ADR 0024), so it needs a way to reach the
web app. The app must also make sure only one PennyTrack uses a database at
a time (FR-26, FR-39) and must stop everything cleanly when it closes, even
after an error (FR-28, NFR-18).

The threat. A server on 127.0.0.1 cannot be reached from other computers
(NFR-02), but every program on this Mac can connect to it, and so can web
pages open in a browser. 2.0 already defends against web pages:

- the Host check refuses requests sent to any name other than 127.0.0.1 or
  localhost, which stops DNS rebinding (ADR 0021)
- CSRF tokens stop other websites from changing data (ADR 0013, ADR 0014)
- strict security headers stop other websites from loading PennyTrack's
  pages and files (ADR 0022)

A program running on the Mac is not stopped by any of these. It can send the
right Host header and read every page, the export and a CSRF token. 3.0 must
refuse requests that do not come from the app's own window (NFR-15).

The Step 1 inspect found that `open_server()` already accepts port 0 and
reports the port it got, but the server stops only on Ctrl+C.

## Options considered

How the window reaches the pages:

- A. The local server on 127.0.0.1, on a free port that macOS picks at each
  launch (port 0).
- B. The local server on a fixed port, such as 8766. It fails whenever
  another program already has that port.
- C. No HTTP: pywebview's bridge between JavaScript and Python. Every page,
  form and API call would have to be rewritten, which is out of scope.

Protection from other programs:

- A. A secret for each launch, kept only in memory, that the window proves
  it has, on top of the 2.0 checks.
- B. The 2.0 checks only. Local programs could still read everything.

One running copy:

- A. A lock file held with `flock`. The system releases it when the process
  ends in any way, including a crash or a force quit.
- B. A file that holds the process ID. After a crash, the next launch has to
  guess whether that process is still PennyTrack.

Where the server runs:

- A. On a background thread in the app's own process.
- B. In a separate child process. It is more isolated, but it can be left
  running if the app crashes.

## Decision

Option A in every case.

The port:

- The app starts the server with port 0 and opens the window on
  `http://127.0.0.1:<port>/`, using the port the system gave it. The address
  is always 127.0.0.1, never 0.0.0.0. The session cookie is named after the
  port, as in 2.0 (ADR 0021).

The launch secret:

- At each launch the app makes a random secret with Python's `secrets`
  module. It is kept only in memory: never written to a file, the log or the
  address bar.
- The window first opens a start address that carries the secret. The server
  compares it in constant time (`secrets.compare_digest`), sets a cookie that
  holds it, and redirects to the dashboard. The start address works once.
- The cookie is `HttpOnly`, so page scripts cannot read it, and
  `SameSite=Strict`, so it is only sent with requests from PennyTrack's own
  pages. It has no expiry date, so it ends when the app quits.
- When the app runs with a secret, every request without the right cookie is
  refused with a plain error page before anything else runs, after the Host
  check. Static files included.
- `pennytrack serve` runs without a secret and behaves exactly as in 2.0, so
  browser mode keeps working for development and as a fallback.
- The cookie name, the start address and the error text are settled in
  Step 9, tests first.

One running copy:

- The lock is a file next to the database (`pennytrack.db.lock` beside
  `pennytrack.db`), held with an exclusive, non-blocking `fcntl.flock`. The
  app, the 1.0 menu and `pennytrack serve` all take it, so one PennyTrack
  uses a database at a time (FR-39).
- Opening PennyTrack again from the Dock or Finder normally brings the
  running copy to the front, because macOS does not start a second copy of
  an app bundle that is already running. This is checked on the owner's Mac
  in Step 12.
- Any other second start finds the lock taken. The app says that PennyTrack
  is already running and quits; the menu and `serve` print the same and exit
  with code 1. Nothing is opened or changed.
- A lock left by a crash or a force quit is free again, because the system
  released it with the process. The file itself is left in place and reused.

Startup and shutdown:

- Startup order: take the lock, check the data folder, make the automatic
  backup if one is due, start the server and wait until it answers, then
  open the window (FR-25). If any step fails, the app shows an error window,
  logs the details, undoes the steps already done in reverse order and quits.
- pywebview runs on the main thread, as macOS requires for windows. The
  server runs on a background thread in the same process.
- When the window closes or the app quits, pywebview returns control to the
  app, which stops the server, closes the database and releases the lock. This
  is in a `finally` block, so it also happens after an error.
- The reusable local server module (Step 8) provides start, wait until it
  answers, and stop, used by both `pennytrack serve` and the app. How
  Waitress is stopped from another thread is checked against the installed
  Waitress in Step 8.

## Consequences

- No port can clash, and `pennytrack serve` on 8765 never conflicts with the
  app's port.
- Other programs on the Mac and web pages in a browser can reach the port but
  get only a refusal. A program that can read the app's memory, or that runs
  with the owner's full rights, can still do anything the owner can, as with
  any app. PennyTrack still has no accounts, passwords or encryption.
- Browser mode (`pennytrack serve`) has the 2.0 protection only, as before.
  This is noted in the known limitations and SECURITY.md when the protection
  is built.
- Two PennyTracks can no longer share a database. Two copies on different
  databases still can. This is a change from 2.0 and goes in the CHANGELOG
  when the lock is built (Step 10).
- A force quit can stop the server in the middle of a request. SQLite's
  journal protects the database, as in 2.0.
- One process means nothing can be left running after the app has gone.
