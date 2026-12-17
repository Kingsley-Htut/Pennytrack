# 0017: The import page keeps the previewed file in memory

## Status

Accepted (2026-12-17)

Related: ADR 0010 (CSV import), ADR 0013 (web app skeleton), ADR 0015
(files in the API), requirements FR-20 and section 7.3, ui-design section 8.5,
issue #42.

## Context

Requirement 7.3 says an import is applied only after an explicit
confirmation, and that the data applied is the same file content that was
previewed, checked again when applied. On the Import / Export page the preview
and the confirmation are two separate requests. A browser cannot send a chosen
file a second time, so the confirmation needs another way to reach the file
that was previewed.

## Options considered

- A. Keep the previewed text in the app's memory under a random one-time
  code. The Import buttons send only the code.
- B. Put the CSV text in a hidden field of the confirmation form. Browsers
  rewrite line endings when they send a form, which can change a description
  that spans several lines and can push a file near the 5 MiB limit over the
  upload limit. The page would also carry the whole file.
- C. Ask the user to choose the same file again, and refuse it if it differs.
  This is simple but clumsy.

## Decision

Option A, in `pennytrack.web.import_drafts`:

- A preview without row errors is kept as a draft: the file's text, its name,
  the number of new rows and the row numbers of the duplicates. The code is
  32 random characters from Python's `secrets` module.
- At most 5 drafts are kept, each for one hour. Nothing is written to disk.
  A restart forgets every draft, and it also changes the form key (ADR 0013).
- Taking a draft removes it, under a lock, because Waitress serves requests on
  several threads. One preview can be imported once, so a double click or a
  form sent again can never import twice.
- The import checks the text again against the expenses stored at that
  moment. If the new rows or the duplicates differ from what the preview
  showed, nothing is imported and a new preview is shown instead (status
  409).
- Each import choice is a small form of its own, with a hidden
  `include_duplicates` field and a button that names exactly what it imports,
  for example "Import 112 new expenses" or "Import all 120, including 8
  duplicates". This replaces the checkbox in wireframe 8.5, because a button's
  count cannot follow a checkbox without JavaScript.

## Consequences

- The app now keeps a little state between requests: at most 5 files of up to
  5 MiB each, about 25 MiB in the worst case.
- Someone who waits more than an hour, or restarts PennyTrack, has to choose
  the file again. The page says so.
- The JSON API is unchanged: a script sends the file again to
  `POST /api/import`, which checks it again.
- Tests replace the store's clock to check expiry, and the store is created
  per app, so tests never share drafts.
