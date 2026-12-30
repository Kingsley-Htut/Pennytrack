# 0044: A complete export is imported into an account without expenses

## Status

Accepted (2026-12-30)

Related: ADR 0039 (tables and text), ADR 0042 (previews in Postgres), ADR 0043 (the
file and the limits), requirements-v4 FR-55.

## Context

Somebody with the Mac app wants to go on online, once, with everything. The number of
items and the total have to match the Mac app exactly. The file comes from outside, and
anybody can change a text file.

PennyTrack has no way to delete a budget change or a custom category, so an account
that was ever used may have some.

## Options considered

An account that has something already:

- A. **Only without expenses.** Expenses keep their numbers, and the total is easy to
  prove.
- B. Add to what is there and skip duplicates. Numbers change, and totals no longer
  match.

Which files:

- C. **Those of the Mac app and of the website.** A member can load an own copy again.
- D. Only those of the Mac app.

Categories that differ only in upper and lower case, such as Café and CAFÉ, which a Mac
database can hold and Postgres cannot (M18):

- E. **Keep the first spelling and say so.** Expenses keep their own spelling.
- F. Refuse the file. Nobody could correct it, because the Mac app cannot delete a
  category.

## Decision

Options A, C and E, only on the page and only online.

- **Nothing in the file is believed.** Every part, type, date, amount and number is
  checked, and an unknown or repeated name refuses the file. Its own summary has to
  match what was counted. One problem refuses everything.
- Texts that are too long or empty are listed with the expense they belong to. The
  limits are those of ADR 0043. The file may have 5 MiB, like a CSV file.
- NUL characters are removed and counted. Other old characters stay.
- For the same category and month, the file's budget wins. Categories are combined, and
  the currency symbol is the one of the file. The time zone stays. The preview says all
  of this, and the `account` part of the file is ignored.
- The preview waits where a CSV preview does (ADR 0042). Migration 0007 adds its kind, so
  neither can be imported as the other.
- Importing uses up the preview, locks the account and looks again whether it has
  expenses. After saving, everything is read back and compared. A difference undoes it
  all.

## Consequences

- Somebody who tried the website first has to delete those expenses.
- A budget or custom category whose name is longer than 50 characters cannot be
  corrected in the Mac app, so such a file cannot be imported. Expenses can still be
  moved with a CSV file.
- 10,000 expenses with 200 letters each need 3.3 MiB. In other scripts a letter needs up
  to four bytes, so a full account with long texts may be larger than 5 MiB.
- There is no sync. A later change in the Mac app does not reach the website.
