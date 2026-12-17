# 0015: Budgets, reports, import and export in the JSON API

## Status

Accepted (2026-12-17)

Related: ADR 0004 (CSV export), ADR 0010 (CSV import), ADR 0014 (API
conventions), requirements FR-10, FR-14 to FR-20, FR-22 and NFR-10, issue #39.

## Context

FR-22 asks the API to cover budgets, reports, CSV import and CSV export, with
the same rules as the menu. Three questions needed an answer: how a CSV file
is sent, how a request names the overall budget, and how to avoid writing the
import steps (check, back up, save) and the export format twice.

## Options considered

Sending a CSV file:

- A. A multipart form upload in a field named `file`, which is what a browser
  file field and `curl -F` send.
- B. The raw CSV text as the whole request body.
- C. The CSV text inside a JSON string.

Naming the overall budget:

- A. `category` is always required, and `null` means the overall budget.
- B. Leave `category` out for the overall budget.

The import steps and the export format:

- A. Shared functions that both the menu and the API call.
- B. Repeat the steps in the API route.

## Decision

- Upload: option A. It is the standard way to send a file, and the import
  page (Step 25) sends files the same way.
- Overall budget: option A. With B, forgetting the category by mistake would
  silently change the overall budget.
- Shared code: option A. `import_service.run_import()` refuses a plan with
  invalid rows, backs up the database and saves every row in one change. The
  menu's `import-csv` command now uses it too. `export.write_csv()` writes the
  CSV for both the file export and the new `csv_bytes()` download, so the two
  can never differ.
- Export is a download (`GET /api/export`). The server never writes a file
  (FR-10).
- Import has two calls: `POST /api/import/preview` saves nothing, and
  `POST /api/import` saves. Duplicates are skipped unless
  `include_duplicates=true` is sent.
- Today's date comes from the app setting `TODAY` (default
  `datetime.date.today`), so budget defaults are testable (NFR-10).
- A request larger than the 5 MiB import limit plus 64 KiB is refused with
  413 before it is read.

## Consequences

- The menu's import output changed slightly: the backup line is printed after
  the import succeeds instead of before. If saving fails, nothing has changed
  and only the error is shown.
- A preview also opens the database, so a missing database is created, as
  with every other web request.
- Clients must send budget amounts as strings, like expense amounts.
