# 0033: Two editions in one repository

## Status

Accepted (2026-12-29)

Related: ADR 0005 (server-rendered web app), ADR 0021 (Host check), ADR 0025
(Briefcase), requirements-v4 FR-47, NFR-41, issue #123.

## Context

4.0 adds a website for several people. The Mac app promises no account and no
internet connection, and its pages, services and tests are worth keeping.

The Step 4 inspect found that the web layer mixes the two worlds in a few
places:

- `create_app()` always registers the Mac-only pages (backups, the welcome
  page, the files page and the 1.0 import).
- `pages.py`, `navigation.py` and the Dashboard, Settings and Import / Export
  templates link to some of those pages.
- `web/context.py` always opens SQLite, and the settings pages and the JSON
  API show the database's path.
- The Mac app contains everything in `src/pennytrack`, because that folder is
  Briefcase's only source.

## Options considered

- A. **A second package, `src/pennytrack_hosted`, that builds its own app**
  from the shared pages, services and templates.
- B. **A folder inside `src/pennytrack`.** Simple imports, but its code would
  ship inside the Mac app without ever running there.
- C. **A separate repository.** Clean, but the shared code would be copied or
  published as a package, and one change would need two pull requests.
- D. **One app with a setting that switches features off.** One mistake in the
  setting would show Mac pages online.

## Decision

Option A.

- `pennytrack` never imports `pennytrack_hosted`. The hosted package may
  import `pennytrack`. A test checks this.
- Each edition has its own function that builds the app. The hosted one never
  registers the Mac-only pages, so they do not exist there.
- Shared pages ask for their storage, clock and links through one small
  interface, and no longer name SQLite or a Mac-only page themselves.
- The hosted edition's packages are an optional extra, `hosted`, with exact
  versions. They are never among the core or desktop dependencies.
- The Host check stays in both. Each edition gives it the addresses it allows.

## Consequences

- The Mac app contains no hosted code and no hosted packages.
- A change to a shared page affects both editions, so both sets of tests run
  for every pull request.
- Shared pages must be separated from the Mac-only parts first (issue #124).
  The existing tests guard the Mac app while that happens.
