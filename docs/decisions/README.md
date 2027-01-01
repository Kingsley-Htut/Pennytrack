# Architecture decision records

Each record explains one significant design choice: the problem, the options
considered, what was decided and what follows from it. Accepted records are
left as written: when a later decision changes an earlier one, the note
column below points to the later record.

Every record listed here has the status Accepted.

| No. | Decision | Note |
|---|---|---|
| [0001](0001-cli-interface.md) | Use a command-line interface for v1.0 | 1.0. The menu is kept in 2.0 (0005) |
| [0002](0002-json-storage.md) | Use a local JSON file for storage | 1.0. Replaced by SQLite in 2.0 (0006, 0012); JSON is now read only by `migrate-json` (0009) |
| [0003](0003-decimal-for-money.md) | Use Decimal for money | 1.0, still in force |
| [0004](0004-csv-export.md) | CSV export format and overwrite policy | 1.0, still in force |
| [0005](0005-flask-server-rendered-web-app.md) | Flask with server-rendered templates, and the CLI in 2.0 | |
| [0006](0006-money-storage-and-sqlite-schema.md) | Money storage, schema approach and migration strategy for SQLite | Money as whole cents |
| [0007](0007-charts-and-offline-assets.md) | Hand-built SVG charts and locally served assets | |
| [0008](0008-sqlite-schema-layout.md) | SQLite schema layout for expenses, categories and settings | |
| [0009](0009-json-to-sqlite-migration.md) | Migrating 1.0 JSON data to SQLite | |
| [0010](0010-csv-import.md) | CSV import: limits, backups and preview by default | |
| [0011](0011-budget-storage.md) | Budget storage and services | |
| [0012](0012-cli-uses-sqlite.md) | The 1.0 menu uses SQLite | |
| [0013](0013-web-app-skeleton.md) | Web app skeleton, sessions and errors | |
| [0014](0014-json-api-conventions.md) | JSON API conventions and CSRF tokens for the API | |
| [0015](0015-budgets-reports-and-files-api.md) | Budgets, reports, import and export in the JSON API | |
| [0016](0016-chart-geometry-and-drawing.md) | Chart measurements in Python, bars drawn by templates | |
| [0017](0017-import-preview-kept-in-memory.md) | The import page keeps the previewed file in memory | |
| [0018](0018-currency-symbol-display.md) | How the currency symbol is shown | |
| [0019](0019-serve-command.md) | The `pennytrack serve` command | |
| [0020](0020-end-to-end-testing.md) | End-to-end tests without a browser driver | |
| [0021](0021-host-check-and-session-cookie.md) | Refuse other websites' addresses, and name the cookie after the port | |
| [0022](0022-security-headers-and-content-security-policy.md) | Security headers and a strict Content Security Policy | |
| [0023](0023-database-problems.md) | Damaged, busy, read-only and missing databases | |
| [0024](0024-native-window-toolkit.md) | pywebview for the native window | 3.0 |
| [0025](0025-packaging-and-signing.md) | Briefcase builds PennyTrack.app, signed ad hoc | 3.0 |
| [0026](0026-communication-and-lifecycle.md) | A protected local server, one lock per database, one process | 3.0 |
| [0027](0027-desktop-testing-and-ci.md) | Desktop tests with a fake window, CI on Linux only | 3.0 |
| [0028](0028-how-the-app-starts.md) | PennyTrack.app starts through `python -m pennytrack` | 3.0 |
| [0029](0029-build-and-install-scripts.md) | Committed scripts build and install PennyTrack.app | 3.0 |
| [0030](0030-mit-licence.md) | PennyTrack is released under the MIT licence | 3.1 |
| [0031](0031-contributions-and-support.md) | Issues and pull requests are welcome, with no promised reply time | 3.1 |
| [0032](0032-release-packaging.md) | A script zips a checked build as the release download | 3.1 |
| [0033](0033-two-editions-in-one-repository.md) | Two editions in one repository | 4.0, being built |
| [0034](0034-postgres-and-one-transaction-per-request.md) | Postgres 18, with one transaction for each request | 4.0, being built |
| [0035](0035-database-roles-and-row-level-security.md) | Database roles and row-level security | 4.0, being built |
| [0036](0036-google-sign-in-invitations-and-sessions.md) | Google sign-in, invitations and our own sessions | 4.0, being built |
| [0037](0037-migrations-with-alembic.md) | Postgres migrations with Alembic | 4.0, being built |
| [0038](0038-one-image-on-render-and-neon.md) | One container image, on Render and Neon | 4.0, being built |
| [0039](0039-postgres-tables-text-numbers-and-edits.md) | Postgres tables, and the rules for text, numbers and edits | 4.0, being built |
| [0040](0040-postgres-answers-questions-about-many-expenses.md) | Postgres answers questions about many expenses | 4.0, being built |
| [0041](0041-each-account-has-a-time-zone.md) | Each account has a time zone | 4.0, being built. Previews belong to one account |
| [0042](0042-previewed-imports-in-postgres.md) | Previewed imports are kept in Postgres online | 4.0, being built. The Mac app keeps them in memory (0017) |
| [0043](0043-complete-export-and-limits.md) | One JSON file for the complete export, and limits for each account | 4.0, being built |
| [0044](0044-importing-a-complete-export.md) | A complete export is imported into an account without expenses | 4.0, being built |
| [0045](0045-made-up-data.md) | Made-up data is marked when it is added | 4.0, being built |
| [0046](0046-keeping-to-the-limits.md) | How the limits for each account are kept | 4.0, being built |
| [0047](0047-security-events.md) | Security events are recorded in Postgres for 90 days | 4.0, being built |
| [0048](0048-deleting-an-account.md) | Deleted accounts are listed in a database of their own | 4.0, being built |
| [0049](0049-health-checks-and-logs.md) | Two health checks, and logs that name nobody | 4.0, being built |
| [0050](0050-publishing-the-image.md) | The image is public in GitHub's registry | 4.0, being built |

## Writing a new record

Use the next number (0051) and the same layout as records 0005 onwards:

- a title line, `# 0051: Title`
- `## Status`, with `Accepted (YYYY-MM-DD)` once it is agreed
- an optional `Related:` line naming other records
- `## Context`, `## Options considered`, `## Decision` and `## Consequences`

Add a line for it to the table above in the same commit.
