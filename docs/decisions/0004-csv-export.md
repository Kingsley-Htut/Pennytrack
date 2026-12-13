# 0004: CSV export format and overwrite policy

## Status

Accepted

## Context

Users want to analyse their expenses in a spreadsheet. The export must open
correctly in Excel and LibreOffice, must be predictable, and must never
destroy data the user already has.

## Alternatives considered

- **Plain UTF-8 without a BOM**: the cleanest bytes, but Excel on Windows then
  assumes a legacy encoding and garbles accented characters.
- **Excel (.xlsx) output**: richer, but needs a third-party dependency.
- **Writing straight to the target file**: simpler, but a failure part-way
  leaves a truncated file and destroys the previous export.
- **Exporting exactly what is stored**: round-trips perfectly, but allows
  formula injection through descriptions such as `=HYPERLINK(...)`.

## Decision

- Columns are fixed: `id,date,amount,category,description`.
- Rows are ordered by date, then ID number.
- Files are UTF-8 with a byte order mark, with CRLF line endings.
- Amounts are written as plain decimal text with two decimal places.
- Category and description text starting with `=`, `+`, `-`, `@`, tab or
  carriage return gets a leading apostrophe so spreadsheets treat it as text.
- Only files ending in `.csv` are written (a missing extension is added), so
  an export can never overwrite the JSON data file.
- An existing file is replaced only after confirmation. The new file is
  written to a temporary file in the same folder and swapped in with
  `os.replace`; a failed export leaves the old file intact.
- Missing folders are an error; export does not create directories.

## Consequences

- Excel shows accented characters correctly.
- Text beginning with those characters is altered in the export (an extra
  apostrophe), so such files do not round-trip exactly. Importing is out of
  scope for v1.0.
- If another program (such as Excel) has the file open, Windows refuses the
  swap and the user sees an error instead of a corrupt file.
- There is a small window between the existence check and the swap in which
  another process could create the file. This is acceptable for a
  single-user tool.
- Exports are unencrypted and contain real data. `.gitignore` excludes
  `*.csv`, but users must still look after the files themselves.
