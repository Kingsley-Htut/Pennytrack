# 0013: Web app skeleton, sessions and errors

## Status

Accepted (2026-12-17)

Related: ADR 0005 (Flask, server-rendered pages), ADR 0012 (menu uses SQLite),
requirements FR-22, issue #39.

## Context

Step 18 builds the base that every later page and API route uses. Flask signs
its session cookie, which carries the CSRF token and flash messages, with a
secret key, so the app needs one. Waitress serves requests on several threads,
and Python's sqlite3 module refuses by default to use a connection on a thread
other than the one that opened it. Errors need one consistent shape for the API
and for pages.

## Options considered

Secret key:

- A. A new random key each time the server starts, kept only in memory.
- B. A random key saved once to a file under `~/.pennytrack/`.
- C. A fixed key in the code.

Database access:

- A. One repository per request, created on first use and kept in `flask.g`.
- B. One repository for the whole app, shared by every request.

Success messages:

- A. Flask's built-in `flash()`.
- B. A message carried in the page address after a redirect.

## Decision

- Secret key: option A, `secrets.token_hex(32)` at every start. Nothing is
  written to disk. C is unsafe because anyone with the code could forge a
  session. B adds a secret file to protect, for little gain in a single-user
  local app.
- CSRF tokens last as long as the session (`WTF_CSRF_TIME_LIMIT = None`)
  instead of Flask-WTF's default of one hour, so a page left open still works.
  A form opened before a restart is rejected with a 400 response that asks the
  user to reload the page.
- The session cookie uses `SameSite=Lax`.
- Success messages: option A, `flash()`, shown once.
- Database access: option A, so nothing database-related is shared between
  threads.
- The JSON API lives under `/api/`. `GET /api/health` returns
  `{"status": "ok"}` when the database can be read.
- Errors under `/api/` are JSON:
  `{"error": {"status": ..., "title": ..., "message": ...}}`. Other errors are
  a small HTML page. `ValidationError` gives 400, a failed CSRF check 400,
  `ExpenseNotFoundError` 404, an unknown address 404, a wrong method 405 with
  an `Allow` header, `StorageError` 503, and anything unexpected 500 with a
  general message. Details of unexpected errors go to the server log, never to
  the response.

## Consequences

- Restarting the server makes any open form fail once; reloading fixes it.
  Flash messages not yet shown are lost on restart.
- No secret is stored on disk.
- Each request builds its own repository and services. This costs a little
  time but keeps requests independent.
- The health check, like the menu, creates a missing database on first use.
- State-changing API requests also need a CSRF token. How API clients send it
  is decided in Step 19.
