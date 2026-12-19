# 0027: Desktop tests with a fake window, CI on Linux only

## Status

Accepted (2026-12-20)

Related: ADR 0020 (end-to-end tests without a browser driver), ADR 0024
(pywebview), ADR 0025 (Briefcase), ADR 0026 (local server and lifecycle),
requirements-v3 NFR-19 and NFR-22, issue #70.

## Context

CI runs on Ubuntu with Python 3.11 and 3.13. pywebview's macOS backend needs
PyObjC and macOS, so the desktop shell's real window cannot run in CI or in
the assistant's Linux workspace. Briefcase can only build the app on a Mac
(ADR 0025).

Most of what the desktop layer does can still be tested on Linux: the lock,
the data folder service, the log, backups and restore, the local server and
its protection, and the shell's startup and shutdown order when it is given
a fake window. Some things can only be seen on the owner's Mac: the window
itself, menus, dialogs, the Dock and the built app.

The repository is private, so GitHub-hosted runners use the account's
included Actions allowance. A macOS runner uses it about ten times as fast
as a Linux one.

## Options considered

- A. **Linux CI only.** The desktop package is written so that it imports
  pywebview only where the real window is made, and its tests use a fake
  window. Everything that needs macOS is checked by running blocks and the
  app on the owner's Mac, with a manual checklist.
- B. **Option A plus a small macOS CI job** that installs the desktop
  dependencies, checks that the real pywebview and PyObjC import, and runs
  the tests, without opening a window or building the app.
- C. **Option B plus a Briefcase build in CI.** Slow, and expensive in macOS
  minutes, for an app built and used on one Mac.

## Decision

Option A.

- The CI workflow stays as it is: Ubuntu, Python 3.11 and 3.13, Ruff, then
  pytest. The desktop dependencies are not installed there.
- pywebview and PyObjC are imported only inside one module of the desktop
  package, where the real window is created, and only when it is called. The
  rest of the desktop package depends on a small window interface, so the
  shell is given its window, server, clock and paths (NFR-22).
- A test checks that importing `pennytrack`, `pennytrack.web` and the desktop
  shell does not import pywebview, so the rule cannot break silently.
- Desktop tests use a fake window and, where the server matters, a real
  local server on a free port, as the 2.0 real-server tests do (ADR 0020).
- Tests that need the real pywebview are skipped where it is not installed,
  using `pytest.importorskip`, so they run in every block on the owner's Mac
  (where `.venv` has the desktop dependencies from Step 7) and show as
  skipped in CI. pytest reports every skip.
- What cannot be automated goes on a manual app checklist,
  `docs/manual-app-checklist.md`, started with the first desktop step that
  needs it and completed in Step 21. Each step that changes something
  visible says in one line what the owner should see.
- The built app is checked on the owner's Mac: the build block verifies the
  signature with `codesign` and prints the result, and the owner opens the
  app and reports what happens (Steps 19 and 20).

## Consequences

- CI stays fast and uses only Linux minutes.
- A change in pywebview or PyObjC that breaks the real window is not caught
  by CI. It is caught by the next block run on the owner's Mac, which runs
  the tests that need the real toolkit. Exact version pins (Step 7) keep such
  changes deliberate.
- The manual checklist is part of the release: every item is run on the
  owner's Mac before v3.0.0 (Step 24).
- A macOS CI job (option B) can be added later if version drift becomes a
  problem. That would need a new ADR.
