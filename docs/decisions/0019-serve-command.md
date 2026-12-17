# 0019: The `pennytrack serve` command

## Status

Accepted (2026-12-17)

Related: ADR 0005 (Flask web app, CLI kept), ADR 0012 (menu uses SQLite),
ADR 0013 (web app skeleton), requirements FR-23, NFR-02 and NFR-08, issue #42.

## Context

The web app has been built since Step 18 but could only run inside the tests.
FR-23 says it is started with a new `pennytrack serve` command and that
`pennytrack` with no command still opens the menu. NFR-02 says the server
binds to 127.0.0.1, and that any other address needs its own decision and a
documented warning. Step 10 chose Waitress, a pure-Python server, because
Flask describes its built-in server as for development only.

Two facts from the project owner's Mac (Step 26 inspect, 2026-12-17): ports
5000 and 7000 are already taken by macOS (AirPlay Receiver), and the
`pennytrack` command did not exist, because `pyproject.toml` declared no
entry point. Only `python -m pennytrack` worked, although the docs already
said `pennytrack migrate-json`.

## Options considered

Default port:

- A. 8765: free on the owner's Mac and rarely used by other tools.
- B. 8000: familiar, but used by many developer tools.
- C. 5000: Flask's usual port, but taken by AirPlay Receiver on macOS.

Address:

- A. Always 127.0.0.1, with no option to change it.
- B. A `--host` option limited to this computer's own addresses.
- C. A `--host` option for any address, with a printed warning.

Database checks:

- A. The menu's checks, then open the database once before serving.
- B. Start at once and let the first page report any problem.

Browser:

- A. Print the address only.
- B. An `--open` option.
- C. Open the browser every time, with a `--no-browser` option.

## Decision

Option A in every case.

- `pennytrack serve [--db-file PATH] [--port N]`. The default database is
  `~/.pennytrack/pennytrack.db` and the default port is 8765. A port must be a
  whole number from 1024 to 65535; lower ports are reserved for the system.
- The address is always 127.0.0.1. There is no `--host` option.
- `--data-file` belongs to the menu. `pennytrack --data-file demo.db serve` is
  refused with exit code 1 and a message showing the `--db-file` command, so
  nobody believes they are serving `demo.db` while the real data is served.
- Before the server opens, the database gets the menu's checks (ADR 0012): 1.0
  JSON data without a database points to `pennytrack migrate-json`, and a
  folder or a file that is not SQLite is refused and left alone. Then the
  database is opened once, which creates and upgrades it if needed, so any
  problem is reported in Terminal with exit code 1.
- The port is taken before anything is printed. A busy port is reported with
  exit code 1 and a suggestion to try the next port. PennyTrack never quietly
  moves to another port, so the address stays predictable.
- When it is ready it prints the version, the database, the address, that
  only this computer can reach it and there is no login, and how to stop it.
  Ctrl+C prints `PennyTrack stopped.` and exits with code 0. Nothing secret is
  printed. Unexpected errors are logged with details in Terminal, never shown
  in the browser (ADR 0013).
- The address is printed and the browser is not opened.
- `pyproject.toml` declares the `pennytrack` command, so `pennytrack serve`,
  `pennytrack migrate-json` and `pennytrack import-csv` work after
  `pip install -e .`. `python -m pennytrack` still works.
- The code is in `src/pennytrack/web/server.py` (taking the port and running
  Waitress) and `src/pennytrack/cli.py` (the command, the checks and the
  messages). `cli.py` imports the web app only when `serve` runs, so the menu
  starts without loading Flask.

## Consequences

- Other computers, phones and tablets cannot use the web app. This is
  deliberate in 2.0.
- There is no login. Anyone using the same computer account can open the app
  while it runs. This is documented in the user guide and the known
  limitations.
- Existing installs must run `python -m pip install -e .` once more to get the
  `pennytrack` command.
- Restarting the server makes a form opened before the restart fail once
  (ADR 0013). Reloading the page fixes it.
- A check against DNS rebinding (a website reaching the app through a
  look-alike address) and a strict Content Security Policy remain for Step 28.
