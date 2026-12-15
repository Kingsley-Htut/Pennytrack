# 0005: Flask with server-rendered templates, and the CLI in 2.0

## Status

Accepted (2026-12-15)

## Context

PennyTrack 2.0 adds a local web application with a browser interface and a JSON
API. The project rules require that it works offline (no CDNs), binds to
127.0.0.1, escapes user text, protects state-changing requests, keeps route
handlers thin and takes its dependencies by injection. It is maintained by one
person who is a web beginner, so the fewest moving parts wins.

The 1.0 command-line interface is an interactive menu. `main()` in `cli.py`
builds a `JsonExpenseRepository`, wraps it in an `ExpenseService` and passes
that service to `Cli`. The argument parser has only `--data-file` and
`--version`; it has no subcommands.

Facts checked on PyPI on 2026-12-15:

- Flask 3.1.3 requires Python 3.9 or newer. It depends on blinker, click,
  itsdangerous, jinja2, markupsafe and werkzeug (and on importlib-metadata only
  below Python 3.10).
- Flask-WTF 1.3.0 requires Python 3.10 or newer and depends on flask,
  itsdangerous and wtforms. WTForms 3.3.2 requires Python 3.11 or newer.
- PyPI lists no Python version classifiers for these packages. Python 3.11 and
  3.13 are allowed by their metadata, but support is proven only when CI runs
  on both (Step 10).

## Alternatives considered

Web approach:

- **Flask with server-rendered Jinja2 templates**: small and long established,
  no build step and no Node.js. Templates only display data. Chosen.
- **FastAPI with Jinja2 templates**: strong input validation and generated API
  documentation, but it is built around JSON APIs. Server-rendered pages would
  need a separate server program and extra packages for forms, and its
  validation would have to be proven never to turn a JSON number into a Decimal
  through a float. It has no built-in CSRF protection either. Not tested here.
- **A Python JSON API plus a separate JavaScript app**: the richest
  interactivity, but it needs Node.js, a build step, a second language, a
  second test setup and bundling to work offline. Too much for one maintainer.

The 1.0 command-line interface:

- **Keep it as a second front end on the shared services**: chosen.
- **Freeze it on the JSON file**: least work, but the CLI and the web app would
  hold two copies of the data that drift apart.
- **Retire it**: simplest code, but it removes a working feature (about 1,400
  lines including tests) and would need an explicit CHANGELOG note.

## Decision

- The web layer is **Flask** with **server-rendered Jinja2 templates**. Plain
  JavaScript is used only where needed (for example delete confirmation and
  charts). There is no JavaScript framework, no Node.js and no build step.
- The app is created by an app factory that receives its service and repository
  by injection, so tests can use fakes and temporary databases.
- Page routes call the services directly. The JSON API is a second thin layer
  over the same services. Neither contains business rules or SQL, and both map
  errors to clear messages and correct HTTP status codes.
- The templates rely on Flask's automatic escaping of user text. A test must
  prove this (Step 21).
- The 1.0 CLI is **kept**. It offers the 1.0 expense features only. Budgets,
  CSV import and charts are web-only in 2.0.
- The CLI uses the same services and the same SQLite repository as the web app,
  with no duplicated logic.
- The CLI keeps using the JSON file until the migration exists (Step 14). After
  that it uses SQLite. If it finds 1.0 JSON data and no database, it says so and
  points to the migration instead of showing an empty list.
- Running `pennytrack` with no subcommand still opens the interactive menu.
  Step 26 adds a `serve` subcommand, and a test must prove that the bare
  command is unchanged.
- The meaning of `--data-file` in 2.0 (a database file, or the JSON source for
  the migration) is decided in Step 14.

Still open, decided in Step 10 with a one-line reason per dependency:

- The CSRF mechanism: Flask-WTF (adds Flask-WTF and WTForms) or a small token
  check built on itsdangerous, which Flask already depends on.
- Which server runs the app. Flask documents its built-in server as a
  development server, and whether that is acceptable for one local user is
  decided after reading the current Flask documentation.

## Consequences

- New runtime dependencies are Flask and its dependencies, plus possibly
  Flask-WTF and WTForms. Each is justified when added.
- Pages reload on each action. This is simpler and works offline, but is less
  interactive than a JavaScript app.
- The page routes and the JSON API are two thin layers that must stay
  consistent. Both call the same services, and both are tested.
- The CLI remains a second front end to keep working and tested. Its tests stay
  and are adapted, and any change in its behaviour goes in the CHANGELOG.
- Changes to the CLI's storage and to `--data-file` are deliberate, tested and
  documented, never silent.
