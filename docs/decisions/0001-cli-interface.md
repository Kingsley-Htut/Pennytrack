# 0001: Use a command-line interface for v1.0

## Status

Accepted

## Context

PennyTrack is a learning project that should run on any desktop with Python and
no extra dependencies. The interface should be quick to build, easy to test and
should not distract from the core logic (validation, storage, services).

## Alternatives considered

- **Desktop GUI (tkinter or a third-party toolkit)**: richer, but GUI code is
  harder to test and adds concepts unrelated to the project goals.
- **Web interface (Flask or similar)**: needs a framework, a server and
  front-end work. Better suited to a later version that reuses the service
  layer.
- **argparse subcommands** (`pennytrack add --amount 5 ...`): scriptable, but
  every field must be supplied up front, so a typo means retyping the whole
  command.

## Decision

Provide an interactive numbered menu using only the standard library. Each
field is prompted separately and re-prompted on invalid input. `argparse` is
used only for `--data-file` and `--version`.

The CLI receives its input function, output function and clock as parameters,
so tests can script a whole session. It contains no business rules and never
touches files directly.

## Consequences

- No third-party dependencies for the interface.
- Sessions are testable without a terminal.
- Not scriptable in v1.0: no flags for adding or listing expenses.
- Interactive only: there is no mid-form cancel. Quitting during a form
  discards it, because nothing is saved until the form is complete.
- A GUI or web interface could later reuse `ExpenseService` unchanged.
