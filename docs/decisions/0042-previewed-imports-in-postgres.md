# 0042: Previewed imports are kept in Postgres online

## Status

Accepted (2026-12-30)

Related: ADR 0017 (previews in memory, still true for the Mac app), ADR 0035
(row-level security), ADR 0037 (migrations), requirements-v4 FR-50 and FR-53.

## Context

A preview and its import are two requests, and a browser cannot send the chosen
file twice. PennyTrack keeps the file in between. On a Mac that is in memory.

Online, memory is emptied whenever the free host puts the website to sleep. Only
the code kept members apart there, not Postgres. And 5 previews of 5 MiB for each
of 50 members could reach 1.25 GiB, while the planned free database holds 1 GB.

## Options considered

How many each account keeps:

- A. **The newest one.** At most 250 MiB for 50 accounts.
- B. Five, as on a Mac.

How long:

- C. **One hour, as on a Mac.** A file holds private details, so it goes soon.
- D. One day.

Files of people who never come back:

- E. **Every new preview clears away everybody's old ones.** A host that sleeps
  cannot run a clean-up at fixed times.
- F. Only when that member previews a file again. It could stay for months.

## Decision

Options A, C and E, with migration 0005.

- The table `import_previews` has the account as its key, so there is never more
  than one row for each. It has the same rules as every other private table.
- The file is kept as bytes, because a text in Postgres cannot hold a NUL character.
- An import deletes the preview and saves the expenses in one change. Two clicks
  import once, and an import that fails can be tried again.
- If the expenses changed since the preview, the answer is still a refusal (409)
  with a new preview. What a refused request did is normally undone, so the page
  says that this one change must be saved.
- `forget_old_previews()` deletes what has expired and returns nothing. It runs as a
  role of its own, `pennytrack_cleaner`, which cannot sign in. Its rule reaches only
  expired previews, and it may read only the column with their time.
- The Mac app does not change.

## Consequences

- With two tabs open, the older preview is no longer available. The page says so and
  asks for the file again.
- If nobody previews a file for a while, an old one stays until somebody does. It
  cannot be imported any more.
- A backup made within that time contains the file. Step 36 decides whether backups
  leave this table out.
- Postgres frees the space of replaced previews a little later, so somebody who
  previews large files again and again could fill the database. Step 27 adds limits.
- Each account keeps private details for a short time in one more table, which
  deleting the account also empties.
