# 0041: Each account has a time zone

## Status

Accepted (2026-12-30)

Related: ADR 0017 (import previews), ADR 0036 (signing in), ADR 0039 (tables),
requirements-v4 FR-50 and FR-51, issue #149.

## Context

The Mac app takes "today" from the computer's clock. A server's clock is usually
set to UTC, where it is still yesterday during a Melbourne morning. Each member
needs their own day, from the first page they see.

Opening the pages to several members also showed that previewed imports were kept
in one list for everybody.

## Options considered

Choosing the time zone:

- A. **The browser suggests it, and the person can change it.**
- B. The person always picks it from a list. More work, and easier to get wrong.

Keeping it:

- C. **In the settings table.** It has row-level security already.
- D. In a new column of the account. That needs a migration, and the website may
  not change that table.

Previewed imports, until they are kept in Postgres (Step 21):

- E. **Each belongs to its account, which may keep 5.**
- F. No importing until then.

## Decision

Options A, C and E.

- The first sign-in page asks for the time zone. A small script chooses the
  browser's own. Without JavaScript the person picks one.
- It is saved right after the account is made, as a change of its own. If that
  fails, the account still works: its day is the day in UTC, and the page asks for
  the time zone.
- Names and rules come from the pinned `tzdata` package, never from the computer.
  Browsers may send an older name of a place, and today's name is saved.
- One request asks the clock once, so a page made at midnight has one day.
- The JSON API's settings name the time zone. It is changed on the Settings page.
- A preview's code works only for the account that uploaded the file.

## Consequences

- `tzdata` (Apache-2.0) is one more package, in the hosted edition only. It has to
  be raised when a government changes its clocks.
- Changing the time zone changes what "today" means from then on. Dates that are
  saved stay as they are.
- The website asks for one more setting on pages that need today's date.
- Until Step 21 each member can keep up to 25 MiB of previews in memory, so the
  website must not go online before that. Step 21 is done: see ADR 0042.
