# 0043: One JSON file for the complete export, and limits for each account

## Status

Accepted (2026-12-30)

Related: ADR 0010 (CSV import), ADR 0035 (database roles), ADR 0036 (sessions),
requirements-v4 FR-54, FR-55, FR-58 and NFR-38.

## Context

The CSV export holds only expenses. Everybody should be able to take everything with
them, and the website has to read the same file from the Mac app in step 25.

Online, a free database holds 1 GB for everybody. Nothing limits how long a text may
be: the storage took one description of 1,000,000 characters. Measured with 10,000
made-up expenses in Postgres 18.7, in Claude's Linux workspace:

| Length of a description | Added | After every one was edited |
|---|---|---|
| 25 characters | 2.6 MB | 4.8 MB |
| 200 characters | 4.4 MB | 8.4 MB |
| 500 characters | 7.4 MB | 14.6 MB |

## Options considered

The file:

- A. **One JSON file with a version.** One thing to keep, and easy to check strictly.
- B. A ZIP with several CSV files. Easier to open in a spreadsheet, harder to import
  safely.

The limits:

- C. **10,000 expenses and short texts.** About 420 MB for 50 full accounts.
- D. Half of that.

An imported text that is too long:

- E. **Refuse the file and list the rows.** Nothing changes in silence.
- F. Shorten the text and say so.

## Decision

Options A, C and E.

- [The complete export](../complete-export.md) describes the file. Both editions make
  the same one. The CSV export stays as it is.
- The page offers it, and online Settings too. The JSON API does not, because nothing
  needs it and every address has to be protected.
- The website still may not read the sessions. Migration 0006 adds one function that
  returns the times of the present account's sessions, and no fingerprint. It takes no
  account as a value, so the website cannot ask for another one by mistake.
- An account whose identity is missing gets an error, not a file that looks complete.

Limits online, built in step 27. The Mac app has none:

| What | Limit |
|---|---|
| Expenses | 10,000 |
| Description | 200 characters |
| Category name | 50 characters |
| Custom categories | 100 |
| Budget changes | 1,000 |
| Files previewed or imported in 24 hours | 20 |
| Exports in 24 hours | 10 |

## Consequences

- The file is not encrypted, and holds an address and a Google account ID online. The
  page says so.
- A spreadsheet does not open it as a table.
- Previews may need 250 MB more. Texts in Chinese or with emoji need more room than
  measured here, so the very worst case could still fill the database.
- A Mac file with longer texts cannot be imported online until they are shortened.
- Until step 27 nothing keeps to these limits, so the website must not go online.
