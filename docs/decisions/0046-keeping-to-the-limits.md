# 0046: How the limits for each account are kept

## Status

Accepted (2026-12-31)

Related: ADR 0035 (rules in Postgres), ADR 0039 (tables), ADR 0042 (previews), ADR 0043
(the numbers), requirements-v4 FR-58 and NFR-38.

## Context

ADR 0043 says how much one account may keep and do online. Texts had no limit at all.
Two requests at once could both have taken the last place for a category or a budget,
because only adding expenses locked the account. And a file that is refused is not free:
the website read every expense of the account before it looked at the file.

## Options considered

Where the limits are kept:

- A. **Lengths in the code and in Postgres, numbers in the code with the account locked.**
- B. Everything in Postgres as well, with triggers. Stronger, but logic that is hard to
  see and test, and slow for a large import.

What counts as a file:

- C. **Every file that is checked, also if it is refused.**
- D. Only files that work. Broken ones could then be sent all day.

What a day is:

- E. **Any 24 hours.** Nobody can use two days at midnight.
- F. A calendar day.

## Decision

Options A, C and E, online only.

- The code says which text is too long, at its field or its row of a file. A `CHECK` in
  Postgres refuses it too, should the code ever forget (migration 0009).
- Adding an expense, a category or a budget locks the account first, and counts after
  that.
- A use is noted in a change of its own, before the page reads anything from the
  database. So a request that fails counts as well, and one that is refused costs almost
  nothing. What fails without the database, such as a missing file, does not count.
- Previewing a file and importing it counts once.
- The notes hold an account, a kind and a time. The website may add and read its own, but
  not choose the time, change or delete them. Every new note clears away everybody's old
  ones, as with previews.
- A reached limit answers with 409, or with 429 and `Retry-After` if waiting helps.

## Consequences

- Custom categories and budget changes cannot be deleted, so nobody can make room for
  more. The message says so.
- If nobody checks a file or exports, old notes stay until somebody does.
- Reading pages has no limit. The load test in step 32 and the review in step 33 look at
  that again.
- Each file and export needs one more short change in the database.
